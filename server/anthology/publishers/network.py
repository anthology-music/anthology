"""The only code that connects to publishers' sites (spec: publishers, Protection of the
internal network).

The host is resolved here, every address is checked, and the connection goes to a checked
address, so that a name cannot resolve to something else between check and connection (DNS
rebinding). The original name stays in the ``Host`` header and is the TLS server name, so the
certificate is verified for the name. Connections are never reused and no proxy is used.
"""

import asyncio
import ipaddress
import socket
import ssl
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx

from anthology import __version__
from anthology.core.config import PROJECT_URL
from anthology.publishers.errors import Failed, NotMetadata, Refused, TooLarge

USER_AGENT = f"Anthology/{__version__} ({PROJECT_URL})"
# The product token robots.txt groups are matched against.
ROBOTS_AGENT = "Anthology"
MAX_BYTES = 1_000_000
ROBOTS_MAX_BYTES = 500_000
CONNECT_TIMEOUT = 10.0
TOTAL_TIMEOUT = 20.0
CONTENT_TYPES = ("text/html", "application/xhtml+xml", "application/json", "application/ld+json")
DEFAULT_PORTS = {"http": 80, "https": 443}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_COMPATIBLE = ipaddress.ip_network("::/96")

Resolver = Callable[[str, int], Awaitable[list[str]]]


async def resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(info[4][0] for info in infos))


# --- addresses of the site --------------------------------------------------------------------


def parse_url(text: str) -> httpx.URL:
    """An http(s) URL without user info and fragment; ``Refused`` for anything else."""
    try:
        url = httpx.URL(text.strip())
        if url.scheme not in DEFAULT_PORTS or not url.raw_host or url.userinfo:
            raise Refused("invalid_url")
        if url.port is not None and not 0 < url.port < 65536:
            raise Refused("invalid_url")
    except (httpx.InvalidURL, ValueError, UnicodeError) as error:
        raise Refused("invalid_url") from error
    return url.copy_with(fragment=None) if url.fragment else url


def host_of(url: httpx.URL) -> str:
    """The host in ASCII, lower case (international names converted)."""
    return url.raw_host.decode("ascii").lower()


def port_of(url: httpx.URL) -> int:
    return url.port or DEFAULT_PORTS[url.scheme]


@dataclass(frozen=True)
class Origin:
    scheme: str
    host: str
    port: int

    @classmethod
    def of(cls, url: httpx.URL) -> "Origin":
        return cls(url.scheme, host_of(url), port_of(url))


def on_website(url: httpx.URL, website: Origin) -> bool:
    """Scheme, host and port as the website's; allowed are http to https on the default ports
    and the ``www.`` form of the host."""
    if host_of(url).removeprefix("www.") != website.host.removeprefix("www."):
        return False
    if url.scheme == website.scheme and port_of(url) == website.port:
        return True
    return (website.scheme, website.port) == ("http", 80) and (url.scheme, port_of(url)) == (
        "https",
        443,
    )


# --- which addresses may be connected to ------------------------------------------------------


def _embedded(address: ipaddress.IPv6Address) -> list[ipaddress.IPv4Address]:
    """IPv4 addresses inside an IPv6 address (6to4, NAT64, Teredo, IPv4-compatible)."""
    found = []
    if address.sixtofour:
        found.append(address.sixtofour)
    if address.teredo:
        found.extend(address.teredo)
    if address in _NAT64 or address in _COMPATIBLE:
        found.append(ipaddress.IPv4Address(int(address) & 0xFFFFFFFF))
    return found


def address_allowed(text: str, *, listed: bool) -> bool:
    """Public unicast addresses; with ``listed`` (the operator allowed the host) also internal
    ones, but never link-local ones."""
    address = ipaddress.ip_address(text.partition("%")[0])
    candidates: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = [address]
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            candidates = [address.ipv4_mapped]
        else:
            candidates += _embedded(address)
    if any(candidate.is_link_local or candidate.is_multicast for candidate in candidates):
        return False
    return listed or all(candidate.is_global for candidate in candidates)


@dataclass(frozen=True)
class PrivateHosts:
    """``ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS``: hosts that may have internal addresses."""

    entries: frozenset[tuple[str, int | None]] = field(default_factory=frozenset)

    @classmethod
    def parse(cls, text: str) -> "PrivateHosts":
        entries = set()
        for entry in (part.strip() for part in text.split(",")):
            if not entry:
                continue
            port = None
            if entry.startswith("["):
                host, _, rest = entry[1:].partition("]")
                port = int(rest[1:]) if rest.startswith(":") else None
            elif entry.count(":") == 1:
                host, _, number = entry.partition(":")
                port = int(number)
            else:
                host = entry
            netloc = f"[{host}]" if ":" in host else host
            entries.add((host_of(httpx.URL(f"http://{netloc}")), port))
        return cls(frozenset(entries))

    def contains(self, host: str, port: int) -> bool:
        return (host, None) in self.entries or (host, port) in self.entries


# --- one request ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Answer:
    status: int
    headers: httpx.Headers
    body: bytes = b""


class Network:
    def __init__(
        self,
        private_hosts: PrivateHosts,
        *,
        resolver: Resolver = resolve,
        transport: httpx.AsyncBaseTransport | None = None,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self.private_hosts = private_hosts
        self.resolver = resolver
        self.transport = transport or httpx.AsyncHTTPTransport(
            verify=ssl_context if ssl_context is not None else True,
            trust_env=False,  # a proxy would resolve the name itself
            limits=httpx.Limits(max_keepalive_connections=0),
        )

    async def aclose(self) -> None:
        await self.transport.aclose()

    async def get(
        self,
        url: httpx.URL,
        *,
        robots: bool = False,
        accept: tuple[str, ...] = CONTENT_TYPES,
        max_bytes: int = MAX_BYTES,
        allow_listed: bool = True,
    ) -> Answer:
        """One GET without redirects. A page's body is only read for status 200 and an accepted
        content type, up to the size limit; of robots.txt the first 500 KB are read, whatever
        its type. Without ``allow_listed``, the hosts the operator allowed count like any
        other."""
        try:
            async with asyncio.timeout(TOTAL_TIMEOUT):
                addresses = await self._addresses(url, allow_listed)
                response = await self._connect(url, addresses, accept)
                try:
                    return await self._read(response, robots, accept, max_bytes)
                finally:
                    await response.stream.aclose()
        except TimeoutError as error:
            raise Failed("unreachable") from error
        except (httpx.HTTPError, OSError) as error:
            raise Failed("unreachable") from error

    async def _addresses(self, url: httpx.URL, allow_listed: bool) -> list[str]:
        host, port = host_of(url), port_of(url)
        try:
            addresses = await self.resolver(host, port)
        except (OSError, UnicodeError) as error:
            raise Failed("unreachable") from error
        listed = allow_listed and self.private_hosts.contains(host, port)
        if not all(address_allowed(address, listed=listed) for address in addresses):
            raise Refused("refused_address", url.netloc.decode("ascii"))
        if not addresses:
            raise Failed("unreachable")
        return addresses

    async def _connect(
        self, url: httpx.URL, addresses: list[str], accept: tuple[str, ...]
    ) -> httpx.Response:
        """Connect to the checked addresses in their order until one answers."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + CONNECT_TIMEOUT
        headers = {
            "Host": url.netloc.decode("ascii"),
            "User-Agent": USER_AGENT,
            "Accept": ", ".join(accept),
            "Accept-Encoding": "identity",
        }
        for index, address in enumerate(addresses):
            # Each address left gets its share, so that one that does not answer at all does
            # not use up the whole time.
            connect = max(0.1, (deadline - loop.time()) / (len(addresses) - index))
            request = httpx.Request(
                "GET",
                url.copy_with(host=address),
                headers=headers,
                extensions={
                    "sni_hostname": host_of(url),
                    "timeout": {
                        "connect": connect,
                        "read": TOTAL_TIMEOUT,
                        "write": TOTAL_TIMEOUT,
                        "pool": CONNECT_TIMEOUT,
                    },
                },
            )
            try:
                return await self.transport.handle_async_request(request)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                if index == len(addresses) - 1:
                    raise
        raise Failed("unreachable")

    async def _read(
        self, response: httpx.Response, robots: bool, accept: tuple[str, ...], max_bytes: int
    ) -> Answer:
        status, headers = response.status_code, response.headers
        if status != 200:
            return Answer(status, headers)
        if headers.get("content-encoding", "identity").strip().lower() != "identity":
            raise Refused("compressed")
        if not robots and content_type(headers)[0] not in accept:
            raise NotMetadata
        limit = ROBOTS_MAX_BYTES if robots else max_bytes
        body = bytearray()
        async for chunk in response.stream:
            body += chunk
            if len(body) > limit:
                if not robots:
                    raise TooLarge
                break
        return Answer(status, headers, bytes(body[:limit]))


def content_type(headers: httpx.Headers) -> tuple[str, str | None]:
    """The media type and the charset of a ``Content-Type`` header."""
    mime, _, parameters = headers.get("content-type", "").partition(";")
    charset = None
    for parameter in parameters.split(";"):
        name, _, value = parameter.partition("=")
        if name.strip().lower() == "charset":
            charset = value.strip().strip('"') or None
    return mime.strip().lower(), charset
