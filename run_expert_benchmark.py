"""
Script to demonstrate end-to-end task generation and benchmarking for 
Cross-App and Expert-level difficulties to highlight project diversity.
"""
import asyncio
import os
import argparse
from plato.v2 import AsyncPlato, Env
from dotenv import load_dotenv

from task_templates import (
    instantiate_task,
    DifficultyLevel,
    CrossAppEscalationChainTemplate,
    CrossAppTeamRosterTemplate,
    LeadConversionCountTemplate,
    AccountTotalRevenueTemplate
)
from task_runner import (
    seed_task_batch, 
    run_benchmark, 
    save_tasks, 
    print_benchmark_report, 
    save_benchmark_results
)

load_dotenv(dotenv_path=".env")

async def run_standout_benchmark(num_trials: int = 8, concurrency: int = 2):
    """
    To address the lack of Cross-App and Expert tasks in the baseline tests, this runs 
    a specialized Pass@K benchmark focused exactly on those harder templates.
    """
    print(f"Generating 4 explicit Stand-Out Tasks (Expert/Hard) for benchmarking...")

    # Instantiate four distinctly different and difficult tasks:
    tasks_to_generate = [
        # Cross App Setup (Expert)
        instantiate_task(CrossAppEscalationChainTemplate(), DifficultyLevel.EXPERT, seed=401),
        
        # Cross App Roster (Hard) 
        instantiate_task(CrossAppTeamRosterTemplate(), DifficultyLevel.HARD, seed=402),

        # Pure Math/Date Conversion (Expert)
        instantiate_task(LeadConversionCountTemplate(), DifficultyLevel.EXPERT, seed=403),
        
        # Aggregation Scale Math (Hard)
        instantiate_task(AccountTotalRevenueTemplate(), DifficultyLevel.HARD, seed=404)
    ]

    print(f"Instantiated {len(tasks_to_generate)} tasks.")
    
    # 1. Seeding Data
    print("Seeding tasks across required sandboxes (ESPoCRM and/or Mattermost)...")
    seeded_tasks = await seed_task_batch(tasks_to_generate, concurrency=2)
    save_tasks(seeded_tasks)
    
    # 2. Benchmark Runner
    print(f"\nRunning Full Benchmark on {len(seeded_tasks)} tasks with {num_trials} trials each (Total: {len(seeded_tasks) * num_trials} trials)")
    
    results = await run_benchmark(
        seeded_tasks,
        num_trials=num_trials,
        model_name="anthropic/claude-sonnet-4-5",
        task_concurrency=concurrency,
        trial_concurrency=concurrency,
    )
    
    # 3. Output Pass@K reports
    print_benchmark_report(results, k_values=[1, 4, 8])
    save_benchmark_results(results, path="expert_benchmark_results.json")
    
    print("\nBenchmark Evaluation Complete!")
    print("If you have `rich` installed, you can visualize these results by pointing the visualize script at `expert_benchmark_results.json`:")
    print("    uv run python visualize_benchmark.py")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Standout Deep Benchmark (Hard/Expert + CrossApp).")
    parser.add_argument("--trials", type=int, default=8, help="Number of trials to run per task for reliable Pass@K")
    parser.add_argument("--concurrency", type=int, default=2, help="Amount of agent sessions to run concurrently")
    args = parser.parse_args()

    asyncio.run(run_standout_benchmark(num_trials=args.trials, concurrency=args.concurrency))
