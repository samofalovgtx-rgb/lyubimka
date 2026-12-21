"""Up/down state machine.

A service is marked "down" only after ``fail_threshold`` failed checks in a
row (one slow network hiccup should not wake anybody up), and "up" again after
the first successful check. Each transition produces one event, which becomes
an alert.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from .checks import CheckResult
from .config import Service

UP = "up"
DOWN = "down"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class ServiceState:
    status: str = UNKNOWN
    fail_streak: int = 0
    first_fail_at: datetime | None = None
    down_since: datetime | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class DownEvent:
    service: str
    url: str
    since: datetime
    error: str
    failures: int


@dataclass(frozen=True)
class RecoveryEvent:
    service: str
    url: str
    down_since: datetime
    recovered_at: datetime
    last_error: str | None = None

    @property
    def duration(self) -> timedelta:
        return self.recovered_at - self.down_since


@dataclass(frozen=True)
class CertEvent:
    service: str
    url: str
    expires: datetime
    days_left: int


Event = DownEvent | RecoveryEvent | CertEvent


def apply_check(
    state: ServiceState, service: Service, result: CheckResult
) -> tuple[ServiceState, DownEvent | RecoveryEvent | None]:
    """Return the new state and the event (if the state changed)."""
    if result.ok:
        if state.status == DOWN:
            event = RecoveryEvent(
                service=service.name,
                url=service.url,
                down_since=state.down_since or result.checked_at,
                recovered_at=result.checked_at,
                last_error=state.last_error,
            )
            return ServiceState(status=UP), event
        return ServiceState(status=UP), None

    streak = state.fail_streak + 1
    first_fail_at = state.first_fail_at or result.checked_at
    error = result.error or "?"
    if state.status == DOWN:
        return replace(state, fail_streak=streak, last_error=error), None
    if streak >= service.fail_threshold:
        new_state = ServiceState(
            status=DOWN,
            fail_streak=streak,
            first_fail_at=first_fail_at,
            down_since=first_fail_at,
            last_error=error,
        )
        return new_state, DownEvent(service.name, service.url, first_fail_at, error, streak)
    return replace(state, fail_streak=streak, first_fail_at=first_fail_at, last_error=error), None
