# Fake language model

A server that answers like a language model, by rules instead of a model, for the server tests,
the end-to-end tests and the walkthrough. No model or provider is contacted and no key is needed.

```
uv run anthology-fake-language-model --port 8433
```

| Path | Interface |
|---|---|
| `POST /v1/chat/completions` | OpenAI-compatible |
| `POST /v1/messages` | Claude API |

It reads lines of the form `Label: value` (title, composer, arranger, original, instrumentation,
grade, duration, order number, ISMN, ISWC; also the German labels) as a product, and every link
marker `[12] text` as a result of a search page.

Switches (command line or environment):

- `--cut-tokens N` (`ANTHOLOGY_FAKE_LANGUAGE_MODEL_CUT_TOKENS`): only the last `N` tokens (four
  characters each) of an input are read, as a server with a small context does.
- `--delay S` (`ANTHOLOGY_FAKE_LANGUAGE_MODEL_DELAY`): every answer takes `S` seconds.
- `--refuse` (`ANTHOLOGY_FAKE_LANGUAGE_MODEL_REFUSE=true`): every request is refused.

Tests that run it in process set failures and other answers with `app.state.model.answers`,
invented values with `app.state.model.invent`, hold requests with `app.state.model.gate` and
read the requests from `app.state.model.requests`.

Point the server at it with `ANTHOLOGY_LLM_API=openai`,
`ANTHOLOGY_LLM_URL=http://127.0.0.1:8433/v1` and `ANTHOLOGY_LLM_MODEL=fake`.
