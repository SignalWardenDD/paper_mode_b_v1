from datetime import datetime, timezone
import time


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def sleep_seconds(s: int):
    time.sleep(max(0, s))


def bps_to_mult(bps: float) -> float:
    return 1.0 + bps / 10000.0


def pct(x):
    return 100.0 * x
