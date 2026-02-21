"""Benchmark Orchestration for Plato Task Generation.

Handles seeding data into environments, running agent trials,
computing pass@k metrics, and persistence.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from datagen_client import DatagenEnvSpec, DatagenSession
from task_templates import TaskInstance, verify_task
from worlds_client import WorldsClient

PLATO_API_KEY = os.getenv("PLATO_API_KEY")

BASE_ARTIFACTS = {
    "espocrm": "56f85a14-8e82-4053-a7df-8490c31a14e3",
    "mattermost": "1b642f11-10a5-44cd-8b3f-cd5dbe7108de",
}


# ===================== Data Structures =====================

@dataclass
class TrialResult:
    task_id: str
    trial_index: int
    session_id: str
    agent_output: str | None
    passed: bool
    status: str  # "completed" | "failed" | "timeout"
    duration_seconds: float
    error: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "trial_index": self.trial_index,
            "session_id": self.session_id,
            "agent_output": self.agent_output,
            "passed": self.passed,
            "status": self.status,
            "duration_seconds": self.duration_seconds,
            "error": self.error,
        }


@dataclass
class TaskBenchmarkResult:
    task: TaskInstance
    trials: list[TrialResult] = field(default_factory=list)

    @property
    def num_trials(self) -> int:
        return len(self.trials)

    @property
    def num_passed(self) -> int:
        return sum(1 for t in self.trials if t.passed)

    def pass_at_k(self, k: int) -> float:
        """Unbiased pass@k estimator: 1 - C(n-c, k) / C(n, k)."""
        n = self.num_trials
        c = self.num_passed
        if n < k:
            return float(c > 0)
        if c == 0:
            return 0.0
        if c >= n:
            return 1.0
        # 1 - C(n-c, k) / C(n, k)
        return 1.0 - math.comb(n - c, k) / math.comb(n, k)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": self.task.to_dict(),
            "trials": [t.to_dict() for t in self.trials],
            "num_trials": self.num_trials,
            "num_passed": self.num_passed,
            "pass_at_1": self.pass_at_k(1),
            "pass_at_4": self.pass_at_k(4),
            "pass_at_8": self.pass_at_k(8),
        }


# ===================== Persistence =====================

def save_tasks(tasks: list[TaskInstance], directory: str = "task_catalog") -> None:
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    for task in tasks:
        filepath = path / f"{task.task_id}.json"
        filepath.write_text(json.dumps(task.to_dict(), indent=2))
        
    # Merge with existing index to prevent overwriting
    index_file = path / "_index.json"
    existing_tasks = []
    if index_file.exists():
        try:
            data = json.loads(index_file.read_text())
            if isinstance(data, list):
                existing_tasks = data
        except json.JSONDecodeError:
            pass

    tasks_dict = {t.get("task_id"): t for t in existing_tasks if isinstance(t, dict) and "task_id" in t}
    for task in tasks:
        tasks_dict[task.task_id] = task.to_dict()
        
    merged_index = list(tasks_dict.values())
    index_file.write_text(json.dumps(merged_index, indent=2))
    
    print(f"Saved {len(tasks)} tasks to {directory}/")


def load_tasks(directory: str = "task_catalog") -> list[TaskInstance]:
    path = Path(directory)
    index_file = path / "_index.json"
    if index_file.exists():
        data = json.loads(index_file.read_text())
        return [TaskInstance.from_dict(d) for d in data]
    # Fallback: load individual files
    tasks = []
    for filepath in sorted(path.glob("*.json")):
        if filepath.name.startswith("_"):
            continue
        data = json.loads(filepath.read_text())
        tasks.append(TaskInstance.from_dict(data))
    return tasks


def save_benchmark_results(
    results: list[TaskBenchmarkResult],
    path: str = "benchmark_results.json",
) -> None:
    data = {
        "results": [r.to_dict() for r in results],
        "summary": _compute_summary(results),
    }
    Path(path).write_text(json.dumps(data, indent=2))
    print(f"Saved benchmark results to {path}")


def _compute_summary(results: list[TaskBenchmarkResult]) -> dict[str, Any]:
    if not results:
        return {}

    total_trials = sum(r.num_trials for r in results)
    total_passed = sum(r.num_passed for r in results)

    # Aggregate pass@k
    k_values = [1, 4, 8]
    aggregate_pass_at = {}
    for k in k_values:
        scores = [r.pass_at_k(k) for r in results]
        aggregate_pass_at[f"pass@{k}"] = sum(scores) / len(scores) if scores else 0.0

    # By difficulty
    by_difficulty: dict[str, list[float]] = {}
    for r in results:
        d = r.task.difficulty.name
        by_difficulty.setdefault(d, []).append(r.pass_at_k(1))

    difficulty_summary = {
        d: {"count": len(scores), "avg_pass@1": sum(scores) / len(scores)}
        for d, scores in by_difficulty.items()
    }

    # By template
    by_template: dict[str, list[float]] = {}
    for r in results:
        t = r.task.template_id
        by_template.setdefault(t, []).append(r.pass_at_k(1))

    template_summary = {
        t: {"count": len(scores), "avg_pass@1": sum(scores) / len(scores)}
        for t, scores in by_template.items()
    }

    return {
        "total_tasks": len(results),
        "total_trials": total_trials,
        "total_passed": total_passed,
        **aggregate_pass_at,
        "by_difficulty": difficulty_summary,
        "by_template": template_summary,
    }


# ===================== Seeding Pipeline =====================

async def seed_task_data(task: TaskInstance) -> TaskInstance:
    """Seed a single task's data into the environment and get artifact IDs."""
    envs = [
        DatagenEnvSpec(simulator=sim, artifact_id=BASE_ARTIFACTS.get(sim))
        for sim in task.simulators
    ]

    print(f"Seeding task {task.task_id} ({len(envs)} envs, {len(task.datagen_commands)} commands)...")

    async with DatagenSession(envs=envs) as session:
        for i, command in enumerate(task.datagen_commands):
            print(f"  Command {i+1}/{len(task.datagen_commands)}...")
            await session.send_and_wait(command, timeout=900)

        result = await session.stop()

        if isinstance(result, dict):
            task.artifact_ids = result
        else:
            task.artifact_ids = {task.simulators[0]: result}

    print(f"  Seeded: {task.artifact_ids}")
    return task


async def seed_task_batch(
    tasks: list[TaskInstance],
    concurrency: int = 3,
) -> list[TaskInstance]:
    """Seed multiple tasks with bounded concurrency."""
    semaphore = asyncio.Semaphore(concurrency)

    async def _seed_one(task: TaskInstance) -> TaskInstance:
        async with semaphore:
            return await seed_task_data(task)

    results = await asyncio.gather(*[_seed_one(t) for t in tasks], return_exceptions=True)

    seeded = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            print(f"ERROR seeding {tasks[i].task_id}: {result}")
        else:
            seeded.append(result)

    print(f"Successfully seeded {len(seeded)}/{len(tasks)} tasks")
    return seeded


# ===================== Trial Execution =====================

async def run_single_trial(
    task: TaskInstance,
    trial_index: int,
    model_name: str = "anthropic/claude-sonnet-4-5",
    max_turns: int = 100,
    timeout: float = 1800.0,
) -> TrialResult:
    """Run a single agent trial for a task."""
    start = time.monotonic()
    session_id = ""
    agent_output = None
    status = "failed"
    error = None

    try:
        envs = [
            {
                "type": "artifact",
                "artifact_id": task.artifact_ids[sim],
                "alias": sim,
            }
            for sim in task.simulators
        ]

        async with WorldsClient(api_key=PLATO_API_KEY) as client:
            launch_result = await client.launch(
                envs=envs,
                instruction=task.prompt,
                agent_image="computer-use-agent:3.2.0",
                agent_config={
                    "model_name": model_name,
                    "max_turns": max_turns,
                },
                world_package="plato-world-cua-benchmark:3.0.15",
                login_flow=True,
                use_extension_recorder=False,
                record_session=True,
            )

            session_id = launch_result["session_id"]
            print(f"  Trial {trial_index}: session={session_id}")

            try:
                completion = await client.wait_for_completion(session_id, timeout=timeout)
                status = completion["status"]
                error = completion.get("error")
            except TimeoutError:
                status = "timeout"
                error = f"Timed out after {timeout}s"

            agent_output = await client.get_agent_output(session_id)

    except Exception as e:
        status = "failed"
        error = str(e)

    duration = time.monotonic() - start
    passed = verify_task(task, agent_output) if agent_output else False

    return TrialResult(
        task_id=task.task_id,
        trial_index=trial_index,
        session_id=session_id,
        agent_output=agent_output,
        passed=passed,
        status=status,
        duration_seconds=duration,
        error=error,
    )


async def run_trials_for_task(
    task: TaskInstance,
    num_trials: int = 8,
    concurrency: int = 2,
    model_name: str = "anthropic/claude-sonnet-4-5",
    max_turns: int = 100,
    timeout: float = 1800.0,
) -> TaskBenchmarkResult:
    """Run multiple trials for a single task."""
    print(f"\nRunning {num_trials} trials for {task.task_id}...")
    semaphore = asyncio.Semaphore(concurrency)

    async def _run_one(trial_index: int) -> TrialResult:
        async with semaphore:
            return await run_single_trial(
                task, trial_index, model_name, max_turns, timeout,
            )

    trials = await asyncio.gather(*[_run_one(i) for i in range(num_trials)])

    result = TaskBenchmarkResult(task=task, trials=list(trials))
    print(
        f"  {task.task_id}: {result.num_passed}/{result.num_trials} passed, "
        f"pass@1={result.pass_at_k(1):.2f}"
    )
    return result


# ===================== Benchmark Runner =====================

async def run_benchmark(
    tasks: list[TaskInstance],
    num_trials: int = 8,
    model_name: str = "anthropic/claude-sonnet-4-5",
    task_concurrency: int = 2,
    trial_concurrency: int = 2,
    max_turns: int = 100,
    timeout: float = 1800.0,
) -> list[TaskBenchmarkResult]:
    """Run the full benchmark across all tasks."""
    print(f"\n{'='*60}")
    print(f"BENCHMARK: {len(tasks)} tasks x {num_trials} trials")
    print(f"Model: {model_name}")
    print(f"{'='*60}\n")

    semaphore = asyncio.Semaphore(task_concurrency)

    async def _run_task(task: TaskInstance) -> TaskBenchmarkResult:
        async with semaphore:
            return await run_trials_for_task(
                task, num_trials, trial_concurrency, model_name, max_turns, timeout,
            )

    results = await asyncio.gather(*[_run_task(t) for t in tasks])
    return list(results)


def print_benchmark_report(
    results: list[TaskBenchmarkResult],
    k_values: list[int] | None = None,
) -> None:
    """Print a formatted benchmark report."""
    if k_values is None:
        k_values = [1, 4, 8]

    print(f"\n{'='*80}")
    print("BENCHMARK REPORT")
    print(f"{'='*80}\n")

    # Per-task results
    print(f"{'Task ID':<55} {'Diff':<7} {'Pass':>5} {'Total':>5}", end="")
    for k in k_values:
        print(f" {'p@'+str(k):>6}", end="")
    print()
    print("-" * (73 + 7 * len(k_values)))

    for r in results:
        print(
            f"{r.task.task_id:<55} "
            f"{r.task.difficulty.name:<7} "
            f"{r.num_passed:>5} "
            f"{r.num_trials:>5}",
            end="",
        )
        for k in k_values:
            print(f" {r.pass_at_k(k):>6.2f}", end="")
        print()

    # Aggregate by difficulty
    print(f"\n{'--- By Difficulty ---'}")
    by_diff: dict[str, list[TaskBenchmarkResult]] = {}
    for r in results:
        by_diff.setdefault(r.task.difficulty.name, []).append(r)

    for diff_name in ["EASY", "MEDIUM", "HARD", "EXPERT"]:
        if diff_name not in by_diff:
            continue
        group = by_diff[diff_name]
        print(f"  {diff_name:<8}", end="")
        for k in k_values:
            avg = sum(r.pass_at_k(k) for r in group) / len(group)
            print(f"  avg_p@{k}={avg:.2f}", end="")
        print(f"  (n={len(group)})")

    # Aggregate by template
    print(f"\n{'--- By Template ---'}")
    by_tmpl: dict[str, list[TaskBenchmarkResult]] = {}
    for r in results:
        by_tmpl.setdefault(r.task.template_id, []).append(r)

    for tmpl_id, group in by_tmpl.items():
        print(f"  {tmpl_id:<45}", end="")
        for k in k_values:
            avg = sum(r.pass_at_k(k) for r in group) / len(group)
            print(f"  avg_p@{k}={avg:.2f}", end="")
        print(f"  (n={len(group)})")

    # Overall
    print(f"\n{'--- Overall ---'}")
    for k in k_values:
        avg = sum(r.pass_at_k(k) for r in results) / len(results) if results else 0
        print(f"  avg_pass@{k} = {avg:.3f}")

    print(f"\n{'='*80}")
