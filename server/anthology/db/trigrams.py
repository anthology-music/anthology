"""Trigram similarity as PostgreSQL's pg_trgm computes it, registered as the SQL function
``similarity`` on SQLite so that queries using it run on both engines."""


def trigrams(text: str) -> set[str]:
    """Trigrams of each word of ``text``, padded like pg_trgm (two spaces before, one
    after)."""
    found: set[str] = set()
    for word in text.split():
        padded = f"  {word} "
        found.update(padded[index : index + 3] for index in range(len(padded) - 2))
    return found


def similarity(left: str | None, right: str | None) -> float:
    """Shared trigrams over all trigrams of two texts (0 to 1)."""
    a, b = trigrams(left or ""), trigrams(right or "")
    return len(a & b) / len(a | b) if a and b else 0.0
