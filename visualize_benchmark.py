import json
import os
from collections import defaultdict
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich import box
import sys

def render_benchmark_visualization(results_file):
    console = Console()
    
    if not os.path.exists(results_file):
        console.print(f"[red]Error: Results file '{results_file}' not found.[/red]")
        return
        
    with open(results_file, "r") as f:
        data = json.load(f)
        
    results = data.get("results", [])
    if not results:
        console.print("[yellow]No benchmark results found in file.[/yellow]")
        return

    # Title Panel
    title = Text("Plato Scale Templates Benchmark", justify="center", style="bold cyan")
    console.print()
    console.print(Panel(title, box=box.DOUBLE_EDGE, expand=False))
    console.print()

    # Main Metrics Table
    table = Table(
        title="[bold]Per-Task Evaluation Results[/bold]", 
        box=box.SIMPLE_HEAVY, 
        header_style="bold magenta",
        title_justify="left"
    )
    
    table.add_column("Task ID", style="cyan", no_wrap=True)
    table.add_column("Difficulty", style="yellow")
    table.add_column("Success Rate", justify="right")
    table.add_column("Pass@1", justify="right")
    table.add_column("Pass@4", justify="right")
    table.add_column("Pass@8", justify="right")

    difficulties = defaultdict(list)
    templates = defaultdict(list)
    k_vals = {"pass@1": [], "pass@4": [], "pass@8": []}

    for res in results:
        task_info = res.get("task", {})
        task_id = task_info.get("task_id", "Unknown")
        diff = task_info.get("difficulty_name", "UNKNOWN")
        passed = res.get("num_passed", 0)
        total = res.get("num_trials", 1)
        
        # Color difficulty
        diff_color = {
            "EASY": "green", 
            "MEDIUM": "blue", 
            "HARD": "dark_orange", 
            "EXPERT": "red"
        }.get(diff, "white")
        
        styled_diff = f"[bold {diff_color}]{diff}[/]"
        
        # Color success
        success_ratio = passed / total if total > 0 else 0
        success_color = "green" if success_ratio == 1.0 else "red" if success_ratio == 0 else "yellow"
        styled_success = f"[{success_color}]{passed}/{total}[/]"
        
        p1 = res.get("pass_at_1", 0.0)
        p4 = res.get("pass_at_4", 0.0)
        p8 = res.get("pass_at_8", 0.0)
        
        difficulties[diff].append(p1)
        
        # Group by template by stripping difficulty and seed from task_id
        # e.g. espocrm_highest_value_opportunity_easy_000100 -> espocrm_highest_value_opportunity
        parts = task_id.split('_')
        # find the difficulty part and slice before it
        template_id = task_id
        for d in ["easy", "medium", "hard", "expert"]:
            if d in parts:
                idx = parts.index(d)
                template_id = "_".join(parts[:idx])
                break
        templates[template_id].append(p1)
        
        k_vals["pass@1"].append(p1)
        k_vals["pass@4"].append(p4)
        k_vals["pass@8"].append(p8)

        # Color P@K
        styled_p1 = f"[{'green' if p1 > 0 else 'red'}]{p1:.2f}[/]"
        styled_p4 = f"[{'green' if p4 > 0 else 'red'}]{p4:.2f}[/]"
        styled_p8 = f"[{'green' if p8 > 0 else 'red'}]{p8:.2f}[/]"

        table.add_row(task_id, styled_diff, styled_success, styled_p1, styled_p4, styled_p8)

    console.print(table)
    console.print()

    # Create Summary Tables
    # 1. By Difficulty
    diff_table = Table(box=box.MINIMAL_DOUBLE_HEAD, header_style="bold yellow", title="[bold]Aggregated by Difficulty[/bold]", title_justify="left")
    diff_table.add_column("Difficulty Level")
    diff_table.add_column("Avg Pass@1", justify="right")
    diff_table.add_column("Tasks", justify="right")
    
    for diff, scores in difficulties.items():
        avg = sum(scores) / len(scores)
        diff_table.add_row(diff, f"{avg:.2f}", str(len(scores)))
        
    # 2. Overall
    overall_table = Table(box=box.MINIMAL_DOUBLE_HEAD, header_style="bold green", title="[bold]Overall Performance[/bold]", title_justify="left")
    overall_table.add_column("Metric")
    overall_table.add_column("Average", justify="right")
    
    for k, scores in k_vals.items():
        if scores:
            avg = sum(scores) / len(scores)
            overall_table.add_row(k.capitalize(), f"{avg:.3f}")
            
    # Print them side by side or sequentially
    console.print(diff_table)
    console.print(overall_table)

if __name__ == "__main__":
    file_path = sys.argv[1] if len(sys.argv) > 1 else "benchmark_results.json"
    render_benchmark_visualization(file_path)
