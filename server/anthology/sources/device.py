"""What a service answers about a device login, reduced to the documented fields (spec:
sources, Device login)."""

from typing import Any
from urllib.parse import urlsplit

from anthology.sources.client import parse_time
from anthology.sources.schemas import DeviceLoginOut


def _https(value: Any) -> str | None:
    """The address if it is safe to show as a link: ``https`` with a host."""
    text = str(value or "")
    try:
        parts = urlsplit(text)
        safe = parts.scheme == "https" and bool(parts.hostname) and len(text) <= 2048
    except ValueError:
        return None
    return text if safe else None


def read_answer(answer: dict[str, Any]) -> DeviceLoginOut:
    """Only the documented fields of the service's answer; anything unusable is ``failed``."""
    message = str(answer["message"])[:500] if answer.get("message") else None
    state = answer.get("state")
    if state in ("none", "done", "expired", "denied"):
        return DeviceLoginOut(state=state, message=message)
    url = _https(answer.get("verification_url"))
    if state != "pending" or url is None:
        return DeviceLoginOut(state="failed", message=message)
    interval = answer.get("interval")
    return DeviceLoginOut(
        state="pending",
        verification_url=url,
        user_code=str(answer["user_code"])[:64] if answer.get("user_code") else None,
        expires_at=parse_time(answer.get("expires_at")),
        interval=min(max(int(interval), 1), 60) if isinstance(interval, int | float) else 5,
        message=message,
    )
