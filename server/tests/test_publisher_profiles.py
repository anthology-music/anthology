"""Publisher profiles: the document, reading it from an address and comparing versions (spec:
publishers; change publisher-profiles 1.2, 1.3 and 1.5)."""

import asyncio
import json

import httpx
import pytest

from anthology.publishers import profiles
from anthology.publishers.adapters.html_selectors import HtmlSelectorsAdapter
from anthology.publishers.adapters.structured_data import StructuredDataAdapter
from anthology.publishers.network import Network, PrivateHosts
from tests.publisher_helpers import Resolver

ADAPTERS = {
    "structured_data": StructuredDataAdapter(),
    "html_selectors": HtmlSelectorsAdapter(),
}
PUBLIC = "93.184.216.34"
PROFILE = {
    "format": 1,
    "id": "example-music",
    "version": 3,
    "name": "Example Music",
    "country": "CH",
    "website": "https://example.com/",
    "adapter_type": "html_selectors",
    "adapter_config": {
        "search_url": "https://example.com/search?q={query}",
        "item": ".product",
        "title": "h2",
    },
    "rate_limit_per_min": 6,
}


def document(**values) -> str:
    merged = PROFILE | values
    return json.dumps({k: v for k, v in merged.items() if v is not ...})


def refusal(call) -> tuple[str, dict]:
    with pytest.raises(profiles.ProfileError) as refused:
        call()
    return refused.value.code, refused.value.data


# --- the document ----------------------------------------------------------------------------


def test_a_profile_is_read_and_stored_as_the_server_would() -> None:
    profile = profiles.parse(
        "\ufeff"
        + document(
            name="  Example   Music ",
            country=" CH ",
            adapter_config=PROFILE["adapter_config"] | {"item": " .product ", "grade": ""},
            rate_limit_per_min=...,
        )
    )

    values = profiles.normalise(profile, ADAPTERS)

    assert (profile.id, profile.version) == ("example-music", 3)
    assert values == {
        "name": "Example Music",
        "country": "CH",
        "website": "https://example.com/",
        "adapter_type": "html_selectors",
        "adapter_config": PROFILE["adapter_config"],
        "rate_limit_per_min": 6,
    }


@pytest.mark.parametrize(
    ("text", "code", "data"),
    [
        ("<html></html>", "not_a_profile", {}),
        ("[1]", "not_a_profile", {}),
        ('{"name": "x"}', "not_a_profile", {}),
        ('{"format": 1, "name": NaN}', "not_a_profile", {}),
        ("[" * 60_000, "not_a_profile", {}),
        (document(name="a\x00b"), "not_a_profile", {}),
        (document(name="\ud800"), "not_a_profile", {}),
        (document(format=2), "unsupported_format", {}),
        (document(format="1"), "unsupported_format", {}),
        (document(format=True), "unsupported_format", {}),
        (document(name="x" * 70_000), "too_large", {}),
        (document(id=...), "invalid_profile", {"field": "id", "reason": "required"}),
        (document(id="No Id"), "invalid_profile", {"field": "id", "reason": "invalid"}),
        (document(version=0), "invalid_profile", {"field": "version", "reason": "out_of_range"}),
        (
            document(version=2**31),
            "invalid_profile",
            {"field": "version", "reason": "out_of_range"},
        ),
        (document(version="3"), "invalid_profile", {"field": "version", "reason": "invalid"}),
        (document(name="x" * 256), "invalid_profile", {"field": "name", "reason": "too_long"}),
        (
            document(rate_limit_per_min=61),
            "invalid_profile",
            {"field": "rate_limit_per_min", "reason": "out_of_range"},
        ),
        (document(secret_key="x"), "invalid_profile", {"reason": "unknown_field"}),
    ],
)
def test_an_invalid_document_is_refused(text: str, code: str, data: dict) -> None:
    assert refusal(lambda: profiles.parse(text)) == (code, data)


@pytest.mark.parametrize(
    ("values", "data"),
    [
        ({"website": "ftp://example.com"}, {"field": "website", "reason": "invalid_url"}),
        ({"name": "   "}, {"field": "name", "reason": "required"}),
        (
            {"adapter_config": {"search_url": "https://example.com/s"}},
            {"field": "search_url", "reason": "missing_placeholder"},
        ),
        (
            {"adapter_config": PROFILE["adapter_config"] | {"confidential": "x"}},
            {"field": "adapter_config", "reason": "unknown_field"},
        ),
    ],
)
def test_the_adapter_checks_the_configuration(values: dict, data: dict) -> None:
    profile = profiles.parse(document(**values))

    assert refusal(lambda: profiles.normalise(profile, ADAPTERS)) == ("invalid_profile", data)


def test_a_missing_adapter_is_named() -> None:
    profile = profiles.parse(document(adapter_type="not_installed"))

    assert refusal(lambda: profiles.normalise(profile, ADAPTERS)) == (
        "adapter_missing",
        {"adapter_type": "not_installed"},
    )


def test_errors_contain_nothing_of_the_input() -> None:
    secret = "s3cr3t-content"
    for text in (
        secret,
        document(id=secret.upper()),
        document(**{secret: 1}),
        document(adapter_config={secret: secret}),
    ):
        with pytest.raises(profiles.ProfileError) as refused:
            profiles.normalise(profiles.parse(text), ADAPTERS)

        error = refused.value
        shown = f"{error} {error.data} {error.__cause__}"
        assert secret not in shown.lower()


# --- comparing versions ----------------------------------------------------------------------

BASE = {
    "name": "Example",
    "country": "CH",
    "website": "https://example.com/",
    "adapter_type": "html_selectors",
    "adapter_config": {"item": "li", "title": "h2", "grade": ".grade"},
    "rate_limit_per_min": 6,
}


def values(config: dict | None = None, **changes) -> dict:
    return BASE | {"adapter_config": BASE["adapter_config"] | (config or {})} | changes


def without(option: str) -> dict:
    return BASE | {
        "adapter_config": {k: v for k, v in BASE["adapter_config"].items() if k != option}
    }


def summary(current: dict, new: dict) -> list[tuple]:
    return [(c.field, c.current, c.new, c.conflict) for c in profiles.compare(BASE, current, new)]


@pytest.mark.parametrize(
    ("current", "new", "expected"),
    [
        (BASE, BASE, []),
        # changed only locally: stays
        (values({"item": "div"}, name="Mine"), BASE, []),
        # changed only in the profile: preselected
        (
            BASE,
            values({"item": "div"}, rate_limit_per_min=10),
            [("adapter_config.item", "li", "div", False), ("rate_limit_per_min", 6, 10, False)],
        ),
        # the same change on both sides
        (values({"item": "div"}), values({"item": "div"}), []),
        # all three differ: a conflict
        (
            values({"item": "p"}, country=None),
            values({"item": "div"}, country="DE"),
            [("country", None, "DE", True), ("adapter_config.item", "p", "div", True)],
        ),
        # options added and removed; "missing" is a value like any other
        (
            BASE,
            values({"ismn": ".ismn"}),
            [("adapter_config.ismn", None, ".ismn", False)],
        ),
        (BASE, without("grade"), [("adapter_config.grade", ".grade", None, False)]),
        (without("grade"), BASE, []),
        (
            without("grade"),
            values({"grade": ".level"}),
            [("adapter_config.grade", None, ".level", True)],
        ),
        (values({"ismn": ".mine"}), BASE, []),
    ],
)
def test_comparison_of_three_versions(current: dict, new: dict, expected: list) -> None:
    assert summary(current, new) == expected


def choice(item: dict) -> dict:
    return {"adapter_type": item["adapter_type"], "adapter_config": item["adapter_config"]}


def test_another_adapter_type_is_one_choice() -> None:
    other = BASE | {"adapter_type": "structured_data", "adapter_config": {"search_url": "s"}}

    assert summary(BASE, other) == [("adapter", choice(BASE), choice(other), False)]
    # an option changed locally makes it a conflict
    edited = values({"item": "div"})
    assert summary(edited, other) == [("adapter", choice(edited), choice(other), True)]
    # the type changed locally: nothing while the profile keeps its adapter
    assert summary(other, BASE) == []
    # ... and one conflicting choice when it changes an option
    newer = values({"title": "h3"})
    assert summary(other, newer) == [("adapter", choice(other), choice(newer), True)]


def test_taken_values_become_the_change() -> None:
    new = values({"item": "div"}, name="New") | {"rate_limit_per_min": 9}
    new["adapter_config"].pop("grade")
    current = values({"title": "mine"})

    assert profiles.patch(current, new, []) == {}
    assert profiles.patch(current, new, ["adapter_config.grade", "adapter_config.item"]) == {
        "adapter_config": {"item": "div", "title": "mine"}
    }
    assert profiles.patch(current, new, ["name", "rate_limit_per_min"]) == {
        "name": "New",
        "rate_limit_per_min": 9,
    }
    assert profiles.patch(current, new, ["adapter"]) == choice(new)


# --- reading from an address -----------------------------------------------------------------


class Site:
    """Answers by host and path; records every connection."""

    def __init__(self, **answers) -> None:
        self.requests: list[tuple[str, str, str]] = []
        self.answers: dict[str, httpx.Response] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.headers["host"]
        self.requests.append((request.url.scheme, host, request.url.path))
        return self.answers[f"{host}{request.url.path}"]

    def network(self, private: str = "", **addresses: str) -> Network:
        """Every name is public unless ``addresses`` says otherwise."""

        async def resolver(host: str, port: int) -> list[str]:
            return [addresses.get(host.replace(".", "_"), PUBLIC)]

        return Network(
            PrivateHosts.parse(private),
            resolver=resolver,
            transport=httpx.MockTransport(self),
        )


def answer(body: str | bytes = "", content_type: str = "application/json", status: int = 200):
    return httpx.Response(status, headers={"content-type": content_type}, content=body)


def redirect(location: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": location})


async def refused_fetch(network: Network, url: str) -> tuple[str, dict]:
    with pytest.raises(profiles.ProfileError) as refused:
        await profiles.fetch(network, url)
    return refused.value.code, refused.value.data


@pytest.mark.parametrize("content_type", ["application/json", "text/plain; charset=utf-8"])
async def test_a_profile_is_read(content_type: str) -> None:
    site = Site()
    site.answers["a.example/p.json"] = answer(document(), content_type)

    text = await profiles.fetch(site.network(), " https://a.example/p.json ")

    assert text == document()


@pytest.mark.scenario("publishers > Reading profiles from an address > Not a profile")
@pytest.mark.parametrize(
    ("response", "code"),
    [
        (answer("<h1>s3cr3t</h1>", "text/html"), "not_a_profile"),
        (answer(b"\xff\xfes3cr3t"), "not_a_profile"),
        (answer("s3cr3t" * 20_000), "too_large"),
        (answer("s3cr3t", status=404), "http_error"),
    ],
)
async def test_an_answer_that_is_no_profile_reveals_nothing(response, code: str) -> None:
    site = Site()
    site.answers["a.example/p"] = response

    with pytest.raises(profiles.ProfileError) as refused:
        profiles.parse(await profiles.fetch(site.network(), "https://a.example/p"))

    assert refused.value.code == code
    assert "s3cr3t" not in f"{refused.value} {refused.value.data}"


@pytest.mark.scenario("publishers > Reading profiles from an address > Not a profile")
async def test_an_answer_that_is_other_text_reveals_nothing() -> None:
    site = Site()
    site.answers["a.example/p"] = answer("s3cr3t", "text/plain")
    text = await profiles.fetch(site.network(), "https://a.example/p")

    assert refusal(lambda: profiles.parse(text)) == ("not_a_profile", {})


@pytest.mark.scenario(
    "publishers > Reading profiles from an address > Profile address in the internal network"
)
@pytest.mark.parametrize("address", ["10.0.0.5", "127.0.0.1", "::1", "169.254.169.254"])
async def test_an_internal_host_is_not_contacted(address: str) -> None:
    site = Site()

    refused = await refused_fetch(site.network(intra_lan=address), "https://intra.lan/p")

    assert refused == ("refused_address", {"host": "intra.lan"})
    assert site.requests == []


async def test_link_local_stays_refused_for_an_allowed_host() -> None:
    site = Site()
    network = site.network("meta.lan", meta_lan="169.254.169.254")

    assert (await refused_fetch(network, "https://meta.lan/p"))[0] == "refused_address"
    assert site.requests == []


async def test_http_needs_a_host_and_port_the_operator_allowed() -> None:
    site = Site()
    site.answers["intra.lan:8080/p"] = answer(document())
    network = site.network("intra.lan:8080", intra_lan="10.0.0.5")

    assert await profiles.fetch(network, "http://intra.lan:8080/p") == document()
    assert (await refused_fetch(network, "http://intra.lan:9/p"))[0] == "https_required"
    assert (await refused_fetch(network, "http://a.example/p"))[0] == "https_required"
    assert len(site.requests) == 1


async def test_redirects_are_followed_on_public_and_the_entered_host() -> None:
    site = Site()
    site.answers["intra.lan/p"] = redirect("/q")
    site.answers["intra.lan/q"] = redirect("https://b.example/r")
    site.answers["b.example/r"] = answer(document())
    network = site.network("intra.lan", intra_lan="10.0.0.5")

    assert await profiles.fetch(network, "https://intra.lan/p") == document()
    assert [(host, path) for _scheme, host, path in site.requests] == [
        ("intra.lan", "/p"),
        ("intra.lan", "/q"),
        ("b.example", "/r"),
    ]


@pytest.mark.scenario(
    "publishers > Reading profiles from an address > Redirect to an allowed internal host"
)
async def test_a_redirect_does_not_reach_another_allowed_host() -> None:
    site = Site()
    site.answers["a.example/p"] = redirect("https://catalogue.lan/secret")
    network = site.network("catalogue.lan", catalogue_lan="10.0.0.7")

    refused = await refused_fetch(network, "https://a.example/p")

    assert refused == ("refused_address", {})  # the target is part of the answer
    assert [host for _scheme, host, _path in site.requests] == ["a.example"]


@pytest.mark.parametrize(
    ("location", "code"),
    [
        ("http://b.example/x", "https_required"),
        ("ftp://b.example/x", "invalid_url"),
        ("https://user:pw@b.example/x", "invalid_url"),
    ],
)
async def test_a_bad_redirect_is_refused(location: str, code: str) -> None:
    site = Site()
    site.answers["a.example/p"] = redirect(location)

    assert (await refused_fetch(site.network(), "https://a.example/p"))[0] == code
    assert len(site.requests) == 1


async def test_at_most_three_redirects() -> None:
    site = Site()
    for number in range(5):
        site.answers[f"a.example/{number}"] = redirect(f"/{number + 1}")

    refused = await refused_fetch(site.network(), "https://a.example/0")

    assert refused == ("too_many_redirects", {})
    assert len(site.requests) == 4


async def test_the_whole_chain_has_a_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(profiles, "TOTAL_TIMEOUT", 0.2)

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.15)  # each request alone is within the limit
        return redirect("/next")

    network = Network(
        PrivateHosts.parse(""), resolver=Resolver(a=[PUBLIC]), transport=httpx.MockTransport(slow)
    )

    assert (await refused_fetch(network, "https://a/p"))[0] == "unreachable"
