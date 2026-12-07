# Evals, CI/CD Gates, Observability & Production Checklist

## 1. Evaluation Strategy (Outcome + Trajectory)

| Evaluation Target | Method | Best Use |
| :--- | :--- | :--- |
| Reference answer | exact or semantic comparator | stable tasks with known answers |
| Requirements | checker | tasks with multiple valid answers |
| Exact facts and rules | code | dates, limits, schemas, permissions |
| Meaning and quality | LLM judge | clarity, completeness, rubric compliance |

- **Eval suite coverage**: normal cases, boundary values, missing/conflicting data, unavailable tools, repeated side-effect requests, multi-turn requirement changes, prompt injection attempts, incorrect handoffs, latency/budget overruns, user cancellation/refusal.
- **Tool evaluation**: correct selection, exact arguments, call order, no unnecessary calls, no duplicated side effects, agreement between real tool output and final response.
- **Test the evaluator**: verify known-good passes, known-bad fails, multiple valid answers pass, incomplete answers are not silently completed.
- **Release Gate**:
```yaml
release_gate:
  critical_cases_pass_rate: 100%
  overall_pass_rate: ">= 95%"
  side_effect_errors: 0
  p95_latency: "<= target"
  mean_cost: "<= budget"
```

---

## 2. CI/CD Deterministic Gates

Pipeline order:
`format -> lint -> typecheck -> unit tests -> integration tests -> secret scan -> dependency scan -> policy checks -> agent evals -> independent semantic review -> human approval -> deploy`

**Prevent gaming the tests**:
- New tests must fail against the old implementation first.
- Existing tests require separate approval to modify.
- Block unexpected skip tags, weakened assertions, disabled linters, or reduced coverage/test count.
- Keep gate configuration outside the agent's write scope.

---

## 3. Observability

Minimum trace events:
`run_started`, `context_loaded`, `model_called`, `tool_requested`, `tool_validated`, `tool_completed`, `route_selected`, `approval_requested`, `approval_received`, `memory_written`, `evaluation_completed`, `run_completed / run_failed / run_escalated`.

Record `run_id`, `trace_id`, `user_id`, timestamps, latency, model/prompt/tool versions, safely filtered arguments, token usage, cost, validation result, graph transition, and stopping reason. Never log secrets or unredacted sensitive data.

---

## 4. Anti-Patterns to Avoid

- One giant prompt instead of an architecture.
- A model with permission to perform any action.
- Unvalidated tool inputs or outputs.
- An agent grading its own work in the same context.
- Loops without iteration, time, and cost budgets.
- Goals expressed as "make it better."
- All memory stored in one vector database.
- Side effects without idempotency keys.
- Human approval implemented only as a prompt instruction.
- Treating one successful demo as proof of reliability.
- Letting the agent edit tests and gate configuration.
- Adding more agents as a default solution.
- Parallelizing dependent steps.
- Passing an entire chat instead of a structured handoff.
- Claiming success without evidence of the external effect.

---

## 5. Production Checklist

- **Architecture**: Every model call has a clear reason; exact rules in code; required sequencing in workflow; parallel ops genuinely independent; clear agent boundaries.
- **Tools & Safety**: Schemas on inputs/outputs; read/write separated; side effects require confirmation + idempotency; server-side auth; secrets hidden from model & logs; gates protected from agent edits.
- **Loops**: Iteration/time/token/cost budgets; objectively checkable success; repeated-failure stop; human escalation.
- **Memory**: Session state, facts, semantic memory, artifacts separated; provenance & confidence stored; async semantic extraction; TTL, correction & deletion supported.
- **Evaluations**: Outcome + trajectory tested; tool choice/args/order covered; multi-turn & handoff cases; evaluator tested; critical cases repeated; regressions block release.
- **Observability**: Every run traced; versions recorded; pass rate / p95 latency / cost monitored; incidents converted into regression cases.
