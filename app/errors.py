"""The one shape of an error response: a stable code and a message.

Neither holds an internal detail or a submitted value. FastAPI's own answer to an invalid request
repeats the input, which can be a password, so it is replaced here.
"""

from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class ErrorBody(BaseModel):
    code: str
    message: str


class ApiError(Exception):
    """Ends a request with an error response."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.body = ErrorBody(code=code, message=message)

    def response(self) -> JSONResponse:
        return JSONResponse(self.body.model_dump(), status_code=self.status_code)


def not_signed_in() -> ApiError:
    return ApiError(status.HTTP_401_UNAUTHORIZED, "not_signed_in", "Sign in to continue.")


def no_access() -> ApiError:
    """Also the answer for a record that does not exist, so that ids cannot be probed."""
    return ApiError(
        status.HTTP_403_FORBIDDEN,
        "no_access",
        "You do not have access to this record or action.",
    )


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """Describe the error responses of a route in the API documentation."""
    return {status_code: {"model": ErrorBody} for status_code in status_codes}


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_request: Request, error: ApiError) -> JSONResponse:
        return error.response()

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _error: RequestValidationError) -> JSONResponse:
        return ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_request",
            "The request has a missing, unknown or invalid value.",
        ).response()

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException) -> JSONResponse:
        known = HTTPStatus(error.status_code)
        response = ApiError(known, known.name.lower(), known.phrase).response()
        response.headers.update(error.headers or {})
        return response

    @app.exception_handler(Exception)
    async def unexpected_error(_request: Request, _error: Exception) -> JSONResponse:
        """Answer a failure anywhere in the application. The server still logs the exception.

        Starlette calls this outside AccessMiddleware, so the header is set here as well.
        """
        response = ApiError(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "Something went wrong. Try again later.",
        ).response()
        response.headers["Cache-Control"] = "no-store"
        return response
