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
    # Whether the completion won a reward (feature 0139). None: not known.
    got_reward: bool | None = None
    reward_name: str = ""
    pieces_earned: int | None = None
    pieces_required: int | None = None


def _count(value: object) -> int | None:
    return value if type(value) is int and 0 <= value < 2**31 else None


def _reward_fields(data: dict) -> dict:
    """The result of the reward draw. A won reward may come without its details."""
    won = data.get("got_reward")
    if type(won) is not bool:
        return {}
    if not won:
        return {"got_reward": False}
    reward, progress = (
        value if isinstance(value, dict) else {}
        for value in (data.get("reward"), data.get("cumulative_progress"))
    )
    name = reward.get("name")
    earned, required = (
        _count(progress.get(key)) for key in ("pieces_earned", "pieces_required")
    )
    known = earned is not None and required is not None
    return {
        "got_reward": True,
        "reward_name": name[:255] if isinstance(name, str) else "",
        "pieces_earned": earned if known else None,
        "pieces_required": required if known else None,
    }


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
        streak=_count(streak),
        time_zone=zone if len(zone) <= 64 else "",
        **_reward_fields(data),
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
