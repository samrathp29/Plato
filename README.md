# Plato Take-Home: Scalable Task Generation System

This repository implements a **Scalable Task Generation Pipeline** for the Plato AI agent benchmarking platform. It programmatically generates challenging, verifiable tasks for AI agents running in sandboxed browser environments (ESPoCRM and Mattermost), orchestrates data seeding via the Datagen API, executes agents using the Chronos Sandbox, and fully automates the evaluation of outputs.

---

## Quick Start

Ensure you have Python 3.12+ and `uv` installed.

```bash
# 1. Install dependencies
uv sync

# 2. Set up environment variables
# Ensure your .env file is populated with:
# PLATO_API_KEY=...
# ANTHROPIC_API_KEY=...
# DATAGEN_API_KEY=...
# DATAGEN_USER_EMAIL=...
# DATAGEN_PLATO_API_KEY=...

# 3. Generate and seed tasks into sandbox environments
uv run python main.py

# 4. Run a benchmark (4 tasks x 8 trials, Expert/Hard + Cross-App):
uv run python run_expert_benchmark.py --trials 8 --concurrency 2
```

Other available scripts:
```bash
# Visualize benchmark results
uv run python visualize_benchmark.py expert_benchmark_results.json

# List all registered templates
uv run python -c "from task_templates import TEMPLATE_REGISTRY; print(f'Loaded {len(TEMPLATE_REGISTRY)} templates.')"

# Run unit tests on verification functions
uv run pytest test_verifiers.py
```

---

## Architecture

The system is separated into three core modules:

1. **Task Engine** (`task_templates.py`):
   - **Template Registry:** 12 distinct `TaskTemplate` classes spanning Single-App (ESPoCRM) and Cross-App (ESPoCRM + Mattermost) flows.
   - **Data Generators:** Each template dynamically yields parameters (`generate_params`), seeding commands (`build_datagen_commands`), ground truth (`extract_answer`), and the prompt (`build_prompt`).
   - **Verifiers:** Evaluate agent output against ground truth via exact match, numeric tolerance, or set comparison.

2. **Benchmark Orchestrator** (`task_runner.py`):
   - Asynchronously seeds task data using `DatagenSession` and dispatches trials via `WorldsClient`.
   - Computes Pass@K metrics using unbiased estimation.
   - Tasks are serialized to `task_catalog/*.json` to avoid re-seeding if trials fail mid-run.

3. **Entry Points**:
   - `main.py` — Task generation and data seeding workflows (`generate_and_seed_tasks`, `seed_missing_templates`, `e2e_single_task`).
   - `run_expert_benchmark.py` — End-to-end benchmark: generates tasks, seeds data, runs trials, and reports Pass@K results.

---

## Alignment with Success Criteria

### 1. Scalability
`generate_task_batch(count=N)` selects from 12 templates and assigns stochastic parameters (randomized names, varied amounts, customized dates), producing arbitrarily many unique task variations.

### 2. Difficulty
Difficulty scales across 4 levels (`EASY`, `MEDIUM`, `HARD`, `EXPERT`) along three axes:
- **Indirection:** Direct value lookups (EASY) to multi-hop reasoning chains (EXPERT requires 4+ hops).
- **Distractors:** Higher difficulties inject more noise records requiring careful filtering.
- **Cross-App Logic:** Harder scenarios require bridging ESPoCRM and Mattermost data via shared identifiers.

### 3. Realistic
Templates model real business workflows: revenue aggregation, SLA escalation tracking, lead conversion analysis, task audits — the kind of cross-referencing RevOps and Support teams do daily.

### 4. Objective
Ground truth is computed deterministically during parameter generation, before any sandbox is launched. Verification uses programmatic operators (`set_equals`, `numeric_tolerance`, exact match) with no subjective judgment.

### 5. Unambiguous
`generate_params()` logic enforces unique answers — e.g., ensuring target values strictly exceed all others by a guaranteed margin to prevent ties.

### 6. Diversity
12 templates cover a full matrix of agent capabilities:
- **Aggregation** — max, sum, group-by queries
- **Math/Arithmetic** — elapsed time calculations, SLA metrics
- **Data Filtering** — temporal and conditional filtering
- **Cross-App** — bridging CRM + Mattermost via linked identifiers
- **Listing/Set Matching** — roster compilation, multi-set intersection
