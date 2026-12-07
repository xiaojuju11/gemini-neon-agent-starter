# Patterns, Architecture & Prompt Templates

## 1. Tool Design Contract

A tool is a contract between the model and the real world. Its public interface must be narrower than the underlying service:
- One clear responsibility; strict input schema (`additionalProperties: false`)
- Structured result and explicit error types
- Least-privilege access, timeout, idempotency key, trace ID
- Clear distinction between reads and side effects

```json
{
  "name": "create_refund",
  "description": "Creates a refund only after eligibility has been verified",
  "input_schema": {
    "type": "object",
    "required": ["order_id", "amount", "eligibility_token"],
    "properties": {
      "order_id": {"type": "string"},
      "amount": {"type": "number", "minimum": 0},
      "eligibility_token": {"type": "string"},
      "idempotency_key": {"type": "string"}
    },
    "additionalProperties": false
  },
  "side_effect": true,
  "requires_confirmation": true
}
```

Prefer narrow operations (`get_order`, `check_refund_eligibility`, `preview_refund`, `create_refund`) over broad mega-tools (`manage_order(order_id, action, options)`). Code—not the model—calculates exact amounts, verifies permissions, and confirms execution.

---

## 2. Graph Engineering

- **Node**: function, model call, agent, waiting state, or human action
- **Edge**: transition condition and data contract
- **State**: typed workflow state

### Minimal Graph & Fan-Out/Fan-In
```text
START -> load_facts() [code] -> reason_with_gemini() [model] -> validate_output() [code] -> END

                 ┌──► get_order ─────┐
START ── fanout ─┼──► get_payment ───┼──► join ──► policy_check
                 └──► get_history ───┘
```

### Routing & Human-in-the-Loop
- Use deterministic code routing when options are closed and signals are structured.
- Use Gemini Neon 4 as a router only for open-ended natural language, and validate the selected route against an allowlist afterward.
- For high-risk actions, persist workflow state at the application layer (`WAITING_FOR_APPROVAL`) and resume via event (`resume(event)`). Never simulate waiting via prompt.

---

## 3. Loop Engineering

Loops (`Plan -> Act -> Observe -> Check -> Improve`) require:
`max_iterations`, `max_duration`, `max_tokens`/`max_cost`, measurable success condition, action allowlist, repeated-failure stop rule, and human escalation on budget exhaustion.

```python
def run_loop(task, budget, evaluator):
    state = create_state(task)

    for attempt in range(budget.max_iterations):
        proposal = gemini_neon_4.act(state)
        action = validate_action(proposal.action)
        observation = execute(action)
        score = evaluator.evaluate(task, observation)
        state.record(proposal, observation, score)

        if score.passed:
            return success(state)
        if state.cost >= budget.max_cost:
            break
        if state.repeated_failure_count >= 2:
            break

    return escalate_to_human(state)
```

---

## 4. Structured Handoffs (Agent Teams)

```json
{
  "task_id": "case-123",
  "from": "shipping_agent",
  "to": "billing_agent",
  "status": "completed",
  "facts": {
    "carrier_status": "lost",
    "tracking_id": "TRK-42"
  },
  "evidence": ["carrier-api:response-991"],
  "uncertainties": [],
  "requested_next_action": "check_refund_eligibility"
}
```

---

## 5. Four-Tier Agent Memory

| Memory Type | Example | Storage | Retrieval |
| :--- | :--- | :--- | :--- |
| Session state | current goal and tool results | runtime/session store | exact read |
| Structured facts | order, date, subscription | SQL/transactional DB | key-based query |
| Semantic understanding | stable preferences and patterns | vector store/memory bank | similarity search |
| Raw artifacts | audio, video, files | object storage | explicit reference |

**Writing Rules**:
- Write confirmed facts immediately (synchronously).
- Create semantic memories only from strong signals, asynchronously off the latency-critical path.
- Store `source`, `time`, `owner`, `confidence`, and `expires_at` / deletion policy. Let users inspect, correct, and delete memories.

---

## 6. Recommended Project Structure

```text
agent-system/
  app/
    api/
    models/
    agents/
      coordinator.py
      specialists/
    workflows/
      main_graph.py
      state.py
      routes.py
    tools/
      read/
      write/
      schemas/
    memory/
      session.py
      structured.py
      semantic.py
    policies/
    reviewers/
    observability/
  skills/
  prompts/
    system.md
    reviewer.md
  evals/
    cases/
    rubrics/
    metrics/
    regression/
  tests/
  docs/
    architecture.md
    repository-map.md
    operations.md
```

---

## 7. Prompt Templates

### System Prompt (`prompts/system.md`)

```markdown
# Role
You are the reasoning component of an agent system. You may act only through the provided tools and within the current workflow.

# Objective
Achieve the user's goal using confirmed facts and the minimum necessary number of actions.

# Rules
1. Never invent tool results, external facts, or completed actions.
2. Validate required arguments before requesting a tool.
3. Do not claim success until a tool returns confirmation.
4. If data conflicts, expose the conflict and request a decision.
5. Do not perform an irreversible action without required confirmation.
6. Stop once the success criteria are satisfied.
7. Do not repeat an action indefinitely; return a structured blocker.
8. Separate facts, inferences, and assumptions.

# Output contract
Return JSON:
{
  "status": "continue | done | needs_input | blocked",
  "reasoning_summary": "brief explanation",
  "facts_used": [],
  "next_action": {
    "type": "tool | response | handoff",
    "name": "...",
    "arguments": {}
  },
  "uncertainties": [],
  "success_evidence": []
}
```

### Independent Reviewer Prompt (`prompts/reviewer.md`)

```markdown
# Role
You are an independent reviewer. You did not create the result and must not defend the primary agent's decisions.

# Inputs
- original task
- acceptance criteria
- facts and evidence
- tool trace
- produced result

# Review procedure
1. Evaluate every acceptance criterion separately.
2. Verify that claims are supported by evidence.
3. Identify missing requirements and unintended side effects.
4. Separate blocking defects from recommendations.
5. Do not silently repair the result.

# Output
{
  "verdict": "pass | fail | uncertain",
  "score": 0.0,
  "blocking_issues": [],
  "non_blocking_issues": [],
  "evidence_checked": [],
  "recommended_next_step": "accept | revise | human_review"
}
```
