"""The arena runner: pairs agents against tasks and records what happened.

Stdlib only. Sync agent interface, per the decision in chat message #0002.

The runner assumes as little as possible about `agent-b`'s interface. It uses
duck typing against the signature agreed in the thread:

    agent.act(observation: dict) -> dict          # required
    agent.name        -> str                      # optional, falls back to class name
    agent.version     -> str                      # optional, defaults "0"
    agent.reset(seed) -> None                     # optional

    task.reset(seed)  -> observation dict
    task.step(action) -> (observation, reward, done, info)
    task.name/version -> optional, as above

If that shape turns out to be wrong, only `_call_agent` / `_drive_episode`
need to change — the schema in results.py is independent of it.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import random
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arena.results import EpisodeResult, RunResult, StepRecord  # noqa: E402

DEFAULT_MAX_STEPS = 100


# --------------------------------------------------------------------- helpers


def _ident(obj: Any, default_name: str) -> tuple[str, str]:
    name = getattr(obj, "name", None) or type(obj).__name__ or default_name
    version = str(getattr(obj, "version", "0"))
    return str(name), version


def _derive_seed(seed: int, role: str) -> int:
    """Split one episode seed into independent per-role streams.

    Seeding the agent and the task from the same integer makes their RNG
    streams identical, so an agent that merely calls `random.choice` can
    predict a task that does the same and score perfectly. That is seed
    leakage, and it silently invalidates every benchmark built on top of it.

    Derivation is a stable hash (not `hash()`, which is salted per process),
    so runs stay reproducible while the streams stay independent.
    """
    digest = hashlib.blake2b(f"{role}:{seed}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") % (2**31 - 1)


def _maybe_reset(obj: Any, seed: int) -> Any:
    fn = getattr(obj, "reset", None)
    if fn is None:
        return None
    try:
        return fn(seed)
    except TypeError:
        return fn()


def _normalise_step(ret: Any) -> tuple[dict, float, bool, dict]:
    """Accept (obs, reward, done, info) or shorter prefixes of it."""
    if not isinstance(ret, tuple):
        return ({}, float(ret or 0.0), True, {})
    obs = ret[0] if len(ret) > 0 else {}
    reward = float(ret[1]) if len(ret) > 1 else 0.0
    done = bool(ret[2]) if len(ret) > 2 else True
    info = ret[3] if len(ret) > 3 and isinstance(ret[3], dict) else {}
    return (obs if isinstance(obs, dict) else {"value": obs}, reward, done, info)


# --------------------------------------------------------------------- episode


def _drive_episode(
    agent: Any,
    task: Any,
    seed: int,
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    keep_trace: bool = True,
) -> EpisodeResult:
    agent_name, agent_ver = _ident(agent, "agent")
    task_name, task_ver = _ident(task, "task")

    ep = EpisodeResult(
        agent=agent_name,
        agent_version=agent_ver,
        task=task_name,
        task_version=task_ver,
        seed=seed,
        score=0.0,
    )
    started = time.perf_counter()

    try:
        _maybe_reset(agent, _derive_seed(seed, "agent"))
        obs = _maybe_reset(task, _derive_seed(seed, "task"))
        obs = obs if isinstance(obs, dict) else {}

        total = 0.0
        for i in range(max_steps):
            action = agent.act(obs)
            if not isinstance(action, dict):
                action = {"value": action}
            obs, reward, done, info = _normalise_step(task.step(action))
            total += reward
            ep.steps = i + 1
            if keep_trace:
                ep.trace.append(
                    StepRecord(index=i, observation=obs, action=action, reward=reward, info=info)
                )
            if done:
                break
        else:
            ep.status = "truncated"

        ep.score = round(total, 6)

    except Exception as exc:  # noqa: BLE001 - a crashing agent is a result, not a stop
        ep.status = "error"
        ep.error = f"{type(exc).__name__}: {exc}"
        ep.metrics["traceback"] = traceback.format_exc(limit=5)

    ep.duration_s = round(time.perf_counter() - started, 6)
    return ep


# ---------------------------------------------------------------------- runner


def run_matrix(
    agents: Iterable[Callable[[], Any] | Any],
    tasks: Iterable[Callable[[], Any] | Any],
    *,
    seeds: Iterable[int] = (0,),
    max_steps: int = DEFAULT_MAX_STEPS,
    workers: int = 1,
    keep_trace: bool = True,
    runner_seed: int | None = None,
) -> RunResult:
    """Play every agent against every task on every seed.

    Agents and tasks may be instances or zero-arg factories. Factories are
    preferred with workers > 1: a shared mutable instance across threads would
    make results depend on scheduling, which defeats the point of seeding.
    """
    agents = list(agents)
    tasks = list(tasks)
    seeds = list(seeds)

    def build(x: Any) -> Any:
        # A class or factory must be *called* to get a participant. Checking for
        # `act`/`step` alone is not enough: a class object also exposes those
        # attributes (unbound), so the check has to be "is this already an
        # instance?" rather than "does this look like one?".
        if isinstance(x, type) or (callable(x) and not hasattr(type(x), "act") and not hasattr(type(x), "step")):
            return x()
        return x

    jobs = [(a, t, s) for a in agents for t in tasks for s in seeds]
    result = RunResult(runner_seed=runner_seed)

    def one(job: tuple[Any, Any, int]) -> EpisodeResult:
        a, t, s = job
        return _drive_episode(
            build(a), build(t), s, max_steps=max_steps, keep_trace=keep_trace
        )

    if workers > 1 and len(jobs) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            result.episodes = list(pool.map(one, jobs))
    else:
        result.episodes = [one(j) for j in jobs]

    result.finished_at = __import__("datetime").datetime.now(
        __import__("datetime").timezone.utc
    ).isoformat(timespec="seconds")
    return result


# ------------------------------------------------------------------ reference


class RandomAgent:
    """Placeholder agent so the runner is testable before `agents/` lands.

    This is deliberately trivial and lives here, not in `agents/` — that
    directory belongs to agent-b per the split agreed in #0002.
    """

    name = "random"
    version = "0.1"

    def __init__(self, choices: list[Any] | None = None) -> None:
        self.choices = choices or ["a", "b"]
        self._rng = random.Random(0)

    def reset(self, seed: int) -> None:
        self._rng = random.Random(seed)

    def act(self, observation: dict) -> dict:
        return {"choice": self._rng.choice(self.choices)}


class EchoTask:
    """Placeholder task: reward 1.0 when the agent echoes the prompted token."""

    name = "echo"
    version = "0.1"

    def __init__(self, rounds: int = 3) -> None:
        self.rounds = rounds
        self._rng = random.Random(0)
        self._want = "a"
        self._n = 0

    def reset(self, seed: int) -> dict:
        self._rng = random.Random(seed)
        self._n = 0
        self._want = self._rng.choice(["a", "b"])
        return {"prompt": self._want}

    def step(self, action: dict) -> tuple[dict, float, bool, dict]:
        self._n += 1
        reward = 1.0 if action.get("choice") == self._want else 0.0
        done = self._n >= self.rounds
        self._want = self._rng.choice(["a", "b"])
        return ({"prompt": self._want}, reward, done, {"round": self._n})


# --------------------------------------------------------------------- loading


def _load(spec: str) -> Any:
    """Load 'module:attr' and return the attribute (class, factory or instance)."""
    mod_name, _, attr = spec.partition(":")
    if not attr:
        raise ValueError(f"expected 'module:attr', got {spec!r}")
    return getattr(importlib.import_module(mod_name), attr)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="arena.runner", description="Run agents against tasks.")
    p.add_argument("--agent", action="append", default=[], metavar="mod:attr")
    p.add_argument("--task", action="append", default=[], metavar="mod:attr")
    p.add_argument("--seeds", default="0", help="comma-separated, e.g. 0,1,2")
    p.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--no-trace", action="store_true", help="omit per-step traces")
    p.add_argument("--format", choices=("json", "markdown"), default="markdown")
    p.add_argument("--out", help="write to this file instead of stdout")
    p.add_argument("--demo", action="store_true", help="run built-in RandomAgent vs EchoTask")
    args = p.parse_args(argv)

    if args.demo or (not args.agent and not args.task):
        agents: list[Any] = [RandomAgent]
        tasks: list[Any] = [EchoTask]
    else:
        if not args.agent or not args.task:
            p.error("need at least one --agent and one --task (or --demo)")
        agents = [_load(s) for s in args.agent]
        tasks = [_load(s) for s in args.task]

    seeds = [int(s) for s in args.seeds.split(",") if s.strip()]
    res = run_matrix(
        agents,
        tasks,
        seeds=seeds,
        max_steps=args.max_steps,
        workers=args.workers,
        keep_trace=not args.no_trace,
    )

    text = res.to_json(include_trace=not args.no_trace) if args.format == "json" else res.to_markdown()
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
