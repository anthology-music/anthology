"""What the fake model "reads": lines of the form ``Label: value`` and link markers. No model,
no guessing: the same text always gives the same answer."""

import re

LINK = re.compile(r"\[(\d+)\] ([^\[\n]+)")
LABELS = {
    "title": ("title", "titel"),
    "composers": ("composer", "komponist", "music", "musik"),
    "arrangers": ("arranger", "arr", "arr.", "bearbeitung", "arrangement"),
    "original_title": ("original", "original title", "originaltitel"),
    "instrumentation": ("instrumentation", "besetzung"),
    "grade": ("grade", "difficulty", "schwierigkeit", "schwierigkeitsgrad"),
    "duration": ("duration", "dauer"),
    "order_number": ("order number", "order no.", "art. no.", "bestellnummer", "sku"),
    "ismn": ("ismn",),
    "iswc": ("iswc",),
}
SINGLE = tuple(name for name in LABELS if name not in ("composers", "arrangers"))


def _labelled(lines: list[str]) -> dict[str, list[tuple[str, str]]]:
    """Field -> (value, line) of every line with a known label."""
    found: dict[str, list[tuple[str, str]]] = {}
    for line in lines:
        label, colon, value = line.partition(":")
        if not colon or not value.strip():
            continue
        for name, labels in LABELS.items():
            if label.strip().casefold() in labels:
                found.setdefault(name, []).append((value.strip(), line))
    return found


def product(text: str) -> dict:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    found = _labelled(lines)
    # Without a labelled value the page is no product page.
    if found and "title" not in found:
        first = next((line for line in lines if ":" not in line and not LINK.search(line)), None)
        if first:
            found["title"] = [(first, first)]
    answer: dict = {}
    for name in SINGLE:
        value, evidence = found.get(name, [("", "")])[0]
        answer[name] = {"value": value, "evidence": evidence}
    for name in ("composers", "arrangers"):
        answer[name] = [{"value": v, "evidence": line} for v, line in found.get(name, [])]
    return answer


def results(text: str) -> list[dict]:
    return [
        {"title": title.strip(), "evidence": title.strip(), "link": int(number)}
        for number, title in LINK.findall(text)
    ]
