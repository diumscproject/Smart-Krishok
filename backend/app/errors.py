"""Uniform error envelope: {"error": {"code": ..., "message": ..., ...extra}}."""
from typing import Any, Optional


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, **extra: Any):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.extra = extra

    def body(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, **self.extra}}


def not_found(what: str, ident: Optional[Any] = None) -> AppError:
    return AppError(404, "NOT_FOUND", f"{what} not found" + (f": {ident}" if ident is not None else ""))


def to_json(data: Any) -> Any:
    """JSON-encode with money as exact strings (e.g. "1350.00"), matching the response models."""
    from decimal import Decimal
    from fastapi.encoders import jsonable_encoder
    return jsonable_encoder(data, custom_encoder={Decimal: lambda d: str(d)})
