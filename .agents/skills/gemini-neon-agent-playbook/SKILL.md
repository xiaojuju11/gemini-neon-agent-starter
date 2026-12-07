---
name: gemini-neon-agent-playbook
description: >-
  Architectural playbook for designing, building, reviewing, and evaluating reliable
  AI agent systems using Gemini Neon 4 patterns (architecture selection, tool contracts,
  graph engineering, bounded loops, 4-tier memory, evals, CI gates, and checklists).
  Use when designing a new agent system, structuring agent directories, writing system
  or reviewer prompts, designing agent memory/evals, or auditing an agent architecture.
---

# Gemini Neon 4 Agent Architecture Playbook

Use this skill when designing, scaffolding, reviewing, or hardening an AI agent system.

## Step 1: Select the Minimal Architecture

Start with the smallest design that solves the problem. Add complexity only for a measurable reason:

| Architecture | Best Fit | Main Strength | Main Risk |
| :--- | :--- | :--- | :--- |
| Single agent | Small task, 2–5 tools, adaptive order | Simple and flexible | Loses control as complexity grows |
| Sequential workflow | Steps always run in a fixed order | Predictable | Inflexible |
| Parallel workflow | Independent subtasks | Lower latency | Higher cost and merge complexity |
| Agent team | Stable specialist responsibilities | Isolated instructions and context | Delegation and handoff failures |
| Graph workflow | Required steps, branches, approvals, pauses | Control and auditability | More engineering overhead |
| Dynamic graph | Workflow shape depends on input | Adaptive | Harder to test and constrain |

**When NOT to use a graph**: If a few functions and one agent are sufficient, skip the graph. Use a graph when you need explicit control over required steps, parallel execution, data dependencies, stopping points, human decisions, or audit paths.

## Step 2: Apply the Production 4-Layer Architecture

Flow: `User/Event -> Input validation -> AuthN/AuthZ -> Deterministic router -> [Response | Loop | Sequential | Graph] -> Output validation -> Audit log -> Response`

1. **Layer 1 (Learn)**: Concise repo map + current plan/state + relevant docs + on-demand skills + exact user facts & semantic memories.
2. **Layer 2 (Guard)**: Schema validation, typecheck, unit/integration tests, linters, secret/SAST/dependency scans, time/iteration/token/cost budgets, allowlists, server-side auth.
3. **Layer 3 (Review)**: Independent reviewer in a fresh context checking requirements, evidence, diffs/screenshots, with human approval for critical ops.
4. **Layer 4 (Score)**: Evaluate tool choice, args, order, handoffs, real-world outcome, latency, cost, and repeatability.

## Step 3: Load Detailed References on Demand

Depending on which subsystem you are building or reviewing, read the relevant reference:
- For **Tool Design, Graph Engineering, Bounded Loops, Handoffs, 4-Tier Memory, Project Layout, and Prompt Templates**: read [patterns-and-prompts.md](./references/patterns-and-prompts.md)
- For **Evaluation Strategy, CI/CD Deterministic Gates, Observability, Anti-Patterns, and Production Checklist**: read [evals-ci-checklist.md](./references/evals-ci-checklist.md)

## Step 4: Follow the 6-Phase Implementation Roadmap

1. **Phase 1 — Baseline**: 1 agent, 2–5 read-only tools, strict schemas, full tracing, step/cost limits, 20–30 eval cases.
2. **Phase 2 — Safe Actions**: Split read/write tools, idempotency keys, policy checks, confirmation for side effects, audit log, mock tools for evals.
3. **Phase 3 — Workflow**: Typed state, deterministic policy nodes, routing, persistence/resume, human approval, parallel independent reads.
4. **Phase 4 — Specialization**: Split specialists only along stable boundaries, structured JSON handoffs, separate evals for specialists/coordinator, multi-agent cost controls.
5. **Phase 5 — Memory**: Separate session state, structured facts (SQL), semantic memory (provenance + confidence), async extraction, user inspect/correct/delete controls.
6. **Phase 6 — Production Hardening**: Deterministic CI gates, independent reviewer, CI evals, canary rollout & rollback, monitoring, incident-to-regression cases.
