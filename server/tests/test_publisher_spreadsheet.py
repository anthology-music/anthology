"""Reading catalogue files and turning their rows into products (spec: publishers, Catalogue
import; change publisher-catalogue-import 1.1 and 1.2)."""

import io
import zipfile
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from anthology.publishers import columns, spreadsheet
from anthology.publishers.spreadsheet import FileError
from tests.catalogue_helpers import xlsx_file

PARTS = xlsx_file(("Notes", [["Titel"], ["Harbor Lights"]]))


def write(folder: Path, content: bytes, name: str = "upload") -> Path:
    path = folder / name
    path.write_bytes(content)
    return path


def read(path: Path, sheet: str | None = None) -> list[list]:
    with spreadsheet.open_table(path, sheet) as table:
        return [cells for _number, cells in table.rows]


def refused(path: Path) -> str:
    with pytest.raises(FileError) as error:
        read(path)
    return error.value.code


def repacked(source: bytes, **parts: bytes | str) -> bytes:
    """The workbook with parts replaced or added (``__`` in a name stands for ``/``)."""
    changed = {name.replace("__", "/").replace("_dot_", "."): v for name, v in parts.items()}
    result = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(source)) as old:
        with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as new:
            for name in old.namelist():
                if name not in changed:
                    new.writestr(name, old.read(name))
            for name, content in changed.items():
                new.writestr(name, content)
    return result.getvalue()


# --- reading ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        "Titel;Komponist\r\nMärchen;Dvořák\r\n".encode(),
        "Titel;Komponist\r\nMärchen;Dvořák\r\n".encode("utf-8-sig"),
        "Titel\tKomponist\r\nMärchen\tDvořák\r\n".encode("utf-16"),
        "Titel,Komponist\nMärchen,Dvořák\n".encode(),
    ],
    ids=["utf-8", "bom", "utf-16", "comma"],
)
def test_csv_in_several_encodings_and_separators(tmp_path: Path, content: bytes) -> None:
    assert read(write(tmp_path, content)) == [["Titel", "Komponist"], ["Märchen", "Dvořák"]]


def test_windows_1252_with_undefined_bytes(tmp_path: Path) -> None:
    content = "Titel;Grad\r\nM\xe4rchen \x96 Suite;3\r\n".encode("latin-1") + b"Odd \x81;2\r\n"
    assert read(write(tmp_path, content)) == [
        ["Titel", "Grad"],
        ["Märchen \u2013 Suite", "3"],
        ["Odd �", "2"],
    ]


def test_a_list_of_titles_with_commas_is_one_column(tmp_path: Path) -> None:
    content = b"Titel\r\nHello, Dolly\r\nHarbor Lights\r\nMarch\r\n"
    assert read(write(tmp_path, content)) == [
        ["Titel"],
        ["Hello, Dolly"],
        ["Harbor Lights"],
        ["March"],
    ]


def test_quoted_cells_and_lines_of_address(tmp_path: Path) -> None:
    content = b'Band Example\r\nStreet 1\r\nTitel;Arrangeur\r\n"A; B";"de Haan, Jacob"\r\n'
    assert read(write(tmp_path, content)) == [
        ["Band Example"],
        ["Street 1"],
        ["Titel", "Arrangeur"],
        ["A; B", "de Haan, Jacob"],
    ]


def test_sheets_of_a_workbook(tmp_path: Path) -> None:
    content = xlsx_file(("First", [["a"]]), ("Second", [["b", 2.0, None]]))
    path = write(tmp_path, content, "no-extension")

    with spreadsheet.open_table(path) as table:
        assert (table.sheets, table.sheet) == (["First", "Second"], "First")
    assert read(path, "Second") == [["b", 2]]
    with pytest.raises(FileError) as error:
        read(path, "Third")
    assert error.value.code == "unknown_sheet"


def test_a_wrong_declared_size_is_not_trusted(tmp_path: Path) -> None:
    content = xlsx_file(("Notes", [["Titel", "Grad"], ["Harbor Lights", "3"]]))
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
    assert '<dimension ref="A1:B2"' in sheet
    lie = sheet.replace('<dimension ref="A1:B2"', '<dimension ref="A1:A1"')
    changed = repacked(content, xl__worksheets__sheet1_dot_xml=lie)

    assert read(write(tmp_path, changed)) == [["Titel", "Grad"], ["Harbor Lights", "3"]]


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"%PDF-1.7\n...", "unsupported_file"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(100), "unsupported_file"),
        (b"Titel\x00;Grad\r\n", "unsupported_file"),
        ("Titel\x00".encode("utf-16"), "unsupported_file"),
        (PARTS[: len(PARTS) // 2], "unreadable_file"),
    ],
    ids=["pdf", "xls or encrypted", "nul", "nul in utf-16", "truncated"],
)
def test_files_that_are_refused(tmp_path: Path, content: bytes, code: str) -> None:
    assert refused(write(tmp_path, content)) == code


def test_a_zip_without_a_workbook(tmp_path: Path) -> None:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("content.xml", "<document/>")
    assert refused(write(tmp_path, stream.getvalue())) == "unsupported_file"


def test_an_archive_bomb(tmp_path: Path) -> None:
    bomb = repacked(PARTS, xl__media__big_dot_bin=bytes(spreadsheet.MAX_UNPACKED + 1))
    assert len(bomb) < spreadsheet.MAX_BYTES
    assert refused(write(tmp_path, bomb)) == "unpacked_too_large"


@pytest.mark.parametrize("part", ["xl__sharedStrings_dot_xml", "xl__styles_dot_xml"])
def test_parts_held_in_memory_have_a_smaller_limit(tmp_path: Path, part: str) -> None:
    changed = repacked(PARTS, **{part: b" " * (spreadsheet.MAX_IN_MEMORY + 1)})
    assert refused(write(tmp_path, changed)) == "unpacked_too_large"


def test_entities_are_not_expanded(tmp_path: Path) -> None:
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">'
        '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetData><row r="1"><c t="inlineStr"><is><t>&b;</t></is></c></row></sheetData>'
        "</worksheet>"
    )
    changed = repacked(PARTS, xl__worksheets__sheet1_dot_xml=bomb)
    assert refused(write(tmp_path, changed)) == "unreadable_file"


def test_limits_of_size_rows_and_columns(tmp_path: Path, monkeypatch) -> None:
    path = write(tmp_path, b"Titel\r\none\r\n\r\ntwo\r\n")
    monkeypatch.setattr(spreadsheet, "MAX_ROWS", 2)
    with spreadsheet.open_table(path, heading_row=1) as table:
        assert len(list(table.rows)) == 4  # empty rows and the heading do not count
    monkeypatch.setattr(spreadsheet, "MAX_ROWS", 1)
    with pytest.raises(FileError) as error, spreadsheet.open_table(path, heading_row=1) as table:
        list(table.rows)
    assert (error.value.code, error.value.limit) == ("too_many_rows", 1)

    wide = write(tmp_path, xlsx_file(("Wide", [["x"] * (spreadsheet.MAX_COLUMNS + 1)])), "wide")
    assert refused(wide) == "too_many_columns"

    monkeypatch.setattr(spreadsheet, "MAX_BYTES", 5)
    assert refused(path) == "file_too_large"


# --- columns ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "header",
    [
        ["Titel", "Komponist", "Arrangeur", "Bestell-Nr.", "Besetzung", "Schwierigkeit", "Dauer"],
        ["Title", "Composer", "Arranged by", "Order no.", "Instrumentation", "Grade", "Duration"],
    ],
    ids=["german", "english"],
)
def test_headings_are_recognised(header: list[str]) -> None:
    rows = [["Music House"], ["Main Street 1"], header, ["Harbor Lights"]]

    assert columns.suggest(rows) == (
        3,
        {
            "title": 0,
            "composers": 1,
            "arrangers": 2,
            "order_number": 3,
            "instrumentation": 4,
            "grade": 5,
            "duration_sec": 6,
        },
    )


def test_no_row_that_looks_like_headings() -> None:
    assert columns.suggest([["Harbor Lights", "3"]]) == (None, {})


def test_repeated_and_empty_headings_are_remembered() -> None:
    header = ["Titel", "Ref", "", "Ref"]
    stored = columns.to_stored(header, {"title": 0, "order_number": 3, "grade": 2})
    assert stored == {"title": ["titel", 0], "order_number": ["ref", 1], "grade": ["", 2]}

    assert columns.from_stored(["Titel", "Ref", "", "Ref"], stored) == {
        "title": 0,
        "order_number": 3,
        "grade": 2,
    }
    # Moved columns are found again; a missing heading gives nothing.
    assert columns.from_stored(["Ref", "Titel", "", "Ref"], stored)["order_number"] == 3
    assert columns.from_stored(["Titel", "Ref", ""], stored) is None
    assert columns.from_stored(["Titel", "Ref", "Grad", "Ref"], stored) is None


def test_the_remembered_assignment_wins_over_the_names() -> None:
    stored = {"title": ["werk nr", 0], "order_number": ["titel", 0]}
    rows = [["Werk-Nr.", "Titel"]]
    assert columns.suggest(rows, stored=stored) == (1, {"title": 0, "order_number": 1})
    assert columns.suggest([["Titel"]], stored=stored) == (1, {"title": 0})


ASSIGNED = {name: index for index, name in enumerate(columns.FIELDS)}


def cells(**values) -> list:
    return [values.get(name) for name in columns.FIELDS]


def test_a_row_becomes_a_product() -> None:
    hit = columns.convert(
        cells(
            title="  Harbor\x00 Lights ",
            composers="de Haan, Jacob; Ada Example",
            arrangers="Ben Sample / Carl Other\nDora Third & Ben Sample",
            order_number=4711.0,
            ismn="M-001-14080-5",
            grade=3.0,
            link="https://example.org/p/1",
        ),
        ASSIGNED,
    )

    assert hit.title == "Harbor Lights"
    assert hit.composers == ["de Haan, Jacob", "Ada Example"]
    assert hit.arrangers == ["Ben Sample", "Carl Other", "Dora Third"]
    assert (hit.order_number, hit.grade) == ("4711", "3")
    assert hit.ismn == "9790001140805"
    assert hit.link == "https://example.org/p/1"
    assert hit.excerpts["order_number"] == "4711"
    assert hit.complete and len(hit.key) == 64
    assert columns.convert(cells(composers="Ada Example"), ASSIGNED) is None


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("4:30", 270),
        ("05:30:00", 330),
        ("75:30:00", 75 * 60 + 30),
        ("1:02:03", 3723),
        (time(5, 30), 330),
        (time(0, 5, 30), 330),
        (time(1, 2, 3), 3723),
        (timedelta(hours=75, minutes=30), 75 * 60 + 30),
        (datetime(1900, 1, 3, 3, 30), 75 * 60 + 30),
        (datetime(2026, 3, 2), None),
        ("12'30\"", 750),
        ("unknown", None),
    ],
)
def test_durations(value: object, seconds: int | None) -> None:
    hit = columns.convert(cells(title="X", duration_sec=value), ASSIGNED)
    assert hit.duration_sec == seconds


def test_durations_as_excel_stores_them(tmp_path: Path) -> None:
    rows = [["x", time(5, 30)], ["x", timedelta(hours=75, minutes=30)], ["x", time(0, 4, 5)]]
    path = write(tmp_path, xlsx_file(("Times", rows)))

    found = [columns.convert(r, {"title": 0, "duration_sec": 1}) for r in read(path)]
    assert [hit.duration_sec for hit in found] == [330, 75 * 60 + 30, 245]


def test_a_grade_that_excel_turned_into_a_date_is_dropped() -> None:
    hit = columns.convert(
        cells(title="X", grade=datetime(2026, 3, 2), order_number=date(2026, 1, 2)), ASSIGNED
    )
    assert (hit.grade, hit.order_number) == (None, None)
    assert hit.excerpts == {"title": "X"}


def test_what_a_product_is_recognised_by() -> None:
    def key(**values) -> str:
        return columns.convert(cells(**values), ASSIGNED).key

    base = key(title="Harbor Lights", order_number="EX 1", arrangers="Ben Sample")
    assert base == key(title=" HARBOR  lights", order_number="ex 1", arrangers="ben sample")
    assert base != key(title="Harbor Lights", order_number="EX 1", arrangers="Carl Other")
    assert key(title="Свет") != key(title="Мост")
