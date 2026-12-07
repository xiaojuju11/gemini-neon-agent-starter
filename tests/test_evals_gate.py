from __future__ import annotations

from evals.runner import run_eval_suite


def test_eval_suite_meets_release_gate() -> None:
    summary = run_eval_suite()
    assert summary.total >= 20
    assert summary.failures == []
    assert summary.critical_pass_rate == 1.0
    assert summary.overall_pass_rate >= 0.95
    assert summary.side_effect_errors == 0
    assert summary.passes_release_gate() is True
