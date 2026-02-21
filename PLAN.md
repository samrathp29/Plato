# Plan: Scalable Task Generation System for Plato

## Context

We need to build a **scalable pipeline** that programmatically generates challenging, verifiable tasks for AI agents running in sandboxed browser environments (primarily ESPoCRM + Mattermost). The system must produce arbitrary numbers of tasks (8, 16, 100+) where frontier models struggle (pass@8 < 100%), each with a pre-recorded ground truth answer and an automated verifier.

The existing codebase already has working clients for data seeding (`DatagenSession` in `datagen_client.py`) and agent execution (`WorldsClient` in `worlds_client.py`). We are building the **task generation layer** and **benchmark orchestration** on top of these.

---

## System Architecture

### New Files (2) + Modifications (2)

```
plato-takehome/
  main.py                  # MODIFY: add generate + benchmark entry points
  datagen_client.py        # EXISTING: used as-is (DatagenSession, format_data_generation_message)
  worlds_client.py         # EXISTING: used as-is (WorldsClient)
  helpers.py               # EXISTING: used as-is (extract_json_from_datagen_response)
  task_templates.py        # NEW: template definitions, data models, verifiers, registry
  task_runner.py           # NEW: seeding pipeline, trial execution, pass@k, reporting
  task_catalog/            # NEW: generated task JSON files (created at runtime)
  CLAUDE.md                # MODIFY: add references to PLAN.md + alignment checks
```

### Module Interaction Diagram

```
main.py (entry points)
  │
  ├─► task_templates.py (generate TaskInstance objects)
  │     ├── TaskTemplate base class + concrete templates
  │     ├── TaskInstance dataclass (prompt, expected_answer, datagen_commands)
  │     ├── Verification functions (verify_exact, verify_numeric, verify_set, etc.)
  │     ├── TEMPLATE_REGISTRY dict
  │     └── generate_task_batch() → list[TaskInstance]
  │
  └─► task_runner.py (orchestrate seeding + execution + benchmarking)
        ├── seed_task_data(task) → uses DatagenSession from datagen_client.py
        ├── run_single_trial(task) → uses WorldsClient from worlds_client.py
        ├── verify_task(task, output) → uses verifiers from task_templates.py
        ├── run_benchmark(tasks, num_trials) → list[TaskBenchmarkResult]
        ├── pass_at_k computation
        ├── save_tasks() / load_tasks() → task_catalog/*.json
        └── print_benchmark_report()
```

---

## Module 1: `task_templates.py` — Template Engine

### Data Structures

```python
class DifficultyLevel(Enum):
    EASY = 1       # direct entity lookup (0 hops)
    MEDIUM = 2     # 1 join / 1 indirection
    HARD = 3       # 2-3 joins + filtering
    EXPERT = 4     # 4+ hops, cross-app, distractors

@dataclass
class TaskInstance:
    task_id: str                         # "espocrm_highest_opp_easy_000042"
    template_id: str                     # which template
    difficulty: DifficultyLevel
    simulators: list[str]                # ["espocrm"] or ["espocrm", "mattermost"]
    prompt: str                          # agent instruction
    expected_answer: Any                 # ground truth
    answer_format: str                   # "string" | "number" | "json_list" | "json_object"
    datagen_commands: list[str]          # commands to seed data
    artifact_ids: dict[str, str]         # filled after seeding
    verification_type: str               # "exact" | "numeric_tolerance" | "set_equals" | "contains_all"
    verification_config: dict[str, Any]  # e.g. {"case_sensitive": False}
    metadata: dict[str, Any]             # params, seed, etc.

    def to_dict() -> dict                # for JSON serialization
    @classmethod from_dict(data) -> TaskInstance
```

### Verification Functions

```python
def verify_exact(output, expected, config) -> bool       # case-insensitive string match
def verify_numeric_tolerance(output, expected, config) -> bool  # float within tolerance
def verify_set_equals(output, expected, config) -> bool   # unordered list comparison
def verify_contains_all(output, expected, config) -> bool # dict key-value subset check
def verify_json_field(output, expected, config) -> bool   # extract nested field, compare

VERIFIERS = {"exact": verify_exact, ...}
def verify_task(task: TaskInstance, agent_output: str | None) -> bool
```

### Template Base Class

```python
class TaskTemplate:
    template_id: str
    simulators: list[str]
    skill_tags: list[str]

    def generate_params(rng: random.Random) -> dict          # random data for one instance
    def build_datagen_commands(params: dict) -> list[str]     # datagen commands to seed
    def extract_answer(params: dict) -> Any                   # ground truth from params
    def build_prompt(params: dict, difficulty: DifficultyLevel) -> str  # agent instruction
    def get_answer_format() -> str
    def get_verification_type() -> str
    def get_verification_config() -> dict
```

### Template Registry & Generation

```python
TEMPLATE_REGISTRY: dict[str, TaskTemplate] = {}

async def instantiate_task(template, difficulty, seed) -> TaskInstance
async def generate_task_batch(count, difficulty=None, template_ids=None, seed_start=0) -> list[TaskInstance]
```

### Concrete Templates (12 total)

**ESPoCRM single-app (8 templates):**

| ID | Skills | Prompt Pattern |
|----|--------|---------------|
| `espocrm_highest_value_opportunity` | aggregation, filtering | "Find the opportunity with the highest amount" |
| `espocrm_meeting_contact_email` | multi-hop, relational | "Find email of contact in meeting linked to top account" |
| `espocrm_account_total_revenue` | aggregation, grouping | "Which account has the highest total opportunity value?" |
| `espocrm_lead_conversion_count` | counting, date filtering | "How many leads were converted in [date range]?" |
| `espocrm_overdue_tasks` | date comparison, listing | "List overdue tasks assigned to [user]" |
| `espocrm_contact_activity_summary` | multi-entity counting | "How many meetings + calls does [contact] have?" |
| `espocrm_case_resolution_time` | date arithmetic | "What's the avg resolution time for cases in [month]?" |
| `espocrm_call_duration_analysis` | numeric aggregation | "Which user has the most total call duration?" |

**Cross-app ESPoCRM + Mattermost (4 templates):**

| ID | Skills | Prompt Pattern |
|----|--------|---------------|
| `cross_app_user_lookup` | cross-app, navigation | "Find Mattermost username for person who closed top deal" |
| `cross_app_announcement` | cross-app, search | "Find CRM event → look for related Mattermost post" |
| `cross_app_team_roster` | cross-app, listing | "Match CRM team members to Mattermost profiles" |
| `cross_app_escalation_chain` | cross-app, multi-hop | "CRM case → assigned user → Mattermost messages" |

**Scalability**: 12 templates x 4 difficulties = 48 variants. Each variant parameterized with random names/amounts/dates = unlimited unique instances.

### Difficulty Scaling (3 axes)

1. **Indirection layers** (in `build_prompt`): EASY=0 hops, MEDIUM=1, HARD=2-3, EXPERT=4+
2. **Distractor volume** (in `generate_params`): `num_distractors = base + difficulty.value * 3`
3. **Cross-app complexity**: EASY/MEDIUM=single app, HARD/EXPERT=cross-app

---

## Module 2: `task_runner.py` — Benchmark Orchestration

### Data Structures

```python
@dataclass
class TrialResult:
    task_id: str
    trial_index: int
    session_id: str
    agent_output: str | None
    passed: bool
    status: str              # "completed" | "failed" | "timeout"
    duration_seconds: float
    error: str | None

@dataclass
class TaskBenchmarkResult:
    task: TaskInstance
    trials: list[TrialResult]

    @property num_trials -> int
    @property num_passed -> int
    def pass_at_k(k: int) -> float    # unbiased estimator: 1 - C(n-c,k)/C(n,k)
```

### Seeding Pipeline

```python
BASE_ARTIFACTS = {
    "espocrm": "56f85a14-8e82-4053-a7df-8490c31a14e3",
    "mattermost": "1b642f11-10a5-44cd-8b3f-cd5dbe7108de",
}

async def seed_task_data(task: TaskInstance) -> TaskInstance
    # DatagenSession(envs=[DatagenEnvSpec(sim, artifact_id=BASE_ARTIFACTS[sim])])
    # Send each datagen_command via session.send_and_wait()
    # session.stop() → fills task.artifact_ids

async def seed_task_batch(tasks, concurrency=3) -> list[TaskInstance]
    # asyncio.Semaphore for bounded concurrency
```

### Trial Execution

```python
async def run_single_trial(task, trial_index, model_name, max_turns, timeout) -> TrialResult
    # WorldsClient.launch() with task.artifact_ids + task.prompt
    # wait_for_completion() → get_agent_output() → verify_task()

async def run_trials_for_task(task, num_trials=8, concurrency=2) -> TaskBenchmarkResult
```

### Benchmark Runner

```python
async def run_benchmark(tasks, num_trials=8, model_name, task_concurrency=2) -> list[TaskBenchmarkResult]
def print_benchmark_report(results, k_values=[1, 4, 8])
    # Per-task pass@k
    # Aggregate by difficulty
    # Aggregate by template
```

### Persistence

```python
def save_tasks(tasks, directory="task_catalog")      # JSON files
def load_tasks(directory="task_catalog") -> list[TaskInstance]
def save_benchmark_results(results, path="benchmark_results.json")
```

---

## Module 3: `main.py` — Entry Points (additions)

```python
async def generate_and_seed_tasks(count=16):
    tasks = await generate_task_batch(count=count, seed_start=42)
    seeded = await seed_task_batch(tasks, concurrency=3)
    save_tasks(seeded)

async def run_full_benchmark(num_trials=8, model="anthropic/claude-sonnet-4-5"):
    tasks = load_tasks()
    results = await run_benchmark(tasks, num_trials=num_trials, model_name=model)
    print_benchmark_report(results)
    save_benchmark_results(results)
```

---

## Development Order

### Phase 1: Foundation — `task_templates.py`
Build order:
1. `DifficultyLevel` enum, `TaskInstance` dataclass with `to_dict`/`from_dict`
2. All 5 verification functions + `VERIFIERS` dict + `verify_task()`
3. `TaskTemplate` base class
4. First concrete template: `HighestValueOpportunityTemplate` (simplest, ESPoCRM only)
5. `TEMPLATE_REGISTRY`, `instantiate_task()`, `generate_task_batch()`

**Validate offline**: instantiate a task, check params generated, check prompt text, check verifier passes/fails with mock data.

### Phase 2: Runner — `task_runner.py`
Build order:
1. `TrialResult`, `TaskBenchmarkResult` dataclasses with `pass_at_k()`
2. `save_tasks()` / `load_tasks()` / `save_benchmark_results()` (persistence)
3. `seed_task_data()` using `DatagenSession`
4. `run_single_trial()` using `WorldsClient`
5. `run_trials_for_task()`, `run_benchmark()`, `print_benchmark_report()`

### Phase 3: End-to-End Validation
1. Generate 1 task (HighestValueOpportunity, EASY, seed=42)
2. Seed it into ESPoCRM via datagen
3. Run 1 agent trial via Chronos
4. Verify output matches expected answer
5. Debug any issues (datagen not creating exact data, output format mismatch, etc.)

### Phase 4: Scale Templates
1. Add `MeetingContactEmailTemplate` (multi-hop)
2. Add remaining 6 ESPoCRM templates
3. Add `CrossAppUserLookupTemplate` (cross-app)
4. Add remaining 3 cross-app templates
5. Test each at EASY first, then scale difficulty

### Phase 5: Full Benchmark Run
1. Generate 16+ tasks across templates/difficulties
2. Seed all (bounded concurrency)
3. Run 8 trials per task
4. Print report with pass@k metrics

### Phase 6: Wire up `main.py` entry points

---

## Testing Flow (Precise, Methodical)

### Step 1: Offline Unit Validation (no API calls)
```python
# In a temp script or python -c:
from task_templates import *
import random

# Test template parameter generation
tmpl = HighestValueOpportunityTemplate()
params = tmpl.generate_params(random.Random(42))
assert len(params["opportunities"]) >= 8
assert all("amount" in o for o in params["opportunities"])

# Test answer extraction
answer = tmpl.extract_answer(params)
assert isinstance(answer, str) and len(answer) > 0

# Test prompt generation at all difficulties
for diff in DifficultyLevel:
    prompt = tmpl.build_prompt(params, diff)
    assert len(prompt) > 20

# Test datagen commands
cmds = tmpl.build_datagen_commands(params)
assert len(cmds) >= 1 and "json" in cmds[0].lower()

# Test verifier
task = TaskInstance(task_id="test", template_id="test", difficulty=DifficultyLevel.EASY,
    simulators=["espocrm"], prompt="test", expected_answer="Acme Corp Deal",
    answer_format="string", datagen_commands=[], artifact_ids={},
    verification_type="exact", verification_config={"case_sensitive": False}, metadata={})
assert verify_task(task, "acme corp deal") == True
assert verify_task(task, "wrong answer") == False
assert verify_task(task, None) == False
```

### Step 2: Datagen Integration (1 API call)
```python
task = await instantiate_task(HighestValueOpportunityTemplate(), DifficultyLevel.EASY, seed=42)
task = await seed_task_data(task)
assert task.artifact_ids.get("espocrm")  # got an artifact ID
print(f"Seeded: artifact={task.artifact_ids}")
save_tasks([task])
```

### Step 3: Single Agent Trial (1 Chronos session)
```python
task = load_tasks()[0]
result = await run_single_trial(task, trial_index=0)
print(f"Status: {result.status}, Passed: {result.passed}")
print(f"Output: {result.agent_output}")
print(f"Expected: {task.expected_answer}")
```

### Step 4: Mini Benchmark (4 tasks x 2 trials)
```python
tasks = await generate_task_batch(count=4, seed_start=42)
seeded = await seed_task_batch(tasks)
results = await run_benchmark(seeded, num_trials=2)
print_benchmark_report(results, k_values=[1, 2])
```

### Step 5: Full Benchmark (16+ tasks x 8 trials)
```python
# Only after Steps 1-4 pass
tasks = await generate_task_batch(count=16, seed_start=42)
seeded = await seed_task_batch(tasks, concurrency=3)
save_tasks(seeded)
results = await run_benchmark(seeded, num_trials=8, task_concurrency=2, trial_concurrency=2)
print_benchmark_report(results)
save_benchmark_results(results)
```

---

## Success Criteria (from TASK.md)

| Criterion | How We Meet It | How to Verify |
|-----------|---------------|---------------|
| **Scalability** | Template registry + `generate_task_batch(count=N)` — any N | Run with count=4, count=16, count=100 |
| **Difficulty** | 4 difficulty levels; HARD/EXPERT add multi-hop + distractors | pass@8 < 100% at HARD/EXPERT in benchmark report |
| **Realistic** | Templates model real CRM workflows (find deals, track contacts, check tasks) | Template descriptions map to real business operations |
| **Objective** | Ground truth recorded at generation time; verifier is deterministic comparison | Verifier returns same result for same input every time |
| **Unambiguous** | Prompts say "Return ONLY the [thing]"; data ensures single max/unique answer | No ties in generated data (enforced in `generate_params`) |
| **Diversity** | 12 templates covering: aggregation, multi-hop, date math, cross-app, counting, listing | skill_tags cover all major categories |

---

## External Documentation Links

- **ESPoCRM Docs**: https://docs.espocrm.com/
  - Entity Manager: https://docs.espocrm.com/administration/entity-manager/
  - Sales Management: https://docs.espocrm.com/user-guide/sales-management/
  - Activities & Calendar: https://docs.espocrm.com/user-guide/activities-and-calendar/
- **Mattermost Docs**: https://docs.mattermost.com/
  - REST API: https://developers.mattermost.com/api-documentation/
- **Plato SDK**: Internal package `plato-sdk-v2` (no public docs; see `worlds_client.py` and `datagen_client.py` for usage patterns)
- **pass@k Estimator**: Based on the HumanEval paper formula: `1 - C(n-c, k) / C(n, k)`

---

## Key Existing Code to Reuse (do NOT rewrite)

| What | Where | Used By |
|------|-------|---------|
| `DatagenSession` context manager | `datagen_client.py` | `task_runner.seed_task_data()` |
| `DatagenEnvSpec` dataclass | `datagen_client.py` | `task_runner.seed_task_data()` |
| `format_data_generation_message()` | `datagen_client.py:758` | All template `build_datagen_commands()` |
| `WorldsClient` context manager | `worlds_client.py` | `task_runner.run_single_trial()` |
| `WorldsClient.launch()` | `worlds_client.py` | `task_runner.run_single_trial()` |
| `WorldsClient.wait_for_completion()` | `worlds_client.py` | `task_runner.run_single_trial()` |
| `WorldsClient.get_agent_output()` | `worlds_client.py` | `task_runner.run_single_trial()` |
| `extract_json_from_datagen_response()` | `helpers.py` | Optional: verify seeded data |

---

## Risk Mitigations

1. **Datagen may not create data exactly as specified** → After seeding, optionally query data back to validate ground truth still holds
2. **Agent output format varies** → Verifiers are lenient (case-insensitive, strip whitespace/currency symbols); prompts explicitly say "Return ONLY the [thing] as plain text"
3. **ESPoCRM field names unknown** → First datagen command in Phase 3 should fetch schema; adjust templates if entity/field names differ
4. **API rate limits** → Bounded concurrency via `asyncio.Semaphore(2-3)` throughout
5. **Long benchmark runtime** → Save results incrementally; support loading pre-seeded tasks to skip re-seeding
