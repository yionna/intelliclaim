"""Per-call budgets shared by orchestration and the guarded SQL executor."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import signal
import threading
import time


class DeadlineExceeded(TimeoutError):
    pass


@dataclass(frozen=True)
class Limits:
    deadline: float = float("inf")
    query_seconds: float = 10
    max_rows: int = 500
    max_bytes: int = 128_000


CURRENT_LIMITS = ContextVar("claims_limits", default=Limits())


def remaining(deadline):
    value = deadline - time.monotonic()
    if value <= 0:
        raise DeadlineExceeded("The execution deadline was reached.")
    return value


@contextmanager
def request_limits(limits):
    token = CURRENT_LIMITS.set(limits)
    alarm = hasattr(signal, "setitimer") and threading.current_thread() is threading.main_thread()
    previous = None
    started = time.monotonic()
    try:
        if alarm:
            delay = remaining(limits.deadline)
            previous = (signal.getsignal(signal.SIGALRM), signal.getitimer(signal.ITIMER_REAL))
            def expire(signum, frame):
                raise DeadlineExceeded("The execution deadline was reached.")
            signal.signal(signal.SIGALRM, expire)
            old_delay = previous[1][0]
            signal.setitimer(signal.ITIMER_REAL, min(delay, old_delay) if old_delay else delay)
        yield
    finally:
        CURRENT_LIMITS.reset(token)
        if previous:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous[0])
            delay, interval = previous[1]
            if delay:
                signal.setitimer(signal.ITIMER_REAL, max(0.000001, delay-(time.monotonic()-started)), interval)
