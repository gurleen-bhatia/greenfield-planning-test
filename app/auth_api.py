"""Sign-in, sign-out and the signed-in user."""

from dataclasses import asdict
from typing import Annotated

from fastapi import FastAPI, Request, Response, status
from pydantic import AfterValidator, Field, SecretStr, StringConstraints

from app.access import SESSION_COOKIE, DatabaseSession, SignedInUser
from app.errors import ApiError, error_responses
from app.identity import SESSION_LIFETIME, sign_in, sign_out
from app.passwords import MAX_PASSWORD_LENGTH, is_unicode_text
from app.permissions import Role
from app.schemas import NO_NUL, RequestBody, ResponseBody

COOKIE_PATH = "/api"


def _check_unicode_text(password: SecretStr) -> SecretStr:
    if not is_unicode_text(password.get_secret_value()):
        raise ValueError("the password is not valid text")
    return password


class SignInRequest(RequestBody):
    email: Annotated[str, StringConstraints(min_length=1, max_length=255, pattern=NO_NUL)]
    password: Annotated[
        SecretStr,
        Field(min_length=1, max_length=MAX_PASSWORD_LENGTH),
        AfterValidator(_check_unicode_text),
    ]


class UserView(ResponseBody):
    id: int
    company_id: int
    client_id: int | None
    email: str
    role: Role
    has_manager_access: bool
    has_scheduling_access: bool
    has_billing_access: bool
    has_vendor_relations_access: bool


def add_auth_routes(app: FastAPI, *, has_secure_cookie: bool) -> None:
    @app.post(
        "/api/auth/sign-in",
        status_code=status.HTTP_204_NO_CONTENT,
        responses=error_responses(401, 415, 422),
    )
    def sign_in_user(
        credentials: SignInRequest,
        response: Response,
        session: DatabaseSession,
    ) -> None:
        """Start a session and set its cookie. Every refusal gives the same answer."""
        token = sign_in(session, credentials.email, credentials.password.get_secret_value())
        if token is None:
            raise ApiError(
                status.HTTP_401_UNAUTHORIZED,
                "sign_in_refused",
                "The email or password is wrong, or the user cannot sign in now.",
            )
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=int(SESSION_LIFETIME.total_seconds()),
            path=COOKIE_PATH,
            secure=has_secure_cookie,
            httponly=True,
            samesite="strict",
        )

    @app.post(
        "/api/auth/sign-out",
        status_code=status.HTTP_204_NO_CONTENT,
        responses=error_responses(401, 415),
    )
    def sign_out_user(request: Request, response: Response, session: DatabaseSession) -> None:
        """End the session on the server and remove its cookie."""
        sign_out(session, request.cookies[SESSION_COOKIE])
        response.delete_cookie(
            SESSION_COOKIE,
            path=COOKIE_PATH,
            secure=has_secure_cookie,
            httponly=True,
            samesite="strict",
        )

    @app.get("/api/auth/me", responses=error_responses(401))
    def get_signed_in_user(user: SignedInUser) -> UserView:
        return UserView(**asdict(user))
