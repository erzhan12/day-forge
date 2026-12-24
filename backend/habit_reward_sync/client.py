"""The one habit-reward call Day Forge makes: complete a habit for a date."""

from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from schedules.window import TIME_ZONE_RESOLUTION_ERRORS


class RewardError(Exception):
    """Base for all habit-reward failures. Messages never carry a response body."""


class RewardAuthError(RewardError):
    """The API key was refused (401/403)."""


class RewardUnavailableError(RewardError):
    """Worth trying again: timeout, connection failure, 408, 429 or 5xx."""


class RewardRefusedError(RewardError):
    """Trying the same request again would not help."""

    def __init__(self, reason: str):
        super().__init__(f"habit-reward refused the completion: {reason}")
        self.reason = reason


@dataclass(frozen=True)
class Completion:
    """What habit-reward said; everything is empty when it said nothing usable."""

    habit_name: str = ""
    streak: int | None = None
    time_zone: str = ""


def _parse(response: requests.Response) -> Completion:
    """The habit is already completed here, so a bad body is not a failure."""
    try:
        data = response.json()
    except ValueError:
        return Completion()
    if not isinstance(data, dict):
        return Completion()
    name, streak, zone = (
        data.get(key) for key in ("habit_name", "streak_count", "user_timezone")
    )
    try:
        ZoneInfo(zone)
    except TIME_ZONE_RESOLUTION_ERRORS:
        zone = ""
    return Completion(
        habit_name=name[:255] if isinstance(name, str) else "",
        streak=streak if type(streak) is int and 0 <= streak < 2**31 else None,
        time_zone=zone if len(zone) <= 64 else "",
    )


def complete_habit(api_key: str, habit_id: int, target_date: date) -> Completion:
    """Complete one habit. A repeat for the same date answers 409 and is a success."""
    try:
        response = requests.post(
            f"{settings.HABIT_REWARD_BASE_URL}/v1/habits/{habit_id}/complete",
            json={"target_date": target_date.isoformat()},
            headers={"X-API-Key": api_key},
            timeout=settings.HABIT_REWARD_REQUEST_TIMEOUT,
            # requests forwards custom headers to a redirect's target host.
            allow_redirects=False,
        )
    except requests.RequestException as e:
        raise RewardUnavailableError(type(e).__name__) from None
    status = response.status_code
    if status == 409:
        return Completion()
    if 200 <= status < 300:
        return _parse(response)
    if status in (401, 403):
        raise RewardAuthError("habit-reward refused the API key")
    if status in (408, 429) or status >= 500:
        raise RewardUnavailableError(f"HTTP {status}")
    raise RewardRefusedError({404: "not_found", 422: "inactive"}.get(status, "rejected"))
