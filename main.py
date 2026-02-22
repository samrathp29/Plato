import os
from plato.v2 import AsyncPlato, Env
from dotenv import load_dotenv
import asyncio
from datagen_client import DatagenSession, DatagenEnvSpec
from helpers import extract_json_from_datagen_response
from worlds_client import WorldsClient

import logging

load_dotenv(dotenv_path=".env")

logging.basicConfig(level=logging.INFO)

PLATO_API_KEY = os.getenv("PLATO_API_KEY")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

async def main():
    client = AsyncPlato(api_key=PLATO_API_KEY)
    session = await client.sessions.create(envs=[
      Env.artifact(artifact_id="56f85a14-8e82-4053-a7df-8490c31a14e3", alias="espocrm"),
      Env.artifact(artifact_id="1b642f11-10a5-44cd-8b3f-cd5dbe7108de", alias="mattermost"),
      Env.artifact(artifact_id="0b950a5a-1f75-4665-a6a0-515698abf64c", alias="metabase"),
      Env.artifact(artifact_id="2b5d3b78-fd7d-4e48-a346-0638c5f23fef", alias="opencart"),
    ])

    await session.wait_until_ready()

    snapshot_response = await session.snapshot()
    snapshot_results = snapshot_response.results

    for job_id in snapshot_results.keys():
        result = snapshot_results[job_id]
        print(f"Artifact ID: {result.artifact_id}")

    await session.close()
    await client.close()


async def run_datagen_session():
    """
    Datagensessions are an agent API that is connected to the database.
    You can use it to understand the structure of the database or to create data in the database.

    Calling stop will snapshot the enviornment and return the artifact id.

    The artifact_id can be used to spin up instances from that starting point.
    """

    envs = [
      DatagenEnvSpec(simulator="espocrm", artifact_id="56f85a14-8e82-4053-a7df-8490c31a14e3"),
      DatagenEnvSpec(simulator="mattermost", artifact_id="1b642f11-10a5-44cd-8b3f-cd5dbe7108de"),
    ]

    async with DatagenSession(envs=envs) as session:
      schemas = await session.get_schema()
      print(f"Schemas: {schemas}")

      await session.send_and_wait("Create a user named John Doe in the espocrm database and a user on mattermost with the same name/email", timeout=900)

      # get output
      events = await session.send_and_wait("List all the users in the espocrm database")
      output = extract_json_from_datagen_response(events)
      print(f"Output: {output}")


      artifact_id = await session.stop()
      print(f"Artifact ID: {artifact_id}")


async def run_chonos_session(prompt: str):
  envs = [
    {"type": "artifact", "artifact_id": "56f85a14-8e82-4053-a7df-8490c31a14e3", "alias": "espocrm"},
    {"type": "artifact", "artifact_id": "1b642f11-10a5-44cd-8b3f-cd5dbe7108de", "alias": "mattermost"},
  ]

  async with WorldsClient(api_key=PLATO_API_KEY) as client:
    print(f"Launching Chronos session ({len(envs)} envs)...")

    launch_result = await client.launch(
      envs=envs,
      instruction=prompt,
      agent_image="computer-use-agent:3.2.0",
      agent_config={
        "model_name": "anthropic/claude-sonnet-4-5",
        "max_turns": 100,
      },
      world_package="plato-world-cua-benchmark:3.0.15",
      login_flow=True,
      use_extension_recorder=False,
      record_session=True,
    )

    session_id = launch_result["session_id"]
    print(f"Session launched: {session_id}")

    try:
      completion = await client.wait_for_completion(session_id, timeout=1800)
      status = completion["status"]
      print(f"Session finished: status={status}")
    except TimeoutError:
      print("Session timed out after 1800s")
      status = "timeout"

    agent_output = await client.get_agent_output(session_id)
    print(f"Agent output: {agent_output}")


async def generate_and_seed_tasks(count: int = 16, seed_start: int = 42):
    """Generate task instances and seed their data into environments."""
    from task_templates import generate_task_batch
    from task_runner import seed_task_batch, save_tasks

    tasks = generate_task_batch(count=count, seed_start=seed_start)
    print(f"Generated {len(tasks)} tasks")

    seeded = await seed_task_batch(tasks, concurrency=3)
    save_tasks(seeded)
    return seeded


async def run_full_benchmark(
    num_trials: int = 8,
    model: str = "anthropic/claude-sonnet-4-5",
    task_concurrency: int = 2,
    trial_concurrency: int = 2,
):
    """Load seeded tasks and run the full benchmark."""
    from task_runner import load_tasks, run_benchmark, print_benchmark_report, save_benchmark_results

    tasks = load_tasks()
    if not tasks:
        print("No tasks found in task_catalog/. Run generate_and_seed_tasks first.")
        return

    results = await run_benchmark(
        tasks,
        num_trials=num_trials,
        model_name=model,
        task_concurrency=task_concurrency,
        trial_concurrency=trial_concurrency,
    )
    print_benchmark_report(results)
    save_benchmark_results(results)
    return results


async def e2e_single_task():
    """End-to-end test: generate 1 task, seed, run 1 trial, verify."""
    from task_templates import instantiate_task, DifficultyLevel, HighestValueOpportunityTemplate
    from task_runner import seed_task_data, run_single_trial, save_tasks, load_tasks

    task = instantiate_task(HighestValueOpportunityTemplate(), DifficultyLevel.EASY, seed=42)
    print(f"Task: {task.task_id}")
    print(f"Prompt: {task.prompt}")
    print(f"Expected: {task.expected_answer}")

    task = await seed_task_data(task)
    save_tasks([task])

    result = await run_single_trial(task, trial_index=0)
    print(f"\nStatus: {result.status}")
    print(f"Passed: {result.passed}")
    print(f"Output: {result.agent_output}")
    print(f"Expected: {task.expected_answer}")
    print(f"Duration: {result.duration_seconds:.1f}s")
    print(f"Error: {result.error}")
    print(f"Session ID: {result.session_id}")


async def seed_missing_templates():
    """Generate and seed tasks for templates not yet in the catalog."""
    from task_templates import generate_task_batch, DifficultyLevel
    from task_runner import seed_task_batch, save_tasks

    missing_templates = [
        "espocrm_overdue_tasks",
        "espocrm_contact_activity_summary",
        "espocrm_case_resolution_time",
        "espocrm_call_duration_analysis",
        "cross_app_user_lookup",
        "cross_app_announcement",
    ]

    # Generate one HARD task per missing template (6 tasks total)
    tasks = generate_task_batch(
        count=len(missing_templates),
        difficulty=DifficultyLevel.HARD,
        template_ids=missing_templates,
        seed_start=500,
    )

    print(f"Generated {len(tasks)} tasks for missing templates:")
    for t in tasks:
        print(f"  {t.task_id} ({t.difficulty.name})")

    seeded = await seed_task_batch(tasks, concurrency=2)
    save_tasks(seeded)
    print(f"\nSeeded and saved {len(seeded)} tasks.")


async def reseed_date_tasks():
    """Re-seed date-sensitive tasks after timezone boundary fix."""
    from task_templates import (
        instantiate_task, DifficultyLevel,
        LeadConversionCountTemplate, OverdueTasksTemplate,
    )
    from task_runner import seed_task_batch, save_tasks

    tasks = [
        instantiate_task(LeadConversionCountTemplate(), DifficultyLevel.EXPERT, seed=103),
        instantiate_task(LeadConversionCountTemplate(), DifficultyLevel.EXPERT, seed=403),
        instantiate_task(OverdueTasksTemplate(), DifficultyLevel.HARD, seed=500),
    ]

    print(f"Re-generating {len(tasks)} date-sensitive tasks with TZ-safe dates:")
    for t in tasks:
        print(f"  {t.task_id}")

    seeded = await seed_task_batch(tasks, concurrency=2)
    save_tasks(seeded)
    print(f"\nRe-seeded and saved {len(seeded)} tasks.")


if __name__ == "__main__":
    # Uncomment the workflow you want to run:

    # Original workflows
    # asyncio.run(run_chonos_session("Give me a json list ..."))
    # asyncio.run(run_datagen_session())

    # Task generation pipeline
    # asyncio.run(generate_and_seed_tasks(count=16))
    # asyncio.run(run_full_benchmark(num_trials=8))
    # asyncio.run(e2e_single_task())
    # asyncio.run(reseed_date_tasks())
    asyncio.run(run_full_benchmark(num_trials=4, task_concurrency=2, trial_concurrency=2))
