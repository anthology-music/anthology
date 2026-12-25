"""Which column of a file holds which field, and a row as a product (spec: publishers,
Catalogue import; design of change publisher-catalogue-import, Columns and Values).

Fields are those of ``Hit``. An assignment is field -> column index for one file; it is
remembered as field -> [folded heading, occurrence], an empty heading as ["", index].
"""

import re
import unicodedata
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta

from anthology.publishers import spreadsheet
from anthology.publishers.adapters import normalize
from anthology.publishers.adapters.base import Hit
from anthology.publishers.errors import Refused
from anthology.publishers.matching import identity
from anthology.publishers.network import parse_url

PERSONS = ("composers", "arrangers")
FIELDS = (
    "title",
    "composers",
    "arrangers",
    "original_title",
    "instrumentation",
    "grade",
    "duration_sec",
    "order_number",
    "ismn",
    "iswc",
    "link",
)
# The heading row is looked for among the first rows.
HEADING_WINDOW = 20

# German and English headings, written as ``fold_heading`` leaves them.
NAMES = {
    "title": ("titel", "title", "werktitel", "werk", "stuck", "stucktitel", "piece", "work"),
    "composers": (
        "komponist",
        "komponisten",
        "composer",
        "composers",
        "komposition",
        "musik",
        "music",
        "composed by",
    ),
    "arrangers": (
        "arrangeur",
        "arrangeure",
        "arranger",
        "arrangers",
        "bearbeiter",
        "bearbeitung",
        "bearb",
        "arr",
        "arrangement",
        "arranged by",
    ),
    "original_title": ("originaltitel", "original title", "original"),
    "instrumentation": ("besetzung", "instrumentation", "instrumentierung", "ensemble"),
    "grade": (
        "grad",
        "schwierigkeit",
        "schwierigkeitsgrad",
        "grade",
        "difficulty",
        "level",
        "stufe",
    ),
    "duration_sec": (
        "dauer",
        "spieldauer",
        "spielzeit",
        "laufzeit",
        "zeit",
        "duration",
        "time",
        "playing time",
    ),
    "order_number": (
        "bestellnummer",
        "bestell nr",
        "best nr",
        "artikelnummer",
        "artikel nr",
        "art nr",
        "verlagsnummer",
        "editionsnummer",
        "archivnummer",
        "archiv nr",
        "order number",
        "order no",
        "item number",
        "item no",
        "catalogue number",
        "catalog number",
        "cat no",
        "sku",
    ),
    "ismn": ("ismn",),
    "iswc": ("iswc",),
    "link": ("link", "url", "web", "webseite", "produktlink", "product link"),
}
_FIELD_OF = {name: field for field, names in NAMES.items() for name in names}
# Several persons in a cell; not at commas ("de Haan, Jacob").
_PERSON_SEPARATORS = re.compile(r"[;/&\r\n]+")
# A duration typed as "5:30" that Excel stored as five and a half hours.
_HOURS = re.compile(r"^\s*(\d{1,3}):([0-5]\d):00\s*$")


def fold_heading(value: object) -> str:
    """A heading as it is compared: without case, accents and punctuation; other scripts
    keep their letters."""
    text = unicodedata.normalize("NFKD", spreadsheet.display(value)).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in text).split())[:200]


def suggest_columns(header: Sequence) -> dict[str, int]:
    """Field -> the first column with a known heading for it."""
    found: dict[str, int] = {}
    for index, value in enumerate(header):
        field = _FIELD_OF.get(fold_heading(value))
        if field is not None:
            found.setdefault(field, index)
    return found


def to_stored(header: Sequence, columns: dict[str, int]) -> dict[str, list]:
    headings = [fold_heading(value) for value in header]
    stored = {}
    for field, index in columns.items():
        heading = headings[index] if index < len(headings) else ""
        stored[field] = [heading, headings[:index].count(heading) if heading else index]
    return stored


def from_stored(header: Sequence, stored: dict[str, list]) -> dict[str, int] | None:
    """The columns of a remembered assignment in this heading row; None unless all of its
    headings are there."""
    headings = [fold_heading(value) for value in header]
    found = {}
    for field, (heading, number) in stored.items():
        if heading:
            same = [index for index, other in enumerate(headings) if other == heading]
            if number >= len(same):
                return None
            found[field] = same[number]
        elif number >= len(headings) or not headings[number]:
            found[field] = number
        else:
            return None
    return found or None


def suggest(
    rows: Sequence[list],
    *,
    heading_row: int | None = None,
    stored: dict[str, list] | None = None,
    stored_row: int | None = None,
) -> tuple[int | None, dict[str, int]]:
    """The heading row (from 1) and the columns to start with. The remembered assignment wins
    if all its headings are there; else the row with the most known names."""
    window = rows[:HEADING_WINDOW]
    if heading_row is not None:
        header = rows[heading_row - 1] if heading_row <= len(rows) else []
        remembered = from_stored(header, stored) if stored else None
        return heading_row, remembered or suggest_columns(header)
    if stored:
        numbers = list(range(1, len(window) + 1))
        if stored_row in numbers:
            numbers.insert(0, stored_row)
        for number in numbers:
            header = window[number - 1]
            if header and (columns := from_stored(header, stored)) is not None:
                return number, columns
    best, chosen = (False, 0), (None, {})
    for number, header in enumerate(window, start=1):
        columns = suggest_columns(header)
        score = ("title" in columns, len(columns))
        if columns and score > best:
            best, chosen = score, (number, columns)
    return chosen


def _text(value: object) -> str | None:
    """The text of a cell. A date in a column that is no date (a grade "2-3") is dropped."""
    if isinstance(value, datetime | date | time | timedelta):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str):
        value = value.replace("\x00", "")
    return normalize.text(value)


def _persons(value: object) -> list[str]:
    if not isinstance(value, str):
        return []
    found = [_text(part) for part in _PERSON_SEPARATORS.split(value)]
    return list(dict.fromkeys(name for name in found if name))


def _minutes(value: timedelta) -> int | None:
    """A length of at least one hour without seconds is read as minutes and seconds."""
    seconds = int(value.total_seconds())
    if seconds >= 3600 and seconds % 60 == 0:
        seconds //= 60
    return seconds if 0 < seconds < 100 * 3600 else None


def _duration(value: object) -> int | None:
    if isinstance(value, timedelta):
        return _minutes(value)
    if isinstance(value, time):
        return _minutes(timedelta(hours=value.hour, minutes=value.minute, seconds=value.second))
    if isinstance(value, datetime):
        # A time of more than a day: a date in the first month of Excel's calendar.
        for base in (datetime(1899, 12, 31), datetime(1904, 1, 1)):
            if timedelta() <= value - base < timedelta(days=31):
                return _minutes(value - base)
        return None
    if isinstance(value, str) and (match := _HOURS.match(value)) and int(match[1]):
        return int(match[1]) * 60 + int(match[2])
    return normalize.duration(value)


def _link(value: object) -> str | None:
    """An address as written; whether it leads to the website is checked when it is read."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if len(value) > normalize.MAX_LINK or any(c.isspace() or c == "\x00" for c in value):
        return None
    if "://" in value:
        try:
            parse_url(value)
        except Refused:
            return None
    return value


def convert(cells: Sequence, columns: dict[str, int]) -> Hit | None:
    """The product of a row with its key; None for a row without a title."""
    values = {name: cells[index] for name, index in columns.items() if index < len(cells)}
    title = _text(values.get("title"))
    if title is None:
        return None
    hit = Hit(title=title)
    excerpts = {}
    for name, value in values.items():
        if spreadsheet.empty(value):
            continue
        if name in PERSONS:
            read = _persons(value)
        elif name == "duration_sec":
            read = _duration(value)
        elif name == "ismn":
            read = normalize.ismn(_text(value))
        elif name == "link":
            read = _link(value)
        else:
            read = _text(value)
        if read in (None, []):
            continue
        setattr(hit, name, read)
        shown = spreadsheet.display(value).replace("\x00", "")
        excerpts[name] = " ".join(shown.split())[: normalize.MAX_TEXT]
    hit.excerpts = excerpts
    hit.key = identity(hit)
    return hit
