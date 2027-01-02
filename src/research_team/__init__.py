"""Multi-Agent Research Team.

An open-source research engine: agents with fixed jobs plan the questions, pick sentences
from web pages, write a report from them and check every statement against the page it
cites. It ships with a CLI and a web application (``research_team.web``).

The public surface of the package is intentionally small so that the workflow
can be embedded in larger systems (for example a web API or a background job
runner) without depending on CLI internals.
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "__version__",
    "AppConfig",
    "ResearchOptions",
    "ResearchResult",
    "RunControl",
    "ProgressEvent",
    "run_research_workflow",
    "ResearchTeamError",
    "ConfigError",
    "DependencyError",
    "WorkflowError",
    "RateLimitExceededError",
    "ProviderUnavailableError",
    "NoSourcesError",
    "WorkflowCancelledError",
    "WorkflowTimeoutError",
]

#: The single source of truth for the package version (read by pyproject.toml).
__version__ = "3.0.0rc1"


_EXCEPTION_NAMES = frozenset(
    {
        "ResearchTeamError",
        "ConfigError",
        "DependencyError",
        "WorkflowError",
        "RateLimitExceededError",
        "ProviderUnavailableError",
        "NoSourcesError",
        "WorkflowCancelledError",
        "WorkflowTimeoutError",
    }
)


def __getattr__(name: str) -> Any:
    """Lazily expose the public API without importing heavy dependencies eagerly.

    Importing :mod:`research_team` should be cheap (for example to read
    :data:`__version__`), so everything else is only loaded when it is accessed.
    """
    if name == "AppConfig":
        from .config import AppConfig

        return AppConfig
    if name in {"ResearchResult", "ResearchOptions", "run_research_workflow"}:
        from . import workflow

        return getattr(workflow, name)
    if name in {"RunControl", "ProgressEvent"}:
        from . import progress

        return getattr(progress, name)
    if name in _EXCEPTION_NAMES:
        from . import exceptions

        return getattr(exceptions, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
