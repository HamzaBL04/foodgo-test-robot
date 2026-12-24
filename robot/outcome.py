"""The fixed rule that turns the facts of a run into PASS, FAIL or ERROR. No judgement by hand, no browser, no AI.

First match wins:
  1. a limit was reached, FoodGO was changed, or the robot itself broke  -> FAIL
  2. the model provider failed and the database shows no new order       -> ERROR (says nothing about robot or FoodGO)
  3. the database does not show the right order (wrong, or too many)     -> FAIL
  4. the right order is there                                            -> PASS (with a note if the provider failed later)
SKIPPED is decided before a run starts, so it is not in this file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# browser-use reports the error as text: "ModelUnavailableError: status_code: 503, ...".
# Only the start is read. A plain "TimeoutError" is not here: it can come from the browser or a tool.
_PROVIDER_FAILED = re.compile(
    r"(?:ModelRateLimitError|ModelUnavailableError|ModelOverloadedError|ModelServerError"
    r"|ModelConnectionError|ModelTimeoutError|ModelRequestTimeout)\b"
    r"|Model\w+Error: status_code: (?:408|429|5\d\d)\b"
)


@dataclass(frozen=True)
class Facts:
    verdict_passed: bool  # from the database
    failed_checks: list[str]
    new_orders: int | None  # from the database; None = not known, and then never ERROR
    max_steps: int
    time_limit_s: int
    cost_limit_usd: float
    status: str | None = None  # browser-use: completed | error | timeout | max_steps; None = no result
    time_limit_hit: bool = False  # the time ran out, whatever the status says (see runner.py)
    agent_error: str | None = None
    agent_success: bool | None = None  # what the agent claims; only used to point out a contradiction
    steps: int | None = None
    cost_known: bool = True
    cost_usd: float | None = None
    provider_errors: dict[str, int] = field(default_factory=dict)  # failed calls during the run, retries included
    other_failures: list[str] = field(default_factory=list)  # crash, FoodGO folder changed


def is_provider_failure(error: str | None) -> bool:
    return bool(error and _PROVIDER_FAILED.match(error))


def short_error(error: str) -> str:
    """'ModelUnavailableError 503: This model is ...' (the full text stays in run.json as agent_error)."""
    name = error.split(":", 1)[0]
    status = re.search(r"status_code: (\d+)", error)
    message = re.search(r"'message': (['\"])(.*?)\1", error)
    text = message.group(2) if message else error.split(":", 1)[-1].strip()
    daily = " (daily quota used up)" if "PerDay" in error else ""
    return f"{name}{' ' + status.group(1) if status else ''}{daily}: {text[:160]}"


def _count(errors: dict[str, int]) -> str:
    return ", ".join(f"{what} x{n}" for what, n in errors.items())


def decide(f: Facts) -> tuple[str, list[str], list[str]]:
    """(outcome, reasons, notes). A PASS has no reasons; notes never change the outcome."""
    provider_failed = f.status == "error" and is_provider_failure(f.agent_error)
    database = [] if f.verdict_passed else ["database check failed: " + "; ".join(f.failed_checks)]

    stop = list(f.other_failures)
    if f.status == "timeout" or f.time_limit_hit:
        text = f"time limit ({f.time_limit_s}s) reached"
        if f.provider_errors:
            text += f"; the model provider was failing too ({_count(f.provider_errors)})"
        stop.append(text)
    if f.status == "max_steps" or (f.steps is not None and f.steps >= f.max_steps):
        stop.append(f"step limit ({f.max_steps}) reached")
    if f.status == "error" and not provider_failed:
        stop.append(f"agent error: {(f.agent_error or 'unknown')[:500]}")
    if not f.cost_known:
        stop.append("cost unknown, so the cost limit could not be checked")
    elif f.cost_usd is not None and f.cost_usd > f.cost_limit_usd:
        stop.append(f"cost limit passed: ${f.cost_usd:.3f} > ${f.cost_limit_usd:.2f}")

    provider = [f"the model provider failed: {short_error(f.agent_error)}"] if provider_failed else []
    if stop:
        return "FAIL", database + stop + provider, []
    if provider_failed and f.new_orders == 0:
        return "ERROR", [f"{provider[0]} (no order was placed)"], []
    if not f.verdict_passed:
        claim = ["agent said it succeeded, but the database disagrees"] if f.agent_success is True else []
        return "FAIL", database + provider + claim, []
    return "PASS", [], [f"the order was already correct when {provider[0]}"] if provider else []
