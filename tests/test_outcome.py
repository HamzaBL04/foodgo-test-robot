"""PASS, FAIL or ERROR: every line of the rule in robot/outcome.py. No AI, no browser, no FoodGO."""

import asyncio
import sys

import pytest

from robot import __main__ as cli
from robot.outcome import Facts, decide, is_provider_failure
from robot.runner import RunReport

# Copied from the runs of 2026-12-23 (the 429 is shortened).
BUSY_503 = (
    "ModelUnavailableError: status_code: 503, model_name: gemini-3.5-flash-lite, body: {'error': {'code': 503, "
    "'message': 'This model is currently experiencing high demand. Spikes in demand are usually temporary. "
    "Please try again later.', 'status': 'UNAVAILABLE'}}"
)
DAILY_429 = (
    "ModelRateLimitError: status_code: 429, model_name: gemini-3.5-flash, body: {'error': {'code': 429, "
    "'message': 'You exceeded your current quota, please check your plan and billing details.', "
    "'status': 'RESOURCE_EXHAUSTED', 'details': [{'violations': "
    "[{'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier', 'quotaValue': '20'}]}]}}"
)


def outcome(**facts):
    base = dict(
        verdict_passed=False, failed_checks=["the order"], new_orders=0, max_steps=50, time_limit_s=900, cost_limit_usd=1.0,
        status="completed", steps=10, cost_usd=0.02,
    )
    return decide(Facts(**{**base, **facts}))


@pytest.mark.parametrize(
    "error",
    [
        BUSY_503,
        DAILY_429,
        "ModelServerError: status_code: 500, model_name: m, body: None",
        "ModelOverloadedError: status_code: 529, model_name: m, body: None",
        "ModelHTTPError: status_code: 504, model_name: m, body: None",
        "ModelConnectionError: Connection error. (ConnectError: refused)",
        "ModelTimeoutError: Request timed out.",
        "ModelRequestTimeout: Request to model 'm' timed out after 300 seconds",
    ],
)
def test_provider_failed_and_no_order_is_error(error):
    result, reasons, _ = outcome(status="error", agent_error=error)
    assert result == "ERROR"
    assert "provider failed" in reasons[0]


@pytest.mark.parametrize(
    "error",
    [
        "TimeoutError: browser did not start",  # could be the browser or a tool, not the model
        "ModelAuthenticationError: status_code: 403, model_name: m, body: None",
        "ModelNotFoundError: status_code: 404, model_name: m, body: None",
        "ModelRequestRejectedError: status_code: 400, model_name: m, body: {'message': 'saw status_code: 503'}",
        "UnexpectedModelBehavior: gave up after ModelUnavailableError",
        None,
    ],
)
def test_any_other_error_is_fail(error):
    assert not is_provider_failure(error)
    assert outcome(status="error", agent_error=error)[0] == "FAIL"
    assert outcome(status="error", agent_error=error, verdict_passed=True, new_orders=1)[0] == "FAIL"


@pytest.mark.parametrize("new_orders", [1, 2])
def test_wrong_or_too_many_orders_is_fail_even_if_the_provider_failed(new_orders):
    result, reasons, _ = outcome(status="error", agent_error=BUSY_503, new_orders=new_orders)
    assert result == "FAIL"
    assert "database check failed" in reasons[0]
    assert any("503" in r for r in reasons)


def test_unknown_number_of_orders_is_never_error():
    assert outcome(status="error", agent_error=BUSY_503, new_orders=None)[0] == "FAIL"


def test_correct_order_then_provider_failure_is_pass_with_a_note():
    result, reasons, notes = outcome(status="error", agent_error=BUSY_503, verdict_passed=True, new_orders=1)
    assert (result, reasons) == ("PASS", [])
    assert "503" in notes[0]


def test_normal_pass_and_normal_fail():
    assert outcome(verdict_passed=True, new_orders=1) == ("PASS", [], [])
    result, reasons, _ = outcome(agent_success=True)
    assert result == "FAIL"
    assert "agent said it succeeded, but the database disagrees" in reasons


LIMITS = {
    "steps": dict(steps=50),
    "max_steps status": dict(status="max_steps"),
    "time": dict(status="timeout"),
    "time, other status": dict(time_limit_hit=True),
    "cost": dict(cost_usd=1.5),
    "cost unknown": dict(cost_known=False, cost_usd=None),
    "FoodGO changed": dict(other_failures=["FoodGO folder was changed"]),
}


@pytest.mark.parametrize("order", [dict(), dict(verdict_passed=True, new_orders=1)], ids=["no order", "correct order"])
@pytest.mark.parametrize("limit", LIMITS.values(), ids=LIMITS.keys())
def test_a_limit_beats_everything_also_a_provider_failure(limit, order):
    assert outcome(**{"status": "error", "agent_error": BUSY_503, **limit, **order})[0] == "FAIL"


def test_time_limit_says_when_the_provider_was_failing_too():
    reasons = outcome(status="timeout", provider_errors={"503": 5, "timeout": 1})[1]
    assert any("time limit (900s) reached; the model provider was failing too (503 x5, timeout x1)" in r for r in reasons)
    assert not any("provider" in r for r in outcome(status="timeout")[1])


def test_reasons_are_short_and_name_the_daily_quota():
    assert outcome(status="error", agent_error=DAILY_429)[1] == [
        "the model provider failed: ModelRateLimitError 429 (daily quota used up): You exceeded your current quota, "
        "please check your plan and billing details. (no order was placed)"
    ]


# --- the same rule inside a whole (fake) run, as saved in run.json ---


def test_run_with_provider_outage_is_saved_as_error(fake_run):
    saved = fake_run(passed=False, new_orders=0, status="error", error=BUSY_503, provider_errors=["503"] * 7)
    assert saved["outcome"] == "ERROR"
    assert saved["agent_error"] == BUSY_503
    assert saved["model_calls"]["provider_errors"] == {"503": 7}
    assert saved["verdict"]["new_orders"] == 0


def test_run_with_correct_order_and_late_outage_is_saved_as_pass_with_note(fake_run):
    saved = fake_run(passed=True, new_orders=1, status="error", error=BUSY_503)
    assert (saved["outcome"], saved["reasons"]) == ("PASS", [])
    assert "503" in saved["notes"][0]


@pytest.mark.parametrize("how", [dict(status="timeout"), dict(raises=asyncio.TimeoutError())], ids=["inner", "outer"])
def test_run_that_hits_the_time_limit_during_an_outage(fake_run, how):
    saved = fake_run(passed=False, new_orders=0, provider_errors=["503", "503"], **how)
    assert saved["outcome"] == "FAIL"
    assert any("time limit (900s) reached; the model provider was failing too (503 x2)" in r for r in saved["reasons"])


@pytest.mark.parametrize(
    "ending",
    [
        dict(status="completed", success=False, passed=False, new_orders=0),
        dict(status="error", error=BUSY_503, passed=False, new_orders=0),  # not ERROR: the time limit wins
        dict(status="completed", success=True, passed=True, new_orders=1),
    ],
    ids=["gave up", "503 on the last answer", "correct order"],
)
def test_time_limit_is_seen_when_browser_use_forced_a_last_answer(fake_run, ending):
    """browser-use reports such a run as completed or error, never as timeout. Limit 900 s: it cuts off at 774 s."""
    saved = fake_run(provider_errors=["503"] * 4, duration_s=790, **ending)
    assert (saved["outcome"], saved["time_limit_hit"], saved["agent_seconds"]) == ("FAIL", True, 790)
    assert any("time limit (900s) reached; the model provider was failing too (503 x4)" in r for r in saved["reasons"])


def test_a_long_run_inside_the_time_limit_is_not_a_timeout(fake_run):
    assert fake_run(passed=True, new_orders=1, duration_s=770)["outcome"] == "PASS"


def test_run_where_the_agent_crashes_is_fail(fake_run):
    saved = fake_run(passed=False, new_orders=0, raises=RuntimeError("boom"))
    assert saved["outcome"] == "FAIL"
    assert any("agent crashed: RuntimeError: boom" in r for r in saved["reasons"])


@pytest.mark.parametrize("result,code", [("PASS", 0), ("FAIL", 1), ("SKIPPED", 2), ("ERROR", 3)])
def test_command_line_exit_codes(monkeypatch, tmp_path, capsys, result, code):
    report = RunReport(tmp_path, result, ["why"], {"run_id": "x", "notes": ["a note"]})
    monkeypatch.setattr(cli, "run_goal", lambda goal, settings: report)
    monkeypatch.setattr(sys, "argv", ["robot", "order_dar_lella"])
    assert cli.main() == code
    out = capsys.readouterr().out
    assert result in out and "why" in out and "note: a note" in out
