"""The Gemini model the agent uses: patient when Google is busy, and never faster than the per-minute limit.

Both work inside the web client, so every single call to Google is paced and counted, the retries too.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

import httpx2

MAX_RETRIES = 6  # browser-use asks for 2. Google's client waits about 1, 2, 4, 8, 16 and 32 s between tries.
# 429 is left out on purpose: retrying a used-up daily quota is useless, and this list cannot tell it from a
# per-minute limit. Pacing is what keeps us away from the per-minute limit.
RETRY_STATUS_CODES = [408, 500, 502, 503, 504]
_NO_ANSWER_S = 60  # a call cancelled after waiting this long counts as a provider problem


class ModelCalls:
    """Spaces out the calls to the model and counts the ones that failed.

    Calls start at least 60 / per_minute seconds apart. That keeps any 60 seconds under the limit,
    also when one run starts right after another. per_minute = 0 turns the pacing off.
    """

    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._gap = 60 / per_minute if per_minute > 0 else 0.0
        self._next = float("-inf")
        self.clock, self._sleep = clock, sleep
        self.calls = 0
        self.waited_s = 0.0
        self.errors: dict[str, int] = {}

    async def pace(self) -> None:
        now = self.clock()
        start = max(now, self._next)
        self._next = start + self._gap  # reserved before waiting, so two calls at once cannot take the same slot
        self.calls += 1
        if start > now:
            self.waited_s += start - now
            await self._sleep(start - now)

    def failed(self, what: str) -> None:
        self.errors[what] = self.errors.get(what, 0) + 1

    def to_dict(self) -> dict:
        return {"calls": self.calls, "paced_wait_seconds": round(self.waited_s, 1), "provider_errors": self.errors}


class PacedClient(httpx2.AsyncClient):
    def __init__(self, calls: ModelCalls, **kwargs):
        # The same timeouts pydantic-ai gives its own Google client; browser-use's limits are shorter anyway.
        super().__init__(timeout=httpx2.Timeout(1200, connect=5), **kwargs)
        self._calls = calls

    async def send(self, request, **kwargs):
        await self._calls.pace()
        started = self._calls.clock()
        try:
            response = await super().send(request, **kwargs)
        except httpx2.TimeoutException:
            self._calls.failed("timeout")
            raise
        except httpx2.TransportError:
            self._calls.failed("connection error")
            raise
        except asyncio.CancelledError:
            if self._calls.clock() - started >= _NO_ANSWER_S:
                self._calls.failed("no answer")
            raise
        if response.status_code in (408, 429) or response.status_code >= 500:
            self._calls.failed(str(response.status_code))
        return response


def gemini_model(name: str, client: PacedClient, *, api_key: str | None = None, first_wait_s: float = 1.0, jitter: float = 1.0):
    """A model for browser-use's Agent. The caller closes the client. Without api_key, the key comes from .env."""
    from google.genai.types import HttpRetryOptions
    from pydantic_ai.models.google import GoogleModel
    from pydantic_ai.providers.google import GoogleProvider

    retry = HttpRetryOptions(http_status_codes=RETRY_STATUS_CODES, initial_delay=first_wait_s, jitter=jitter)
    provider = GoogleProvider(api_key=api_key, http_client=client, retry_options=retry)
    # The number of tries comes from max_retries: on every request it replaces the one in retry_options.
    return GoogleModel(name, provider=provider, settings={"max_retries": MAX_RETRIES})
