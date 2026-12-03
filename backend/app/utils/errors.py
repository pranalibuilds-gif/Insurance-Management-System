from typing import Any

from flask import Flask, current_app, jsonify
from werkzeug.exceptions import HTTPException


class AppError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str = "application_error",
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details


class BadRequestError(AppError):
    def __init__(self, message: str = "Bad request.", details: Any = None) -> None:
        super().__init__(message, 400, "bad_request", details)


class UnauthorizedError(AppError):
    def __init__(
        self, message: str = "Authentication is required."
    ) -> None:
        super().__init__(message, 401, "unauthorized")


class ForbiddenError(AppError):
    def __init__(
        self, message: str = "You are not allowed to perform this action."
    ) -> None:
        super().__init__(message, 403, "forbidden")


class NotFoundError(AppError):
    def __init__(
        self, message: str = "The requested resource was not found."
    ) -> None:
        super().__init__(message, 404, "not_found")


class ConflictError(AppError):
    def __init__(
        self, message: str = "The request conflicts with current state."
    ) -> None:
        super().__init__(message, 409, "conflict")


class UnprocessableEntityError(AppError):
    def __init__(
        self,
        message: str = "The request could not be processed.",
        details: Any = None,
    ) -> None:
        super().__init__(message, 422, "unprocessable_entity", details)


def error_response(
    code: str, message: str, status_code: int, details: Any = None
):
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return jsonify({"error": error}), status_code


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(AppError)
    def handle_app_error(error: AppError):
        return error_response(
            error.code, error.message, error.status_code, error.details
        )

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        status_code = error.code or 500
        return error_response(
            error.name.lower().replace(" ", "_"),
            error.description,
            status_code,
        )

    @app.errorhandler(Exception)
    def handle_unexpected_error(_error: Exception):
        current_app.logger.exception("Unhandled application error")
        return error_response(
            "internal_server_error",
            "An unexpected error occurred.",
            500,
        )
