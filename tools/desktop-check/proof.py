"""Proves on a real system that the installed app updates itself and takes links (change
app-delivery, task 1.4). The app is built with the Cargo feature ``proof``: it does what
``proof.json`` in its configuration folder says and writes what happened into a report.

    python3 proof.py update --app PATH --old FOLDER --new FOLDER --old-version V --new-version V \
        --package ID --tauri "node …/tauri.js" --modify-trust-store
    python3 proof.py link --app PATH --on-throwaway-machine

``update``: ``FOLDER`` holds the package and what ``tools/release/sign.py`` wrote for it, signed
with a key made for this run, whose public half both builds carry. The server answers like
Anthology, over HTTPS with an authority added to the system's trust store. The installed older
app keeps a test value in the credential store, refuses a wrong signature, an older package
under the newer number, a signature without a version and a download from another origin, then
replaces itself, starts again and must still read the value; on macOS the system asks a question
first, which nobody answers here, so there the value must still be in place.
``TAURI_SIGNING_PRIVATE_KEY`` (and its password) is that throwaway key;
``TAURI_PROOF_OTHER_KEY`` a second one, without password.

``link``: the system opens ``anthology://`` links, with the app not running and running.

Only for a CI runner or a container: it changes the trust store, writes the app's
configuration and ends every process of the app. Standard library only.
"""

import argparse
import base64
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs, quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check

# A start, the update and the next start of a slow runner.
TIMEOUT = 180
# Where the app keeps the test value on macOS (credentials.rs, proof.rs).
KEYCHAIN_SERVICE = "io.github.anthology-music.anthology"
KEYCHAIN_ACCOUNT = "https://proof.anthology.invalid"
# An answer to one question of the credential store or the server.
STEP = 90


class Proof(check.Failure):
    pass


# --- the server -----------------------------------------------------------------------------------


def numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("-")[0].split("."))


class UpdateServer(check.Server):
    """``offer``: the version announced, the package and its signature, and where from."""

    def __init__(self, host: str, tls: object) -> None:
        super().__init__(host, check.APP_ORIGINS, tls)
        self.RequestHandlerClass = UpdateHandler
        self.url = f"https://{host}:{self.server_port}"
        self.offer: tuple[str, Path, str, str] | None = None
        self.downloads = 0
        threading.Thread(target=self.serve_forever, daemon=True).start()


class UpdateHandler(check.Handler):
    server: UpdateServer

    def do_GET(self) -> None:
        path, _, query = self.path.partition("?")
        if path.startswith("/api/v1/apps/update/"):
            self.server.log.append(self.path)
            asked = parse_qs(query)
            installed = asked.get("version", [""])[0]
            # The real server answers 422 without it.
            if asked.get("origin") != [self.server.url]:
                self._answer(422, None)
                return
            offer = self.server.offer
            if offer is None or numbers(installed) >= numbers(offer[0]):
                self._answer(204, None)
                return
            version, _, signature, origin = offer
            answer = {"version": version, "url": f"{origin}/apps/file", "signature": signature}
            self._answer(200, answer)
        elif path == "/apps/file" and self.server.offer is not None:
            self.server.downloads += 1
            content = self.server.offer[1].read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        else:
            super().do_GET()


# --- the app --------------------------------------------------------------------------------------


def config_folder() -> Path:
    identifier = json.loads(check.CONFIG.read_text(encoding="utf-8"))["identifier"]
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / identifier
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / identifier
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / identifier


class Report:
    """The app's lines, one JSON object each."""

    def __init__(self, file: Path) -> None:
        self.file = file

    def lines(self) -> list[dict]:
        if not self.file.is_file():
            return []
        text = self.file.read_text(encoding="utf-8")
        # A line that is still being written has no end yet.
        return [json.loads(line) for line in text.split("\n")[:-1]]

    def clear(self) -> None:
        self.file.unlink(missing_ok=True)

    def wait(self, what: str, found: Callable[[dict], bool], timeout: float = STEP) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for line in self.lines():
                if found(line):
                    return line
            time.sleep(0.2)
        said = "\n".join(map(json.dumps, self.lines())) or "nothing"
        raise Proof(f"the app did not report {what} within {timeout:.0f} s; it said:\n{said}")


def instruct(report: Report, **instructions: object) -> None:
    folder = config_folder()
    folder.mkdir(parents=True, exist_ok=True)
    content = {"report": str(report.file), **instructions}
    (folder / "proof.json").write_text(json.dumps(content), encoding="utf-8")


def end_app(app: Path) -> None:
    """Every process of the app: after an update it is not a child of this one."""
    if sys.platform == "win32":
        command = ["taskkill", "/F", "/T", "/IM", app.name]
    else:
        # By name: the path also stands in the command lines of this script and its callers.
        command = ["pkill", "-9", "-x", app.name]
    subprocess.run(command, capture_output=True)  # noqa: S603
    time.sleep(2)


def start(app: Path, log: Path) -> None:
    with log.open("ab") as output:
        subprocess.Popen(  # noqa: S603
            [str(app)], stdout=output, stderr=subprocess.STDOUT, start_new_session=True
        )


# --- update ---------------------------------------------------------------------------------------


def package_of(folder: Path, package: str) -> tuple[Path, str]:
    """The update file of a folder that ``sign.py`` signed, and its signature."""
    entries = json.loads((folder / "packages.json").read_bytes())["packages"]
    entry = next(entry for entry in entries if entry["id"] == package)
    return folder / entry["name"], entry["signature"]


def sign(tauri: list[str], file: Path, key: str | None = None, version: str | None = None) -> str:
    """``tauri signer sign`` as ``sign.py`` does it, for what it would never make."""
    environment = dict(os.environ)
    if key is not None:
        environment["TAURI_SIGNING_PRIVATE_KEY"] = key
        environment["TAURI_SIGNING_PRIVATE_KEY_PASSWORD"] = ""
    version_arguments = ["--app-version", version] if version else []
    command = [*tauri, "signer", "sign", *version_arguments, str(file)]
    result = subprocess.run(  # noqa: S603
        command, env=environment, capture_output=True, text=True, errors="replace", timeout=300
    )
    if result.returncode:
        raise Proof(f"signing {file.name} failed: {result.stderr or result.stdout}")
    return file.with_name(f"{file.name}.sig").read_text(encoding="utf-8").strip()


def signed_version(signature: str) -> str | None:
    comment = base64.b64decode(signature).decode().splitlines()[2]
    fields = comment.split("\t")
    return next((field[8:] for field in fields if field.startswith("version:")), None)


def refusals(options: argparse.Namespace, server: UpdateServer, other: UpdateServer,
             folder: Path) -> list[tuple[str, tuple[str, Path, str, str]]]:  # fmt: skip
    new, signature = package_of(options.new, options.package)
    old, old_signature = package_of(options.old, options.package)
    other_key = os.environ["TAURI_PROOF_OTHER_KEY"]
    copies = {name: folder / name / new.name for name in ("wrong", "unversioned")}
    for copy in copies.values():
        copy.parent.mkdir()
        shutil.copyfile(new, copy)
    wrong = sign(options.tauri, copies["wrong"], other_key, options.new_version)
    unversioned = sign(options.tauri, copies["unversioned"])
    # The cases have to be what their names say, or a refusal would prove nothing.
    if signed_version(unversioned) is not None:
        raise Proof("the Tauri CLI wrote a version into a signature without --app-version")
    if signed_version(old_signature) != options.old_version:
        raise Proof("the older package is not signed for the older version")
    version = options.new_version
    return [
        ("a wrong signature", (version, new, wrong, server.url)),
        ("an older package under a newer number", (version, old, old_signature, server.url)),
        ("a signature without a version", (version, new, unversioned, server.url)),
        ("a download from another origin", (version, new, signature, other.url)),
    ]


def keychain_asks(report: Report, read: Callable[[dict], bool], value: str) -> None:
    """To macOS every build without a paid certificate is another program: before the new one may
    read the value, the system asks the user, and nobody answers here. The value has to be there
    still, and the app must not have taken it for missing."""
    time.sleep(10)
    entry = ["-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT]
    found = subprocess.run(["security", "find-generic-password", *entry], capture_output=True)  # noqa: S603, S607
    if found.returncode:
        raise Proof("the value is no longer in the keychain after the update")
    answers = [line for line in report.lines() if read(line)]
    if any(line["value"] != value for line in answers):
        raise Proof(f"the new version read something else: {answers}")
    asking = subprocess.run(["pgrep", "-x", "SecurityAgent"], capture_output=True)  # noqa: S607
    print("the new version started; the value is still in the keychain")
    print("read without a question" if answers else "the new version waits for the keychain")
    print(f"the system shows a question: {asking.returncode == 0}")


def update(options: argparse.Namespace, folder: Path) -> None:
    address = check.lan_address()
    name = f"Anthology desktop proof {secrets.token_hex(4)}"
    tls = check.make_certificates(folder, address, name)
    server, other = UpdateServer(address, tls), UpdateServer(address, tls)
    report = Report(folder / "report.jsonl")
    log = folder / "app.log"
    value = secrets.token_urlsafe(24)
    old, new = options.old_version, options.new_version
    of_old = lambda event: lambda line: line["event"] == event and line["version"] == old  # noqa: E731
    try:
        cases = refusals(options, server, other, folder)
        package, signature = package_of(options.new, options.package)
        good = (new, package, signature, server.url)
        with check.trusted(folder / "ca.pem", name), check.configured(server.url, folder) as env:
            # `configured` gives the app folders of its own on Linux; `start` uses the usual ones.
            if env != dict(os.environ):
                raise Proof("the update is proven on Windows and macOS")
            end_app(options.app)
            instruct(report, store=value)
            start(options.app, log)
            stored = report.wait("the stored value", of_old("stored"))
            secret = report.wait("the value read back", of_old("secret"))
            if not stored["ok"] or secret["value"] != value:
                raise Proof(f"the older app cannot keep a value: {stored}, {secret['available']}")
            end_app(options.app)
            print(f"{old} installed, a value kept in the credential store")

            for case, offer in cases:
                server.offer = other.offer = offer
                downloads = other.downloads
                report.clear()
                instruct(report, update=True)
                start(options.app, log)
                answer = report.wait(f"what it did with {case}", of_old("update"))
                if answer["result"] != "update_refused":
                    raise Proof(f"{case}: expected a refusal, got {answer}")
                if other.downloads != downloads:
                    raise Proof(f"{case}: the app asked the other origin")
                end_app(options.app)
                print(f"refused: {case}")

            server.offer = good
            report.clear()
            instruct(report, update=True)
            start(options.app, log)
            report.wait(
                "the start of the update",
                lambda line: line["event"] == "update" and line["result"] == "installing",
            )
            of_new = lambda event: lambda line: line["event"] == event and line["version"] == new  # noqa: E731
            report.wait(f"the start of {new}", of_new("start"), TIMEOUT)
            if sys.platform == "darwin":
                keychain_asks(report, of_new("secret"), value)
                return
            secret = report.wait(f"the value read by {new} after its restart", of_new("secret"))
            if secret["value"] != value:
                raise Proof(f"{new} cannot read the value of {old}: {secret}")
            answer = report.wait(
                "that nothing newer is offered",
                lambda line: line["event"] == "update" and line["version"] == new,
            )
            if answer["result"] != "none":
                raise Proof(f"{new} was offered another update: {answer}")
            print(f"{old} replaced itself with {new}, which still reads the value")
    except check.Failure:
        print("--- requests at the server", *server.log, sep="\n")
        if log.is_file():
            print("--- log of the app", log.read_text(encoding="utf-8", errors="replace"), sep="\n")
        raise
    finally:
        end_app(options.app)
        (config_folder() / "proof.json").unlink(missing_ok=True)
        for running in (server, other):
            running.shutdown()
            running.server_close()


# --- link -----------------------------------------------------------------------------------------


def open_link(url: str) -> None:
    """As a browser does: the system chooses the app."""
    if sys.platform == "win32":
        os.startfile(url)  # type: ignore[attr-defined]  # noqa: S606
    else:
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        # xdg-open may stay until the app it started ends.
        subprocess.Popen([opener, url], start_new_session=True)  # noqa: S603


def link(options: argparse.Namespace, folder: Path) -> None:
    report = Report(folder / "report.jsonl")
    server = "https://music.example.org:8443"

    def url(code: str) -> str:
        return f"anthology://connect?server={quote(server, safe='')}&code={code}"

    def received(code: str) -> dict:
        return report.wait(
            "the link", lambda line: line["event"] == "link" and line["code"] == code
        )

    end_app(options.app)
    instruct(report)
    try:
        first, second = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        open_link(url(first))
        started = received(first)
        if started["server"] != server:
            raise Proof(f"the app read another address: {started}")
        print("a link started the app")
        # Until the app takes a second start, not merely runs.
        time.sleep(5)
        open_link(url(second))
        running = received(second)
        if running["process"] != started["process"]:
            raise Proof("the second link reached another process, not the running app")
        print("a link reached the running app")
    finally:
        end_app(options.app)
        (config_folder() / "proof.json").unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    updating = commands.add_parser("update")
    updating.add_argument("--app", type=Path, required=True, help="the installed executable")
    updating.add_argument("--old", type=Path, required=True)
    updating.add_argument("--new", type=Path, required=True)
    updating.add_argument("--old-version", required=True)
    updating.add_argument("--new-version", required=True)
    updating.add_argument("--package", required=True)
    updating.add_argument("--tauri", type=shlex.split, required=True)
    updating.add_argument("--modify-trust-store", action="store_true", required=True)
    linking = commands.add_parser("link")
    linking.add_argument("--app", type=Path, required=True, help="the installed executable")
    linking.add_argument("--on-throwaway-machine", action="store_true", required=True)
    options = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        try:
            (update if options.command == "update" else link)(options, Path(folder))
        except check.Failure as error:
            print(f"{options.command}: FAILED: {error}", file=sys.stderr)
            return 1
    print(f"{options.command}: passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
