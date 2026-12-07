---
description: Core architectural rules and repository map for gemini-neon-agent-starter.
---

# Repository Rules (gemini-neon-agent-starter)

An agent system is software engineering around a model:
`Agent system = Model + Tools + State + Control flow + Guardrails + Evals`

## 1. Core Engineering Rules

- **Deterministic work -> Code**: exact math, eligibility, permissions, schemas, timeouts, idempotency.
- **Ambiguous reasoning -> Model**: interpretation, open-ended routing (validated against an allowlist), synthesis.
- **Mandatory sequence / approvals -> Graph (`app/workflows/refund_graph.py`)**: persist state and pause at app layer (`WAITING_FOR_APPROVAL`); never simulate waiting via prompt.
- **Iterative work -> Bounded loop (`app/workflows/loop.py`)**: enforce `max_iterations`, `max_duration_seconds`, `max_cost`, action allowlist, and repeated-failure stop (`>= 2`).
- **Tools (`app/tools/`)**: strict Pydantic input schemas (`extra="forbid"`), separate `read/` and `write/`, idempotency keys on side effects.
- **Memory (`app/memory/`)**: 4 distinct tiers—`session.py`, `structured.py` (SQLite), `semantic.py` (async extraction + provenance/confidence/TTL), `artifacts.py`.
- **Verification & Gates**: Never weaken test assertions, add unexpected skips, or bypass CI/eval release gates.

## 2. Repository Map

- Contracts & model adapters: `app/models/`
- Narrow read/write tools & registry: `app/tools/`
- Deterministic policies: `app/policies/`
- Graph, HITL & bounded loop engines: `app/workflows/`
- 4-tier memory modules: `app/memory/`
- Independent reviewer: `app/reviewers/`
- Structured handoff coordinator: `app/agents/`
- Trace observability (12 standard events): `app/observability/`
- Prompt templates: `prompts/`
- Eval suite & release gate: `evals/`
- Unit & integration tests: `tests/`

## 3. Commands

```bash
uv run pytest
uv run python -m evals.runner
uv run ruff check .
```

For full design patterns and checklists, load `.agents/skills/gemini-neon-agent-playbook/SKILL.md` on demand.
