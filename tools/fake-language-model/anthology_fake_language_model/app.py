"""A fake language model server with both interfaces Anthology speaks: OpenAI-compatible
(``POST /v1/chat/completions``) and the Claude API (``POST /v1/messages``). It answers by
rules (``rules.py``) and can invent values, cut inputs, refuse and fail."""

import argparse
import asyncio
import json
import os
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import Response

from anthology_fake_language_model import rules

CHARS_PER_TOKEN = 4


@dataclass
class Settings:
    cut_tokens: int = 0  # inputs keep only their last tokens, as Ollama cuts them; 0: whole
    delay: float = 0.0
    refuse: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        def value(name: str, default: str) -> str:
            return os.environ.get(f"ANTHOLOGY_FAKE_LANGUAGE_MODEL_{name}", default)

        return cls(
            cut_tokens=int(value("CUT_TOKENS", "0")),
            delay=float(value("DELAY", "0")),
            refuse=value("REFUSE", "") == "true",
        )


@dataclass
class Answer:
    """What a test sets for the next requests, ``times`` times (None: always)."""

    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    body: str | bytes | None = None  # instead of the whole answer
    content: str | None = None  # instead of the text the model wrote
    # ``finish_reason`` or ``stop_reason`` of the interface that is asked.
    stop: str | None = None
    refusal: bool = False
    times: int | None = None


@dataclass
class Seen:
    path: str
    headers: dict[str, str]
    body: dict[str, Any]


@dataclass
class Model:
    settings: Settings
    requests: list[Seen] = field(default_factory=list)
    answers: list[Answer] = field(default_factory=list)
    # Values added to or replacing what was read: field -> value of the answer.
    invent: dict[str, Any] = field(default_factory=dict)
    # Set while requests shall wait; a test releases them.
    gate: asyncio.Event | None = None
    running: int = 0
    most_running: int = 0

    def next_answer(self) -> Answer | None:
        while self.answers:
            answer = self.answers[0]
            if answer.times is None:
                return answer
            if answer.times > 0:
                answer.times -= 1
                return answer
            self.answers.pop(0)
        return None

    def write(self, text: str, schema: dict) -> str:
        """The answer to ``text`` in the form of ``schema``."""
        if self.settings.cut_tokens:
            text = text[-self.settings.cut_tokens * CHARS_PER_TOKEN :]
        words = text.split()
        properties = schema.get("properties", {})
        page = "\n".join(text.strip().split("\n")[1:-1])  # without the code words
        answer: dict[str, Any] = {}
        if "first_word" in properties:
            answer["first_word"] = words[0] if words else ""
            answer["last_word"] = words[-1] if words else ""
        if "results" in properties:
            answer["results"] = rules.results(page)
        else:
            answer |= rules.product(page)
        return json.dumps(answer | self.invent)


def _openai(model: Model, body: dict, answer: Answer) -> dict:
    schema = body["response_format"]["json_schema"]["schema"]
    content = answer.content
    if content is None:
        content = model.write(body["messages"][-1]["content"], schema)
    refused = answer.refusal or model.settings.refuse
    return {
        "object": "chat.completion",
        "model": body["model"],
        "choices": [
            {
                "index": 0,
                "finish_reason": answer.stop or "stop",
                "message": {
                    "role": "assistant",
                    "content": None if refused else content,
                    "refusal": "no" if refused else None,
                },
            }
        ],
    }


def _anthropic(model: Model, body: dict, answer: Answer) -> dict:
    schema = body["output_config"]["format"]["schema"]
    content = answer.content
    if content is None:
        content = model.write(body["messages"][-1]["content"], schema)
    refused = answer.refusal or model.settings.refuse
    return {
        "id": "msg_fake",
        "type": "message",
        "role": "assistant",
        "model": body["model"],
        "stop_reason": "refusal" if refused else answer.stop or "end_turn",
        "stop_sequence": None,
        "content": [] if refused else [{"type": "text", "text": content}],
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Fake language model")
    model = Model(settings or Settings.from_env())
    app.state.model = model

    async def serve(request: Request, write) -> Response:
        body = await request.json()
        model.requests.append(Seen(request.url.path, dict(request.headers), body))
        answer = model.next_answer() or Answer()
        model.running += 1
        model.most_running = max(model.most_running, model.running)
        try:
            if model.settings.delay:
                await asyncio.sleep(model.settings.delay)
            if model.gate is not None:
                await model.gate.wait()
        finally:
            model.running -= 1
        if answer.body is not None:
            return Response(answer.body, answer.status, answer.headers)
        if answer.status != 200:
            # A real server may repeat the request in its error.
            error = {"error": {"type": "api_error", "message": json.dumps(body)}}
            return Response(json.dumps(error), answer.status, answer.headers, "application/json")
        return Response(json.dumps(write(model, body, answer)), media_type="application/json")

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Response:
        return await serve(request, _openai)

    @app.post("/v1/messages")
    async def messages(request: Request) -> Response:
        return await serve(request, _anthropic)

    return app


def main() -> None:
    import uvicorn

    defaults = Settings.from_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8433)
    parser.add_argument("--cut-tokens", type=int, default=defaults.cut_tokens)
    parser.add_argument("--delay", type=float, default=defaults.delay)
    parser.add_argument("--refuse", action="store_true", default=defaults.refuse)
    args = parser.parse_args()
    app = create_app(Settings(args.cut_tokens, args.delay, args.refuse))
    uvicorn.run(app, host=args.host, port=args.port)
