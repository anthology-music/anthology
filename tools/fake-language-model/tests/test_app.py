import json

import httpx

from anthology_fake_language_model.app import Answer, Settings, create_app

PAGE = "Harbor Lights\nArranger: Ben Sample\nGrade: 3\n[1] Harbor Lights March"
TEXT = f"amber\n{PAGE}\nzipper"
PRODUCT = {"properties": {"first_word": {}, "last_word": {}, "title": {}}}
RESULTS = {"properties": {"results": {}}}


def client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://fake.test")


def chat(schema: dict, text: str = TEXT) -> dict:
    return {
        "model": "fake",
        "messages": [{"role": "user", "content": text}],
        "response_format": {"json_schema": {"schema": schema}},
    }


def message(schema: dict) -> dict:
    return {
        "model": "fake",
        "messages": [{"role": "user", "content": TEXT}],
        "output_config": {"format": {"schema": schema}},
    }


async def test_both_interfaces_answer_by_rules() -> None:
    async with client(create_app(Settings())) as http:
        openai = (await http.post("/v1/chat/completions", json=chat(PRODUCT))).json()
        claude = (await http.post("/v1/messages", json=message(RESULTS))).json()

    product = json.loads(openai["choices"][0]["message"]["content"])
    assert openai["choices"][0]["finish_reason"] == "stop"
    assert (product["first_word"], product["last_word"]) == ("amber", "zipper")
    assert product["title"] == {"value": "Harbor Lights", "evidence": "Harbor Lights"}
    assert product["arrangers"] == [{"value": "Ben Sample", "evidence": "Arranger: Ben Sample"}]
    assert product["ismn"] == {"value": "", "evidence": ""}
    assert claude["stop_reason"] == "end_turn"
    assert json.loads(claude["content"][0]["text"])["results"] == [
        {"title": "Harbor Lights March", "evidence": "Harbor Lights March", "link": 1}
    ]


async def test_cut_inputs_invented_values_refusals_and_failures() -> None:
    app = create_app(Settings(cut_tokens=10))
    model = app.state.model
    model.invent = {"grade": {"value": "9", "evidence": "Grade: 9"}}
    async with client(app) as http:
        cut = (await http.post("/v1/chat/completions", json=chat(PRODUCT))).json()
        model.answers = [Answer(429, times=1), Answer(refusal=True, times=1)]
        busy = await http.post("/v1/chat/completions", json=chat(PRODUCT))
        refused = (await http.post("/v1/messages", json=message(PRODUCT))).json()
        after = await http.post("/v1/chat/completions", json=chat(PRODUCT))

    content = json.loads(cut["choices"][0]["message"]["content"])
    assert content["first_word"] != "amber"
    assert content["grade"] == {"value": "9", "evidence": "Grade: 9"}
    assert busy.status_code == 429
    assert (refused["stop_reason"], refused["content"]) == ("refusal", [])
    assert after.status_code == 200
    assert len(model.requests) == 4
