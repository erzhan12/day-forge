"""Map a calendar date to the WHOOP records that describe it (feature 0107).

For date D in the user's zone:

1. Sleep: records from D−1 12:00 to D 12:00 local; naps dropped; the longest
   remaining record wins.
2. Recovery: WHOOP starts a cycle at sleep onset, so ``sleep.cycle_id`` is
   D's cycle and its recovery is D's recovery.
3. Previous day's strain: the cycle that ended at the sleep's start.
4. Workouts: those that started inside that previous cycle, oldest first.

The step count (feature 0144, ``load_step_day``) belongs to a whole cycle, so
it takes the day from the cycle's main sleep and needs none of steps 2-4.
``load_settled_steps`` (feature 0145) is stricter, for a use that cannot be
taken back.

Records stay in memory; nothing is stored, cached or logged.
"""

import dataclasses
import datetime

from whoop_sync import service

NOON = datetime.time(12, 0)


@dataclasses.dataclass(frozen=True)
class WhoopDay:
    date: datetime.date
    sleep: dict | None
    recovery: dict | None
    previous_cycle: dict | None
    workouts: list[dict]
    # The user's zone; bed/wake fall back to it when a record lacks an offset.
    tz: datetime.tzinfo = datetime.UTC


@dataclasses.dataclass(frozen=True)
class StepDay:
    """The step count of one WHOOP cycle. All ``None`` when there is no cycle."""

    date: datetime.date
    # The day the cycle belongs to; ``None`` when its sleep does not tell.
    cycle_date: datetime.date | None = None
    cycle_id: int | None = None
    cycle_state: str | None = None
    step_count: int | None = None


def parse_timestamp(value) -> datetime.datetime:
    """Parse a WHOOP ISO-8601 timestamp into an aware datetime."""
    if not isinstance(value, str):
        raise service.WhoopProviderError("WHOOP record has a malformed timestamp")
    try:
        parsed = datetime.datetime.fromisoformat(value)
    except ValueError:
        raise service.WhoopProviderError("WHOOP record has a malformed timestamp") from None
    if parsed.tzinfo is None:
        raise service.WhoopProviderError("WHOOP record has a malformed timestamp")
    return parsed


def _cycle_id(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise service.WhoopProviderError("WHOOP record has a malformed cycle id")
    return value


def _sleep_window(
    day: datetime.date, tz: datetime.tzinfo
) -> tuple[datetime.datetime, datetime.datetime]:
    """Noon of the day before to noon of ``day``, local."""
    return (
        datetime.datetime.combine(day - datetime.timedelta(days=1), NOON, tzinfo=tz),
        datetime.datetime.combine(day, NOON, tzinfo=tz),
    )


def _main_sleep(records: list[dict]) -> dict | None:
    best, best_length = None, None
    for record in records:
        nap = record.get("nap")
        if not isinstance(nap, bool):
            raise service.WhoopProviderError("WHOOP sleep has a malformed nap flag")
        length = parse_timestamp(record.get("end")) - parse_timestamp(record.get("start"))
        _cycle_id(record.get("cycle_id"))
        if nap:
            continue
        if best_length is None or length > best_length:
            best, best_length = record, length
    return best


def _previous_cycle(cycles: list[dict], sleep: dict, sleep_start) -> dict | None:
    """Newest cycle other than the sleep's own that ended by the sleep start."""
    current = sleep["cycle_id"]
    for cycle in cycles:
        if _cycle_id(cycle.get("id")) == current or cycle.get("end") is None:
            continue
        parse_timestamp(cycle.get("start"))
        if parse_timestamp(cycle["end"]) <= sleep_start:
            return cycle
    return None


def load_day(account, day: datetime.date, tz: datetime.tzinfo) -> WhoopDay:
    sleep = _main_sleep(service.fetch_sleeps(account, *_sleep_window(day, tz)))
    if sleep is None:
        return WhoopDay(
            date=day, sleep=None, recovery=None, previous_cycle=None, workouts=[], tz=tz
        )

    sleep_start = parse_timestamp(sleep["start"])
    recovery = service.fetch_recovery(account, sleep["cycle_id"])
    previous = _previous_cycle(
        service.fetch_cycles_ending_by(account, sleep_start, limit=2), sleep, sleep_start
    )
    workouts: list[dict] = []
    if previous is not None:
        cycle_start = parse_timestamp(previous["start"])
        cycle_end = parse_timestamp(previous["end"])
        started_inside = [
            (parse_timestamp(w.get("start")), w)
            for w in service.fetch_workouts(account, cycle_start, cycle_end)
        ]
        workouts = [
            w
            for start, w in sorted(started_inside, key=lambda item: item[0])
            if cycle_start <= start < cycle_end
        ]
    return WhoopDay(
        date=day,
        sleep=sleep,
        recovery=recovery,
        previous_cycle=previous,
        workouts=workouts,
        tz=tz,
    )


def _step_day(day: datetime.date, cycle: dict, cycle_date: datetime.date | None) -> StepDay:
    """Check the cycle fields the step export returns."""
    steps = cycle.get("step_count")
    if steps is not None and (isinstance(steps, bool) or not isinstance(steps, int) or steps < 0):
        raise service.WhoopProviderError("WHOOP cycle has a malformed step count")
    end = cycle.get("end")
    if end is not None:
        parse_timestamp(end)
    return StepDay(
        date=day,
        cycle_date=cycle_date,
        cycle_id=_cycle_id(cycle.get("id")),
        cycle_state="open" if end is None else "closed",
        step_count=steps,
    )


def _step_sleep(account, day: datetime.date, tz: datetime.tzinfo) -> dict | None:
    """The day's main sleep among those that start inside its window.

    WHOOP also returns a sleep that was already running at noon. ``load_day``
    keeps it, but here it would give one cycle's steps to two days.
    """
    window_start, window_end = _sleep_window(day, tz)
    records = service.fetch_sleeps(account, window_start, window_end)
    _main_sleep(records)  # a malformed record is an error even when it is skipped
    return _main_sleep(
        [r for r in records if window_start <= parse_timestamp(r["start"]) < window_end]
    )


def load_step_day(
    account, day: datetime.date, tz: datetime.tzinfo, today: datetime.date
) -> StepDay:
    """Step count for ``day``, which must not be after ``today``.

    A cycle runs from sleep to sleep, so after midnight the open cycle still
    belongs to yesterday: ``cycle_date`` says so, and stays ``None`` rather
    than being guessed from the clock.
    """
    if day == today:
        cycle = service.fetch_latest_cycle(account)
        if cycle is None:
            return StepDay(date=day)
        live = _step_day(day, cycle, None)
        if live.cycle_state != "open":
            return StepDay(date=day)
        matches = []
        for candidate in (day, day - datetime.timedelta(days=1)):
            sleep = _step_sleep(account, candidate, tz)
            if sleep is not None and sleep["cycle_id"] == live.cycle_id:
                matches.append(candidate)
        return dataclasses.replace(live, cycle_date=matches[0]) if len(matches) == 1 else live

    return _earlier_day(account, day, tz)[0]


def _earlier_day(
    account, day: datetime.date, tz: datetime.tzinfo
) -> tuple[StepDay, datetime.datetime | None]:
    """The steps of the cycle that ``day``'s main sleep opened, and its end."""
    sleep = _step_sleep(account, day, tz)
    cycle = None if sleep is None else service.fetch_cycle(account, sleep["cycle_id"])
    if cycle is None:
        return StepDay(date=day), None
    result = _step_day(day, cycle, day)
    if result.cycle_id != sleep["cycle_id"]:
        raise service.WhoopProviderError("WHOOP returned another cycle than requested")
    return result, None if cycle.get("end") is None else parse_timestamp(cycle["end"])


def load_settled_steps(
    account, day: datetime.date, tz: datetime.tzinfo, today: datetime.date
) -> int | None:
    """Steps that certainly belong to ``day``, or ``None``.

    When WHOOP misses a night the cycle can run on and hold the steps of two
    days. So a running cycle counts only on its own day, and an earlier day only
    if its cycle ended before noon of the next one, when the next night can
    still have begun.
    """
    if day == today:
        live = load_step_day(account, day, tz, today)
        return live.step_count if live.cycle_date == day else None
    result, end = _earlier_day(account, day, tz)
    noon = datetime.datetime.combine(day + datetime.timedelta(days=1), NOON, tzinfo=tz)
    return result.step_count if end is not None and end < noon else None
