"""Why a request to a publisher gave no page (spec: publishers, Fair use, Protection of the
internal network). ``code`` is shown to admins; ``detail`` is a host or an HTTP status, never
an address with a path or query."""


class PublisherError(Exception):
    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


class RobotsDisallowed(PublisherError):
    """``code``: ``robots_disallowed`` or ``robots_unreadable``."""


class Refused(PublisherError):
    """``code``: ``other_origin``, ``invalid_url``, ``refused_address``, ``compressed``,
    ``not_queried`` (a publisher with a catalogue file) or ``no_catalogue`` (one without)."""


class NotMetadata(PublisherError):
    def __init__(self) -> None:
        super().__init__("not_metadata")


class TooLarge(PublisherError):
    def __init__(self) -> None:
        super().__init__("too_large")


class Failed(PublisherError):
    """``code``: ``http_error``, ``unreachable`` or ``too_many_redirects``."""


class Overloaded(PublisherError):
    """The publisher answered "too many requests" and asked for a pause."""

    def __init__(self, seconds: float) -> None:
        super().__init__("overloaded")
        self.seconds = seconds


class Wait(Exception):
    """The next request slot is not free yet; ``asked``: the pause is longer than the rate
    limit's interval, because the publisher asked for it."""

    def __init__(self, seconds: float, asked: bool) -> None:
        super().__init__(f"wait {seconds:.1f} s")
        self.seconds = seconds
        self.asked = asked


class ModelFailed(PublisherError):
    """The language model cannot be used: ``code`` is ``model_unavailable``, ``model_rejected``
    or ``model_context``; or ``mining_unreadable``, the publisher's reservation file."""


class ModelLimit(PublisherError):
    """The requests of the day are used up."""

    def __init__(self) -> None:
        super().__init__("model_limit")


class PageNotRead(PublisherError):
    """This page gave nothing to read: ``mining_reserved`` (spec: publishers, Pages reserved
    from text and data mining) or ``model_unusable``."""


class Outdated(Exception):
    """What the running search started with no longer holds, so nothing more is sent to the
    language model: ``reason`` is ``deleted``, ``deactivated``, ``changed`` or
    ``model_changed``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PublisherGone(Exception):
    """The publisher was deleted while it was queried."""
