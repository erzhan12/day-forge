"""Which days of a paired Habitica item count as done (feature 0131).

Pure rules over Habitica's task history. Facts they rest on, from its source:

- A Daily gets a ``completed: true`` entry when ticked and loses it when
  unticked. A missed Daily gets a ``completed: false`` entry at the day turnover.
- A Habit has one entry per day. Every click moves its time, "-" adds to
  ``scoredDown`` and never lowers ``scoredUp``.
- The "yesterday" prompt ticks Dailies first and runs the turnover after it.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo


@dataclass(frozen=True)
class HabiticaDay:
    """How Habitica splits time into days for one user."""

    zone: tzinfo
    day_start: int
    turnovers: tuple[datetime, ...]

    def date_of(self, moment: datetime) -> date:
        """The date shown by the clock, or the day before until ``day_start``."""
        local = moment.astimezone(self.zone)
        return local.date() - timedelta(days=local.hour < self.day_start)

    def turned_over_after(self, moment: datetime) -> bool:
        """Whether a turnover ran later on the same day as ``moment``."""
        day = self.date_of(moment)
        return any(t > moment and self.date_of(t) == day for t in self.turnovers)


def entry_time(entry: dict) -> datetime | None:
    raw = entry.get("date")
    if type(raw) not in (int, float):
        return None
    try:
        return datetime.fromtimestamp(raw / 1000, UTC)
    except (ValueError, OverflowError, OSError):
        return None


def _timed(history: Iterable, since: datetime) -> list[tuple[datetime, dict]]:
    timed = []
    for entry in history:
        moment = entry_time(entry) if isinstance(entry, dict) else None
        if moment is not None and moment >= since:
            timed.append((moment, entry))
    return timed


def daily_marks(history: Iterable, since: datetime) -> list[datetime]:
    """When the Daily was ticked, for the ticks that still stand."""
    return [moment for moment, entry in _timed(history, since) if entry.get("completed") is True]


def daily_mark_date(moment: datetime, day: HabiticaDay) -> date:
    """A tick followed by a turnover on the same day answered "yesterday"."""
    return day.date_of(moment) - timedelta(days=day.turned_over_after(moment))


def habit_marks(
    history: Iterable, since: datetime, active_since: datetime, day: HabiticaDay
) -> dict[date, datetime]:
    """The days with more "+" than "-", each with the time of its last click."""
    marks = {}
    for moment, entry in _timed(history, since):
        up, down = entry.get("scoredUp"), entry.get("scoredDown") or 0
        if type(up) is not int or type(down) is not int or up <= down:
            continue
        target = day.date_of(moment)
        # The entry does not say when its "+" was made. With a "-" on the day
        # the pair was created, the "+" may be older than the pair.
        if down and target == day.date_of(active_since):
            continue
        marks[target] = max(moment, marks.get(target, moment))
    return marks
