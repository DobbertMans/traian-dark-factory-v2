"""The error every refused request turns into (§4)."""
from __future__ import annotations


class ApiError(Exception):
    """A refusal with the HTTP status and error code the specification names."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    @property
    def payload(self) -> dict[str, dict[str, str]]:
        return {"error": {"code": self.code, "message": self.message}}


def validation_failed(message: str) -> ApiError:
    return ApiError(422, "validation_failed", message)


def not_found(message: str) -> ApiError:
    return ApiError(404, "not_found", message)


def conflict(code: str, message: str) -> ApiError:
    return ApiError(409, code, message)
