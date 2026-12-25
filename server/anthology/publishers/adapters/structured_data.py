"""The adapter for structured data: a search URL template; the product pages found through it
are read for schema.org JSON-LD or microdata (spec: publishers, Generic adapters without
code)."""

import asyncio
from typing import Any, ClassVar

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
from anthology.publishers.network import Origin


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
        results = await asyncio.to_thread(read_results, page, config.get("result_link"), limit)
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
                    hit = await asyncio.to_thread(read_product, product, client) or hit
            if hit.title is None and (title := normalize.text(name)):
                hit.title = title
                hit.excerpts["title"] = title[:MAX_EXCERPT]
            hit.link = hit.link or url
            if hit != Hit():
                hits.append(hit)
        return hits
