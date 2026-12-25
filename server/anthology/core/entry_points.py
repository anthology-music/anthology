"""Entry points of the installed packages, without those of the plugin folder.

Publisher plugins are read from a folder that is appended to ``sys.path``
(``publishers.adapters.loading``). Every other discovery of entry points, e.g. of the output
adapters, must not see what that folder contains.
"""

import logging
import os
import re
import sys
from importlib.metadata import Distribution, EntryPoint, distributions
from pathlib import Path

logger = logging.getLogger(__name__)

# The folders appended to ``sys.path`` by this process.
_plugin_folders: set[str] = set()


def add_plugin_folder(folder: Path) -> None:
    """Make the folder importable, behind everything installed, once."""
    path = str(folder.absolute())
    _plugin_folders.add(os.path.realpath(path))
    if path not in sys.path:
        sys.path.append(path)


def installed_entry_points(group: str, plugin_folder: Path) -> list[EntryPoint]:
    """The entry points of ``group`` outside the plugin folder; of each distribution name only
    the first one found counts, as for ``importlib.metadata.entry_points``."""
    hidden = _plugin_folders | {os.path.realpath(plugin_folder)}
    path = [entry for entry in sys.path if os.path.realpath(entry) not in hidden]
    seen: set[str] = set()
    found: list[EntryPoint] = []
    for distribution in distributions(path=path):
        try:
            name = normalized_name(distribution)
            if name in seen:
                continue
            seen.add(name)
            found.extend(distribution.entry_points.select(group=group))
        except Exception:
            logger.exception("the metadata of an installed package cannot be read")
    return found


def normalized_name(distribution: Distribution) -> str:
    return re.sub(r"[-_.]+", "-", distribution.metadata.get("Name")).lower()
