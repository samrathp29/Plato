# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Client library for the **Plato** AI agent benchmarking platform. Creates challenging, verifiable tasks for AI agents running in sandboxed browser environments (ESPoCRM, Mattermost, Metabase, OpenCart). Agents interact with these web apps via the Chronos API, and results are verified programmatically.

See [TASK.md](TASK.md) for the full project specification and evaluation criteria.

## Setup

- **Python 3.12+** (specified in `.python-version`)
- **UV** package manager (`uv sync` to install dependencies)

## Running

All execution is via `main.py` with `asyncio.run()`:

```bash
# Run an AI agent session via Chronos
python main.py

# The entry point in main.py can be swapped between:
# - run_chonos_session(prompt)  — launch agent in browser environment
# - run_datagen_session()       — create synthetic data via datagen agent
# - main()                      — take environment snapshots
```

No test framework, CI/CD, or build system is configured.

## Architecture

Four Python files, ~1600 lines total:

| File | Purpose |
|------|---------|
| `main.py` | Entry point. Three async workflows: snapshots, datagen, and chronos agent execution |
| `datagen_client.py` | Two-layer client for the datagen tRPC API. `DatagenClient` (low-level HTTP) and `DatagenSession` (high-level lifecycle manager with async context manager) |
| `worlds_client.py` | `WorldsClient` for the Chronos REST API. Launches agent sessions, polls for completion, extracts agent output from OpenTelemetry logs |
| `helpers.py` | `extract_json_from_datagen_response()` — parses JSON from agent text responses (code blocks, raw text, regex fallback) |

### Key Workflows

1. **Datagen Session** (`DatagenSession`): Create session → send natural language commands to manipulate databases → snapshot environment → get artifact ID for reproducible state
2. **Chronos Session** (`WorldsClient`): Launch agent with instruction + artifact IDs → agent runs in sandboxed browser → poll for completion → extract output from OTel logs
3. **Snapshots** (`AsyncPlato` from SDK): Create session from artifacts → wait until ready → snapshot → get new artifact IDs

### Patterns

- **Async context managers** throughout (`async with DatagenSession(...) as session`)
- **tRPC protocol** with superjson wrapping in `DatagenClient`
- **Long-polling** for datagen message events (server-side, no client polling interval)
- **Exponential backoff retry** in `WorldsClient._retry_on_transient()` for 502/503/429 errors
- **Artifact-based state management**: environments are snapshot/restored via artifact IDs

## Dependencies

- `plato-sdk-v2` — Plato platform SDK (`AsyncPlato`, `AsyncChronos`, `Env`)
- `python-dotenv` — loads `.env` file
- `httpx` — async HTTP client (transitive)

## Environment Variables

**Required:**
- `PLATO_API_KEY` — Plato platform auth (used by SDK and WorldsClient)
- `ANTHROPIC_API_KEY` — Claude API key for agent execution
- `DATAGEN_API_KEY` — separate auth key for the datagen tRPC API
- `DATAGEN_USER_EMAIL` — your email, sent as `X-User-Email` header to datagen
- `DATAGEN_PLATO_API_KEY` — same value as `PLATO_API_KEY`, sent as `X-Plato-Api-Key` header to datagen

**Optional:**
- `CHRONOS_URL` — override Chronos endpoint (default: `https://chronos.plato.so`)
- `DATAGEN_BASE_URL` — override datagen endpoint (default: `https://cave.plato.so/api/trpc`)
- `GEMINI_API_KEY`, `OPENAI_API_KEY` — auto-injected when launching agents with alternative models
- `AWS_*` — auto-injected for session recording and Chrome snapshots

## Supported Environments

Simulators available via artifacts: **ESPoCRM**, **Mattermost**, **Metabase**, **OpenCart**. Each can be snapshot and restored independently. Multi-environment sessions are supported.

## Working Plan

Always reference [PLAN.md](PLAN.md) for the current implementation plan, development order, and system design. Follow the phased development order specified there.

## Alignment Checks

After completing each component/phase, verify alignment with the success criteria and requirements from [TASK.md](TASK.md) before moving forward:

1. **Scalability** — Can `generate_task_batch(count=N)` produce N tasks for any N?
2. **Difficulty** — Do HARD/EXPERT difficulty levels add meaningful complexity (multi-hop, distractors)?
3. **Realistic** — Do templates model real business workflows?
4. **Objective** — Is the verifier a deterministic comparison against pre-recorded ground truth?
5. **Unambiguous** — Does generated data guarantee a single correct answer (no ties, unique targets)?
6. **Diversity** — Do templates cover different skill categories (aggregation, multi-hop, cross-app, date math, counting)?

If any criterion is not met, fix it before proceeding to the next phase.
