"""Goals: what the agent is asked to do, when the goal can run, and how the database judges it.

Step 1 has one goal. More goals are added only when the owner says so.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .oracle import Verdict, verify_one_cash_order
from .settings import Settings

TUNIS = ZoneInfo("Africa/Tunis")


@dataclass(frozen=True)
class Goal:
    id: str
    title: str
    task: Callable[[Settings], str]  # the words the agent gets
    skip_reason: Callable[[datetime], str | None]  # None = can run now
    verify: Callable[[Path, set[str]], Verdict]  # judged from the database only


# --- Goal 1: Yasmine orders one dish from Dar Lella, pays cash ---------------

YASMINE_PHONE = "+21620111222"

# FoodGO's own clock decides if ordering is open. Dar Lella closes at 23:30 Tunis time,
# so near that time the goal is not testable (the app would rightly refuse).
_DAR_LELLA_CLOSES = (23, 30)
_SAFETY_MARGIN_MIN = 10


def _dar_lella_skip(now: datetime) -> str | None:
    local = now.astimezone(TUNIS)
    minutes_left = (_DAR_LELLA_CLOSES[0] * 60 + _DAR_LELLA_CLOSES[1]) - (local.hour * 60 + local.minute)
    if minutes_left < _SAFETY_MARGIN_MIN:
        return (
            f"It is {local:%H:%M} in Tunis and Dar Lella stops taking orders at 23:30. "
            "Run this goal earlier in the day."
        )
    return None


def _dar_lella_task(settings: Settings) -> str:
    return (
        f"You are testing a food ordering website called FoodGO, open at {settings.base_url} . "
        "Use it like a normal customer.\n"
        f"1. Sign in as the customer Yasmine (phone number {YASMINE_PHONE}). "
        "FoodGO sends a 6-digit code by text message; in this test version the code is shown on the screen.\n"
        "2. Order exactly one dish from the restaurant Dar Lella.\n"
        "3. Pay with cash (cash on delivery).\n"
        "4. Stop as soon as FoodGO confirms the order. Place only ONE order; never submit the order twice, "
        "even if a page looks slow.\n"
        "If you cannot do it, say clearly what stopped you. "
        f"Only use {settings.base_url} and no other website."
    )


ORDER_DAR_LELLA = Goal(
    id="order_dar_lella",
    title="Sign in as Yasmine, order one dish from Dar Lella, pay cash",
    task=_dar_lella_task,
    skip_reason=_dar_lella_skip,
    verify=lambda db, before: verify_one_cash_order(db, before, phone=YASMINE_PHONE, restaurant="Dar Lella"),
)

GOALS: dict[str, Goal] = {ORDER_DAR_LELLA.id: ORDER_DAR_LELLA}
