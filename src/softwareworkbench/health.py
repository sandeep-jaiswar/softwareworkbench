"""Dependency-free health and readiness reporting for deployed workbenches."""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import Any


@dataclass(frozen=True)
class HealthCheck:
    """One deterministic operational check."""

    name: str
    status: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


@dataclass(frozen=True)
class HealthReport:
    """A serializable health response suitable for health/readiness endpoints."""

    status: str
    checks: tuple[HealthCheck, ...]

    @property
    def ready(self) -> bool:
        return self.status == "ok"

    def as_dict(self) -> dict[str, Any]:
        return {"status": self.status, "ready": self.ready,
                "checks": [check.as_dict() for check in self.checks]}


def check(workbench: Any) -> HealthReport:
    """Inspect local configuration without making network or model calls.

    A healthy result means the process can accept work. External dependencies
    such as OPA and model endpoints are intentionally reported as configured,
    not probed, so health checks remain fast and side-effect free.
    """

    checks: list[HealthCheck] = []
    policy = str(getattr(workbench, "policy_version", ""))
    checks.append(HealthCheck("policy", "ok" if policy.strip() else "error",
                              policy or "policy version is empty"))

    provider = getattr(workbench, "provider", None)
    checks.append(HealthCheck("provider", "ok" if provider is not None else "error",
                              type(provider).__name__ if provider is not None else "provider is not configured"))

    log = getattr(workbench, "log", None)
    try:
        events = log.all() if log is not None else ()
        detail = f"{len(events)} committed events"
        path = getattr(log, "path", None)
        if path is not None:
            path = os.fspath(path)
            if os.path.exists(path):
                if not os.path.isfile(path) or not os.access(path, os.W_OK):
                    raise OSError("event log file is not appendable")
            else:
                parent = os.path.dirname(path) or "."
                if not os.path.isdir(parent) or not os.access(parent, os.W_OK):
                    raise OSError("event log directory is not writable")
            detail = f"{detail}; durable path configured"
        checks.append(HealthCheck("event_log", "ok", detail))
    except Exception as exc:
        checks.append(HealthCheck("event_log", "error", type(exc).__name__))

    try:
        tool_count = len(workbench.tools.list_tools())
        checks.append(HealthCheck("tools", "ok", f"{tool_count} registered tools"))
    except Exception as exc:
        checks.append(HealthCheck("tools", "error", type(exc).__name__))

    status = "ok" if all(item.status == "ok" for item in checks) else "error"
    return HealthReport(status, tuple(checks))
