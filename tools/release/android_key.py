"""The certificate of the project's Android key (change android-app, docs/releasing.md).

``release.py check`` stops a tag while it is empty or malformed, and ``apk.py inspect`` refuses
an ``.apk`` that another certificate signed. Installed apps accept updates of this key only.
"""

from typing import Final

# SHA-256 of the certificate, as ``keytool -list -v`` prints it (``AB:CD:…``) or as 64 hex digits.
# Empty until the maintainer has created the key.
ANDROID_CERTIFICATE: Final = ""
