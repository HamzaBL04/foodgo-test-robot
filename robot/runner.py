"""Run one goal from start to finish and save everything about it in runs/<run id>/.

Flow: check limits and time -> fresh FoodGO -> remember existing orders -> agent runs ->
the DATABASE judges -> save run.json, steps.jsonl, screenshots/.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from .foodgo_server import FoodGoServer, foodgo_is_untouched
from .gemini import ModelCalls, PacedClient, gemini_model
from .goals import Goal
from .human_check import check_human_like, unknown
from .oracle import Verdict, snapshot_order_ids
from .outcome import Facts, decide
from .recording import save_transcript
from .settings import Settings

# The agent loop gets the time limit minus this, because browser start and stop are not counted by browser-use.
_OVERHEAD_S = 40


@dataclass
class RunReport:
    run_dir: Path
    outcome: str  # PASS | FAIL | ERROR | SKIPPED (see outcome.py)
    reasons: list[str]
    data: dict


def _cost_usd(result, settings: Settings) -> tuple[float | None, str]:
    """browser-use's own estimate; if it does not know the model's price, an optional price from .env."""
    if result.cost_usd is not None:
        return float(result.cost_usd), "browser-use price table"
    pin, pout = os.environ.get("PRICE_INPUT_PER_MTOK"), os.environ.get("PRICE_OUTPUT_PER_MTOK")
    if pin and pout:
        u = result.usage
        cost = u.get("input", 0) / 1e6 * float(pin) + u.get("output", 0) / 1e6 * float(pout)
        return cost, "PRICE_*_PER_MTOK from .env"
    return None, "unknown (model price not known; set PRICE_INPUT_PER_MTOK and PRICE_OUTPUT_PER_MTOK in .env)"


def _agent_time_s(settings: Settings) -> int:
    return max(30, settings.time_limit_s - _OVERHEAD_S)


def _time_ran_out(result, settings: Settings) -> bool:
    """True when browser-use cut the agent off because of the time limit.

    A little before its limit, browser-use stops the work and asks once for a final answer. That run can still end as
    "completed" or "error", so the status alone does not tell. No normal model call or browser action runs past that point.
    """
    from browser_use.agent.loop import Session

    cut_off = Session.delivery_at(SimpleNamespace(timeout_s=_agent_time_s(settings)))  # browser-use's own formula
    return result.duration_s >= cut_off


async def _run_agent(goal: Goal, settings: Settings, run_dir: Path, calls: ModelCalls):
    from browser_use import Agent, Browser  # after settings: telemetry is already off

    browser = Browser(
        "chromium",
        headless=settings.headless,
        allowed_domains=[settings.base_url],  # only FoodGO
        block_ip_addresses=True,
    )
    async with PacedClient(calls) as client:
        agent = Agent(
            goal.task(settings),
            gemini_model(settings.model, client),
            browser=browser,
            workspace=run_dir / "workspace",
            judge=False,  # the agent never grades itself; the database does
            web_search=False,
        )
        # Outer limit covers browser start and stop too, which the agent's own timeout does not.
        return await asyncio.wait_for(
            agent.run(max_steps=settings.max_steps, timeout=_agent_time_s(settings)), timeout=settings.time_limit_s
        )


def run_goal(goal: Goal, settings: Settings) -> RunReport:
    now = datetime.now(timezone.utc)
    run_id = f"{now:%Y%m%d-%H%M%S}_{goal.id}"
    run_dir = settings.runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    data: dict = {
        "run_id": run_id,
        "goal": goal.id,
        "title": goal.title,
        "started_at": now.isoformat(),
        "model": settings.model,
        "limits": {
            "max_steps": settings.max_steps,
            "time_seconds": settings.time_limit_s,
            "cost_usd": settings.cost_limit_usd,
            "model_requests_per_minute": settings.max_requests_per_minute,
        },
        "allowed_site": settings.base_url,
    }

    def finish(outcome: str, reasons: list[str], notes: list[str] | None = None) -> RunReport:
        if "human_like" not in data:
            data.update(unknown("no recorded steps to check"))
        data.update(outcome=outcome, reasons=reasons, notes=notes or [], finished_at=datetime.now(timezone.utc).isoformat())
        (run_dir / "run.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return RunReport(run_dir, outcome, reasons, data)

    if (why := goal.skip_reason(now)) is not None:
        return finish("SKIPPED", [why])
    if not settings.has_api_key:
        return finish("SKIPPED", ["No Google key found. Put GOOGLE_API_KEY in .env (see .env.example)."])
    if dirty := foodgo_is_untouched(settings):
        return finish("FAIL", [f"FoodGO folder already has changes before the run: {dirty[:3]}"])

    server = FoodGoServer(settings, log_path=run_dir / "foodgo-server.log")
    problems: list[str] = []
    status: str | None = None
    result = None
    calls = ModelCalls(settings.max_requests_per_minute)
    started = time.monotonic()
    try:
        with server.fresh():
            before = snapshot_order_ids(settings.db_path)
            data["orders_before"] = len(before)
            try:
                result = asyncio.run(_run_agent(goal, settings, run_dir, calls))
            except asyncio.TimeoutError:
                status = "timeout"
            except Exception as e:  # the agent library failed; the database still gets its say
                problems.append(f"agent crashed: {type(e).__name__}: {str(e)[:300]}")
            verdict: Verdict = goal.verify(settings.db_path, before)
    except Exception as e:
        return finish("FAIL", [f"could not run FoodGO: {type(e).__name__}: {str(e)[:300]}"])
    data["duration_seconds"] = round(time.monotonic() - started, 1)
    data["model_calls"] = calls.to_dict()

    # What the agent said is recorded, but never used to decide anything.
    cost: float | None = None
    if result is not None:
        status = result.status
        cost, cost_source = _cost_usd(result, settings)
        data.update(
            agent_status=result.status,
            agent_seconds=round(result.duration_s, 1),  # without starting FoodGO and the browser
            time_limit_hit=_time_ran_out(result, settings),
            agent_claim={"success": result.success, "text": (result.text or "")[:2000]},
            agent_error=result.error,
            steps=result.steps,
            tokens=dict(result.usage),
            cost_usd=cost,
            cost_source=cost_source,
            **{"files": save_transcript(result.messages, run_dir)},
        )
        # Real mouse and keyboard, or code? Recorded and printed only: it never adds a reason to fail.
        data.update(check_human_like(result.messages))

    data["verdict"] = verdict.to_dict()
    if dirty := foodgo_is_untouched(settings):
        problems.append(f"FoodGO folder was changed: {dirty[:3]}")
    data["foodgo_untouched"] = not dirty
    return finish(
        *decide(
            Facts(
                verdict_passed=verdict.passed,
                failed_checks=[c.name for c in verdict.checks if not c.passed],
                new_orders=verdict.new_orders,
                max_steps=settings.max_steps,
                time_limit_s=settings.time_limit_s,
                cost_limit_usd=settings.cost_limit_usd,
                status=status,
                time_limit_hit=data.get("time_limit_hit", False),
                agent_error=result.error if result else None,
                agent_success=result.success if result else None,
                steps=result.steps if result else None,
                cost_known=result is None or cost is not None,
                cost_usd=cost,
                provider_errors=calls.errors,
                other_failures=problems,
            )
        )
    )
