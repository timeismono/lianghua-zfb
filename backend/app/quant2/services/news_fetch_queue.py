"""S02.3-E01 news collection reliability: global request queue with
per-provider concurrency cap, configurable minimum interval, HTTP 429
cooldown, Retry-After support, bounded exponential backoff with jitter.

Design constraints (owner):
- Rate limiting is NEVER solved by infinite retry: attempts are capped
  (max_retries), 429 puts the provider into cooldown, and a request made
  during cooldown fails fast (recorded) instead of hammering upstream.
- One provider failing must not affect other providers: state (lock,
  semaphore, cooldown, last-request time) is strictly per provider; the
  only global element is the queue lock guarding that registry.
- Every attempt's failure reason / retry count is returned to the caller
  for persistence in quant2_news_fetch_runs.

The queue is process-local (single api process in the isolated stack);
cooldown state is mirrored into quant2_news_sources.detail by the route
so it survives restarts as evidence, and re-seeded on startup reads.
Clock/sleeper/jitter are injectable for deterministic tests.
"""
from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, TypeVar

from app.config import settings
from ..providers.base import ProviderUnavailable, UnsupportedCapability

T = TypeVar("T")


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Retry-After: delta-seconds or HTTP-date. Returns seconds or None."""
    if not value:
        return None
    v = str(value).strip()
    if v.isdigit():
        return float(v)
    try:
        dt = parsedate_to_datetime(v)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    ref = now or datetime.now(timezone.utc)
    return max(0.0, (dt - ref).total_seconds())


def is_rate_limited(exc: BaseException) -> bool:
    status = getattr(exc, "status_code", None)
    if status == 429:
        return True
    msg = str(exc).lower()
    return "429" in msg or "rate limit" in msg or "too many requests" in msg


@dataclass
class FetchOutcome:
    value: object = None
    attempts: int = 0          # total attempts made (>=1 when executed)
    retries: int = 0           # attempts - 1
    failures: list[str] = field(default_factory=list)
    rate_limited: bool = False
    cooldown_until: datetime | None = None
    waited_seconds: float = 0.0


class _ProviderState:
    def __init__(self, concurrency: int):
        self.semaphore = threading.Semaphore(max(1, concurrency))
        self.lock = threading.RLock()
        self.last_request_monotonic: float | None = None
        self.cooldown_until_monotonic: float | None = None
        self.cooldown_until: datetime | None = None
        self.consecutive_failures = 0


class NewsFetchQueue:
    """Global queue: one registry, per-provider isolation."""

    def __init__(self, *, min_interval_seconds: float | None = None,
                 max_retries: int | None = None,
                 retry_base_seconds: float | None = None,
                 retry_max_seconds: float | None = None,
                 cooldown_seconds: float | None = None,
                 concurrency: int | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 sleeper: Callable[[float], None] = time.sleep,
                 jitter: Callable[[float], float] | None = None,
                 now_fn: Callable[[], datetime] | None = None):
        self.min_interval = (settings.news_provider_min_interval_seconds
                             if min_interval_seconds is None else min_interval_seconds)
        self.max_retries = (settings.news_max_retries
                            if max_retries is None else max_retries)
        self.retry_base = (settings.news_retry_base_seconds
                           if retry_base_seconds is None else retry_base_seconds)
        self.retry_max = (settings.news_retry_max_seconds
                          if retry_max_seconds is None else retry_max_seconds)
        self.cooldown_seconds = (settings.news_429_cooldown_seconds
                                 if cooldown_seconds is None else cooldown_seconds)
        self.concurrency = (settings.news_provider_concurrency
                            if concurrency is None else concurrency)
        self._clock = clock
        self._sleep = sleeper
        self._jitter = jitter if jitter is not None else (
            lambda cap: random.uniform(0, cap))
        self._now = now_fn or (lambda: datetime.now(timezone.utc))
        self._registry_lock = threading.Lock()
        self._states: dict[str, _ProviderState] = {}

    # -- state ---------------------------------------------------------
    def _state(self, provider_id: str) -> _ProviderState:
        with self._registry_lock:
            st = self._states.get(provider_id)
            if st is None:
                st = _ProviderState(self.concurrency)
                self._states[provider_id] = st
            return st

    def seed_cooldown(self, provider_id: str, cooldown_until: datetime | None):
        """Restore persisted cooldown (e.g. after restart) if still future."""
        if cooldown_until is None:
            return
        if cooldown_until.tzinfo is None:
            cooldown_until = cooldown_until.replace(tzinfo=timezone.utc)
        remaining = (cooldown_until - self._now()).total_seconds()
        if remaining <= 0:
            return
        st = self._state(provider_id)
        with st.lock:
            st.cooldown_until = cooldown_until
            st.cooldown_until_monotonic = self._clock() + remaining

    def cooldown_remaining(self, provider_id: str) -> float:
        st = self._state(provider_id)
        with st.lock:
            if st.cooldown_until_monotonic is None:
                return 0.0
            return max(0.0, st.cooldown_until_monotonic - self._clock())

    def status(self, provider_id: str) -> dict:
        st = self._state(provider_id)
        with st.lock:
            return {"provider_id": provider_id,
                    "cooldown_until": (st.cooldown_until.isoformat()
                                       if st.cooldown_until else None),
                    "cooldown_remaining_seconds": round(
                        self.cooldown_remaining(provider_id), 3),
                    "consecutive_failures": st.consecutive_failures,
                    "min_interval_seconds": self.min_interval,
                    "max_retries": self.max_retries,
                    "concurrency": self.concurrency}

    # -- execution -----------------------------------------------------
    def execute(self, provider_id: str, fetch: Callable[[], T]) -> FetchOutcome:
        """Run fetch under per-provider concurrency + pacing + bounded
        retry. Raises the last ProviderUnavailable (with .outcome
        attached) when attempts are exhausted or during cooldown."""
        st = self._state(provider_id)
        outcome = FetchOutcome()
        with st.semaphore:
            remaining = self.cooldown_remaining(provider_id)
            if remaining > 0:
                outcome.rate_limited = True
                outcome.cooldown_until = st.cooldown_until
                outcome.failures.append(
                    f"provider {provider_id} in 429 cooldown "
                    f"({remaining:.0f}s remaining); request not sent")
                err = ProviderUnavailable(outcome.failures[-1])
                err.status_code = 429
                err.retry_after_seconds = remaining
                err.outcome = outcome
                raise err
            attempt = 0
            while True:
                attempt += 1
                outcome.attempts = attempt
                outcome.retries = attempt - 1
                waited = self._pace(st)
                outcome.waited_seconds += waited
                with st.lock:
                    st.last_request_monotonic = self._clock()
                try:
                    outcome.value = fetch()
                except Exception as exc:  # provider failure, isolated
                    outcome.failures.append(f"attempt {attempt}: {exc}")
                    with st.lock:
                        st.consecutive_failures += 1
                    limited = is_rate_limited(exc)
                    if limited:
                        outcome.rate_limited = True
                        self._start_cooldown(st, exc)
                        outcome.cooldown_until = st.cooldown_until
                    # 429: enter cooldown and stop this run immediately.
                    # The run is recoverable after cooldown; retrying
                    # through a rate limit is exactly what is forbidden.
                    if (limited or attempt > self.max_retries
                            or isinstance(exc, UnsupportedCapability)):
                        try:
                            exc.outcome = outcome  # type: ignore[attr-defined]
                        except Exception:
                            pass
                        raise
                    delay = self._backoff_delay(attempt, exc)
                    outcome.waited_seconds += delay
                    if delay > 0:
                        self._sleep(delay)
                    continue
                with st.lock:
                    st.consecutive_failures = 0
                return outcome

    def _pace(self, st: _ProviderState) -> float:
        if self.min_interval <= 0:
            return 0.0
        with st.lock:
            last = st.last_request_monotonic
        if last is None:
            return 0.0
        wait = self.min_interval - (self._clock() - last)
        if wait > 0:
            self._sleep(wait)
            return wait
        return 0.0

    def _backoff_delay(self, attempt: int, exc: BaseException) -> float:
        retry_after = getattr(exc, "retry_after_seconds", None)
        if retry_after is not None:
            return min(float(retry_after), self.retry_max)
        cap = min(self.retry_max, self.retry_base * (2 ** (attempt - 1)))
        return cap + self._jitter(cap * 0.5)

    def _start_cooldown(self, st: _ProviderState, exc: BaseException):
        retry_after = getattr(exc, "retry_after_seconds", None)
        seconds = (float(retry_after) if retry_after is not None
                   else self.cooldown_seconds)
        seconds = max(seconds, 0.0)
        with st.lock:
            st.cooldown_until_monotonic = self._clock() + seconds
            st.cooldown_until = self._now() + timedelta(seconds=seconds)


# Process-wide global queue (single api process). Tests construct their
# own instances with fake clocks; production code uses this singleton.
GLOBAL_QUEUE = NewsFetchQueue()
