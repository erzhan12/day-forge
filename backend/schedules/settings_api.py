"""JSON endpoint for the per-user schedule window, time zone and planning rules."""

from common.http import parse_json_object
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from schedules.models import UserScheduleSettings
from schedules.mutations import ScheduleChanged, run_user_maintenance, schedule_changed_response
from schedules.window import (
    get_schedule_settings_row,
    parse_hhmm,
    validate_time_zone,
    validate_window,
)

_MAX_LEAD_MINUTES = 24 * 60


def _settings_response(payload: dict, *, status: int = 200) -> JsonResponse:
    response = JsonResponse(payload, status=status)
    response["Cache-Control"] = "private, no-store"
    return response


def _payload(settings: UserScheduleSettings) -> dict:
    return {
        "day_start": settings.day_start.strftime("%H:%M"),
        "day_end": settings.day_end.strftime("%H:%M"),
        "time_zone": settings.time_zone,
        "planning_lead_minutes": settings.planning_lead_minutes,
        "planning_morning_time": settings.planning_morning_time.strftime("%H:%M"),
    }


@login_required
@require_http_methods(["GET", "PATCH"])
def schedule_settings(request):
    if request.method == "GET":
        try:
            user_settings = get_schedule_settings_row(request.user)
        except ScheduleChanged as exc:
            response = schedule_changed_response(exc)
            response["Cache-Control"] = "private, no-store"
            return response
        return _settings_response(_payload(user_settings))

    data, err = parse_json_object(request, response_factory=_settings_response)
    if err is not None:
        return err
    has_start = "day_start" in data
    has_end = "day_end" in data
    has_time_zone = "time_zone" in data
    planning = {}
    errors = {}
    if "planning_lead_minutes" in data:
        lead = data["planning_lead_minutes"]
        # ``type`` and not ``isinstance``: JSON ``true`` is an ``int`` in Python.
        if type(lead) is int and 0 <= lead <= _MAX_LEAD_MINUTES:
            planning["planning_lead_minutes"] = lead
        else:
            errors["planning_lead_minutes"] = (
                f"Must be a whole number from 0 to {_MAX_LEAD_MINUTES}."
            )
    if "planning_morning_time" in data:
        morning = parse_hhmm(data["planning_morning_time"])
        if morning is None:
            errors["planning_morning_time"] = "Use HH:MM format."
        else:
            planning["planning_morning_time"] = morning
    # A sent field is in ``planning`` or in ``errors``, so either means "not empty".
    if has_start != has_end or not (has_start or has_time_zone or planning or errors):
        for field in ("day_start", "day_end"):
            if field not in data:
                errors[field] = f"{field} is required."
    window = None
    if has_start and has_end:
        window, window_errors = validate_window(data["day_start"], data["day_end"])
        if window_errors:
            errors.update(window_errors)
    if has_time_zone:
        try:
            validate_time_zone(data["time_zone"])
        except ValidationError:
            errors["time_zone"] = "Must be a valid IANA time zone."
    if errors:
        return _settings_response({"errors": errors}, status=400)
    if has_start and window is None:
        # Unreachable today (validate_window returns either an error dict or a
        # window), but an assert would be stripped under `python -O`.
        return _settings_response({"errors": {"detail": "Internal validation error."}}, status=500)
    # Create straight into the target window via ``defaults`` so a first-time
    # PATCH never persists the 06:00/23:00 model defaults in a separate write
    # that a concurrent reader could observe between the two saves.
    defaults = dict(planning)
    if window is not None:
        defaults.update(day_start=window.day_start, day_end=window.day_end)
    if has_time_zone:
        defaults["time_zone"] = data["time_zone"]

    def save_settings(locked_user):
        settings, created = UserScheduleSettings.objects.get_or_create(
            user=locked_user, defaults=defaults
        )
        if not created:
            update_fields = list(planning)
            for field, value in planning.items():
                setattr(settings, field, value)
            if window is not None:
                settings.day_start = window.day_start
                settings.day_end = window.day_end
                update_fields.extend(["day_start", "day_end"])
            if has_time_zone:
                settings.time_zone = data["time_zone"]
                update_fields.append("time_zone")
            settings.save(update_fields=[*update_fields, "updated_at"])
        return settings

    try:
        settings = run_user_maintenance(request.user.pk, save_settings)
    except ScheduleChanged as exc:
        response = schedule_changed_response(exc)
        response["Cache-Control"] = "private, no-store"
        return response
    return _settings_response(_payload(settings))
