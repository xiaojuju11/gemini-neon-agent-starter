# gemini-neon-agent-starter

[中文说明](./README_zh.md)

A lightweight, runnable Python blueprint for building **reliable production AI agent systems**—turning the core engineering patterns from Google's *Building Reliable AI Agents with Gemini Neon 4* playbook into tested, modular, framework-agnostic code.

> **Offline-first by default:** Runs completely offline with deterministic mock model & sandbox stores (`uv run pytest`, `uv run python -m evals.runner`), with an optional `google-genai` adapter when you supply `GEMINI_API_KEY`.

## Architecture at a Glance

```text
User / Event
    │
    ▼
Input Validation ──► Deterministic Router
                          │
                          ├──► Parallel Fan-Out Reads (order / payment / history)
                          ├──► Bounded Reasoning Loop (budgets + failure stop)
                          ├──► Deterministic Policy & Risk Check
                          ├──► Human-in-the-Loop Pause / Resume (persisted state)
                          ├──► Narrow Idempotent Tool Execution
                          └──► Independent Fresh-Context Reviewer
    │
    ▼
12-Event Redacted Trace Log ──► Release Gate Evals
```

## What's Implemented

| Pattern | Module | Highlights |
| :--- | :--- | :--- |
| **Strict Contracts** | `app/models/contracts.py` | Pydantic `extra="forbid"` schemas for model outputs, handoffs, reviews, budgets |
| **Narrow Tools** | `app/tools/` | Read/write separation, timeout, allowlist, `idempotency_key` deduplication |
| **Graph + HITL** | `app/workflows/refund_graph.py` | Concurrent fan-out/fan-in reads, persisted `WAITING_FOR_APPROVAL`, `resume()` |
| **Bounded Loop** | `app/workflows/loop.py` | Enforces `max_iterations`, `max_duration_seconds`, `max_cost`, `repeated_failure_count >= 2` |
| **4-Tier Memory** | `app/memory/` | Session state + SQLite facts + async semantic memory (provenance/TTL) + artifact refs |
| **Team Handoffs** | `app/agents/coordinator.py` | Structured JSON handoff contracts between specialists |
| **Independent Review** | `app/reviewers/independent_reviewer.py` | Fresh-context verification against acceptance criteria & tool trace |
| **Observability** | `app/observability/tracer.py` | Emits all 12 standard lifecycle events with automatic secret redaction |
| **Evals & CI Gates** | `evals/` & `.github/workflows/ci.yml` | Outcome + trajectory + tool-order evals with release gate thresholds |
| **Antigravity Ready** | `GEMINI.md` & `.agents/skills/` | Concise rules (< 24 KB) + progressive-disclosure skill |

## Quickstart

```bash
# 1. Install dev dependencies with uv
uv sync --extra dev

# 2. Run unit & integration tests
uv run pytest -v

# 3. Run the 22-case agent evaluation suite & release gate check
uv run python -m evals.runner

# 4. Run linter
uv run ruff check .
```

### Using with Gemini API (Optional)

```bash
uv sync --extra dev --extra gemini
# Set GEMINI_API_KEY in your environment and use GeminiGenAIClient from app.models.model_client
```

## Attribution

Architectural principles and checklists are adapted from the public study notes *Building Reliable AI Agents with Gemini Neon 4* ([source doc](https://docs.google.com/document/d/1hf0lKt1NqZoJ8pdXcOgArjJULEgaFw5a)). All Python code, test suites, eval harnesses, and Antigravity skill packaging in this repository are original and licensed under the [MIT License](./LICENSE).
