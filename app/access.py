"""The check that every request has a signed-in user, and what routes use to know that user.

The check runs before the request reaches a route. So a new route is protected without doing
anything, and a request without a user is answered 401 whatever its body is.
"""

from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, Request, status
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import ApiError, no_access, not_signed_in
from app.identity import authenticate
from app.permissions import Action, CurrentUser, is_allowed

SESSION_COOKIE = "avo_session"

# The only paths that need no signed-in user.
PUBLIC_PATHS = frozenset(
    {
        "/api/health",
        "/api/auth/sign-in",
        "/openapi.json",
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
    },
)
_READING_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class AccessMiddleware:
    def __init__(self, app: ASGIApp, engine: Engine) -> None:
        self._app = app
        self._engine = engine

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_uncached(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self._check(Request(scope))
        except ApiError as error:
            await error.response()(scope, receive, send_uncached)
            return
        await self._app(scope, receive, send_uncached)

    async def _check(self, request: Request) -> None:
        # The path the router uses. request.url is made from the Host header, which the caller
        # chooses, so its path can be another one.
        if request.scope["path"] not in PUBLIC_PATHS:
            token = request.cookies.get(SESSION_COOKIE)
            user = await run_in_threadpool(self._authenticate, token) if token else None
            if user is None:
                raise not_signed_in()
            request.state.user = user
        # A form on another site can send a request, but not one with this content type.
        if request.method not in _READING_METHODS and not _is_json(request):
            raise ApiError(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                "not_json",
                "Send the request with the content type application/json.",
            )

    def _authenticate(self, token: str) -> CurrentUser | None:
        with Session(self._engine) as session:
            return authenticate(session, token)


def _is_json(request: Request) -> bool:
    media_type = request.headers.get("content-type", "").partition(";")[0]
    return media_type.strip().lower() == "application/json"


def _open_session(request: Request) -> Iterator[Session]:
    """A session for one request. The route commits; what it does not commit is undone."""
    with Session(request.app.state.engine) as session:
        yield session


def _current_user(request: Request) -> CurrentUser:
    user: CurrentUser = request.state.user
    return user


DatabaseSession = Annotated[Session, Depends(_open_session)]
SignedInUser = Annotated[CurrentUser, Depends(_current_user)]


def user_allowed_to(action: Action) -> Callable[[CurrentUser], CurrentUser]:
    """A dependency that gives the signed-in user, or answers 403 when they may not do this."""

    def check(user: SignedInUser) -> CurrentUser:
        if not is_allowed(user, action):
            raise no_access()
        return user

    return check
