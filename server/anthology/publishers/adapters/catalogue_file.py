"""The adapter of an imported CSV or Excel file (spec: publishers, Catalogue file): it has no
configuration and only asks its client for the products."""

from typing import Any

from anthology.publishers.adapters.base import INTERFACE_VERSION, Hit, Query, check_config
from anthology.publishers.network import Origin


class CatalogueFileAdapter:
    interface_version = INTERFACE_VERSION
    fields = ()
    reads_catalogue = True

    def validate(self, config: dict[str, Any], website: Origin | None) -> dict[str, Any]:
        return check_config(self.fields, config, website)

    async def search(self, client, config: dict[str, Any], query: Query, limit: int) -> list[Hit]:
        return await client.catalogue(query, limit)
