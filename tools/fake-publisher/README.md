# Fake publisher

A small generated publisher site with invented works, composers and order numbers, for the
server tests, the end-to-end tests and the walkthrough. No real publisher is named or contacted.

```
uv run anthology-fake-publisher --port 8432
```

| Page | Content |
|---|---|
| `/robots.txt` | allows everything but `/private/` |
| `/search?q=…` | result list with title and link, and a JSON-LD `ItemList`; `kind=microdata` or `kind=plain` links to the other product pages |
| `/products/{id}` | product page with JSON-LD and the same facts in plain HTML |
| `/microdata/{id}` | product page with schema.org microdata only |
| `/plain/{id}` | product page with plain HTML only |
| `/labelled/{id}` | plain HTML with "Label: value" lines, read by the fake language model; with `kind=labelled` the result list has no structured data either |

Switches (command line or environment):

- `--overload N` (`ANTHOLOGY_FAKE_PUBLISHER_OVERLOAD`): the first `N` searches are answered
  "too many requests" with `Retry-After: --retry-after` seconds.
- `--redirect-search` (`ANTHOLOGY_FAKE_PUBLISHER_REDIRECT_SEARCH=true`): `/search` redirects to
  `/catalogue/search`.
- `--wrong-type` (`ANTHOLOGY_FAKE_PUBLISHER_WRONG_TYPE=true`): the second product is a PDF.

Tests that run the site in process set any other answer with `app.state.site.answers` and read
the requests from `app.state.site.requests`.

The allow list of the server must name the site's address, e.g.
`ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS=127.0.0.1:8432`.
