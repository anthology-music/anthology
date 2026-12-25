"""Protection of the internal network (spec: publishers; change publisher-registry 2.1)."""

import datetime
import logging
import ssl
from pathlib import Path

import httpx
import pytest
from anthology_fake_publisher.app import Answer
from anthology_fake_publisher.app import Settings as FakeSettings
from anthology_fake_publisher.app import create_app as fake_app
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from sqlalchemy.ext.asyncio import AsyncEngine

from anthology import __version__
from anthology.db import create_sessionmaker
from anthology.publishers.errors import Failed, NotMetadata, Refused, TooLarge
from anthology.publishers.network import (
    MAX_BYTES,
    Network,
    Origin,
    PrivateHosts,
    address_allowed,
    on_website,
    parse_url,
)
from tests.publisher_helpers import (
    HOST,
    Clock,
    Resolver,
    Rig,
    add_publisher,
    fake_publisher,
    serve,
)

PUBLIC = "93.184.216.34"


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.1.1",
        "192.168.1.1",
        "100.64.0.1",  # carrier grade NAT
        "0.0.0.0",  # noqa: S104
        "169.254.169.254",  # link-local: cloud metadata
        "224.0.0.1",  # multicast
        "::1",
        "::",
        "fc00::1",
        "fe80::1%eth0",
        "ff02::1",
        "::ffff:127.0.0.1",  # mapped
        "::ffff:10.0.0.1",
        "2002:7f00:1::",  # 6to4 of 127.0.0.1
        "2002:c0a8:101::1",
        "64:ff9b::a00:1",  # NAT64 of 10.0.0.1
        "64:ff9b::a9fe:a9fe",
        "2001:0:a00:1::1",  # Teredo with an internal server
        "::7f00:1",  # IPv4-compatible
    ],
)
def test_internal_addresses_are_not_allowed(address: str) -> None:
    assert not address_allowed(address, listed=False)


@pytest.mark.parametrize(
    "address", [PUBLIC, "2606:2800:220:1:248:1893:25c8:1946", "64:ff9b::5db8:d822"]
)
def test_public_addresses_are_allowed(address: str) -> None:
    assert address_allowed(address, listed=False)


def test_a_listed_host_may_be_internal_but_never_link_local_or_multicast() -> None:
    assert address_allowed("127.0.0.1", listed=True)
    assert address_allowed("192.168.1.10", listed=True)
    assert address_allowed("fd00::1", listed=True)
    for address in ("169.254.169.254", "fe80::1", "64:ff9b::a9fe:a9fe", "2002:a9fe:a9fe::"):
        assert not address_allowed(address, listed=True), address
    assert not address_allowed("224.0.0.1", listed=True)


def test_the_private_hosts_setting() -> None:
    hosts = PrivateHosts.parse(" Catalogue.test , intern.test:8080,[fd00::1]:81, fd00::2 ,")

    assert hosts.contains("catalogue.test", 80) and hosts.contains("catalogue.test", 9999)
    assert hosts.contains("intern.test", 8080) and not hosts.contains("intern.test", 80)
    assert hosts.contains("fd00::1", 81) and hosts.contains("fd00::2", 443)
    assert not hosts.contains("www.catalogue.test", 80)
    assert PrivateHosts.parse("müller.test").contains("xn--mller-kva.test", 80)


@pytest.mark.parametrize(
    ("website", "url", "allowed"),
    [
        ("http://a.test", "http://a.test/x?q=1", True),
        ("http://a.test", "https://a.test/x", True),
        ("http://a.test", "https://www.a.test/x", True),
        ("https://www.a.test", "https://a.test/x", True),
        ("https://a.test", "http://a.test/x", False),
        ("http://a.test", "http://b.test/x", False),
        ("http://a.test", "http://sub.a.test/x", False),
        ("http://a.test", "http://a.test:8080/x", False),
        ("http://a.test:8080", "https://a.test:8080/x", False),
        ("http://a.test", "https://a.test:8443/x", False),
    ],
)
def test_the_origin_of_the_website(website: str, url: str, allowed: bool) -> None:
    assert on_website(parse_url(url), Origin.of(parse_url(website))) is allowed


@pytest.mark.parametrize(
    "url", ["ftp://a.test/x", "javascript:alert(1)", "http://u:p@a.test/", "//a.test", "/x", ""]
)
def test_other_urls_are_refused(url: str) -> None:
    with pytest.raises(Refused):
        parse_url(url)


# --- connections ----------------------------------------------------------------------------


class Recording:
    """A transport that records the requests it gets."""

    def __init__(self, response: httpx.Response | None = None) -> None:
        self.requests: list[httpx.Request] = []
        self.response = response

    def transport(self) -> httpx.MockTransport:
        def answer(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self.response or httpx.Response(200, html="<p>ok</p>")

        return httpx.MockTransport(answer)


@pytest.mark.scenario(
    "publishers > Protection of the internal network > Address changes after the check"
)
async def test_the_connection_goes_to_the_checked_address() -> None:
    seen = Recording()
    answers = [[PUBLIC], ["127.0.0.1"]]
    calls = []

    async def changing(host: str, port: int) -> list[str]:
        calls.append(host)
        return answers.pop(0)

    network = Network(PrivateHosts(), resolver=changing, transport=seen.transport())

    await network.get(parse_url("https://catalogue.test/search?q=x"))

    [request] = seen.requests
    assert request.url.host == PUBLIC
    assert request.headers["Host"] == "catalogue.test"
    assert request.extensions["sni_hostname"] == "catalogue.test"
    assert calls == ["catalogue.test"]


async def test_the_request_identifies_anthology_and_carries_nothing_else() -> None:
    seen = Recording(httpx.Response(200, html="x", headers={"Set-Cookie": "a=b"}))
    network = Network(
        PrivateHosts(), resolver=Resolver(**{HOST: [PUBLIC]}), transport=seen.transport()
    )

    await network.get(parse_url(f"http://{HOST}:8000/a"))
    await network.get(parse_url(f"http://{HOST}:8000/b"))

    for request in seen.requests:
        assert request.headers["User-Agent"].startswith(f"Anthology/{__version__} (https://")
        assert request.headers["Host"] == f"{HOST}:8000"
        assert request.headers["Accept-Encoding"] == "identity"
        assert "cookie" not in request.headers and "referer" not in request.headers


async def test_one_internal_address_among_public_ones_refuses_the_host() -> None:
    seen = Recording()
    resolver = Resolver(**{HOST: [PUBLIC, "10.0.0.1"]})
    network = Network(PrivateHosts(), resolver=resolver, transport=seen.transport())

    with pytest.raises(Refused) as refused:
        await network.get(parse_url(f"http://{HOST}/"))

    assert (refused.value.code, refused.value.detail) == ("refused_address", HOST)
    assert seen.requests == []


async def test_the_next_address_is_tried_when_one_does_not_answer() -> None:
    async with fake_publisher() as (website, site):
        # Nothing listens on 127.0.0.2: the server is bound to 127.0.0.1 only.
        resolver = Resolver(**{HOST: ["127.0.0.2", "127.0.0.1"]})
        network = Network(PrivateHosts.parse(HOST), resolver=resolver)

        answer = await network.get(parse_url(f"{website}/products/1"))
        await network.aclose()

    assert answer.status == 200
    assert site.paths == ["/products/1"]


async def test_no_address_answers() -> None:
    network = Network(PrivateHosts.parse(HOST), resolver=Resolver())

    with pytest.raises(Failed) as failed:
        await network.get(parse_url(f"http://{HOST}:1/"))
    await network.aclose()

    assert failed.value.code == "unreachable"


class Counting(httpx.AsyncByteStream):
    """A body of 100 pieces of 100 KB; counts how many were read."""

    def __init__(self) -> None:
        self.read = 0

    async def __aiter__(self):
        for _ in range(100):
            self.read += 1
            yield b"x" * 100_000


async def test_reading_stops_at_the_size_limit() -> None:
    body = Counting()
    response = httpx.Response(200, stream=body, headers={"Content-Type": "text/html"})
    network = Network(
        PrivateHosts(),
        resolver=Resolver(**{HOST: [PUBLIC]}),
        transport=Recording(response).transport(),
    )

    with pytest.raises(TooLarge):
        await network.get(parse_url(f"http://{HOST}/big"))

    assert body.read == MAX_BYTES // 100_000 + 1


async def test_other_content_types_and_compressed_answers_are_not_read() -> None:
    for headers, error in (
        ({"Content-Type": "application/pdf"}, NotMetadata),
        ({"Content-Type": "image/png"}, NotMetadata),
        ({}, NotMetadata),
        ({"Content-Type": "text/html", "Content-Encoding": "gzip"}, Refused),
    ):
        body = Counting()
        response = httpx.Response(200, stream=body, headers=headers)
        network = Network(
            PrivateHosts(),
            resolver=Resolver(**{HOST: [PUBLIC]}),
            transport=Recording(response).transport(),
        )
        with pytest.raises(error):
            await network.get(parse_url(f"http://{HOST}/x"))
        assert body.read == 0, headers


# --- the client ------------------------------------------------------------------------------


@pytest.mark.usefixtures("clean_db")
@pytest.mark.scenario("publishers > Protection of the internal network > Other host")
async def test_nothing_outside_the_website_is_requested(engine: AsyncEngine) -> None:
    """A search URL, a product link and a redirect to another host or port."""
    sessionmaker = create_sessionmaker(engine)
    async with fake_publisher() as (website, site), fake_publisher() as (other, elsewhere):
        rig = Rig(sessionmaker, Clock())
        client = rig.client(await add_publisher(sessionmaker, website), website)
        site.answers["/moved"] = Answer(302, headers={"Location": f"{other}/products/1"})
        for url in (
            f"{other}/search?q=Harbor",  # another port
            "http://elsewhere.test/products/1",  # another host
            f"{website}/moved",
        ):
            with pytest.raises(Refused) as refused:
                await rig.get(client, url)
            assert refused.value.code == "other_origin"

    assert elsewhere.requests == []
    assert site.paths == ["/robots.txt", "/moved"]
    assert rig.resolver.calls == [HOST, HOST]


@pytest.mark.usefixtures("clean_db")
async def test_a_request_logs_no_address(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    sessionmaker = create_sessionmaker(engine)
    async with fake_publisher() as (website, _site):
        rig = Rig(sessionmaker, Clock())
        client = rig.client(await add_publisher(sessionmaker, website), website)
        with caplog.at_level(logging.INFO):
            await rig.get(client, f"{website}/search?q=Harbor&key=s3cret")
        await rig.network.aclose()

    assert "s3cret" not in caplog.text


# --- certificates ----------------------------------------------------------------------------


def _certificates(folder: Path, name: str) -> tuple[Path, Path, Path]:
    """A test CA and a server certificate for ``name``: CA, certificate, key."""
    now = datetime.datetime.now(datetime.UTC)
    day = datetime.timedelta(days=1)

    def builder(subject: str, issuer: str, key) -> x509.CertificateBuilder:
        return (
            x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject)]))
            .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer)]))
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - day)
            .not_valid_after(now + day)
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
            )
        )

    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    usage = x509.KeyUsage(True, False, False, False, False, True, True, False, False)
    ca = (
        builder("Test CA", "Test CA", ca_key)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(usage, critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    leaf = (
        builder(name, "Test CA", key)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    paths = folder / "ca.pem", folder / "server.pem", folder / "server.key"
    paths[0].write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    paths[1].write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    paths[2].write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return paths


async def test_the_certificate_is_verified_for_the_name(tmp_path: Path) -> None:
    ca, certificate, key = _certificates(tmp_path, HOST)
    trust = ssl.create_default_context(cafile=str(ca))
    app = fake_app(FakeSettings())
    async with serve(app, ssl_certfile=str(certificate), ssl_keyfile=str(key)) as port:
        network = Network(
            PrivateHosts.parse(f"{HOST},wrong.test"), resolver=Resolver(), ssl_context=trust
        )
        answer = await network.get(parse_url(f"https://{HOST}:{port}/products/1"))
        # The same server under a name its certificate is not for.
        with pytest.raises(Failed) as failed:
            await network.get(parse_url(f"https://wrong.test:{port}/products/1"))
        await network.aclose()

    assert answer.status == 200
    assert failed.value.code == "unreachable"
    assert app.state.site.paths == ["/products/1"]
