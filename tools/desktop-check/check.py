"""Starts the built desktop app against a small server and checks that it gets through.

The server answers like Anthology and applies the server's CORS rule. The check writes the app's
``server.json``, starts the app and passes when the interface asked for ``/api/v1/setup`` from the
app's origin **and was allowed to read the answer**: the first answer is a redirect, which a web
engine follows across origins only if that answer allows its origin. It runs over HTTPS, with a
test authority added to the system's trust store, and over plain HTTP, both on an address of this
computer that is not loopback (which web engines exempt from their rules for unencrypted content).

    python3 check.py --app PATH --modify-trust-store     # HTTPS, then HTTP
    python3 check.py --app PATH --only http

``--modify-trust-store`` adds a certificate authority to the trust store of the whole system and
removes it again. Use it on a CI runner or in a container, never on a computer you work with.

Exit codes: 0 passed; 3 the app asked, but was not allowed to read the answer; 1 anything else.
Standard library only; needs the ``openssl`` command for HTTPS.
"""

import argparse
import contextlib
import json
import os
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "client" / "src-tauri" / "tauri.conf.json"
# The server's rule (server/anthology/api/cors.py; a server test compares them).
APP_ORIGINS = ("tauri://localhost", "http://tauri.localhost", "http://anthology.localhost")
EXPECTED_ORIGIN = APP_ORIGINS[1] if sys.platform == "win32" else APP_ORIGINS[0]
PASSED, FAILED, BLOCKED = 0, 1, 3
FOLLOW_SECONDS = 5


class Failure(Exception):
    pass


# --- the server -----------------------------------------------------------------------------------


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, host: str, allowed: tuple[str, ...], tls: ssl.SSLContext | None) -> None:
        self.allowed = allowed
        self.tls = tls
        self.log: list[str] = []
        self.asked: list[str] = []  # Origin of each first request for /setup
        self.followed: list[str] = []
        super().__init__((host, 0), Handler)

    def finish_request(self, request, client_address) -> None:
        # The handshake happens here, in the request's thread, so that a failure is reported.
        if self.tls is not None:
            try:
                request = self.tls.wrap_socket(request, server_side=True)
            except OSError as error:
                self.log.append(f"TLS handshake failed: {error}")
                return
        super().finish_request(request, client_address)

    def handle_error(self, request, client_address) -> None:
        self.log.append(f"connection error: {sys.exc_info()[1]}")


class Handler(BaseHTTPRequestHandler):
    server: Server

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        origin = self.headers.get("Origin", "")
        if path == "/api/v1/health":
            self._answer(200, {"status": "ok", "version": version()})
        elif path == "/api/v1/setup" and not query:
            self.server.asked.append(origin)
            self._answer(307, None, location="/api/v1/setup?followed=1")
        elif path == "/api/v1/setup":
            self.server.followed.append(origin)
            self._answer(200, {"required": False})
        else:
            self._answer(404, {"detail": "Not Found"})

    def _answer(self, status: int, body: object, location: str | None = None) -> None:
        content = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        origin = self.headers.get("Origin")
        if origin in self.server.allowed:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        if location:
            self.send_header("Location", location)
        if content:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        origin = self.headers.get("Origin") if self.headers else None
        self.server.log.append(f"{format % args} (Origin: {origin})")


def version() -> str:
    return json.loads((ROOT / "client" / "package.json").read_text(encoding="utf-8"))["version"]


def lan_address() -> str:
    """An address of this computer that is not loopback. No packet is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # documentation address: only picks the route
        except OSError as error:
            raise Failure(f"no network to take an address from: {error}") from error
        address = probe.getsockname()[0]
    if address.startswith("127."):
        raise Failure("only a loopback address found: it would prove nothing")
    return address


# --- the test authority ---------------------------------------------------------------------------


def openssl(folder: Path, *arguments: str) -> None:
    command = shutil.which("openssl")
    if command is None:
        git = Path(os.environ.get("PROGRAMFILES", "")) / "Git" / "usr" / "bin" / "openssl.exe"
        if not git.is_file():
            raise Failure("the openssl command is needed for HTTPS")
        command = str(git)
    run([command, *arguments], cwd=folder)


def make_certificates(folder: Path, address: str, name: str) -> ssl.SSLContext:
    """A certificate authority (``ca.pem``) and a certificate of the server for ``address``."""
    (folder / "ca.cnf").write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n"
        f"[dn]\nCN={name}\n"
        "[ext]\nbasicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\n"
        "subjectKeyIdentifier=hash\n"
    )
    (folder / "leaf.cnf").write_text(
        "[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=anthology.test\n"
        "[ext]\nbasicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
        f"extendedKeyUsage=serverAuth\nsubjectAltName=IP:{address}\n"
        "authorityKeyIdentifier=keyid\n"
    )
    new = ("req", "-newkey", "rsa:2048", "-nodes")
    openssl(folder, *new, "-x509", "-days", "7", "-config", "ca.cnf",
            "-keyout", "ca.key", "-out", "ca.pem")  # fmt: skip
    openssl(folder, *new, "-config", "leaf.cnf", "-keyout", "leaf.key", "-out", "leaf.csr")
    openssl(folder, "x509", "-req", "-days", "7", "-in", "leaf.csr", "-CA", "ca.pem",
            "-CAkey", "ca.key", "-CAcreateserial", "-extfile", "leaf.cnf", "-extensions", "ext",
            "-out", "leaf.pem")  # fmt: skip
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "leaf.pem", folder / "leaf.key")
    return context


def linux_trust_store(root: Path = Path("/")) -> tuple[str, list[str], list[str]]:
    """Where a distribution takes an authority from, and how to add and to forget it."""
    # Fedora and its relatives.
    if (root / "etc/pki/ca-trust/source/anchors").is_dir():
        return "/etc/pki/ca-trust/source/anchors", ["update-ca-trust"], ["update-ca-trust"]
    # openSUSE has Debian's command with folders of its own.
    if (root / "etc/pki/trust/anchors").is_dir():
        return "/etc/pki/trust/anchors", ["update-ca-certificates"], ["update-ca-certificates"]
    return (
        "/usr/local/share/ca-certificates",
        ["update-ca-certificates"],
        ["update-ca-certificates", "--fresh"],
    )


@contextlib.contextmanager
def trusted(authority: Path, name: str) -> Iterator[None]:
    """Add the authority to the system's trust store and remove it afterwards."""
    if sys.platform == "win32":
        add = [["certutil", "-f", "-addstore", "Root", str(authority)]]
        remove = [["certutil", "-delstore", "Root", name]]
    elif sys.platform == "darwin":
        keychain = "/Library/Keychains/System.keychain"
        add = [["sudo", "-n", "security", "add-trusted-cert", "-d", "-r", "trustRoot",
                "-k", keychain, str(authority)]]  # fmt: skip
        remove = [["sudo", "-n", "security", "delete-certificate", "-c", name, keychain]]
    else:
        sudo = [] if os.geteuid() == 0 else ["sudo"]
        folder, update, refresh = linux_trust_store()
        target = f"{folder}/anthology-desktop-check.crt"
        add = [[*sudo, "cp", str(authority), target], [*sudo, *update]]
        remove = [[*sudo, "rm", "-f", target], [*sudo, *refresh]]
    try:
        for command in add:
            run(command)
        yield
    finally:
        for command in remove:
            try:
                run(command)
            except Failure as error:
                print(f"warning: the test authority may still be trusted: {error}")


def run(command: list[str], cwd: Path | None = None) -> None:
    try:
        result = subprocess.run(  # noqa: S603
            command, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=60
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Failure(f"{command[0]}: {error}") from error
    if result.returncode:
        raise Failure(f"{' '.join(command)}\n{result.stdout}{result.stderr}")


# --- the app --------------------------------------------------------------------------------------


@contextlib.contextmanager
def configured(address: str, folder: Path) -> Iterator[dict[str, str]]:
    """Write ``server.json`` where the app looks for it; yields the app's environment.

    On Linux the app gets folders of its own. The other systems offer no such switch: an
    existing file is put back afterwards.
    """
    identifier = json.loads(CONFIG.read_text(encoding="utf-8"))["identifier"]
    environment = dict(os.environ)
    if sys.platform == "win32":
        base = Path(os.environ["APPDATA"])
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = folder / "config"
        for variable, name in (("CONFIG", "config"), ("DATA", "data"), ("CACHE", "cache")):
            environment[f"XDG_{variable}_HOME"] = str(folder / name)
    file = base / identifier / "server.json"
    previous = file.read_bytes() if file.is_file() else None
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"server": address}), encoding="utf-8")
    try:
        yield environment
    finally:
        if previous is None:
            file.unlink(missing_ok=True)
        else:
            file.write_bytes(previous)


def stop(process: subprocess.Popen) -> None:
    """End the app with the processes of its web engine."""
    if sys.platform == "win32":
        subprocess.run(  # noqa: S603
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],  # noqa: S607
            capture_output=True,
        )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.wait(timeout=10)


def wait_for_app(server: Server, process: subprocess.Popen, timeout: float) -> tuple[int, str]:
    deadline = time.monotonic() + timeout
    asked_at = None
    while True:
        exited = process.poll()
        if EXPECTED_ORIGIN in server.followed:
            return PASSED, f"the interface read the server's answer as {EXPECTED_ORIGIN}"
        wrong = [origin for origin in server.asked if origin != EXPECTED_ORIGIN]
        if wrong:
            return FAILED, f"the app asked from {wrong[0]!r}, expected {EXPECTED_ORIGIN!r}"
        if server.asked:
            asked_at = asked_at or time.monotonic()
            if time.monotonic() - asked_at > FOLLOW_SECONDS:
                return BLOCKED, "the app asked for /api/v1/setup but may not read the answer"
        if exited is not None:
            return FAILED, f"the app ended with code {exited}"
        if time.monotonic() > deadline:
            return FAILED, f"the app did not ask for /api/v1/setup within {timeout:.0f} s"
        time.sleep(0.1)


def check(scheme: str, options: argparse.Namespace, address: str, folder: Path) -> int:
    allowed = ("https://not-the-app.invalid",) if options.deny_origin else APP_ORIGINS
    name = f"Anthology desktop check {secrets.token_hex(4)}"
    tls = make_certificates(folder, address, name) if scheme == "https" else None
    trust = trusted(folder / "ca.pem", name) if tls else contextlib.nullcontext()
    server = Server(address, allowed, tls)
    url = f"{scheme}://{address}:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log = folder / "app.log"
    try:
        with trust, configured(url, folder) as environment, log.open("wb") as output:
            started = time.monotonic()
            process = subprocess.Popen(  # noqa: S603
                [str(options.app.resolve())],
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                code, message = wait_for_app(server, process, options.timeout)
            finally:
                stop(process)
    finally:
        server.shutdown()
        server.server_close()
    seconds = time.monotonic() - started
    word = "passed" if code == PASSED else "FAILED"
    print(f"{scheme}: {word} after {seconds:.1f} s: {message} ({url})")
    if code != PASSED:
        print("--- requests at the server", *server.log, sep="\n")
        print("--- log of the app", log.read_text(encoding="utf-8", errors="replace"), sep="\n")
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--app", type=Path, required=True, help="the app's executable")
    parser.add_argument("--only", choices=("https", "http"), help="default: both")
    parser.add_argument("--modify-trust-store", action="store_true", help="needed for HTTPS")
    parser.add_argument(
        "--deny-origin", action="store_true", help="a server that does not allow the app"
    )
    parser.add_argument("--timeout", type=float, default=60, help="seconds per start")
    options = parser.parse_args(argv)
    schemes = [options.only] if options.only else ["https", "http"]
    if "https" in schemes and not options.modify_trust_store:
        print(
            "HTTPS needs a test authority in the system's trust store. Pass --modify-trust-store "
            "on a CI runner or in a container only, or --only http.",
            file=sys.stderr,
        )
        return FAILED
    if not options.app.is_file():
        print(f"no app at {options.app}", file=sys.stderr)
        return FAILED
    result = PASSED
    # Every scheme is tried, also after a failure: one run says what works and what does not.
    for scheme in schemes:
        try:
            address = lan_address()
            with tempfile.TemporaryDirectory() as folder:
                code = check(scheme, options, address, Path(folder))
        except Failure as error:
            print(f"{scheme}: FAILED: {error}", file=sys.stderr)
            code = FAILED
        result = result or code
    return result


if __name__ == "__main__":
    sys.exit(main())
