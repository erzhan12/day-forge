"""Canonical per-user working-day window policy for schedules.

Do not use the default constants as runtime policy: resolve a user's window
with :func:`get_schedule_window` at each HTTP/AI enforcement boundary.
"""

import datetime
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.utils import timezone

from schedules.models import UserScheduleSettings
from schedules.mutations import run_user_maintenance
from schedules.time_validation import grid_components

DEFAULT_DAY_START = datetime.time(6, 0)
DEFAULT_DAY_END = datetime.time(23, 0)
DEFAULT_TIME_ZONE = "UTC"

# ZoneInfo can reject bad input in several platform-dependent ways. Keep this
# shared tuple centralized while retaining distinct validate-vs-fallback APIs.
TIME_ZONE_RESOLUTION_ERRORS = (ZoneInfoNotFoundError, ValueError, OSError, TypeError)
TIME_ZONE_ERROR = "Must be a valid IANA time zone."

# Strict two-digit, zero-padded 24-hour HH:MM. ``datetime.strptime`` alone
# leniently accepts "6:0" / "06:5", which violates the HH:MM API contract, so
# guard with this pattern before parsing.
_HHMM_RE = re.compile(r"^\d{2}:\d{2}$")


def check_time_on_grid(value: datetime.time) -> str | None:
    """Return an error message if ``value`` is not a clean 5-minute-grid time.

    A ``datetime.time`` carrying non-zero seconds/microseconds (e.g.
    ``time(6, 0, 30)``) is rejected: HH:MM serialization truncates it, but
    downstream comparisons use the full value, so an off-second value breaks
    the alignment invariant. Also enforces ``minute % 5 == 0``. Returns
    ``None`` when the value is a clean grid time. Shared by ``validate_window``
    (string surface) and ``UserScheduleSettings.clean`` (model surface) so the
    grid/alignment rule lives in exactly one place.
    """
    off_minute_grid, sub_minute = grid_components(value)
    if sub_minute:
        return "Must not include seconds."
    if off_minute_grid:
        return "Must align to 5-minute granularity."
    return None


@dataclass(frozen=True)
class ScheduleWindow:
    day_start: datetime.time
    day_end: datetime.time

    @property
    def start_str(self) -> str:
        return self.day_start.strftime("%H:%M")

    @property
    def end_str(self) -> str:
        return self.day_end.strftime("%H:%M")

    @property
    def start_minutes(self) -> int:
        return self.day_start.hour * 60 + self.day_start.minute

    @property
    def end_minutes(self) -> int:
        return self.day_end.hour * 60 + self.day_end.minute


DEFAULT_WINDOW = ScheduleWindow(DEFAULT_DAY_START, DEFAULT_DAY_END)


@dataclass(frozen=True)
class ScheduleSettings:
    """Frozen runtime policy fetched once per request boundary."""

    window: ScheduleWindow
    time_zone: str


def validate_time_zone(value: object) -> ZoneInfo:
    """Return a resolved IANA zone or raise a stable Django validation error."""
    if not isinstance(value, str):
        raise ValidationError(TIME_ZONE_ERROR)
    try:
        return ZoneInfo(value)
    except TIME_ZONE_RESOLUTION_ERRORS as exc:
        raise ValidationError(TIME_ZONE_ERROR) from exc


def resolve_time_zone(value: object) -> datetime.tzinfo:
    """Resolve stored timezone safely; corrupted rows intentionally fall back to UTC."""
    try:
        return ZoneInfo(value)
    except TIME_ZONE_RESOLUTION_ERRORS:
        return datetime.UTC


def parse_hhmm(raw: object) -> datetime.time | None:
    """A strict two-digit ``HH:MM`` time, or ``None``."""
    if not isinstance(raw, str) or not _HHMM_RE.fullmatch(raw):
        return None
    try:
        return datetime.datetime.strptime(raw, "%H:%M").time()
    except ValueError:
        return None


def validate_window(day_start_str, day_end_str) -> tuple[ScheduleWindow | None, dict | None]:
    """Parse and validate a coupled ``HH:MM`` day-window pair."""
    errors: dict[str, str] = {}
    parsed: dict[str, datetime.time] = {}
    for field, raw in (("day_start", day_start_str), ("day_end", day_end_str)):
        if not isinstance(raw, str):
            errors[field] = "Must be an HH:MM string."
            continue
        # ``strptime`` alone accepts "6:0"/"06:5"; require strict zero-padded
        # two-digit HH:MM first so a non-canonical value is rejected.
        if not _HHMM_RE.match(raw):
            errors[field] = "Use HH:MM format."
            continue
        try:
            value = datetime.datetime.strptime(raw, "%H:%M").time()
        except ValueError:
            errors[field] = "Use HH:MM format."
            continue
        grid_error = check_time_on_grid(value)
        if grid_error:
            errors[field] = grid_error
            continue
        parsed[field] = value
    if errors:
        return None, errors
    if parsed["day_start"] >= parsed["day_end"]:
        errors["day_end"] = "Must be later than day_start; overnight windows are not supported."
        return None, errors
    return ScheduleWindow(parsed["day_start"], parsed["day_end"]), None


def get_schedule_settings_row(user) -> UserScheduleSettings:
    """Read policy cheaply; serialize first-use creation with other policy writes."""
    settings = UserScheduleSettings.objects.filter(user=user).first()
    if settings is None:
        def create_settings(locked_user):
            row, _ = UserScheduleSettings.objects.get_or_create(
                user=locked_user,
                defaults={
                    "day_start": DEFAULT_DAY_START,
                    "day_end": DEFAULT_DAY_END,
                    "time_zone": DEFAULT_TIME_ZONE,
                },
            )
            return row

        settings = run_user_maintenance(user.pk, create_settings)
    return settings


def get_schedule_settings(user) -> ScheduleSettings:
    settings = get_schedule_settings_row(user)
    return ScheduleSettings(
        ScheduleWindow(settings.day_start, settings.day_end), settings.time_zone
    )


def user_local_now(user) -> datetime.datetime:
    """User-local aware ``now`` from persisted settings.

    Mirrors the AI-view pattern in ``ai/views.py`` (the apply / draft / chat
    now() resolution): loads settings via ``get_schedule_settings`` and resolves
    the IANA zone via ``resolve_time_zone`` (which falls back to UTC on
    missing/corrupt values). Returns an aware datetime in the user's zone.
    """
    settings = get_schedule_settings(user)
    return timezone.localtime(timezone.now(), resolve_time_zone(settings.time_zone))


def user_local_date(user) -> datetime.date:
    """User-local calendar date. Thin ``.date()`` over ``user_local_now``."""
    return user_local_now(user).date()


def user_time_zone_readonly(user) -> datetime.tzinfo:
    """The user's saved zone without creating a settings row (feature 0107).

    Falls back to UTC when no settings row exists or the stored zone is
    invalid. Never reserves the SQLite writer.
    """
    time_zone = (
        UserScheduleSettings.objects.filter(user=user).values_list("time_zone", flat=True).first()
    )
    return resolve_time_zone(time_zone)


def user_local_date_readonly(user) -> datetime.date:
    """Non-creating ``today`` resolution for read-only callers (feature 0088).

    Unlike ``user_local_date``/``get_schedule_settings``, never creates a
    ``UserScheduleSettings`` row via ``run_user_maintenance`` and never
    reserves the SQLite writer. Falls back to UTC when no settings row
    exists or the stored zone is invalid.
    """
    return timezone.localtime(timezone.now(), user_time_zone_readonly(user)).date()


def get_schedule_window(user) -> ScheduleWindow:
    """Return a user's frozen window DTO.

    This is a single-user, request-scoped lookup. Do not call it in a loop
    over users: bulk callers should query ``UserScheduleSettings`` directly.
    """
    return get_schedule_settings(user).window


def clamp_boundary(
    start: datetime.time,
    end: datetime.time,
    window: ScheduleWindow,
    *,
    clamp_start: bool,
    clamp_end: bool,
) -> tuple[datetime.time, datetime.time] | None:
    """Clamp only requested boundaries, returning ``None`` if fully outside."""
    if clamp_start:
        if start > window.day_end:
            return None
        start = max(start, window.day_start)
    if clamp_end:
        if end < window.day_start:
            return None
        end = min(end, window.day_end)
    if start >= end:
        return None
    return start, end
