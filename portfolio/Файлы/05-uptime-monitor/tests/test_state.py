from datetime import timedelta

from conftest import make_service, utc

from uptime.checks import CheckResult
from uptime.state import DOWN, UP, UNKNOWN, DownEvent, RecoveryEvent, ServiceState, apply_check

T0 = utc(2026, 12, 21, 12, 0, 0)


def ok(i: int) -> CheckResult:
    return CheckResult("Сторінка оплати", T0 + timedelta(minutes=i), True, 200, 120.0)


def fail(i: int, error: str = "HTTP 503 (очікувався 200)") -> CheckResult:
    return CheckResult("Сторінка оплати", T0 + timedelta(minutes=i), False, 503, 5.0, error)


def run(results, threshold=3, state=None):
    service = make_service(fail_threshold=threshold)
    state = state or ServiceState()
    events = []
    for r in results:
        state, event = apply_check(state, service, r)
        events.append(event)
    return state, events


def test_first_success_marks_up_without_alert():
    state, events = run([ok(0)])
    assert state.status == UP
    assert events == [None]


def test_down_only_after_k_consecutive_failures():
    state, events = run([ok(0), fail(1), fail(2)])
    assert state.status == UP
    assert state.fail_streak == 2
    assert events == [None, None, None]

    state, events = run([ok(0), fail(1), fail(2), fail(3)])
    assert state.status == DOWN
    assert isinstance(events[-1], DownEvent)
    assert events[-1].failures == 3


def test_down_since_is_the_first_failed_check():
    _, events = run([ok(0), fail(1), fail(2), fail(3)])
    assert events[-1].since == T0 + timedelta(minutes=1)


def test_success_in_between_resets_the_streak():
    state, events = run([fail(1), fail(2), ok(3), fail(4), fail(5)])
    assert state.status == UP
    assert state.fail_streak == 2
    assert state.first_fail_at == T0 + timedelta(minutes=4)
    assert all(e is None for e in events)


def test_no_repeated_alert_while_down():
    state, events = run([fail(1), fail(2), fail(3), fail(4), fail(5)])
    assert state.status == DOWN
    assert [type(e).__name__ for e in events] == ["NoneType", "NoneType", "DownEvent", "NoneType", "NoneType"]
    assert state.fail_streak == 5


def test_recovery_event_with_duration():
    state, events = run([ok(0), fail(1), fail(2), fail(3), ok(9)])
    assert state.status == UP
    assert state.fail_streak == 0
    event = events[-1]
    assert isinstance(event, RecoveryEvent)
    assert event.down_since == T0 + timedelta(minutes=1)
    assert event.recovered_at == T0 + timedelta(minutes=9)
    assert event.duration == timedelta(minutes=8)
    assert event.last_error == "HTTP 503 (очікувався 200)"


def test_threshold_one_alerts_immediately():
    state, events = run([fail(1)], threshold=1)
    assert state.status == DOWN
    assert isinstance(events[0], DownEvent)


def test_unknown_service_that_never_worked_still_alerts():
    state, events = run([fail(1), fail(2), fail(3)])
    assert state.status == DOWN
    assert isinstance(events[-1], DownEvent)


def test_last_error_is_the_latest_one():
    state, _ = run([fail(1, "A"), fail(2, "B"), fail(3, "C"), fail(4, "D")])
    assert state.last_error == "D"
    assert ServiceState().status == UNKNOWN
