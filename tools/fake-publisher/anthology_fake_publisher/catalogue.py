"""The invented catalogue of the fake publisher."""

from dataclasses import dataclass


def ismn(number: int) -> str:
    """A 13-digit ISMN (979-0-…) with its check digit."""
    body = f"9790{number:08d}"
    total = sum(int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(body))
    return f"{body}{(10 - total % 10) % 10}"


@dataclass(frozen=True)
class Piece:
    id: int
    title: str
    composer: str
    arranger: str
    original: str
    instrumentation: str
    grade: str
    duration: str  # ISO 8601
    seconds: int
    order_number: str

    @property
    def ismn(self) -> str:
        return ismn(self.id)

    @property
    def iswc(self) -> str:
        return f"T-000.000.{self.id:03d}-0"


PIECES = [
    Piece(
        1,
        "Harbor Lights",
        "Ada Example",
        "Ben Sample",
        "Lanterns at Sea",
        "Concert Band",
        "3",
        "PT4M30S",
        270,
        "FP-001",
    ),
    Piece(
        2,
        "Harbor Lights Medley",
        "Ada Example",
        "Cleo Testcase",
        "Harbor Songs",
        "Brass Band",
        "4",
        "PT7M",
        420,
        "FP-002",
    ),
    Piece(
        3,
        "Harbor Lights March",
        "Dev Placeholder",
        "Ben Sample",
        "Quay March",
        "Concert Band",
        "2",
        "PT3M5S",
        185,
        "FP-003",
    ),
    Piece(
        4,
        "Harbor Lights Suite",
        "Dev Placeholder",
        "Cleo Testcase",
        "Tide Suite",
        "Fanfare Band",
        "5",
        "PT9M",
        540,
        "FP-004",
    ),
]


def search(query: str) -> list[Piece]:
    """Pieces whose title contains the query, or the other way round (an added person)."""
    wanted = query.casefold().strip()
    if not wanted:
        return []
    return [p for p in PIECES if wanted in p.title.casefold() or p.title.casefold() in wanted]


def piece(piece_id: int) -> Piece | None:
    return next((p for p in PIECES if p.id == piece_id), None)
