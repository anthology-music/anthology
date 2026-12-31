"""Requests from the Anthology apps (spec: users, Origins of the apps; ADR 0025).

The apps bring their own interface, so their requests reach the server from another origin.
Only the fixed origins of the apps may read answers. There is nothing to configure: the server
uses bearer tokens and signed URLs, never cookies, so no credentials are allowed either.
"""

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp

# The desktop app: Linux and macOS load it from tauri://, Windows from http://tauri.localhost.
DESKTOP_ORIGINS = ("tauri://localhost", "http://tauri.localhost")
# The Android app: a name of its own below localhost, which many programs share.
ANDROID_ORIGIN = "http://anthology.localhost"
APP_ORIGINS = (*DESKTOP_ORIGINS, ANDROID_ORIGIN)
# Every authorized request needs a preflight; browsers cap how long they keep the answer.
PREFLIGHT_MAX_AGE = 86_400


class AppsFastAPI(FastAPI):
    """FastAPI that answers the apps' origins with CORS headers on every response.

    The middleware wraps the whole stack instead of being added with ``add_middleware``:
    unhandled errors (500) are answered outside the user middleware, and an app must be able
    to read them too, or it would call the server unreachable.
    """

    def build_middleware_stack(self) -> ASGIApp:
        return CORSMiddleware(
            super().build_middleware_stack(),
            allow_origins=APP_ORIGINS,
            allow_methods=("GET", "POST", "PUT", "PATCH", "DELETE"),
            allow_headers=("Authorization", "Content-Type"),
            allow_credentials=False,
            max_age=PREFLIGHT_MAX_AGE,
        )
