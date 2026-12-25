"""The adapter for HTML selectors: a search URL template and CSS selectors for the results and
their fields, optionally also for the product page (spec: publishers, Generic adapters without
code)."""

import asyncio
from typing import Any, ClassVar

from bs4 import Tag

from anthology.publishers.adapters import normalize
from anthology.publishers.adapters.base import (
    INTERFACE_VERSION,
    ConfigError,
    ConfigField,
    FieldKind,
    Hit,
    Query,
    check_config,
    search_url,
    split_selector,
)
from anthology.publishers.adapters.pages import UNUSABLE, base_url, parse, values
from anthology.publishers.client import Page
from anthology.publishers.network import Origin

# Configuration field -> hit attribute.
HIT_FIELDS = {
    "title": "title",
    "composer": "composers",
    "arranger": "arrangers",
    "original": "original_title",
    "instrumentation": "instrumentation",
    "grade": "grade",
    "duration": "duration_sec",
    "order_number": "order_number",
    "ismn": "ismn",
    "iswc": "iswc",
    "link": "link",
}
PERSONS = ("composer", "arranger")
DETAIL = "detail_"
MAX_PERSONS = 50
MAX_EXCERPT = 200


class HtmlSelectorsAdapter:
    interface_version: ClassVar[int] = INTERFACE_VERSION
    fields: ClassVar[tuple[ConfigField, ...]] = (
        ConfigField("search_url", FieldKind.URL_TEMPLATE, required=True),
        ConfigField("item", FieldKind.SELECTOR, required=True),
        *(ConfigField(name, FieldKind.SELECTOR, required=name == "title") for name in HIT_FIELDS),
        *(ConfigField(DETAIL + name, FieldKind.SELECTOR) for name in HIT_FIELDS if name != "link"),
    )

    def validate(self, config: dict[str, Any], website: Origin) -> dict[str, Any]:
        checked = check_config(self.fields, config, website)
        if split_selector(checked["item"])[1] is not None:
            raise ConfigError("item", "invalid_selector")  # results are elements
        return checked

    async def search(self, client, config: dict[str, Any], query: Query, limit: int) -> list[Hit]:
        page = await client.get(search_url(config["search_url"], query.term))
        hits = await asyncio.to_thread(_results, page, config, limit, client)
        detail = {
            name.removeprefix(DETAIL): selector
            for name, selector in config.items()
            if name.startswith(DETAIL)
        }
        for hit in hits:
            if not detail:
                continue
            hit.complete = False
            if hit.link is None:
                continue
            try:
                product = await client.get(hit.link)
            except UNUSABLE:
                continue
            hit.complete = await asyncio.to_thread(_fill, hit, product, detail, client)
        return [hit for hit in hits if hit != Hit()]


def _results(page: Page, config: dict[str, Any], limit: int, client) -> list[Hit]:
    try:
        soup = parse(page)
        base = base_url(soup, page)
        css, _ = split_selector(config["item"])
        hits = []
        for element in soup.select(css, limit=limit):
            hit = Hit()
            _read(hit, element, {n: config[n] for n in HIT_FIELDS if n in config}, base, client)
            hits.append(hit)
        return hits
    except RecursionError:
        return []


def _fill(hit: Hit, page: Page, selectors: dict[str, str], client) -> bool:
    """Values of the product page fill the fields the result list left empty; returns whether
    the page has any of the product's values."""
    try:
        soup = parse(page)
        _read(hit, soup, selectors, base_url(soup, page), client)
        return any(values(soup, selector) for selector in selectors.values())
    except RecursionError:
        return False


def _read(hit: Hit, root: Tag, selectors: dict[str, str], base: str, client) -> None:
    for name, selector in selectors.items():
        attr = HIT_FIELDS[name]
        if getattr(hit, attr):
            continue
        found = values(
            root, selector, every=name in PERSONS, default="href" if name == "link" else None
        )
        if not found:
            continue
        excerpt = ", ".join(found)
        if name in PERSONS:
            value = list(dict.fromkeys(filter(None, map(normalize.text, found))))[:MAX_PERSONS]
        elif name == "duration":
            value = normalize.duration(found[0])
        elif name == "ismn":
            value = normalize.ismn(found[0])
        elif name == "link":
            value = normalize.link(found[0], base, client)
        else:
            value = normalize.text(found[0])
        if value:
            setattr(hit, attr, value)
            hit.excerpts[attr] = excerpt[:MAX_EXCERPT]
