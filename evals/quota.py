"""Reads from each model answer how many requests the free quota still allows."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

_HEADER = "x-ratelimit-remaining-requests"


@contextmanager
def watch_requests() -> Iterator[Callable[[], int | None]]:
    """While open, a function that gives the last number the provider reported."""
    import litellm

    original = litellm.completion
    left: int | None = None

    def completion(*args: Any, **kwargs: Any) -> Any:
        nonlocal left
        response = original(*args, **kwargs)
        headers = (getattr(response, "_hidden_params", None) or {}).get("additional_headers") or {}
        for name, value in headers.items():
            if str(name).lower().endswith(_HEADER) and str(value).isdigit():
                left = int(value)
        return response

    litellm.completion = completion
    try:
        yield lambda: left
    finally:
        litellm.completion = original
