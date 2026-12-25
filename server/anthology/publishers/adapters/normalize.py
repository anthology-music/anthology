"""Values found on a page as hit fields (design of change publisher-registry, Generic
adapters)."""

import re

import httpx

from anthology.publishers.errors import Refused
from anthology.publishers.network import parse_url

MAX_TEXT = 500
MAX_LINK = 2000

_ISO_DURATION = re.compile(
    r"\bP(?=[\dT])(?:(\d{1,3})D)?"
    r"(?:T(?:(\d{1,4})H)?(?:(\d{1,5})M)?(?:(\d{1,6})(?:[.,]\d+)?S)?)?(?![\w])"
)
_CLOCK = re.compile(r"(?<![\d:])(?:(\d{1,2}):)?(\d{1,3}):([0-5]\d)(?![\d:])")
# Minutes and seconds with primes or quotes, also the typographic ones: 5'30"
_PRIMES = re.compile(
    r"(?<![\d'])(\d{1,3})\s*['\u2019\u2032](?![\u2019'])"
    r"(?:\s*([0-5]?\d)\s*(?:\"|\u201d|\u2033|''|\u2019\u2019)?)?"
)
# Minutes and seconds in words: 5 Min. 30 Sek.
_WORDS = re.compile(
    r"(?<![\d.,:])(\d{1,3})\s*(?:minutes?|minuten?|mins?)(?![^\W\d_])\.?"
    r"(?:\s*(?:und|and|,)?\s*([0-5]?\d)\s*(?:sekunden?|seconds?|sek|sec|s)(?![^\W\d_]))?",
    re.IGNORECASE,
)
_ISMN = re.compile(r"(?<![\dA-Za-z])(?:979[\s-]?0|M)(?:[\s-]?\d){9}(?!\d)")


def text(value: object) -> str | None:
    """Text with single spaces, cut at 500 characters; numbers as text."""
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return None
    return " ".join(str(value).split())[:MAX_TEXT].strip() or None


def duration(value: object) -> int | None:
    """Seconds of ISO 8601 (``PT5M30S``), ``5:30``, ``1:02:03``, ``5'30"`` or
    ``5 Min. 30 Sek.``."""
    value = text(value)
    if value is None:
        return None
    seconds = 0
    if (match := _ISO_DURATION.search(value)) and any(match.groups()):
        days, hours, minutes, rest = (int(part or 0) for part in match.groups())
        seconds = ((days * 24 + hours) * 60 + minutes) * 60 + rest
    elif match := _CLOCK.search(value):
        hours, minutes, rest = (int(part or 0) for part in match.groups())
        seconds = (hours * 60 + minutes) * 60 + rest
    elif match := _WORDS.search(value):
        seconds = int(match[1]) * 60 + int(match[2] or 0)
    elif match := _PRIMES.search(value):
        seconds = int(match[1]) * 60 + int(match[2] or 0)
    return seconds if 0 < seconds < 100 * 3600 else None


def ismn(value: object) -> str | None:
    """The first ISMN with a valid check digit as 13 digits; also from the old form
    ``M-…``."""
    value = text(value)
    for match in _ISMN.finditer(value or ""):
        found = re.sub(r"[\s-]", "", match[0])
        digits = "9790" + found[1:] if found.startswith("M") else found
        if sum(int(digit) * (3 if i % 2 else 1) for i, digit in enumerate(digits)) % 10 == 0:
            return digits
    return None


def link(value: object, base: str, client) -> str | None:
    """A product link as an absolute URL on the publisher's website, else None: a page can
    never plant a script link."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        url = str(parse_url(str(parse_url(base).join(value.strip()))))
    except (Refused, httpx.InvalidURL, ValueError, UnicodeError):
        return None
    return url if len(url) <= MAX_LINK and client.on_website(url) else None
