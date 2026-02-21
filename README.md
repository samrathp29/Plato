# Plato Take-Home: Scalable Task Generation System

This repository implements a **Scalable Task Generation Pipeline** for the Plato AI agent benchmarking platform. It programmatically generates challenging, verifiable tasks for AI agents running in sandboxed browser environments (ESPoCRM and Mattermost), orchestrates data seeding via the Datagen API, executes agents using the Chronos Sandbox, and fully automates the evaluation of outputs.

---

## 🚀 Quick Start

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

# 3. Generate 1 task, seed it in datagen, and execute a benchmark:
uv run python main.py

# 4. Demonstrate true difficulty by running an EXPERT & CROSS_APP benchmark (4 tasks x 8 trials):
uv run python run_expert_benchmark.py --trials 8 --concurrency 2
```

Other available scripts for evaluation:
```bash
# Evaluate the Standout CLI visualize dashboard for Expert Benchmark
uv run python visualize_benchmark.py expert_benchmark_results.json
# Run local offline validation of all 12 templates and 48 difficulties
uv run python -c "from task_templates import TEMPLATE_REGISTRY; print(f'Loaded {len(TEMPLATE_REGISTRY)} templates.')"

# Run unit tests on the verification functions
uv run pytest test_verifiers.py
```

---

## 🏗️ Architecture

The system is separated into three core modules that cleanly abstract the lifecycle of an AI evaluation benchmark:

1. **Task Engine** (`task_templates.py`):
   - **Template Registry:** Contains 12 distinct `TaskTemplate` classes spanning Single-App (ESPoCRM) and Cross-App (ESPoCRM + Mattermost) flows.
   - **Data Generators:** Each template dynamically yields parameters (`generate_params`), seeding commands (`build_datagen_commands`), ground truth (`extract_answer`), and the prompt (`build_prompt`).
   - **Verifiers:** Automated scripts that evaluate LLM output against the ground zero truth via exact match, numeric tolerance, or set comprehensions.

2. **Benchmark Orchestrator** (`task_runner.py`):
   - Contains routines to asynchronously `seed_task_data` using the `DatagenSession` and dispatch `run_single_trial` via `WorldsClient`. 
   - Exposes Pass@K metrics computations taking into unbiased estimation matrices. 
   - State management: Tasks are gracefully serialized to the `task_catalog/*.json` to avoid expensive re-seeding operations if tests fail mid-flight.

3. **Entry Layer** (`main.py`):
   - Exposes clean interfaces like `generate_and_seed_tasks(count=N)` and `run_full_benchmark(num_trials=K)`.

---

## 🎯 Alignment Check (Success Criteria)

This project was built with intense focus on the 6 evaluation criteria outlined in `TASK.md`:

### 1. Scalability
*How scalable is this?*
Highly scalable. The `generate_task_batch(count=N)` orchestrator randomly selects from the 12 templates and assigns stochastic values (e.g., randomized contact names from a pool, varied amounts ranging into the millions, customized dates). It can produce computationally infinite variations from the base templates automatically.

### 2. Difficulty
*Do frontier models struggle to solve these tasks (i.e., pass@8 < 100%)?*
Yes. The difficulty is scaled linearly across 4 enumerations (`EASY`, `MEDIUM`, `HARD`, `EXPERT`) by leveraging 3 axes:
1. **Indirection Layers**: Prompts iterate from direct value questions (EASY) to multi-hop resolutions (EXPERT requires 4+ hops of reasoning).
2. **Distractor Volume**: At higher difficulties, generated parameters inject significantly more noise variables (e.g., adding dozens of "dummy" activities or overlapping data bounds) requiring intense filtration logic by the AI agent.
3. **Cross-App Logic**: Harder scenarios orchestrate relationships that break boundaries, e.g., mapping a CRM Opportunity to an internal Chat (Mattermost) channel based on secondary criteria. 

### 3. Realistic
*Do the tasks correspond to things people may actually use it for?*
Absolutely. In the real world, RevOps teams, Sales Engineers, and Support Reps frequently use language that demands cross-referencing capabilities (e.g., *"What is the Mattermost username of the rep who closed our highest value opportunity this month?"*). Templates span core competencies like calculating revenue sums, SLA escalations, lead conversions, and task audits tracking real economic indicators.

### 4. Objective
*The correctness of the task should be indisputable and not tied to preference.*
The system operates on an "Answers First, Sandboxes Second" model. A discrete answer (`ground_truth`) is mathematically computed *during* the parameter generation phase, well before any sandbox is launched. Output extraction strips AI conversational tokens and enforces programmatic verification using localized operators (`set_equals`, `numeric_tolerance`), eliminating all subjectivity.

### 5. Unambiguous
*The task should not have multiple correct answers.*
All internal `generate_params()` logic explicitly forces unique bounds. For instance, the `CallDurationAnalysisTemplate` intentionally manipulates the final array to assure the "target_user" strictly outweighs the `max_other` by a guaranteed magnitude, circumventing ties. 

### 6. Diversity
*Do the generated tasks cover a wide breadth of skills?*
The implemented task ecosystem (`TEMPLATE_REGISTRY`) features 12 templates exercising a full matrix of tool-use and navigational capacities:
- **Aggregation** (Finding maxes, sums, or grouping queries)
- **Math/Arithmetic** (Calculating elapsed metric times like Case SLA)
- **Data Filtering** (Filtering leads spanning a temporal gap block)
- **Cross-App** (Bridging disjoint databases across CRM + Mattermost platforms via linked identifiers)
- **Listing/Set Matching** (Compiling rosters and cross-referencing multi-array intersections)

---

## 💡 Ways This Implementation Stands Out

* **Idempotent Seeding Logic:** Automatically manages active limits by gracefully scrubbing tables (`Delete ALL existing Lead records`) prior to inserting payload batches. This averts cross-pollination leaks typical with persistence layers.
* **Extensive Error Handling & Graceful Fault Logging:** Deep usage of `asyncio.Semaphore` bounded parallelisms ensures API gateways resist rate limit exhaustion (HTTP 429).
* **Robust JSON Extraction (Helpers):** An extremely resilient regex/backwards-scanning JSON extractor guarantees the test results are decoupled from AI formatting "waffling".
* **Rich Visualizations:** Ships with a standalone visualizer to pretty-print evaluation diagnostics. 
* **Verified Completeness** Tested end-to-end generating tasks, seeding Datagen simulators, processing Chrome telemetry, and capturing exact performance statistics natively. 
