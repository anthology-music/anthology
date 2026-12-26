"""Proves on a real system that the installed app plays from its file service (change
offline-sync, task 1.1, ADR 0027): it plays and seeks in a FLAC, an MP3 and two M4A files (an
ordinary one and one laid out like the server's transcodes) and shows a cover, without a proxy and
with a proxy configured in the system, which must receive no request to this computer.

    python3 play.py --app PATH --on-throwaway-machine

The app is built with the Cargo feature ``proof`` (see proof.py): it starts the file service on a
folder of media made here with ``ffmpeg``, lets its own page play them and reports what happened.
That a canary request for a host that does not exist arrives at the proxy shows that the web
engine does use it.

Only for a CI runner or a container: it changes the proxy settings of the system (Linux: the
environment and the settings of GNOME; Windows: those of the user; macOS: those of the network
services), writes the app's configuration and ends every process of the app. Needs ``ffmpeg``;
otherwise standard library only.
"""

import argparse
import base64
import contextlib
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
CANARY_HOST = "canary.anthology.invalid"
# The app's start and four files.
TIMEOUT = 240
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJ"
    "RU5ErkJggg=="
)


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


# --- the proxy ------------------------------------------------------------------------------------


class Proxy(ThreadingHTTPServer):
    """A proxy that forwards nothing and notes what it is asked for."""

    daemon_threads = True

    def __init__(self) -> None:
        self.targets: list[str] = []
        super().__init__(("127.0.0.1", 0), ProxyHandler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def handle_error(self, request, client_address) -> None:
        pass


class ProxyHandler(BaseHTTPRequestHandler):
    server: Proxy

    def do_GET(self) -> None:
        self.server.targets.append(self.path)
        found = urlsplit(self.path).hostname == CANARY_HOST
        content = PIXEL if found else b""
        self.send_response(200 if found else 502)
        if found:
            self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    do_HEAD = do_POST = do_OPTIONS = do_CONNECT = do_GET

    def log_message(self, format: str, *args: object) -> None:
        pass


def host_of(target: str) -> str:
    """Of an address as a proxy gets it: a whole URL, or ``host:port`` after CONNECT."""
    return urlsplit(target if "://" in target else f"//{target}").hostname or ""


def to_this_computer(targets: list[str]) -> list[str]:
    """Those for this computer, without the secret of the file service in them."""
    return [
        re.sub(r"[0-9a-f]{64}", "<secret>", target)
        for target in targets
        if host_of(target) in ("localhost", "::1") or host_of(target).startswith("127.")
    ]


# --- the proxy of the system ----------------------------------------------------------------------

# Every way below configures the proxy with an empty list of exceptions: what is left out of it
# is then the web engine's own decision.


@contextlib.contextmanager
def no_proxy(port: int) -> Iterator[dict[str, str]]:
    yield environment_without_proxy()


def environment_without_proxy() -> dict[str, str]:
    names = ("http_proxy", "https_proxy", "all_proxy", "no_proxy", "ftp_proxy")
    return {key: value for key, value in os.environ.items() if key.lower() not in names}


@contextlib.contextmanager
def environment_proxy(port: int) -> Iterator[dict[str, str]]:
    """Linux without a desktop that has settings of its own."""
    environment = environment_without_proxy()
    environment.pop("XDG_CURRENT_DESKTOP", None)
    url = f"http://127.0.0.1:{port}"
    for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        environment[name] = url
    yield environment


def gsettings(*arguments: str) -> None:
    check.run(["gsettings", *arguments])


@contextlib.contextmanager
def gnome_proxy(port: int) -> Iterator[dict[str, str]]:
    """The settings of GNOME, which the web engine reads there. Needs a session bus."""
    schema = "org.gnome.system.proxy"
    try:
        for protocol in ("http", "https"):
            gsettings("set", f"{schema}.{protocol}", "host", "127.0.0.1")
            gsettings("set", f"{schema}.{protocol}", "port", str(port))
        gsettings("set", schema, "ignore-hosts", "[]")
        gsettings("set", schema, "mode", "manual")
        yield {**environment_without_proxy(), "XDG_CURRENT_DESKTOP": "GNOME"}
    finally:
        for child in ("", ".http", ".https"):
            gsettings("reset-recursively", f"{schema}{child}")


@contextlib.contextmanager
def windows_proxy(port: int) -> Iterator[dict[str, str]]:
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
def macos_proxy(port: int) -> Iterator[dict[str, str]]:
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
    PROXIES = {"none": no_proxy, "environment": environment_proxy, "gnome": gnome_proxy}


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
    problems = []
    result = None
    try:
        proof.end_app(app)
        canary = None if way == "none" else f"http://{CANARY_HOST}/{uuid.uuid4().hex}.png"
        play = {"folder": str(folder), "audio": audio, "cover": cover, "canary": canary}
        proof.instruct(report, play=play)
        with PROXIES[way](proxy.server_port) as environment, log.open("wb") as output:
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
        if canary and canary not in proxy.targets:
            problems.append("the web engine did not use the proxy: the canary did not arrive")
        problems += [f"the proxy received {target}" for target in to_this_computer(proxy.targets)]
    except check.Failure as error:
        problems.append(str(error))
    finally:
        (proof.config_folder() / "proof.json").unlink(missing_ok=True)
        proxy.shutdown()
        proxy.server_close()
    label = "without a proxy" if way == "none" else f"with a proxy ({way})"
    print(f"{label}: {'FAILED' if problems else 'passed'}")
    if result and result.get("audio"):
        for name, played in result["audio"].items():
            print(f"  {name}: {json.dumps(played)}")
        print(f"  cover: {result['cover']}")
    for problem in problems:
        print(f"  - {problem}")
    if problems and log.is_file():
        text = log.read_text(encoding="utf-8", errors="replace")
        print("--- log of the app", text, sep="\n")
    return not problems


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
