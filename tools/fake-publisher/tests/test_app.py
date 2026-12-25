import httpx

from anthology_fake_publisher.app import Answer, Settings, create_app
from anthology_fake_publisher.catalogue import PIECES


def client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fake.test")


async def test_search_and_product_pages() -> None:
    async with client(create_app(Settings())) as http:
        robots = await http.get("/robots.txt")
        found = await http.get("/search", params={"q": "Harbor Lights"})
        nothing = await http.get("/search", params={"q": "zzz"})
        structured = await http.get("/products/1")
        microdata = await http.get("/microdata/1")
        plain = await http.get("/plain/1")

    assert "Disallow: /private/" in robots.text
    assert found.text.count('class="result"') == len(PIECES)
    assert "ItemList" in found.text
    assert 'class="result"' not in nothing.text
    assert "application/ld+json" in structured.text and PIECES[0].ismn in structured.text
    assert "itemprop" in microdata.text and "ld+json" not in microdata.text
    assert "itemprop" not in plain.text and "ld+json" not in plain.text


async def test_labelled_pages_have_no_structured_data() -> None:
    async with client(create_app(Settings())) as http:
        found = await http.get("/search", params={"q": "Harbor", "kind": "labelled"})
        page = await http.get("/labelled/1")

    assert 'href="/labelled/1"' in found.text and "ld+json" not in found.text
    assert f"Arranger: {PIECES[0].arranger}" in page.text and "ld+json" not in page.text


def test_ismns_have_valid_check_digits() -> None:
    for item in PIECES:
        total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(item.ismn))
        assert item.ismn.startswith("9790") and len(item.ismn) == 13 and total % 10 == 0


async def test_switches_and_set_answers() -> None:
    app = create_app(Settings(overload=1, retry_after=7, redirect_search=True, wrong_type=True))
    async with client(app) as http:
        busy = await http.get("/search", params={"q": "a b"})
        moved = await http.get("/search", params={"q": "a b"})
        pdf = await http.get("/products/2")
        app.state.site.answers["/products/1"] = Answer(503, "down", "text/plain", times=1)
        down = await http.get("/products/1")
        up = await http.get("/products/1")

    assert (busy.status_code, busy.headers["Retry-After"]) == (429, "7")
    assert (moved.status_code, moved.headers["Location"]) == (302, "/catalogue/search?q=a+b")
    assert pdf.headers["Content-Type"] == "application/pdf"
    assert (down.status_code, up.status_code) == (503, 200)
    assert app.state.site.paths[-1] == "/products/1"
