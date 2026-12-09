from functools import partial
from typing import Any

from pydantic import BeforeValidator


def nonblank(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonblank string")
    return value


def nonblank_path(value: Any, field: str) -> str:
    segment = nonblank(value, field)
    if segment in (".", "..") or "/" in segment or "\\" in segment:
        raise ValueError(f"{field} must be a single URL path segment")
    return segment


def nonblank_path_arg(field: str) -> BeforeValidator:
    return BeforeValidator(partial(nonblank_path, field=field))
