"""The fake publisher site: search page, product pages (JSON-LD, microdata, plain HTML),
robots.txt, and switches for overload, redirects and wrong content types."""

import argparse
import json
import os
import time
from dataclasses import dataclass, field
from html import escape
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import Response

from anthology_fake_publisher.catalogue import Piece, piece, search

ROBOTS = "User-agent: *\nDisallow: /private/\n"
KINDS = ("products", "microdata", "plain", "labelled")
HTML = "text/html; charset=utf-8"


@dataclass
class Settings:
    overload: int = 0
    retry_after: int = 5
    redirect_search: bool = False
    wrong_type: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        def flag(name: str) -> bool:
            return os.environ.get(f"ANTHOLOGY_FAKE_PUBLISHER_{name}", "") == "true"

        return cls(
            overload=int(os.environ.get("ANTHOLOGY_FAKE_PUBLISHER_OVERLOAD", "0")),
            retry_after=int(os.environ.get("ANTHOLOGY_FAKE_PUBLISHER_RETRY_AFTER", "5")),
            redirect_search=flag("REDIRECT_SEARCH"),
            wrong_type=flag("WRONG_TYPE"),
        )


@dataclass
class Answer:
    """An answer set by a test for one path, given ``times`` times (None: always)."""

    status: int = 200
    body: str | bytes = ""
    content_type: str | None = HTML
    headers: dict[str, str] = field(default_factory=dict)
    times: int | None = None


@dataclass
class Seen:
    path: str
    query: str
    headers: dict[str, str]
    at: float


@dataclass
class Site:
    settings: Settings
    answers: dict[str, Answer] = field(default_factory=dict)
    requests: list[Seen] = field(default_factory=list)

    @property
    def paths(self) -> list[str]:
        return [seen.path for seen in self.requests]


def _page(title: str, body: str, head: str = "") -> str:
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(title)}</title>{head}</head><body>{body}</body></html>"
    )


def _json_ld(data: dict) -> str:
    text = json.dumps(data).replace("</", "<\\/")
    return f'<script type="application/ld+json">{text}</script>'


def _plain(item: Piece) -> str:
    facts = {
        "composer": item.composer,
        "arranger": item.arranger,
        "original": item.original,
        "instrumentation": item.instrumentation,
        "grade": item.grade,
        "duration": f"{item.seconds // 60}:{item.seconds % 60:02d}",
        "order-number": item.order_number,
        "ismn": item.ismn,
        "iswc": item.iswc,
    }
    rows = "".join(f'<p class="{name}">{escape(value)}</p>' for name, value in facts.items())
    return f'<article class="product"><h1>{escape(item.title)}</h1>{rows}</article>'


def labelled_page(item: Piece) -> str:
    """Plain HTML with a label before every value, as many shops show them: what the fake
    language model can read."""
    facts = {
        "Composer": item.composer,
        "Arranger": item.arranger,
        "Instrumentation": item.instrumentation,
        "Grade": item.grade,
        "Duration": f"{item.seconds // 60}:{item.seconds % 60:02d}",
        "Order number": item.order_number,
    }
    rows = "".join(f"<p>{label}: {escape(value)}</p>" for label, value in facts.items())
    return _page(item.title, f"<main><h1>{escape(item.title)}</h1>{rows}</main>")


def structured_page(item: Piece) -> str:
    data = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": item.title,
        "sku": item.order_number,
        "gtin13": item.ismn,
        "about": {
            "@type": "MusicComposition",
            "name": item.title,
            "composer": {"@type": "Person", "name": item.composer},
            "arranger": {"@type": "Person", "name": item.arranger},
            "isBasedOn": {"@type": "MusicComposition", "name": item.original},
            "musicalInstrumentation": item.instrumentation,
            "educationalLevel": item.grade,
            "duration": item.duration,
            "iswcCode": item.iswc,
        },
    }
    return _page(item.title, _plain(item), _json_ld(data))


def microdata_page(item: Piece) -> str:
    def person(prop: str, name: str) -> str:
        return (
            f'<span itemprop="{prop}" itemscope itemtype="https://schema.org/Person">'
            f'<span itemprop="name">{escape(name)}</span></span>'
        )

    body = (
        '<div itemscope itemtype="https://schema.org/MusicComposition">'
        f'<h1 itemprop="name">{escape(item.title)}</h1>'
        f"{person('composer', item.composer)}{person('arranger', item.arranger)}"
        '<span itemprop="isBasedOn" itemscope itemtype="https://schema.org/MusicComposition">'
        f'<span itemprop="name">{escape(item.original)}</span></span>'
        f'<span itemprop="musicalInstrumentation">{escape(item.instrumentation)}</span>'
        f'<meta itemprop="educationalLevel" content="{escape(item.grade)}">'
        f'<time itemprop="duration" datetime="{item.duration}">{item.seconds} s</time>'
        f'<span itemprop="sku">{item.order_number}</span>'
        f'<meta itemprop="gtin13" content="{item.ismn}">'
        f'<span itemprop="iswcCode">{item.iswc}</span>'
        "</div>"
    )
    return _page(item.title, body)


def search_page(query: str, kind: str) -> str:
    found = search(query)
    rows = "".join(
        f'<li class="result"><a class="title" href="/{kind}/{item.id}">'
        f"{escape(item.title)}</a></li>"
        for item in found
    )
    listing = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "itemListElement": [
            {"@type": "ListItem", "position": index, "url": f"/{kind}/{item.id}"}
            for index, item in enumerate(found, start=1)
        ],
    }
    head = "" if kind == "labelled" else _json_ld(listing)
    return _page("Search", f"<ul>{rows}</ul>", head)


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Fake publisher")
    site = Site(settings or Settings.from_env())
    app.state.site = site
    overloaded = {"left": site.settings.overload}

    @app.get("/{path:path}")
    async def serve(request: Request, path: str) -> Response:
        path = "/" + path
        site.requests.append(Seen(path, request.url.query, dict(request.headers), time.monotonic()))
        if answer := site.answers.get(path):
            if answer.times is None or answer.times > 0:
                if answer.times is not None:
                    answer.times -= 1
                headers = dict(answer.headers)
                if answer.content_type:
                    headers["Content-Type"] = answer.content_type
                return Response(answer.body, answer.status, headers)
        if path == "/robots.txt":
            return Response(ROBOTS, media_type="text/plain")
        if path == "/search" and overloaded["left"] > 0:
            overloaded["left"] -= 1
            return Response(
                "too many requests", 429, {"Retry-After": str(site.settings.retry_after)}
            )
        if path == "/search" and site.settings.redirect_search:
            location = "/catalogue/search"
            if request.url.query:
                location = f"{location}?{quote(request.url.query, safe='=&%+')}"
            return Response(status_code=302, headers={"Location": location})
        if path in ("/search", "/catalogue/search"):
            kind = request.query_params.get("kind", "products")
            query = request.query_params.get("q", "")
            return Response(
                search_page(query, kind if kind in KINDS else "products"), media_type=HTML
            )
        kind, _, number = path.strip("/").partition("/")
        item = piece(int(number)) if number.isdigit() else None
        if kind in KINDS and item is not None:
            if site.settings.wrong_type and item.id == 2:
                return Response(b"%PDF-1.4 fake", media_type="application/pdf")
            if kind == "products":
                return Response(structured_page(item), media_type=HTML)
            if kind == "microdata":
                return Response(microdata_page(item), media_type=HTML)
            if kind == "labelled":
                return Response(labelled_page(item), media_type=HTML)
            return Response(_page(item.title, _plain(item)), media_type=HTML)
        return Response("not found", 404, media_type="text/plain")

    return app


def main() -> None:
    import uvicorn

    defaults = Settings.from_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8432)
    parser.add_argument("--overload", type=int, default=defaults.overload)
    parser.add_argument("--retry-after", type=int, default=defaults.retry_after)
    parser.add_argument("--redirect-search", action="store_true", default=defaults.redirect_search)
    parser.add_argument("--wrong-type", action="store_true", default=defaults.wrong_type)
    args = parser.parse_args()
    app = create_app(
        Settings(args.overload, args.retry_after, args.redirect_search, args.wrong_type)
    )
    uvicorn.run(app, host=args.host, port=args.port)
