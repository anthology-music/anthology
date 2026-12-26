"""The public key of the project's releases (ADR 0026; docs/releasing.md, "Once per repository").

The Base64 string of the ``.pub`` file that ``tauri signer generate`` writes. The same string
stands in ``plugins.updater.pubkey`` of ``client/src-tauri/tauri.conf.json``. Empty until the
maintainer has created the key; a tagged build stops then (``tools/release/release.py check``).
"""

from typing import Final

RELEASE_KEY: Final = ""
