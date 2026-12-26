"""Proves on a real system that the installed app plays from its file service (change
offline-sync, task 1.1, ADR 0027): it plays and seeks in a FLAC, an MP3 and two M4A files (an
ordinary one and one laid out like the server's transcodes) and shows a cover, without a proxy and
with proxies configured in the system.

    python3 play.py --app PATH --on-throwaway-machine

The app is built with the Cargo feature ``proof`` (see proof.py): it puts media made here with
``ffmpeg`` into its offline store, asks for the address of its file service as the interface will,
lets its own page play from it and reports what happened.

The configured server is ``music.anthology.invalid``: a name that does not exist, so that it can
be reached only through the proxy, which answers ``/api/v1/health`` and a WebSocket for it. With
a proxy, both have to arrive there, and no request for this computer may: the proxy would see the
secret of the file service. That is what the scenario "Proxy without an exception for this
computer" of the change's offline spec asks for (the traceability tool does not read this file).

Only for a CI runner or a container: it changes the proxy settings of the system (Linux: the
environment and the settings of GNOME; Windows: those of the user; macOS: those of the network
services), writes the app's configuration and ends every process of the app. Needs ``ffmpeg``;
otherwise standard library only.
"""

import argparse
import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check
import proof

# Seconds: long enough to seek far from what is read first (proofPlay in play.js seeks to 40).
SECONDS = 60
SIZE = 600
SERVER_HOST = "music.anthology.invalid"
# The app's start and four files.
TIMEOUT = 240
# The key of RFC 6455 that answers the one of a WebSocket's request.
WEBSOCKET = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


# --- the media ------------------------------------------------------------------------------------


def ffmpeg(*arguments: str) -> None:
    command = shutil.which("ffmpeg")
    if command is None:
        raise check.Failure("ffmpeg is needed to make the media of the test")
    check.run([command, "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *arguments])


def make_media(folder: Path) -> tuple[dict[str, str], str]:
    """The files under their keys, as the file store names them; returns the audio and the cover."""

    def key(variant: str) -> str:
        return f"{uuid.uuid4()}{variant}"

    def tone(target: str, frequency: int, *codec: str) -> None:
        source = f"sine=frequency={frequency}:sample_rate=44100:duration={SECONDS}"
        ffmpeg("-f", "lavfi", "-i", source, "-ac", "2", *codec, str(folder / target))

    audio = {
        "FLAC": key("-original"),
        "MP3": key("-original"),
        "M4A": key("-original"),
        "M4A of a transcode": key("-aac-256"),
    }
    tone(audio["FLAC"], 440, "-c:a", "flac", "-f", "flac")
    tone(audio["MP3"], 550, "-c:a", "libmp3lame", "-b:a", "192k", "-f", "mp3")
    # The header at the end, as many encoders leave it: only a range request finds it.
    tone(audio["M4A"], 660, "-c:a", "aac", "-b:a", "256k", "-f", "mp4")
    # As transcoding/service.py:ffmpeg_args writes it.
    tone(audio["M4A of a transcode"], 770, "-c:a", "aac", "-b:a", "256k", "-f", "mp4",
         "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
         "-frag_duration", "1000000")  # fmt: skip
    cover = str(uuid.uuid4())
    ffmpeg("-f", "lavfi", "-i", f"testsrc=size={SIZE}x{SIZE}", "-frames:v", "1",
           "-f", "image2", "-c:v", "mjpeg", str(folder / cover))  # fmt: skip
    return audio, cover


# --- the proxy and the server behind it ----------------------------------------------------------


class Proxy(ThreadingHTTPServer):
    """A proxy that forwards nothing: it answers itself for the server behind it, and notes what
    it is asked for. On an address of its own it is that server without a proxy in front."""

    daemon_threads = True

    def __init__(self, address: str = "127.0.0.1") -> None:
        self.targets: list[str] = []
        super().__init__((address, 0), ProxyHandler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address) -> None:
        pass


class ProxyHandler(BaseHTTPRequestHandler):
    server: Proxy
    protocol_version = "HTTP/1.1"
    # The host of a tunnel that CONNECT has opened on this connection.
    tunnel: str | None = None

    def do_CONNECT(self) -> None:
        self.server.targets.append(f"CONNECT {self.path}")
        if host_of(self.path) != SERVER_HOST:
            self._answer(502)
            return
        self.tunnel = self.path
        self.send_response(200)
        self.end_headers()
        self.close_connection = False

    def do_GET(self) -> None:
        if self.path == "/proxy.pac":
            self._pac()
            return
        url = self.path if "://" in self.path else f"http://{self.headers.get('Host')}{self.path}"
        self.server.targets.append(url)
        # As a proxy it answers for the server's name only; as the server, for its own address.
        own = self.server.server_address[0]
        name = SERVER_HOST if own == "127.0.0.1" else own
        if urlsplit(url).hostname != name:
            self._answer(502)
        elif self.headers.get("Upgrade", "").lower() == "websocket":
            self._websocket()
        elif urlsplit(url).path == "/api/v1/health":
            body = json.dumps({"status": "ok", "version": check.version()}).encode()
            self._answer(200, body, "application/json")
        else:
            self._answer(404)

    do_HEAD = do_POST = do_OPTIONS = do_GET

    def _answer(self, status: int, content: bytes = b"", kind: str | None = None) -> None:
        self.send_response(status)
        # The page is of another origin than its server.
        if origin := self.headers.get("Origin"):
            self.send_header("Access-Control-Allow-Origin", origin)
        if kind:
            self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def _websocket(self) -> None:
        """Take the connection, say "ok" and wait until the page closes it."""
        key = self.headers["Sec-WebSocket-Key"] + WEBSOCKET
        accept = base64.b64encode(hashlib.sha1(key.encode()).digest()).decode()  # noqa: S324
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        # One unmasked text frame.
        self.wfile.write(b"\x81\x02ok")
        self.wfile.flush()
        with contextlib.suppress(OSError):
            self.connection.settimeout(10)
            self.connection.recv(1024)
        self.close_connection = True

    def _pac(self) -> None:
        """Automatic configuration: everything through this proxy, this computer included."""
        port = self.server.server_port
        script = f'function FindProxyForURL(url, host) {{ return "PROXY 127.0.0.1:{port}"; }}'
        self._answer(200, script.encode(), "application/x-ns-proxy-autoconfig")

    def log_message(self, format: str, *args: object) -> None:
        pass


def host_of(target: str) -> str:
    """Of an address as a proxy gets it: a whole URL, or ``host:port`` after CONNECT."""
    return urlsplit(target if "://" in target else f"//{target}").hostname or ""


def to_this_computer(targets: list[str]) -> list[str]:
    """Those for this computer, without the secret of the file service in them."""
    found = []
    for target in targets:
        host = host_of(target.removeprefix("CONNECT "))
        if host in ("localhost", "::1") or host.startswith("127."):
            found.append(re.sub(r"[0-9a-f]{64}", "<secret>", target))
    return found


# --- the proxy of the system ----------------------------------------------------------------------

# Each gets the proxy's port and, where it is used, a host to except. Without "usual" or
# "excepted" the list of exceptions is empty: this computer is not on it.


@contextlib.contextmanager
def no_proxy(port: int, excepted: str | None = None) -> Iterator[dict[str, str]]:
    yield environment_without_proxy()


def environment_without_proxy() -> dict[str, str]:
    names = ("http_proxy", "https_proxy", "all_proxy", "no_proxy", "ftp_proxy")
    return {key: value for key, value in os.environ.items() if key.lower() not in names}


@contextlib.contextmanager
def environment_proxy(port: int, excepted: str | None = None) -> Iterator[dict[str, str]]:
    """Linux without a desktop that has settings of its own."""
    environment = environment_without_proxy()
    environment.pop("XDG_CURRENT_DESKTOP", None)
    url = f"http://127.0.0.1:{port}"
    for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        environment[name] = url
    if excepted:
        environment["no_proxy"] = excepted
    yield environment


def environment_usual(port: int) -> contextlib.AbstractContextManager[dict[str, str]]:
    return environment_proxy(port, "localhost,127.0.0.1")


def gsettings(*arguments: str) -> None:
    check.run(["gsettings", *arguments])


@contextlib.contextmanager
def gnome(settings: list[tuple[str, tuple[str, str]]]) -> Iterator[dict[str, str]]:
    """The settings of GNOME, which the web engine reads there. Needs a session bus."""
    schema = "org.gnome.system.proxy"
    try:
        for child, (key, value) in settings:
            gsettings("set", f"{schema}{child}", key, value)
        yield {**environment_without_proxy(), "XDG_CURRENT_DESKTOP": "GNOME"}
    finally:
        for child in ("", ".http", ".https"):
            gsettings("reset-recursively", f"{schema}{child}")


def manual(port: int) -> list[tuple[str, tuple[str, str]]]:
    hosts = [
        (child, setting)
        for child in (".http", ".https")
        for setting in (("host", "127.0.0.1"), ("port", str(port)))
    ]
    return [*hosts, ("", ("mode", "manual"))]


def gnome_proxy(port: int) -> contextlib.AbstractContextManager[dict[str, str]]:
    return gnome([("", ("ignore-hosts", "[]")), *manual(port)])


def gnome_usual(port: int) -> contextlib.AbstractContextManager[dict[str, str]]:
    """GNOME's own list of exceptions, which has this computer."""
    return gnome(manual(port))


def gnome_pac(port: int) -> contextlib.AbstractContextManager[dict[str, str]]:
    url = f"http://127.0.0.1:{port}/proxy.pac"
    # GNOME's list of exceptions counts here too.
    return gnome(
        [("", ("ignore-hosts", "[]")), ("", ("autoconfig-url", url)), ("", ("mode", "auto"))]
    )


@contextlib.contextmanager
def windows_proxy(port: int, excepted: str | None = None) -> Iterator[dict[str, str]]:
    """The user's proxy settings, set the way the system's dialog sets them (WinINet)."""
    import ctypes
    from ctypes import wintypes

    class Value(ctypes.Union):
        _fields_ = [
            ("number", wintypes.DWORD),
            ("text", wintypes.LPWSTR),
            ("time", wintypes.FILETIME),
        ]

    class Option(ctypes.Structure):
        _fields_ = [("option", wintypes.DWORD), ("value", Value)]

    class Options(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("connection", wintypes.LPWSTR),
            ("count", wintypes.DWORD),
            ("error", wintypes.DWORD),
            ("options", ctypes.POINTER(Option)),
        ]

    wininet = ctypes.WinDLL("wininet", use_last_error=True)
    wininet.InternetSetOptionW.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD
    ]  # fmt: skip
    wininet.InternetSetOptionW.restype = wintypes.BOOL

    def apply(flags: int, server: str | None) -> None:
        # INTERNET_PER_CONN_FLAGS, _PROXY_SERVER and _PROXY_BYPASS.
        values = [(1, {"number": flags})]
        if server is not None:
            values += [(2, {"text": server}), (3, {"text": ""})]
        options = (Option * len(values))(*(Option(n, Value(**v)) for n, v in values))
        wanted = Options(ctypes.sizeof(Options), None, len(values), 0, options)
        # INTERNET_OPTION_PER_CONNECTION_OPTION, then SETTINGS_CHANGED and REFRESH.
        if not wininet.InternetSetOptionW(None, 75, ctypes.byref(wanted), wanted.size):
            raise check.Failure(f"setting the proxy failed: {ctypes.get_last_error()}")
        for option in (39, 37):
            wininet.InternetSetOptionW(None, option, None, 0)

    try:
        # PROXY_TYPE_DIRECT | PROXY_TYPE_PROXY.
        apply(1 | 2, f"127.0.0.1:{port}")
        yield environment_without_proxy()
    finally:
        # A new machine has: direct, and looking for a configuration by itself.
        apply(1 | 8, None)


def network_services() -> list[str]:
    result = subprocess.run(
        ["networksetup", "-listallnetworkservices"],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    )
    # A line of explanation first; a star marks a disabled service.
    return [line for line in result.stdout.splitlines()[1:] if not line.startswith("*")]


@contextlib.contextmanager
def macos_proxy(port: int, excepted: str | None = None) -> Iterator[dict[str, str]]:
    """The proxy of every network service, as the system's settings set it."""

    def networksetup(*arguments: str) -> None:
        check.run(["sudo", "-n", "networksetup", *arguments])

    services = network_services()
    try:
        for service in services:
            networksetup("-setwebproxy", service, "127.0.0.1", str(port))
            networksetup("-setsecurewebproxy", service, "127.0.0.1", str(port))
            networksetup("-setproxybypassdomains", service, "Empty")
        yield environment_without_proxy()
    finally:
        for service in services:
            with contextlib.suppress(check.Failure):
                networksetup("-setwebproxystate", service, "off")
                networksetup("-setsecurewebproxystate", service, "off")


if sys.platform == "win32":
    PROXIES = {"none": no_proxy, "system": windows_proxy}
elif sys.platform == "darwin":
    PROXIES = {"none": no_proxy, "system": macos_proxy}
else:
    PROXIES = {
        "none": no_proxy,
        "environment": environment_proxy,
        "gnome": gnome_proxy,
        "gnome-pac": gnome_pac,
        "environment-usual": environment_usual,
        "gnome-usual": gnome_usual,
        "environment-server-excepted": environment_proxy,
    }


# --- the check ------------------------------------------------------------------------------------


def problems_of(result: dict, names: list[str]) -> list[str]:
    """What the page reported that is not playing, seeking and showing."""
    if result.get("failed"):
        return [f"the page failed: {result['failed']}"]
    problems = []
    for name in names:
        played = result["audio"].get(name)
        if played is None:
            problems.append(f"{name}: not tried")
        elif played.get("failure") or played.get("error"):
            problems.append(f"{name}: {played.get('failure')}, media error {played.get('error')}")
        elif not played["advanced"] > 1:
            problems.append(f"{name}: the position did not advance: {played['advanced']}")
        elif not 39.5 <= played["landed"] < 45:
            problems.append(f"{name}: the seek to 40 s landed at {played['landed']}")
        elif not 41 < played["after"] < 55:
            problems.append(f"{name}: after the seek the position is {played['after']}")
    if result["cover"] != [SIZE, SIZE]:
        problems.append(f"the cover is shown as {result['cover']}")
    return problems


def attempt(app: Path, way: str, folder: Path, media: tuple[dict[str, str], str]) -> bool:
    audio, cover = media
    report = proof.Report(folder / f"report-{way}.jsonl")
    log = folder / f"app-{way}.log"
    proxy = Proxy()
    # A server that the proxy is not asked for is one that exists: on an address of the network.
    excepted = way.endswith("-server-excepted")
    direct = None
    problems = []
    result = None
    try:
        proof.end_app(app)
        arguments: list[object] = [proxy.server_port]
        server = f"http://{SERVER_HOST}"
        if excepted:
            direct = Proxy(check.lan_address())
            server = f"http://{direct.server_address[0]}:{direct.server_port}"
            arguments.append(direct.server_address[0])
        asked = way != "none"
        play = {"folder": str(folder), "audio": audio, "cover": cover}
        proof.instruct(report, play={**play, "server": server if asked else None})
        with (
            configured(server),
            PROXIES[way](*arguments) as environment,
            log.open("wb") as output,
        ):
            subprocess.Popen(  # noqa: S603
                [str(app)],
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                result = report.wait(
                    "what it played", lambda line: line["event"] == "play", TIMEOUT
                )
            finally:
                proof.end_app(app)
        problems = problems_of(result, list(audio))
        if asked:
            problems += server_problems(result, server, direct or proxy)
        if direct and any(host_of(target) == host_of(server) for target in proxy.targets):
            problems.append("the proxy was asked for the server that is excepted from it")
        problems += [f"the proxy received {target}" for target in to_this_computer(proxy.targets)]
    except check.Failure as error:
        problems.append(str(error))
    finally:
        (proof.config_folder() / "proof.json").unlink(missing_ok=True)
        for running in filter(None, (proxy, direct)):
            running.shutdown()
            running.server_close()
    label = "without a proxy" if way == "none" else f"with a proxy ({way})"
    print(f"{label}: {'FAILED' if problems else 'passed'}")
    if result and result.get("audio"):
        for name, played in result["audio"].items():
            print(f"  {name}: {json.dumps(played)}")
        print(f"  cover: {result['cover']}")
        if "health" in result:
            print(f"  server: health {result['health']}, WebSocket {result['socket']}")
    for problem in problems:
        print(f"  - {problem}")
    if problems and log.is_file():
        text = log.read_text(encoding="utf-8", errors="replace")
        print("--- log of the app", text, sep="\n")
    return not problems


def server_problems(result: dict, server: str, asked: Proxy) -> list[str]:
    """The page reached its server, and through the right one: ``asked`` notes the requests."""
    problems = []
    if result.get("health") != "ok":
        problems.append(f"/health was not answered: {result.get('health')}")
    if result.get("socket") != "ok":
        problems.append(f"the WebSocket did not get through: {result.get('socket')}")
    paths = [urlsplit(t).path for t in asked.targets if host_of(t) == host_of(server)]
    for path in ("/api/v1/health", "/api/v1/proof"):
        if path not in paths:
            problems.append(f"{path} did not arrive where the server is reached")
    return problems


@contextlib.contextmanager
def configured(server: str) -> Iterator[None]:
    """``server.json`` of the app; an existing one is put back."""
    file = proof.config_folder() / "server.json"
    previous = file.read_bytes() if file.is_file() else None
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"server": server}), encoding="utf-8")
    try:
        yield
    finally:
        if previous is None:
            file.unlink(missing_ok=True)
        else:
            file.write_bytes(previous)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--app", type=Path, required=True, help="the installed executable")
    parser.add_argument("--on-throwaway-machine", action="store_true", required=True)
    parser.add_argument("--proxy", action="append", choices=list(PROXIES), help="default: all")
    options = parser.parse_args(argv)
    if not options.app.is_file():
        print(f"no app at {options.app}", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        folder = Path(name)
        try:
            media = make_media(folder)
        except check.Failure as error:
            print(f"play: FAILED: {error}", file=sys.stderr)
            return 1
        # Every way is tried, also after a failure: one run says what works and what does not.
        passed = [attempt(options.app, way, folder, media) for way in options.proxy or PROXIES]
    if not all(passed):
        print("play: FAILED", file=sys.stderr)
        return 1
    print("play: passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
