"""Step 1, live: the real model drives a real browser. Costs money: it runs only with `pytest -m live`, and needs a key."""

from datetime import datetime, timezone

import pytest

from robot.goals import ORDER_DAR_LELLA
from robot.human_check import describe
from robot.runner import run_goal
from robot.settings import load_settings

settings = load_settings()

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not settings.has_api_key, reason="no GOOGLE_API_KEY in .env"),
    pytest.mark.skipif(
        ORDER_DAR_LELLA.skip_reason(datetime.now(timezone.utc)) is not None, reason="Dar Lella is (almost) closed"
    ),
]


def test_yasmine_orders_one_dish_from_dar_lella_paying_cash(capsys):
    report = run_goal(ORDER_DAR_LELLA, settings)
    with capsys.disabled():  # always show it, also when the test passes
        print("\n" + "\n".join(describe(report.data)))
        if report.outcome == "ERROR":
            print("ERROR: " + "; ".join(report.reasons))
    if report.outcome == "ERROR":  # the model provider failed: neither a pass nor a robot failure
        pytest.skip("ERROR: " + "; ".join(report.reasons))
    assert report.outcome == "PASS", f"{report.reasons} (see {report.run_dir})"
