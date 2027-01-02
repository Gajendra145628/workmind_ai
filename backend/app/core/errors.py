"""Domain errors raised by services and translated to HTTP responses in one place.

Services never import FastAPI; they raise these, and `register_exception_handlers` maps them.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "forbidden"


class AuthenticationError(AppError):
    status_code = 401
    code = "unauthorized"


class BusinessRuleError(AppError):
    status_code = 422
    code = "business_rule_violation"


class UnsupportedFileError(AppError):
    status_code = 415
    code = "unsupported_file"


class FileTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"


class DocumentParseError(AppError):
    """The file looked valid but no usable text could be extracted from it."""

    status_code = 422
    code = "document_parse_failed"


class LLMUnavailableError(AppError):
    """The language model can't be reached or isn't configured. Business data is unaffected."""

    status_code = 503
    code = "llm_unavailable"


class LLMOutputError(AppError):
    """The language model answered, but not in the structure we asked for."""

    status_code = 502
    code = "llm_bad_output"


class IndexUnavailableError(AppError):
    """The vector index can't be used as-is (e.g. built with a different embedding model)."""

    status_code = 503
    code = "index_unavailable"


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # pragma: no cover - only registered for AppError
        raise exc
    headers = {"WWW-Authenticate": "Bearer"} if isinstance(exc, AuthenticationError) else None
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message, "code": exc.code},
        headers=headers,
    )


async def _data_error_handler(_: Request, exc: Exception) -> JSONResponse:
    """The database can't represent a value, e.g. an id beyond the integer range."""
    logger.warning("value rejected by the database", exc_info=exc)
    return JSONResponse(
        status_code=422,
        content={"detail": "A value in the request is out of range", "code": "invalid_value"},
    )


async def _integrity_error_handler(_: Request, exc: Exception) -> JSONResponse:
    """Two requests raced past the same check, e.g. a double click on Save."""
    logger.warning("conflicting write rejected by the database", exc_info=exc)
    return JSONResponse(
        status_code=409,
        content={
            "detail": "This conflicts with a change made at the same time; please try again",
            "code": "conflict",
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(DataError, _data_error_handler)
    app.add_exception_handler(IntegrityError, _integrity_error_handler)
