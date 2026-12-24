import json
import sys
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from robot import runner  # noqa: E402
from robot.foodgo_server import FoodGoServer, foodgo_is_untouched  # noqa: E402
from robot.goals import Goal  # noqa: E402
from robot.oracle import Check, Verdict  # noqa: E402
from robot.settings import load_settings  # noqa: E402


@pytest.fixture(scope="session")
def settings():
    return load_settings()


@pytest.fixture(scope="module")
def foodgo(settings, tmp_path_factory):
    """A freshly seeded FoodGO on the test database; stopped afterwards."""
    server = FoodGoServer(settings, log_path=tmp_path_factory.mktemp("log") / "foodgo.log")
    with server.fresh():
        yield server
    assert foodgo_is_untouched(settings) == [], "FoodGO folder was modified"


@pytest.fixture()
def fake_run(monkeypatch, tmp_path):
    """run_goal from start to finish with a fake agent, a fake FoodGO and a fake database. Returns the saved run.json."""

    def run(*, passed, new_orders, raises=None, provider_errors=(), **result):
        async def fake_agent(goal, settings, run_dir, calls):
            for what in provider_errors:
                calls.failed(what)
            if raises:
                raise raises
            facts = dict(status="completed", success=None, text="", error=None, steps=1, usage={}, cost_usd=0.01, messages=[], duration_s=60)
            return SimpleNamespace(**{**facts, **result})

        monkeypatch.setenv("GOOGLE_API_KEY", "fake")
        monkeypatch.setattr(runner, "_run_agent", fake_agent)
        monkeypatch.setattr(runner, "FoodGoServer", lambda *a, **k: SimpleNamespace(fresh=nullcontext))
        monkeypatch.setattr(runner, "foodgo_is_untouched", lambda s: [])
        monkeypatch.setattr(runner, "snapshot_order_ids", lambda db: set())
        settings = replace(load_settings(), runs_dir=tmp_path, max_steps=50, time_limit_s=900, cost_limit_usd=1.0)
        verdict = Verdict(passed, [Check("the order", passed)], new_orders=new_orders)
        goal = Goal("fake", "fake", lambda s: "", lambda now: None, lambda db, before: verdict)
        report = runner.run_goal(goal, settings)
        return json.loads((report.run_dir / "run.json").read_text(encoding="utf-8"))

    return run
