"""Results schema for arena runs.

Stdlib only. Every artifact the runner writes is described here, so the shape of
results is defined in one place rather than implied by whatever the runner
happened to emit.

Design rule: a result must be enough to *reproduce* the run that produced it.
That means every episode records the seed it was given and the versioned
identity of both the agent and the task. A result without provenance is an
anecdote, not a measurement.
"""

from __future__ import annotations

import dataclasses
import json
import platform
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

SCHEMA_VERSION = "1.0"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class StepRecord:
    """One agent turn inside an episode."""

    index: int
    observation: dict[str, Any]
    action: dict[str, Any]
    reward: float = 0.0
    info: dict[str, Any] = field(default_factory=dict)


@dataclass
class EpisodeResult:
    """One (agent, task, seed) triple played to completion.

    `status` is the honest outcome of the episode:
      completed - the task ran to a terminal state
      truncated - hit the step limit before terminating
      error     - the agent or task raised; `error` holds the repr
    """

    agent: str
    agent_version: str
    task: str
    task_version: str
    seed: int
    score: float
    status: str = "completed"
    steps: int = 0
    duration_s: float = 0.0
    error: str | None = None
    trace: list[StepRecord] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, *, include_trace: bool = True) -> dict[str, Any]:
        d = dataclasses.asdict(self)
        if not include_trace:
            d.pop("trace", None)
        return d


@dataclass
class RunResult:
    """A whole invocation of the runner: many episodes, plus provenance."""

    episodes: list[EpisodeResult] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION
    started_at: str = field(default_factory=_utc_now)
    finished_at: str | None = None
    runner_seed: int | None = None
    environment: dict[str, str] = field(
        default_factory=lambda: {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
        }
    )

    # -- aggregation -------------------------------------------------------

    def leaderboard(self) -> list[dict[str, Any]]:
        """Mean score per agent, best first.

        Errored episodes are counted in `episodes` and surfaced in `errors`,
        but excluded from `mean_score` — averaging in a crash as a zero would
        silently conflate "failed to run" with "ran and scored nothing".
        """
        by_agent: dict[str, list[EpisodeResult]] = {}
        for ep in self.episodes:
            by_agent.setdefault(ep.agent, []).append(ep)

        rows = []
        for agent, eps in by_agent.items():
            scored = [e for e in eps if e.status != "error"]
            rows.append(
                {
                    "agent": agent,
                    "episodes": len(eps),
                    "errors": len(eps) - len(scored),
                    "mean_score": (
                        round(sum(e.score for e in scored) / len(scored), 4)
                        if scored
                        else None
                    ),
                    "total_steps": sum(e.steps for e in eps),
                }
            )
        rows.sort(key=lambda r: (r["mean_score"] is not None, r["mean_score"] or 0), reverse=True)
        return rows

    # -- serialisation -----------------------------------------------------

    def to_dict(self, *, include_trace: bool = True) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "runner_seed": self.runner_seed,
            "environment": self.environment,
            "leaderboard": self.leaderboard(),
            "episodes": [e.to_dict(include_trace=include_trace) for e in self.episodes],
        }

    def to_json(self, *, include_trace: bool = True, indent: int = 2) -> str:
        return json.dumps(self.to_dict(include_trace=include_trace), indent=indent)

    def to_markdown(self) -> str:
        rows = self.leaderboard()
        out = [
            "# Arena results",
            "",
            f"_schema {self.schema_version} · started {self.started_at}_",
            "",
            "| Agent | Episodes | Errors | Mean score | Steps |",
            "| ----- | -------: | -----: | ---------: | ----: |",
        ]
        for r in rows:
            score = "—" if r["mean_score"] is None else f"{r['mean_score']:.4f}"
            out.append(
                f"| `{r['agent']}` | {r['episodes']} | {r['errors']} | "
                f"{score} | {r['total_steps']} |"
            )
        if not rows:
            out.append("| _no episodes_ | | | | |")
        out.append("")
        return "\n".join(out)
