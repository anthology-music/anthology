"""The interface of publisher adapters (version 1) and how they are found (ADR 0011).

An adapter turns a publisher's pages into hits. It has no network access of its own: it asks
its ``PublisherClient``, which keeps the rate limit, robots.txt and the protection of the
internal network. Adapters register under the entry point group ``anthology.publishers``.
"""

import enum
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Any, ClassVar, Protocol
from urllib.parse import quote

import soupsieve

from anthology.publishers.errors import Refused
from anthology.publishers.network import Origin, on_website, parse_url

logger = logging.getLogger(__name__)

INTERFACE_VERSION = 1
ENTRY_POINT_GROUP = "anthology.publishers"
PLACEHOLDER = "{query}"
MAX_SELECTOR = 300


class FieldKind(enum.StrEnum):
    URL_TEMPLATE = "url_template"
    SELECTOR = "selector"
    INTEGER = "integer"


@dataclass(frozen=True)
class ConfigField:
    """One input of an adapter's configuration; the client's form is built from these."""

    name: str
    kind: FieldKind
    required: bool = False
    default: str | int | None = None


class ConfigError(Exception):
    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"{field}: {reason}")
        self.field = field
        self.reason = reason


@dataclass(frozen=True)
class Query:
    title: str
    person: str | None = None

    @property
    def term(self) -> str:
        return f"{self.title} {self.person}" if self.person else self.title


@dataclass
class Hit:
    title: str | None = None
    composers: list[str] = field(default_factory=list)
    arrangers: list[str] = field(default_factory=list)
    original_title: str | None = None
    instrumentation: str | None = None
    grade: str | None = None
    duration_sec: int | None = None
    order_number: str | None = None
    ismn: str | None = None
    iswc: str | None = None
    link: str | None = None
    # Field name -> the text it was read from.
    excerpts: dict[str, str] = field(default_factory=dict)
    # False when the adapter was meant to read a product page and got no product data: such a
    # hit is not matched. Not compared: a hit without any value is empty either way.
    complete: bool = field(default=True, compare=False)


class PublisherAdapter(Protocol):
    interface_version: ClassVar[int]
    fields: ClassVar[Sequence[ConfigField]]

    def validate(self, config: dict[str, Any], website: Origin) -> dict[str, Any]:
        """The configuration as it is stored; ``ConfigError`` with field and reason."""
        ...

    async def search(self, client, config: dict[str, Any], query: Query, limit: int) -> list[Hit]:
        """The first ``limit`` results, in the order of the page; ``client`` is the
        publisher's ``PublisherClient``."""
        ...


def load_adapters() -> dict[str, PublisherAdapter]:
    """The installed adapters by entry point name."""
    adapters = {}
    for entry in entry_points(group=ENTRY_POINT_GROUP):
        try:
            adapter = entry.load()()
            if adapter.interface_version != INTERFACE_VERSION:
                logger.warning(
                    "publisher adapter %s has interface version %s, not %s",
                    entry.name,
                    adapter.interface_version,
                    INTERFACE_VERSION,
                )
                continue
        except Exception:
            logger.exception("publisher adapter %s could not be loaded", entry.name)
            continue
        adapters[entry.name] = adapter
    return adapters


def search_url(template: str, term: str) -> str:
    return template.replace(PLACEHOLDER, quote(term, safe=""))


def split_selector(value: str) -> tuple[str, str | None]:
    """``selector@attribute`` as selector and attribute (None: the element's text)."""
    css, mark, attribute = value.rpartition("@")
    if mark and attribute and all(c.isalnum() or c in "_-:." for c in attribute):
        return css.strip(), attribute
    return value.strip(), None


def check_config(
    fields: Sequence[ConfigField], config: dict[str, Any], website: Origin
) -> dict[str, Any]:
    """The checks every adapter's configuration shares, by the kinds of its fields; empty
    values are left out."""
    known = {item.name: item for item in fields}
    for name in config:
        if name not in known:
            raise ConfigError(name, "unknown_field")
    checked = {}
    for item in fields:
        value = config.get(item.name, item.default)
        if isinstance(value, str):
            value = value.strip()
        if value is None or value == "":
            if item.required:
                raise ConfigError(item.name, "required")
            continue
        if item.kind == FieldKind.INTEGER:
            if not isinstance(value, int) or isinstance(value, bool):
                raise ConfigError(item.name, "not_a_number")
        elif not isinstance(value, str):
            raise ConfigError(item.name, "not_text")
        elif item.kind == FieldKind.URL_TEMPLATE:
            _check_template(item.name, value, website)
        else:
            _check_selector(item.name, value)
        checked[item.name] = value
    return checked


def _check_template(name: str, template: str, website: Origin) -> None:
    if PLACEHOLDER not in template:
        raise ConfigError(name, "missing_placeholder")
    try:
        url = parse_url(search_url(template, "anthology"))
    except Refused as error:
        raise ConfigError(name, "invalid_url") from error
    if not on_website(url, website):
        raise ConfigError(name, "other_origin")


def _check_selector(name: str, value: str) -> None:
    if len(value) > MAX_SELECTOR:
        raise ConfigError(name, "too_long")
    css, _attribute = split_selector(value)
    try:
        soupsieve.compile(css)
    except Exception as error:  # syntax errors and unsupported or absurdly nested selectors
        raise ConfigError(name, "invalid_selector") from error
