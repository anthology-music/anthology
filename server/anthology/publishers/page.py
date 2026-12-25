"""A page of a publisher's site, as ``client.py`` gives it to adapters."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Page:
    url: str  # after redirects
    body: bytes
    content_type: str
    charset: str | None
