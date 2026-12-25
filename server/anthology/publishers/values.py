"""How a publisher's values are stored; used for what an admin enters and for profiles, so that
both can be compared."""

import json
import logging
import re
from typing import Any

from anthology.publishers.adapters.base import ConfigError, PublisherAdapter, reads_catalogue
from anthology.publishers.errors import Refused
from anthology.publishers.network import Origin, parse_url

logger = logging.getLogger(__name__)


def stored_name(value: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise ConfigError("name", "required")
    return name


def stored_country(value: str | None) -> str | None:
    return (value or "").strip() or None


def stored_website(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    try:
        return str(parse_url(value))
    except Refused as error:
        raise ConfigError("website", "invalid_url") from error


def origin_of(website: str | None) -> Origin | None:
    return Origin.of(parse_url(website)) if website else None


def validated_config(
    adapters: dict[str, PublisherAdapter], adapter_type: str, config: dict, website: str | None
) -> dict[str, Any]:
    """The configuration as the adapter stores it. An adapter may be a plugin: whatever goes
    wrong in it becomes a ``ConfigError``."""
    adapter = adapters.get(adapter_type)
    if adapter is None:
        raise ConfigError("adapter_type", "unknown_adapter")
    # Only a publisher that is never queried needs no website.
    if website is None and not reads_catalogue(adapter):
        raise ConfigError("website", "required")
    origin = origin_of(website)
    try:
        checked = adapter.validate(config, origin)
        if not isinstance(checked, dict):
            raise TypeError("validate returned no dict")
        json.dumps(checked, allow_nan=False)
    except ConfigError:
        raise
    except (Exception, SystemExit) as error:
        # Neither message nor traceback: they may contain a value of the configuration.
        logger.error(
            "publisher adapter %s failed to validate: %s", adapter_type, type(error).__name__
        )
        raise ConfigError("adapter_config", "invalid") from None
    return checked


def known_error(error: ConfigError, adapter: PublisherAdapter | None = None) -> tuple[str, str]:
    """Field and reason of an error without anything taken from the input: a field the adapter
    does not have is reported as ``adapter_config``."""
    known = {"name", "website", "adapter_type", "adapter_config"}
    if adapter is not None:
        known |= {item.name for item in adapter.fields}
    field = error.field if error.field in known else "adapter_config"
    reason = error.reason if re.fullmatch(r"[a-z_]{1,32}", str(error.reason)) else "invalid"
    return field, reason
