"""Reading an uploaded CSV or Excel file (spec: publishers, Catalogue import; design of change
publisher-catalogue-import, Reading a file).

The kind is decided by content, not by name. Everything here is synchronous and runs in a
thread. A file is hostile until shown otherwise: its size, its unpacked size, its rows and its
columns are limited, XML is parsed with defusedxml, and nothing of it is logged.
"""

import codecs
import csv
import warnings
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from itertools import islice
from pathlib import Path

from defusedxml.ElementTree import fromstring
from openpyxl import load_workbook

MAX_BYTES = 20 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024
# The parts of a workbook that are held in memory (shared strings, styles and the like).
MAX_IN_MEMORY = 50 * 1024 * 1024
# Rows that are not empty, below the heading row.
MAX_ROWS = 100_000
MAX_COLUMNS = 100
# The last row a sheet of Excel has; what claims to come later is not read.
MAX_ROW_NUMBER = 1_048_576
DELIMITERS = (";", ",", "\t")
# A separator that no file uses: the whole line is one column.
NO_DELIMITER = "\x1f"
SAMPLE_ROWS = 50
CHUNK = 64 * 1024

# Files that are no table, by their first bytes: old Excel and encrypted workbooks (OLE), PDF,
# images, other archives and rich text.
SIGNATURES = (
    b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    b"%PDF",
    b"\x89PNG",
    b"\xff\xd8\xff",
    b"GIF8",
    b"\x1f\x8b",
    b"Rar!",
    b"7z\xbc\xaf",
    b"{\\rtf",
)
ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06")
WORKBOOK = "xl/workbook.xml"
CONTENT_TYPES = "[Content_Types].xml"
WORKSHEET_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"

# openpyxl warns about what it does not support; the text may quote the file.
warnings.filterwarnings("ignore", module=r"openpyxl(\.|$)")


class FileError(Exception):
    """``code``: ``unsupported_file``, ``unreadable_file``, ``file_too_large``,
    ``unpacked_too_large``, ``too_many_rows``, ``too_many_columns`` or ``unknown_sheet``.
    ``limit``: the limit a file exceeds."""

    def __init__(self, code: str, limit: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.limit = limit


@dataclass(frozen=True)
class Format:
    kind: str  # "csv" or "xlsx"
    encoding: str | None = None
    delimiter: str | None = None


@dataclass(frozen=True)
class Table:
    """The open sheet of a file. ``rows``: every row with its number (from 1), trailing empty
    cells removed."""

    rows: Iterator[tuple[int, list]]
    sheets: list[str] = field(default_factory=list)  # empty for CSV
    sheet: str | None = None


def inspect(path: Path) -> Format:
    """What the file is; raises for what cannot be a table or is beyond a size limit."""
    try:
        size = path.stat().st_size
        if size > MAX_BYTES:
            raise FileError("file_too_large", MAX_BYTES)
        with path.open("rb") as stream:
            head = stream.read(8)
        if head.startswith(ZIP_SIGNATURES):
            _check_workbook(path)
            return Format("xlsx")
        if head.startswith(SIGNATURES):
            raise FileError("unsupported_file")
        encoding = _encoding(path)
        return Format("csv", encoding, _delimiter(path, encoding))
    except FileError:
        raise
    except FileNotFoundError:
        raise
    except Exception as error:
        raise FileError("unreadable_file") from error


def _check_workbook(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        parts = archive.infolist()
        names = {part.filename for part in parts}
        if WORKBOOK not in names or CONTENT_TYPES not in names:
            raise FileError("unsupported_file")
        # The declared sizes are binding: zipfile reads no more than them.
        if sum(part.file_size for part in parts) > MAX_UNPACKED:
            raise FileError("unpacked_too_large", MAX_UNPACKED)
        types = archive.getinfo(CONTENT_TYPES)
        if types.file_size > MAX_IN_MEMORY:
            raise FileError("unpacked_too_large", MAX_IN_MEMORY)
        worksheets = {
            element.get("PartName", "").lstrip("/")
            for element in fromstring(archive.read(types))
            if element.get("ContentType") == WORKSHEET_TYPE
        } - {"xl/styles.xml", "xl/sharedStrings.xml"}
        held = sum(
            part.file_size
            for part in parts
            if part.filename.lower().endswith((".xml", ".rels")) and part.filename not in worksheets
        )
        if held > MAX_IN_MEMORY:
            raise FileError("unpacked_too_large", MAX_IN_MEMORY)


def _encoding(path: Path) -> str:
    """UTF-8 with or without BOM, UTF-16 with BOM, else Windows-1252; decided on the whole
    file. Text with NUL characters is no text."""
    with path.open("rb") as stream:
        start = stream.read(4)
    if start.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        if not _decodes(path, "utf-16"):
            raise FileError("unreadable_file")
        return "utf-16"
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK):
            if b"\x00" in chunk:
                raise FileError("unsupported_file")
    return "utf-8-sig" if _decodes(path, "utf-8-sig") else "cp1252"


def _decodes(path: Path, encoding: str) -> bool:
    decoder = codecs.getincrementaldecoder(encoding)()
    try:
        with path.open("rb") as stream:
            while True:
                chunk = stream.read(CHUNK)
                if "\x00" in decoder.decode(chunk, final=not chunk):
                    raise FileError("unsupported_file")
                if not chunk:
                    return True
    except UnicodeError:
        return False


def _text_file(path: Path, encoding: str):
    return path.open("r", encoding=encoding, errors="replace", newline="")


def _delimiter(path: Path, encoding: str) -> str:
    """The separator that gives the most rows of the first ones the same number of columns;
    none if no separator splits at least half of them."""
    best, chosen = (0, 0), NO_DELIMITER
    for delimiter in DELIMITERS:
        with _text_file(path, encoding) as stream:
            rows = [
                row
                for row in islice(csv.reader(stream, delimiter=delimiter), SAMPLE_ROWS)
                if any(cell.strip() for cell in row)
            ]
        widths: dict[int, int] = {}
        for row in rows:
            if len(row) > 1:
                widths[len(row)] = widths.get(len(row), 0) + 1
        if not widths:
            continue
        width, count = max(widths.items(), key=lambda item: (item[1], item[0]))
        if count * 2 >= len(rows) and (count, width) > best:
            best, chosen = (count, width), delimiter
    return chosen


def empty(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _limited(rows: Iterator[list | tuple], heading_row: int) -> Iterator[tuple[int, list]]:
    count = 0
    for number, row in enumerate(rows, start=1):
        cells = list(row)
        while cells and empty(cells[-1]):
            del cells[-1]
        if len(cells) > MAX_COLUMNS:
            raise FileError("too_many_columns", MAX_COLUMNS)
        if cells and number > heading_row:
            count += 1
            if count > MAX_ROWS:
                raise FileError("too_many_rows", MAX_ROWS)
        yield number, cells


@contextmanager
def open_table(path: Path, sheet: str | None = None, heading_row: int = 0) -> Iterator[Table]:
    """The rows of the chosen sheet, else of the first one; ``heading_row``: rows up to it do
    not count towards the limit. Whatever goes wrong while reading becomes a ``FileError``."""
    found = inspect(path)
    opened = None
    stream = None
    try:
        if found.kind == "csv":
            opened = _text_file(path, found.encoding)
            reader = csv.reader(opened, delimiter=found.delimiter)
            yield Table(rows=_limited(reader, heading_row))
        else:
            # Formulas are not calculated: their last results are read. A stream, because
            # openpyxl judges a path by its extension.
            stream = path.open("rb")
            opened = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
            sheets = [worksheet.title for worksheet in opened.worksheets]
            if not sheets:
                raise FileError("unreadable_file")
            if sheet is not None and sheet not in sheets:
                raise FileError("unknown_sheet")
            worksheet = opened[sheet or sheets[0]]
            worksheet.reset_dimensions()  # the declared size is not trusted
            rows = worksheet.iter_rows(min_row=1, max_row=MAX_ROW_NUMBER, values_only=True)
            yield Table(sheets=sheets, sheet=worksheet.title, rows=_limited(rows, heading_row))
    except (FileError, FileNotFoundError, GeneratorExit):
        raise
    except Exception as error:
        raise FileError("unreadable_file") from error
    finally:
        if opened is not None:
            opened.close()
        if stream is not None:
            stream.close()


def display(value: object) -> str:
    """A cell as text."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        if value.time() == time():
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date | time):
        return value.isoformat()
    if isinstance(value, timedelta):
        seconds = int(value.total_seconds())
        return f"{seconds // 3600}:{seconds % 3600 // 60:02}:{seconds % 60:02}"
    return str(value)
