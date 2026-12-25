"""Finding publisher adapters: the installed ones and those of the plugin folder (spec:
publishers, Code plugins; ADR 0011).

A plugin is a distribution in the folder that registers adapters; its dependencies lie next to
it. The folder is read at the start of the server, one distribution at a time, so that a damaged
or broken plugin does not affect the others. Plugins run in the server process.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from importlib.metadata import Distribution, EntryPoint, distributions
from pathlib import Path
from typing import Literal

from anthology.core.entry_points import add_plugin_folder, installed_entry_points, normalized_name
from anthology.publishers.adapters.base import (
    ENTRY_POINT_GROUP,
    INTERFACE_VERSION,
    ConfigField,
    FieldKind,
    PublisherAdapter,
)

logger = logging.getLogger(__name__)

# The name of an adapter type: what a publisher stores, and what a profile names.
ADAPTER_NAME = r"^[A-Za-z0-9_.-]{1,64}$"
MAX_LICENSE = 100

FailureReason = Literal[
    "invalid_metadata", "import_error", "invalid_adapter", "interface_version", "name_taken"
]


@dataclass
class Plugin:
    """A distribution of the plugin folder, and whether its adapters are offered."""

    name: str
    version: str | None = None
    license: str | None = None
    adapters: list[str] = field(default_factory=list)
    reason: FailureReason | None = None

    @property
    def state(self) -> Literal["loaded", "failed"]:
        return "failed" if self.reason else "loaded"


class _Unusable(Exception):
    def __init__(self, reason: FailureReason) -> None:
        super().__init__(reason)
        self.reason: FailureReason = reason


def load_adapters(plugin_folder: Path) -> tuple[dict[str, PublisherAdapter], list[Plugin]]:
    """The installed adapters by entry point name, then those of the plugins, and the plugins."""
    adapters: dict[str, PublisherAdapter] = {}
    for entry in installed_entry_points(ENTRY_POINT_GROUP, plugin_folder):
        try:
            if entry.name in adapters:
                raise _Unusable("name_taken")
            adapters[entry.name] = _load(entry)
        except _Unusable as error:
            logger.warning("publisher adapter %s is left out: %s", entry.name, error.reason)
    return adapters, _load_plugins(plugin_folder, adapters)


def _load(entry: EntryPoint) -> PublisherAdapter:
    try:
        adapter = entry.load()()
    except (Exception, SystemExit) as error:
        logger.exception("publisher adapter %s could not be loaded", entry.name)
        raise _Unusable("import_error") from error
    try:
        if adapter.interface_version != INTERFACE_VERSION:
            raise _Unusable("interface_version")
        if not re.fullmatch(ADAPTER_NAME, entry.name) or not _usable(adapter):
            raise _Unusable("invalid_adapter")
    except _Unusable:
        raise
    except (Exception, SystemExit) as error:
        logger.exception("publisher adapter %s is no adapter", entry.name)
        raise _Unusable("invalid_adapter") from error
    return adapter


def _usable(adapter) -> bool:
    fields = adapter.fields
    return (
        isinstance(fields, Sequence)
        and all(
            isinstance(item, ConfigField)
            and isinstance(item.name, str)
            and isinstance(item.kind, FieldKind)
            and isinstance(item.required, bool)
            and isinstance(item.default, str | int | None)
            for item in fields
        )
        and callable(adapter.validate)
        and callable(adapter.search)
        and isinstance(getattr(adapter, "reads_catalogue", False), bool)
        and isinstance(getattr(adapter, "uses_model", False), bool)
        # A catalogue needs no terms of use, a model does.
        and not (
            getattr(adapter, "reads_catalogue", False) and getattr(adapter, "uses_model", False)
        )
    )


def _folder_name(distribution: Distribution) -> str:
    """The name of the metadata folder: all that is known of a damaged distribution."""
    path = getattr(distribution, "_path", None)
    return getattr(path, "name", "?")


def _load_plugins(folder: Path, adapters: dict[str, PublisherAdapter]) -> list[Plugin]:
    """Add the adapters of the plugins to ``adapters``."""
    folder = folder.absolute()
    try:
        if not folder.is_dir():
            return []
        add_plugin_folder(folder)
        found = sorted(distributions(path=[str(folder)]), key=_folder_name)
    except OSError:
        logger.exception("the plugin folder cannot be read")
        return []
    plugins: list[Plugin] = []
    names: set[str] = set()
    for distribution in found:
        plugin = _load_plugin(distribution, adapters, names)
        if plugin is not None:
            plugins.append(plugin)
            if plugin.reason:
                logger.warning("plugin %s is left out: %s", plugin.name, plugin.reason)
    return plugins


def _load_plugin(
    distribution: Distribution, adapters: dict[str, PublisherAdapter], names: set[str]
) -> Plugin | None:
    """One distribution of the folder; ``None`` if it registers no publisher adapter. Its
    adapters are only offered if all of them can be used."""
    try:
        entries = list(distribution.entry_points.select(group=ENTRY_POINT_GROUP))
        metadata = distribution.metadata
        name, version = metadata.get("Name"), metadata.get("Version")
        if not name or not version:
            raise ValueError("no name or version")
        if not entries:
            return None
        plugin = Plugin(
            str(name),
            str(version),
            _license(metadata),
            list(dict.fromkeys(entry.name for entry in entries)),
        )
        normalized = normalized_name(distribution)
    except (Exception, SystemExit):
        logger.exception("the metadata of a plugin cannot be read")
        return Plugin(_folder_name(distribution), reason="invalid_metadata")

    loaded: dict[str, PublisherAdapter] = {}
    try:
        if normalized in names:
            raise _Unusable("name_taken")
        names.add(normalized)
        for entry in entries:
            if entry.name in adapters or entry.name in loaded:
                raise _Unusable("name_taken")
            loaded[entry.name] = _load(entry)
    except _Unusable as error:
        plugin.reason = error.reason
    else:
        adapters.update(loaded)
    return plugin


def _license(metadata) -> str | None:
    """The declared license: the expression, the free text or the classifiers."""
    value = metadata.get("License-Expression") or metadata.get("License")
    if not value or str(value).strip() == "UNKNOWN":
        value = ", ".join(
            str(line).rsplit("::", 1)[-1].strip()
            for line in metadata.get_all("Classifier") or []
            if str(line).startswith("License ::")
        )
    lines = str(value).strip().splitlines()
    if not lines:
        return None
    first = lines[0].strip()
    return first if len(first) <= MAX_LICENSE else first[: MAX_LICENSE - 1] + "…"
