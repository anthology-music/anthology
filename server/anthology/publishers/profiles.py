"""Publisher profiles (spec: publishers, Publisher profiles, Reading profiles from an address,
Profile updates): parsing a profile document, reading one from an address and comparing a newer
version with a publisher.

Errors carry only codes of our own and the names of known fields, never anything of the document:
with an address, the document is an answer the admin may not be meant to see. Addresses may
contain an access token: they are not logged.
"""

import asyncio
import hashlib
import json
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from anthology.publishers import values
from anthology.publishers.adapters.base import ConfigError, PublisherAdapter, missing_code
from anthology.publishers.adapters.loading import ADAPTER_NAME
from anthology.publishers.errors import Failed, NotMetadata, PublisherError, Refused, TooLarge
from anthology.publishers.network import Network, host_of, parse_url, port_of

FORMAT = 1
MAX_DOCUMENT = 65_536
# Code hosting sites send raw files as text.
ACCEPTED = ("application/json", "text/plain")
MAX_REDIRECTS = 3
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
TOTAL_TIMEOUT = 20.0
# The one choice for the adapter type and its options, and the prefix of a single option.
ADAPTER = "adapter"
OPTION = "adapter_config."


class ProfileError(Exception):
    """``code``, and what belongs to it (``field``, ``reason``, ``version``, ...)."""

    def __init__(self, code: str, **data: str | int) -> None:
        super().__init__(code)
        self.code = code
        self.data = data


class Profile(BaseModel):
    """The document, with the limits of ``PublisherIn``."""

    model_config = ConfigDict(extra="forbid", strict=True)

    format: int
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    version: int = Field(ge=1, le=2**31 - 1)
    name: str = Field(min_length=1, max_length=255)
    country: str | None = Field(default=None, max_length=64)
    website: str = Field(min_length=1, max_length=2048)
    adapter_type: str = Field(pattern=ADAPTER_NAME)
    adapter_config: dict[str, Any] = Field(default_factory=dict)
    rate_limit_per_min: int = Field(default=6, ge=1, le=60)


# --- the document ----------------------------------------------------------------------------


def _no_constant(_text: str) -> None:
    raise ValueError("not JSON")


def _check_text(value: Any) -> None:
    """Refuse characters that cannot be stored (NUL, lone surrogates)."""
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("NUL")
        value.encode()
    elif isinstance(value, dict):
        for key, item in value.items():
            _check_text(key)
            _check_text(item)
    elif isinstance(value, list):
        for item in value:
            _check_text(item)


def parse(document: str) -> Profile:
    try:
        if len(document.encode()) > MAX_DOCUMENT:
            raise ProfileError("too_large")
        data = json.loads(document.removeprefix("\ufeff"), parse_constant=_no_constant)
        _check_text(data)
    except (ValueError, RecursionError) as error:
        raise ProfileError("not_a_profile") from error
    if not isinstance(data, dict) or "format" not in data:
        raise ProfileError("not_a_profile")
    if type(data["format"]) is not int or data["format"] != FORMAT:
        raise ProfileError("unsupported_format")
    try:
        return Profile.model_validate(data)
    except ValidationError as error:
        raise _invalid(error) from None  # the cause would contain the input


def _invalid(error: ValidationError) -> ProfileError:
    first = error.errors()[0]
    reason = {
        "missing": "required",
        "extra_forbidden": "unknown_field",
        "string_too_short": "required",
        "string_too_long": "too_long",
        "greater_than_equal": "out_of_range",
        "less_than_equal": "out_of_range",
    }.get(first["type"], "invalid")
    name = first["loc"][0] if first["loc"] else None
    if name in Profile.model_fields:
        return ProfileError("invalid_profile", field=str(name), reason=reason)
    return ProfileError("invalid_profile", reason=reason)  # an unknown key is input


def normalise(profile: Profile, adapters: dict[str, PublisherAdapter]) -> dict[str, Any]:
    """The profile's values as the server would store them for a publisher."""
    adapter = adapters.get(profile.adapter_type)
    if adapter is None:
        code = missing_code(adapters, profile.adapter_type, "adapter_missing")
        raise ProfileError(code, adapter_type=profile.adapter_type)
    try:
        website = values.stored_website(profile.website)
        config = {k: v for k, v in profile.adapter_config.items() if v not in ("", None)}
        return {
            "name": values.stored_name(profile.name),
            "country": values.stored_country(profile.country),
            "website": website,
            "adapter_type": profile.adapter_type,
            "adapter_config": values.validated_config(
                adapters, profile.adapter_type, config, website
            ),
            "rate_limit_per_min": profile.rate_limit_per_min,
        }
    except ConfigError as error:
        field, reason = values.known_error(error, adapter)
        raise ProfileError("invalid_profile", field=field, reason=reason) from None


# --- reading from an address -----------------------------------------------------------------


def address(value: str) -> httpx.URL:
    try:
        return parse_url(value)
    except Refused as error:
        raise ProfileError("invalid_url") from error


async def fetch(network: Network, url: str) -> str:
    """The document at an address an admin entered. https to public hosts; for the entered host
    the operator's allowed hosts apply, and only there, also after redirects."""
    current = address(url)
    entered = host_of(current)
    try:
        async with asyncio.timeout(TOTAL_TIMEOUT):
            for _ in range(MAX_REDIRECTS + 1):
                same = host_of(current) == entered
                if current.scheme == "http" and not (
                    same and network.private_hosts.contains(entered, port_of(current))
                ):
                    raise ProfileError("https_required")
                answer = await network.get(
                    current, accept=ACCEPTED, max_bytes=MAX_DOCUMENT, allow_listed=same
                )
                if answer.status in REDIRECT_STATUSES:
                    current = _redirect(current, answer.headers.get("location"))
                    continue
                if answer.status != 200:
                    raise ProfileError("http_error", status=answer.status)
                try:
                    return answer.body.decode("utf-8-sig")
                except UnicodeDecodeError:
                    raise ProfileError("not_a_profile") from None
            raise ProfileError("too_many_redirects")
    except TimeoutError as error:
        raise ProfileError("unreachable") from error
    except PublisherError as error:
        raise _request_error(error, entered) from error


def _redirect(url: httpx.URL, location: str | None) -> httpx.URL:
    if not location:
        raise ProfileError("invalid_url")
    try:
        return address(str(url.join(location)))
    except (httpx.InvalidURL, ValueError) as error:
        raise ProfileError("invalid_url") from error


def _request_error(error: PublisherError, entered: str) -> ProfileError:
    if isinstance(error, NotMetadata):
        return ProfileError("not_a_profile")
    if isinstance(error, TooLarge):
        return ProfileError("too_large")
    if isinstance(error, Failed):
        return ProfileError("unreachable")
    if error.code == "refused_address" and error.detail:
        # Only the entered host is named: a redirect's target is part of the answer.
        if host_of(httpx.URL(f"http://{error.detail}")) == entered:
            return ProfileError(error.code, host=error.detail)
    return ProfileError(error.code)


# --- comparing a newer version ---------------------------------------------------------------


@dataclass(frozen=True)
class Change:
    """One value a newer version changes. A conflict was also changed locally."""

    field: str
    current: Any
    new: Any
    conflict: bool


def _change(field: str, base: Any, current: Any, new: Any) -> Change | None:
    if current == new or base == new:
        return None
    return Change(field, current, new, conflict=current != base)


def compare(base: dict, current: dict, new: dict) -> list[Change]:
    """What a newer version (``new``) changes, given the values of the imported version
    (``base``) and of the publisher (``current``). A missing option is a value like any other.
    With another adapter type, type and options are one choice."""
    three = (base, current, new)
    changes = [
        _change(name, *(item[name] for item in three)) for name in ("name", "country", "website")
    ]
    if len({item["adapter_type"] for item in three}) > 1:
        changes.append(
            _change(
                ADAPTER,
                *({key: item[key] for key in ("adapter_type", "adapter_config")} for item in three),
            )
        )
    else:
        options = [item["adapter_config"] for item in three]
        changes += [
            _change(OPTION + name, *(option.get(name) for option in options))
            for name in sorted({name for option in options for name in option})
        ]
    changes.append(_change("rate_limit_per_min", *(item["rate_limit_per_min"] for item in three)))
    return [change for change in changes if change is not None]


def patch(current: dict, new: dict, take: list[str]) -> dict[str, Any]:
    """The fields of the publisher that change when the values in ``take`` are taken."""
    result: dict[str, Any] = {}
    for name in take:
        if name == ADAPTER:
            result |= {key: new[key] for key in ("adapter_type", "adapter_config")}
        elif name.startswith(OPTION):
            config = result.setdefault("adapter_config", dict(current["adapter_config"]))
            option = name.removeprefix(OPTION)
            if option in new["adapter_config"]:
                config[option] = new["adapter_config"][option]
            else:
                config.pop(option, None)
        else:
            result[name] = new[name]
    return result


def token(base: dict, current: dict, document: str) -> str:
    """Identifies what an admin compared, so that nothing is applied to anything else."""
    text = json.dumps([base, current, document], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def reference(profile_id: str, version: int) -> str:
    return f"{profile_id}@{version}"


# Refusals about the state of the publisher; all others are about the document or the address.
CONFLICTS = ("no_profile", "no_address", "other_profile", "not_newer", "changed")
