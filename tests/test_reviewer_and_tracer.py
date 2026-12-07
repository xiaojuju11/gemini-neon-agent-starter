from __future__ import annotations

from app.observability.tracer import TraceLogger
from app.reviewers.independent_reviewer import IndependentReviewer


def test_tracer_redacts_secrets_and_records_events() -> None:
    tracer = TraceLogger(run_id="r1", trace_id="t1", user_id="u1")
    tracer.emit(
        "tool_requested",
        {
            "api_key": "super-secret-value",
            "nested": {"authorization": "Bearer abc", "eligibility_token": "domain-tok"},
        },
    )
    payload = tracer.events[0].payload
    assert payload["api_key"] == "***REDACTED***"
    assert payload["nested"]["authorization"] == "***REDACTED***"
    assert payload["nested"]["eligibility_token"] == "domain-tok"


def test_independent_reviewer_rejects_unverified_claims() -> None:
    reviewer = IndependentReviewer()
    result = reviewer.review(
        original_task="Refund ORD-100",
        acceptance_criteria=["Tool confirmed", "Status succeeded"],
        facts={"eligibility": {"eligible": True}},
        tool_trace=["run_started"],  # Missing tool_completed!
        produced_result={"status": "succeeded", "refund_id": "REF-ORD-100"},
    )
    assert result.verdict == "fail"
    assert any("tool_completed" in issue for issue in result.blocking_issues)
