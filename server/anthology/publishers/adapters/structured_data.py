"""The adapter for structured data: a search URL template; the product pages found through it
are read for schema.org JSON-LD or microdata (spec: publishers, Generic adapters without
code)."""

import asyncio
import json
from collections.abc import Callable, Iterator
from typing import Any, ClassVar

from bs4 import BeautifulSoup, Tag

from anthology.publishers.adapters import normalize
from anthology.publishers.adapters.base import (
    INTERFACE_VERSION,
    ConfigField,
    FieldKind,
    Hit,
    Query,
    check_config,
    search_url,
    split_selector,
)
from anthology.publishers.adapters.pages import (
    UNUSABLE,
    attribute,
    base_url,
    element_text,
    parse,
)
from anthology.publishers.client import Page
from anthology.publishers.network import Origin

TYPES = {"Product", "MusicComposition", "CreativeWork"}
# Where further nodes of a document are looked for.
CONTAINERS = ("@graph", "about", "mainEntity")
INSTRUMENTATION = {"instrumentation", "besetzung"}
GRADE = {"grade", "difficulty", "schwierigkeitsgrad"}
ARRANGER_ROLES = ("arrang", "bearb")
MAX_NODES = 2000
MAX_DEPTH = 10
MAX_PERSONS = 50
MAX_EXCERPT = 200
JSON_TYPES = ("application/json", "application/ld+json")


class StructuredDataAdapter:
    interface_version: ClassVar[int] = INTERFACE_VERSION
    fields: ClassVar[tuple[ConfigField, ...]] = (
        ConfigField("search_url", FieldKind.URL_TEMPLATE, required=True),
        ConfigField("result_link", FieldKind.SELECTOR),
    )

    def validate(self, config: dict[str, Any], website: Origin) -> dict[str, Any]:
        return check_config(self.fields, config, website)

    async def search(self, client, config: dict[str, Any], query: Query, limit: int) -> list[Hit]:
        page = await client.get(search_url(config["search_url"], query.term))
        results = await asyncio.to_thread(_results, page, config.get("result_link"), limit)
        hits = []
        for base, href, name in results:
            url = normalize.link(href, base, client)
            hit = Hit(complete=False)
            if url is not None:
                try:
                    product = await client.get(url)
                except UNUSABLE:
                    pass
                else:
                    hit = await asyncio.to_thread(_product, product, client) or hit
            if hit.title is None and (title := normalize.text(name)):
                hit.title = title
                hit.excerpts["title"] = title[:MAX_EXCERPT]
            hit.link = hit.link or url
            if hit != Hit():
                hits.append(hit)
        return hits


# --- the search page -------------------------------------------------------------------------


def _results(page: Page, selector: str | None, limit: int) -> list[tuple[str, str, str | None]]:
    """Base URL, link and name of the first ``limit`` results."""
    try:
        if page.content_type in JSON_TYPES:
            base, documents, soup = page.url, _json_documents(page), None
        else:
            soup = parse(page)
            base, documents = base_url(soup, page), _json_ld(soup)
        found: list[tuple[str, str | None]] = []
        if selector and soup is not None:
            css, name = split_selector(selector)
            found = [(attribute(e, name or "href"), None) for e in soup.select(css)]
        elif not selector:
            found = list(_item_list(documents))
        unique: dict[str, str | None] = {}
        for href, name in found:
            if href:
                unique.setdefault(href, name)
        return [(base, href, name) for href, name in list(unique.items())[:limit]]
    except RecursionError:
        return []


def _item_list(documents: list[Any]) -> Iterator[tuple[str, str | None]]:
    for node in _walk(documents):
        if "ItemList" not in _types(node):
            continue
        for entry in _listed(node.get("itemListElement")):
            if isinstance(entry, str):
                yield entry, None
            elif isinstance(entry, dict):
                item = entry.get("item")
                if isinstance(item, str):
                    yield item, entry.get("name")
                    continue
                item = item if isinstance(item, dict) else entry
                href = item.get("url") or item.get("@id") or entry.get("url")
                if isinstance(href, str):
                    yield href, item.get("name") or entry.get("name")


# --- documents and nodes ----------------------------------------------------------------------


def _loads(text: str) -> Any:
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None  # broken or nested too deeply: no data


def _json_documents(page: Page) -> list[Any]:
    try:
        return [_loads(page.body.decode(page.charset or "utf-8", errors="replace"))]
    except LookupError:  # an unknown charset
        return [_loads(page.body.decode("utf-8", errors="replace"))]


def _json_ld(soup: BeautifulSoup) -> list[Any]:
    return [
        _loads(script.get_text() or "")
        for script in soup.find_all("script")
        if attribute(script, "type").lower().startswith("application/ld+json")
    ]


def _listed(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _walk(documents: list[Any]) -> Iterator[dict]:
    """The nodes of the documents in their order, also those inside ``@graph``, ``about``
    and ``mainEntity``."""
    stack = list(reversed(documents))
    seen = 0
    while stack and seen < MAX_NODES:
        node = stack.pop()
        seen += 1
        if isinstance(node, list):
            stack.extend(reversed(node))
        elif isinstance(node, dict):
            yield node
            stack.extend(reversed([node[key] for key in CONTAINERS if key in node]))


def _types(node: dict) -> set[str]:
    return {
        value.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
        for value in _listed(node.get("@type"))
        if isinstance(value, str)
    }


# --- microdata ---------------------------------------------------------------------------------


def _microdata(soup: BeautifulSoup) -> list[dict]:
    """Microdata items as nodes like those of JSON-LD."""
    return [
        _item(element, 0)
        for element in soup.find_all(attrs={"itemscope": True})
        if not element.has_attr("itemprop")
    ]


def _item(scope: Tag, depth: int) -> dict:
    node: dict[str, Any] = {"@type": attribute(scope, "itemtype").split()}
    stack = [child for child in reversed(scope.contents) if isinstance(child, Tag)]
    while stack:
        element = stack.pop()
        nested = element.has_attr("itemscope")
        if names := attribute(element, "itemprop").split():
            if nested:
                value = _item(element, depth + 1) if depth < MAX_DEPTH else {}
            else:
                value = _property(element)
            for name in names:
                node.setdefault(name, []).append(value)
        if not nested:
            stack.extend(c for c in reversed(element.contents) if isinstance(c, Tag))
    return node


def _property(element: Tag) -> str:
    """The value of a microdata property (HTML standard), ``content`` first."""
    if element.has_attr("content"):
        return attribute(element, "content")
    source = {
        "a": "href",
        "area": "href",
        "link": "href",
        "audio": "src",
        "embed": "src",
        "iframe": "src",
        "img": "src",
        "source": "src",
        "video": "src",
        "object": "data",
        "data": "value",
        "meter": "value",
        "time": "datetime",
    }.get(element.name)
    if source and element.has_attr(source):
        return attribute(element, source)
    return element_text(element)


# --- the product page -------------------------------------------------------------------------


def _scalar(value: Any) -> str | None:
    """The first text of a value: itself, or a node's ``name`` or ``value``."""
    for _depth in range(MAX_DEPTH):
        if isinstance(value, list):
            value = next((v for v in value if v), None)
        elif isinstance(value, dict):
            value = value.get("name") or value.get("value")
        else:
            break
    return normalize.text(value)


def _scalars(value: Any) -> Iterator[str]:
    for entry in _listed(value):
        if found := _scalar(entry):
            yield found


def _persons(value: Any, depth: int = 0) -> list[str]:
    if depth > MAX_DEPTH:
        return []
    if isinstance(value, list):
        return [name for entry in value for name in _persons(entry, depth + 1)]
    if isinstance(value, dict):
        if value.get("name"):
            return _persons(value["name"], depth + 1)
        # A schema.org Role wraps the person.
        for key in ("contributor", "composer", "author", "arranger"):
            if key in value:
                return _persons(value[key], depth + 1)
        return []
    name = normalize.text(value)
    return [name] if name else []


def _arrangers_among(value: Any) -> list[str]:
    found = []
    for entry in _listed(value):
        if not isinstance(entry, dict):
            continue
        roles = [
            str(role).casefold()
            for key in ("roleName", "jobTitle")
            for role in _listed(entry.get(key))
        ]
        if any(word in role for role in roles for word in ARRANGER_ROLES):
            found += _persons(entry)
    return found


def _named_property(value: Any, names: set[str]) -> str | None:
    """``additionalProperty`` entries named like one of ``names``."""
    for entry in _listed(value):
        if isinstance(entry, dict) and (_scalar(entry.get("name")) or "").casefold() in names:
            if found := _scalar(entry.get("value")):
                return found
    return None


def _joined(value: Any) -> str | None:
    return normalize.text(", ".join(_scalars(value)))


def _based_on(value: Any) -> str | None:
    for entry in _listed(value):
        if isinstance(entry, dict) and (name := _scalar(entry.get("name"))):
            return name
    return None


def _product(page: Page, client) -> Hit | None:
    """The product of the page; None when the page describes none."""
    try:
        if page.content_type in JSON_TYPES:
            base, documents = page.url, _json_documents(page)
        else:
            soup = parse(page)
            base = base_url(soup, page)
            documents = _json_ld(soup) + _microdata(soup)
        nodes = [node for node in _walk(documents) if _types(node) & TYPES]
        return _hit(nodes, base, client) if nodes else None
    except RecursionError:
        return None


def _hit(nodes: list[dict], base: str, client) -> Hit:
    hit = Hit()

    def first(name: str, *sources: tuple[str, Callable[[Any], Any]]) -> Any:
        """The first filled property: by the order of the properties, then of the nodes."""
        for prop, read in sources:
            for node in nodes:
                if value := read(node.get(prop)):
                    shown = ", ".join(value) if isinstance(value, list) else value
                    hit.excerpts[name] = f"{prop}: {shown}"[:MAX_EXCERPT]
                    return value
        return None

    def persons(value: Any) -> list[str]:
        return list(dict.fromkeys(_persons(value)))[:MAX_PERSONS]

    def found_ismn(value: Any) -> str | None:
        return next((code for text in _scalars(value) if (code := normalize.ismn(text))), None)

    hit.title = first("title", ("name", _scalar))
    hit.composers = first("composers", ("composer", persons), ("author", persons)) or []
    hit.arrangers = (
        first(
            "arrangers",
            ("arranger", persons),
            ("contributor", lambda v: list(dict.fromkeys(_arrangers_among(v)))[:MAX_PERSONS]),
        )
        or []
    )
    hit.original_title = first(
        "original_title", ("isBasedOn", _based_on), ("exampleOfWork", _based_on)
    )
    hit.instrumentation = first(
        "instrumentation",
        ("musicalInstrumentation", _joined),
        ("additionalProperty", lambda v: _named_property(v, INSTRUMENTATION)),
    )
    hit.grade = first(
        "grade",
        ("educationalLevel", _scalar),
        ("additionalProperty", lambda v: _named_property(v, GRADE)),
    )
    hit.duration_sec = first(
        "duration_sec",
        ("duration", lambda v: normalize.duration(_scalar(v))),
        ("timeRequired", lambda v: normalize.duration(_scalar(v))),
    )
    hit.order_number = first(
        "order_number", ("sku", _scalar), ("mpn", _scalar), ("productID", _scalar)
    )
    hit.ismn = first(
        "ismn",
        *((prop, found_ismn) for prop in ("ismn", "gtin13", "gtin", "isbn", "identifier")),
    )
    hit.iswc = first("iswc", ("iswcCode", _scalar))
    hit.link = first("link", ("url", lambda v: normalize.link(_scalar_url(v), base, client)))
    return hit


def _scalar_url(value: Any) -> str | None:
    return next((entry for entry in _listed(value) if isinstance(entry, str)), None)
