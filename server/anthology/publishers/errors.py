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


class PublisherGone(Exception):
    """The publisher was deleted while it was queried."""
