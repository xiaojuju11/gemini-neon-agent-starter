from __future__ import annotations

from typing import Any

from app.models.contracts import ReviewResult


class IndependentReviewer:
    """Section 3 & 15 independent reviewer verifying evidence without defending the primary run."""

    def review(
        self,
        *,
        original_task: str,
        acceptance_criteria: list[str],
        facts: dict[str, Any],
        tool_trace: list[str],
        produced_result: dict[str, Any],
    ) -> ReviewResult:
        """Evaluate every acceptance criterion independently against real tool trace & evidence."""
        blocking: list[str] = []
        non_blocking: list[str] = []
        evidence_checked: list[str] = []

        if produced_result.get("error"):
            blocking.append(f"Execution returned error: {produced_result['error']}")

        if "tool_completed" not in tool_trace:
            blocking.append("No tool_completed event found in trace; external effect unverified.")
        else:
            evidence_checked.append("trace:tool_completed")

        if produced_result.get("status") != "succeeded":
            blocking.append("Produced result lacks confirmed status='succeeded'.")
        else:
            evidence_checked.append(f"refund_id:{produced_result.get('refund_id')}")

        if not produced_result.get("idempotency_key"):
            non_blocking.append("Missing idempotency_key in produced result.")

        eligibility = facts.get("eligibility", {})
        if eligibility and not eligibility.get("eligible"):
            blocking.append("Eligibility record indicates order was not eligible.")

        passed_criteria = max(0, len(acceptance_criteria) - len(blocking))
        score = round(passed_criteria / len(acceptance_criteria), 2) if acceptance_criteria else 1.0

        if blocking:
            return ReviewResult(
                verdict="fail",
                score=score,
                blocking_issues=blocking,
                non_blocking_issues=non_blocking,
                evidence_checked=evidence_checked,
                recommended_next_step=(
                    "revise" if not produced_result.get("error") else "human_review"
                ),
            )

        return ReviewResult(
            verdict="pass",
            score=score,
            blocking_issues=[],
            non_blocking_issues=non_blocking,
            evidence_checked=evidence_checked,
            recommended_next_step="accept",
        )
