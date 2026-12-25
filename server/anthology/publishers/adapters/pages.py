"""Reading HTML pages with BeautifulSoup and the standard library's parser (no XML parser, so
no entities). Callers run these functions in a thread."""

import warnings
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from anthology.publishers.adapters.base import split_selector
from anthology.publishers.client import Page
from anthology.publishers.errors import Failed, NotMetadata, Refused, RobotsDisallowed, TooLarge

# A product page that gives no page: the hit keeps what was read before.
UNUSABLE = (Failed, NotMetadata, Refused, RobotsDisallowed, TooLarge)


def parse(page: Page) -> BeautifulSoup:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        return BeautifulSoup(page.body, "html.parser", from_encoding=page.charset)


def base_url(soup: BeautifulSoup, page: Page) -> str:
    """What relative links of the page are relative to."""
    base = soup.find("base", href=True)
    if base is None:
        return page.url
    try:
        return urljoin(page.url, str(base["href"]))
    except ValueError:
        return page.url


def element_text(element: Tag) -> str:
    return " ".join(element.get_text().split())


def attribute(element: Tag, name: str) -> str:
    value = element.get(name.lower())
    return " ".join(value) if isinstance(value, list) else (value or "").strip()


def values(
    root: Tag, selector: str, *, every: bool = False, default: str | None = None
) -> list[str]:
    """The text (or ``@attribute``) of the first match of ``selector``, or of every match;
    ``default`` is the attribute read when the selector names none."""
    css, name = split_selector(selector)
    name = name or default
    found = root.select(css, limit=0 if every else 1)
    read = (attribute(e, name) if name else element_text(e) for e in found)
    return [value for value in read if value]
