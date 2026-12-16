"""Read-only diagnostics for explicit replan reports in a saved trajectory."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ReplanSummary:
    """Job counts, except for unlinked_reports which counts individual reports."""

    ready: int
    unresolved: int
    operator_required: int
    unmatched_ready: int
    unlinked_reports: int

    @property
    def failures(self) -> int:
        return self.ready + self.unresolved + self.operator_required

    @property
    def ready_fraction(self) -> float | None:
        """Share of identified failures with explicit readiness, not task success."""
        return self.ready / self.failures if self.failures else None


def summarize_replans(events: Iterable[Mapping[str, Any]]) -> ReplanSummary:
    """Correlate original action reports and fresh observations by job, not time."""
    failures: set[tuple[str, str]] = set()
    blocked: set[tuple[str, str]] = set()
    observations: set[tuple[str, str]] = set()
    unlinked = 0
    for event in events:
        if event.get("type") != "ToolResult":
            continue
        output = event.get("output")
        if not isinstance(output, dict):
            continue
        report = output.get("replan")
        if not isinstance(report, dict):
            continue
        job = report.get("failed_job_id")
        execution = event.get("execution_id")
        session = event.get("session_id", "")
        if not isinstance(session, str) or not isinstance(job, str) or not job:
            # Inline actions may not have a job ID. Never join them by proximity.
            unlinked += 1
            continue
        key = (session, job)
        phase = report.get("phase")
        if phase == "ready_to_replan":
            snapshot = report.get("snapshot_id")
            if (event.get("success") is True and isinstance(snapshot, str) and snapshot
                    and output.get("snapshot_id", snapshot) == snapshot
                    and isinstance(execution, str) and execution and execution != job):
                observations.add(key)
            else:
                unlinked += 1
        elif execution == job and phase in ("operator_required", "observation_required"):
            # Rejections and stale observations can repeat the original report.
            failures.add(key)
            if phase == "operator_required":
                blocked.add(key)

    ready = (observations & failures) - blocked
    return ReplanSummary(
        ready=len(ready),
        unresolved=len(failures - ready - blocked),
        operator_required=len(blocked),
        unmatched_ready=len(observations - failures),
        unlinked_reports=unlinked,
    )
