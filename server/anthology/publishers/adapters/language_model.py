"""The adapter for websites without usable structured data: a search URL template, optionally a
selector for the result links; pages are read by the installation's language model (spec:
publishers, Adapter types, Cost-aware fallback; design of change publisher-adapters-core-split,
The adapter language_model).

The model is asked only for what structured data does not say, and only about products whose
title in the list of results fits the searched one.
"""

import asyncio
from typing import Any, ClassVar

from anthology.publishers import matching
from anthology.publishers.adapters import normalize
from anthology.publishers.adapters.base import (
    INTERFACE_VERSION,
    ConfigField,
    FieldKind,
    Hit,
    Query,
    check_config,
    search_url,
)
from anthology.publishers.adapters.pages import UNUSABLE
from anthology.publishers.adapters.schema_org import MAX_EXCERPT, read_product, read_results
from anthology.publishers.errors import PageNotRead
from anthology.publishers.network import Origin

# Without any of these, structured data does not say enough (many shops publish name and price).
TELLING = ("composers", "arrangers", "grade", "instrumentation")
FILLED = (
    "title",
    "composers",
    "arrangers",
    "original_title",
    "instrumentation",
    "grade",
    "duration_sec",
    "order_number",
    "ismn",
    "iswc",
)


def fits(searched: str, title: str) -> bool:
    """Whether a result's title is similar to the searched one or contains all its words."""
    words = set(matching.title_words(searched))
    return matching.similar_titles(searched, title) or (
        bool(words) and words <= set(matching.title_words(title))
    )


class LanguageModelAdapter:
    interface_version: ClassVar[int] = INTERFACE_VERSION
    fields: ClassVar[tuple[ConfigField, ...]] = (
        ConfigField("search_url", FieldKind.URL_TEMPLATE, required=True),
        ConfigField("result_link", FieldKind.SELECTOR),
    )
    uses_model: ClassVar[bool] = True

    def validate(self, config: dict[str, Any], website: Origin) -> dict[str, Any]:
        return check_config(self.fields, config, website)

    async def search(self, client, config: dict[str, Any], query: Query, limit: int) -> list[Hit]:
        address = search_url(config["search_url"], query.term)
        hits = []
        results, read_by_model = await self._results(
            client, address, config.get("result_link"), limit
        )
        for url, name in results:
            title = normalize.text(name)
            if url is None or (title and not fits(query.title, title)):
                hit = Hit(complete=False, link=url)
            else:
                hit = await self._product(client, url)
            if hit.title is None and title:
                hit.title = title
                hit.excerpts["title"] = title[:MAX_EXCERPT]
                # A title the model read makes the product one it read.
                hit.from_model = hit.from_model or read_by_model
            if hit != Hit():
                hits.append(hit)
        return hits

    @staticmethod
    async def _results(
        client, address: str, selector: str | None, limit: int
    ) -> tuple[list[tuple[str | None, str | None]], bool]:
        """Address and name of the first ``limit`` results: from the page's structured data,
        else by the selector, else read by the language model (then True)."""
        page = await client.get(address)
        found = await asyncio.to_thread(read_results, page, None, limit)
        if not found and selector:
            found = await asyncio.to_thread(read_results, page, selector, limit)
        if found:
            links = [(normalize.link(href, base, client), name) for base, href, name in found]
            return links, False
        read = await client.products_on(address)
        return [(url, name) for name, url in read[:limit]], True

    @staticmethod
    async def _product(client, url: str) -> Hit:
        """The product of a page: from its structured data, completed by the language model
        where that does not say enough."""
        try:
            page = await client.get(url)
        except UNUSABLE:
            return Hit(complete=False, link=url)
        structured = await asyncio.to_thread(read_product, page, client)
        if structured is not None and any(getattr(structured, name) for name in TELLING):
            structured.link = structured.link or url
            return structured
        try:
            read = await client.product_on(url)
        except PageNotRead:
            hit = structured or Hit()
            hit.link, hit.complete = hit.link or url, False
            return hit
        if structured is None:
            return read or Hit(complete=False, link=url)
        for name in FILLED:
            if read is not None and not getattr(structured, name):
                if value := getattr(read, name):
                    setattr(structured, name, value)
                    if name in read.excerpts:
                        structured.excerpts[name] = read.excerpts[name]
        # The address the product was requested at: the client marks the hit by it.
        structured.link = url
        structured.from_model = True
        return structured
