"""Sobres JSON-RPC 2.0 estrictos: cada sobre sólo tiene sus campos."""

from dataclasses import field
from enum import IntEnum
from typing import Literal

from pydantic import Field, JsonValue
from pydantic.dataclasses import dataclass

from .export import export_ts


class ErrorCode(IntEnum):
    PARSE_ERROR = -32700
    INVALID_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    INVALID_PARAMS = -32602
    INTERNAL_ERROR = -32603
    ROBOT_UNAVAILABLE = -32000


@export_ts
@dataclass(frozen=True)
class JsonRpcRequest:
    """Request con id obligatorio. Los campos extra (ej. `access_token`) se ignoran."""

    method: str
    id: str | int
    params: dict[str, JsonValue] = field(default_factory=dict)
    jsonrpc: Literal["2.0"] = "2.0"


@export_ts
@dataclass(frozen=True)
class JsonRpcErrorBody:
    code: int  # valores de ErrorCode
    message: str
    data: JsonValue | None = Field(default=None, exclude_if=lambda v: v is None)


@export_ts
@dataclass(frozen=True)
class JsonRpcFailure:
    error: JsonRpcErrorBody
    id: str | int | None
    jsonrpc: Literal["2.0"] = "2.0"
