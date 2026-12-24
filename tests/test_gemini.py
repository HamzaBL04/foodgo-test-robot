"""Retries and pacing of the model calls, against a fake Google and a fake clock. No AI, no network, no real waiting."""

import asyncio

import httpx2
import pytest
from browser_use.agent.loop import build_agent
from browser_use.llm import resolve_model
from pydantic_ai import Agent

from robot.gemini import ModelCalls, PacedClient, gemini_model
from robot.settings import load_settings

ERRORS = {
    503: {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}},
    429: {
        "error": {
            "code": 429,
            "message": "You exceeded your current quota",
            "status": "RESOURCE_EXHAUSTED",
            "details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}],
        }
    },
}
ANSWER = {
    "candidates": [{"content": {"role": "model", "parts": [{"text": "hello"}]}, "finishReason": "STOP"}],
    "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1, "totalTokenCount": 2},
}


class FakeTime:
    """A clock that only moves when somebody sleeps."""

    def __init__(self):
        self.now, self.sleeps = 1000.0, []

    def clock(self):
        return self.now

    async def sleep(self, seconds, *_):
        self.sleeps.append(seconds)
        self.now += seconds


def ask(answers, *, per_minute=0, time=None, first_wait_s=0.0):
    """One question to the model. `answers`: what fake Google says to each call. Returns (calls, times, error)."""
    time = time or FakeTime()
    calls = ModelCalls(per_minute, clock=time.clock, sleep=time.sleep)
    times = []

    def google(request):
        times.append(time.now)
        a = answers[min(len(times), len(answers)) - 1]
        if isinstance(a, Exception):
            raise a
        return httpx2.Response(200, json=ANSWER) if a == 200 else httpx2.Response(a, json=ERRORS[a])

    async def go():
        async with PacedClient(calls, transport=httpx2.MockTransport(google)) as client:
            model, extra = resolve_model(
                gemini_model("gemini-3.5-flash-lite", client, api_key="fake", first_wait_s=first_wait_s, jitter=0.0)
            )
            # The settings browser-use itself would send, so its own "2 retries" would show up here.
            settings = build_agent(model, model_settings=extra).model_settings
            await Agent(model, model_settings=settings).run("hi")

    try:
        asyncio.run(go())
    except Exception as e:
        return calls, times, type(e).__name__
    return calls, times, None


def test_busy_503_is_tried_7_times():
    calls, times, error = ask([503])
    assert (len(times), error) == (7, "ModelUnavailableError")
    assert calls.errors == {"503": 7}


def test_recovers_when_google_comes_back():
    calls, times, error = ask([503, 503, 503, 503, 200])
    assert (len(times), error) == (5, None)
    assert calls.errors == {"503": 4}


def test_waits_between_retries_grow(monkeypatch):
    time = FakeTime()
    monkeypatch.setattr(asyncio, "sleep", time.sleep)  # what Google's client uses to wait
    ask([503], time=time, first_wait_s=1.0)
    assert [s for s in time.sleeps if s] == [1, 2, 4, 8, 16, 32]


def test_quota_429_is_not_retried():
    calls, times, error = ask([429])
    assert (len(times), error) == (1, "ModelRateLimitError")
    assert calls.errors == {"429": 1}


def test_connection_errors_and_timeouts_are_counted():
    assert ask([httpx2.ConnectError("refused"), 200])[0].errors == {"connection error": 1}
    assert ask([httpx2.ReadTimeout("slow"), 200])[0].errors == {"timeout": 1}


def test_retries_are_paced_too():
    _, times, _ = ask([503], per_minute=12)
    assert [b - a for a, b in zip(times, times[1:])] == [5] * 6


def pace(calls, n):
    async def go():
        for _ in range(n):
            await calls.pace()

    asyncio.run(go())


def test_never_more_than_the_limit_in_any_minute():
    time, starts = FakeTime(), []
    calls = ModelCalls(12, clock=time.clock, sleep=time.sleep)
    for _ in range(100):
        pace(calls, 1)
        starts.append(time.now)
    assert max(sum(1 for t in starts if s <= t < s + 60) for s in starts) == 12
    assert calls.waited_s == pytest.approx(99 * 5)


def test_no_wait_when_calls_are_already_slow():
    time = FakeTime()
    calls = ModelCalls(12, clock=time.clock, sleep=time.sleep)
    for _ in range(5):
        pace(calls, 1)
        time.now += 7
    assert time.sleeps == []


def test_calls_at_the_same_moment_get_different_slots():
    waits = []

    async def note(seconds):
        waits.append(seconds)

    calls = ModelCalls(12, clock=lambda: 0.0, sleep=note)

    async def go():
        await asyncio.gather(*(calls.pace() for _ in range(4)))

    asyncio.run(go())
    assert waits == [5, 10, 15]


def test_zero_turns_pacing_off():
    time = FakeTime()
    pace(ModelCalls(0, clock=time.clock, sleep=time.sleep), 50)
    assert time.sleeps == []


@pytest.mark.parametrize("cancelled_after,errors", [(1, {}), (120, {"no answer": 1})])
def test_only_a_long_silent_call_counts_as_provider_problem(cancelled_after, errors):
    time = FakeTime()
    calls = ModelCalls(0, clock=time.clock, sleep=time.sleep)

    async def silent(request):
        time.now += cancelled_after
        raise asyncio.CancelledError

    async def go():
        async with PacedClient(calls, transport=httpx2.MockTransport(silent)) as client:
            await client.get("http://google.test")

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(go())
    assert calls.errors == errors


def test_setting_defaults_to_12_and_can_be_changed(monkeypatch):
    monkeypatch.delenv("MAX_REQUESTS_PER_MINUTE", raising=False)
    assert load_settings().max_requests_per_minute == 12
    monkeypatch.setenv("MAX_REQUESTS_PER_MINUTE", "8")
    assert load_settings().max_requests_per_minute == 8
