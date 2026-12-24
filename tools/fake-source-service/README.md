# Fake source service

A source service that speaks the Anthology source service interface v1
(`docs/architecture/source-service-api.md`) without contacting any streaming service: a fixed
catalogue of fictional albums, links of the form `https://fake.example/album/<n>`, an optional
login and downloads that write generated tones (FLAC with tags through FFmpeg, WAV without it).

For tests and development only; it is never part of an image. The server tests mount it in
process; the end-to-end tests start it on port 8429.

```
uv run anthology-fake-source --port 8429
```

| Variable | Default | Meaning |
|---|---|---|
| `ANTHOLOGY_FAKE_SOURCE_LOGIN` | empty | `user:secret` makes the service require that login |
| `ANTHOLOGY_FAKE_SOURCE_DEVICE_LOGIN` | empty | `true` makes the service require a device login |
| `ANTHOLOGY_FAKE_SOURCE_ID`, `ANTHOLOGY_FAKE_SOURCE_NAME` | `fake`, `Fake` | identity, to run two services |
| `ANTHOLOGY_FAKE_SOURCE_INTERFACE` | `1` | reported interface version (tests of incompatible services) |
| `ANTHOLOGY_FAKE_SOURCE_DELAY` | `0.2` | seconds per downloaded track |
| `ANTHOLOGY_FAKE_SOURCE_FFMPEG` | `ffmpeg` | FFmpeg for FLAC output |

`POST /test/rate-limit {"seconds": n}` makes downloads wait for `n` seconds (tests only).
`POST /test/device-login {"outcome": "done"}` decides a pending device login (`done`, `denied`,
`expired`), `POST /test/revoke-session` ends the session as the provider would, and
`POST /test/provider {"reachable": false}` makes a device login fail to start (tests only).
`POST /test/hold {"after": 1}` keeps every task from writing more than one track until
`{"after": null}` releases it, so that a test does not race against the download (tests only).
`POST /test/session-storage {"writable": false}` keeps a logout from deleting the stored session
until it is writable again: the logout answers `500` `logout_incomplete` (tests only).
A download task waits while the service is logged out and continues after the next login;
`DELETE /v1/tasks/<id>` cancels it; the cancelled task stays readable.
