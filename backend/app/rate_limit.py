from collections import defaultdict, deque
from threading import Lock
from time import monotonic


class LoginRateLimiter:
    """Conservative in-process throttle for the single-worker local V1 runtime.

    This is not a distributed limiter. Keep the local API single-worker; a remote or
    multi-worker deployment must replace it with a shared persistent limiter first.
    """

    def __init__(self, max_attempts: int = 10, window_seconds: int = 900) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allowed(self, key: str) -> bool:
        now = monotonic()
        with self._lock:
            bucket = self._attempts[key]
            while bucket and now - bucket[0] > self.window_seconds:
                bucket.popleft()
            return len(bucket) < self.max_attempts

    def record_failure(self, key: str) -> None:
        with self._lock:
            self._attempts[key].append(monotonic())

    def clear(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)


login_limiter = LoginRateLimiter()
