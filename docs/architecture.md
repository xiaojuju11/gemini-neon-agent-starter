# Architecture Overview

## Control Flow

```text
User / Event
    │
    ▼
Input Validation & AuthZ
    │
    ▼
Deterministic Router (`app/policies/refund_policy.py`)
    │
    ├──► Fan-out Parallel Reads (`get_order`, `get_payment`, `get_history`)
    ├──► Join & Eligibility Check (deterministic code)
    ├──► Risk Gate -> WAITING_FOR_APPROVAL (persisted) -> resume(event)
    ├──► Idempotent Side-Effect Tool (`create_refund`)
    └──► Independent Reviewer (`app/reviewers/independent_reviewer.py`)
    │
    ▼
Trace Audit Log (`app/observability/tracer.py`) ──► Response
```

## Four-Tier Memory

| Tier | Module | Storage | Write Path |
| :--- | :--- | :--- | :--- |
| Session state | `app/memory/session.py` | In-memory runtime store | Immediate |
| Structured facts | `app/memory/structured.py` | SQLite transactional DB | Synchronous on confirmed facts |
| Semantic understanding | `app/memory/semantic.py` | Provenance + confidence store | Async off critical path |
| Raw artifacts | `app/memory/artifacts.py` | Object store / explicit refs | Explicit reference only |
