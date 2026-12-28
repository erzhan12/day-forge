"""Habitica REST client wrapper for the habitica_sync app."""

import logging
import math
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

import requests
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from schedules.window import user_local_date

from habitica_sync.schemas import NormalizedHabiticaTask

logger = logging.getLogger(__name__)


def is_user_today(target_date: date, *, local_today: date) -> bool:
    """Compare against the request's saved-timezone date snapshot."""
    return target_date == local_today


class HabiticaError(Exception):
    """Base for all Habitica service-layer errors."""


class HabiticaAuthError(HabiticaError):
    """Habitica rejected the credentials (401/403)."""


class HabiticaTimeoutError(HabiticaError):
    """Network timeout to Habitica."""


class HabiticaProviderError(HabiticaError):
    """Anything else from the REST layer."""


class HabiticaNotFoundError(HabiticaProviderError):
    """The account has no such task (404)."""


class HabiticaRateLimitError(HabiticaProviderError):
    """Too many requests (429)."""


def _headers(api_user_id: str, token: str) -> dict[str, str]:
    """Habitica auth headers. Never log the token."""
    return {
        "x-api-user": api_user_id,
        "x-api-key": token,
        "x-client": f"{settings.HABITICA_CLIENT_ID}-DayForge",
        "Content-Type": "application/json",
    }


def _raise_for_status(response: requests.Response) -> None:
    if response.status_code in (401, 403):
        raise HabiticaAuthError("Habitica authentication failed")
    if response.status_code == 404:
        raise HabiticaNotFoundError("Habitica task not found")
    if response.status_code == 429:
        raise HabiticaRateLimitError("Habitica rate limit reached")
    if not (200 <= response.status_code < 300):
        raise HabiticaProviderError("Habitica provider error")


def _unwrap_task_envelope(response: requests.Response) -> list:
    _raise_for_status(response)
    payload = response.json()
    if payload.get("success") is False:
        raise HabiticaProviderError("Habitica provider returned an error envelope")
    data = payload.get("data")
    if not isinstance(data, list):
        raise HabiticaProviderError("Habitica provider returned malformed task data")
    return data


def verify_credentials(api_user_id: str, token: str) -> None:
    """Prove the Habitica credentials with one authenticated task-list probe."""
    try:
        response = requests.get(
            f"{settings.HABITICA_BASE_URL}/tasks/user",
            params={"type": "todos"},
            headers=_headers(api_user_id, token),
            timeout=settings.HABITICA_REQUEST_TIMEOUT,
            # Habitica authenticates via CUSTOM headers, and requests only
            # strips ``Authorization`` on a cross-host redirect — ``x-api-key``
            # would be forwarded verbatim to the redirect target. Todoist gets
            # that protection for free from its Bearer header; we have to opt
            # out of redirects instead. The REST API never legitimately 3xxs.
            allow_redirects=False,
        )
        _unwrap_task_envelope(response)
    except HabiticaError:
        raise
    except requests.Timeout as e:
        raise HabiticaTimeoutError("Habitica request timed out") from e
    except requests.RequestException as e:
        raise HabiticaProviderError("Habitica provider error") from e
    except Exception as e:  # pragma: no cover - defensive
        raise HabiticaProviderError("Habitica provider error") from e


def _normalize_due_date(raw: str | None) -> str | None:
    if raw is None:
        return None
    if "T" in raw:
        return date.fromisoformat(raw[:10]).isoformat()
    return date.fromisoformat(raw).isoformat()


def _finite_float(raw) -> float | None:
    # ``type`` and not ``isinstance``: a bool is an int.
    if type(raw) not in (int, float):
        return None
    try:
        number = float(raw)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _non_negative_int(raw) -> int | None:
    return raw if type(raw) is int and raw >= 0 else None


def _normalize_todo(task, *, position: int = 0) -> NormalizedHabiticaTask:
    return NormalizedHabiticaTask(
        id=str(task["id"]),
        title=str(task["text"]),
        type="todo",
        due_date=_normalize_due_date(task.get("date")),
        completed=bool(task.get("completed")),
        position=position,
    )


def _normalize_daily(task, *, position: int = 0) -> NormalizedHabiticaTask:
    return NormalizedHabiticaTask(
        id=str(task["id"]),
        title=str(task["text"]),
        type="daily",
        due_date=None,
        completed=bool(task.get("completed")),
        position=position,
        value=_finite_float(task.get("value")),
        streak=_non_negative_int(task.get("streak")),
    )


def _include_todo(
    task: NormalizedHabiticaTask,
    target_date: date,
    *,
    local_today: date,
) -> bool:
    target = target_date.isoformat()
    if is_user_today(target_date, local_today=local_today):
        if task.due_date is None:
            return True
        if task.due_date == target:
            return True
        return not task.completed and task.due_date < target
    return task.due_date == target


def _fetch_tasks(api_user_id: str, token: str, task_type: str) -> list:
    response = requests.get(
        f"{settings.HABITICA_BASE_URL}/tasks/user",
        params={"type": task_type},
        headers=_headers(api_user_id, token),
        timeout=settings.HABITICA_REQUEST_TIMEOUT,
        # See verify_credentials: x-api-key is a CUSTOM header, so requests
        # does not strip it across hosts the way it strips Authorization.
        allow_redirects=False,
    )
    return _unwrap_task_envelope(response)


def fetch_tasks_for_date(
    account,
    target_date: date,
    *,
    local_today: date | None = None,
) -> list[NormalizedHabiticaTask]:
    """Fetch and normalise Habitica todos and due dailies for one date."""
    if local_today is None:
        local_today = user_local_date(account.user)
    token = account.get_token()
    try:
        normalized: list[NormalizedHabiticaTask] = []
        for idx, raw in enumerate(_fetch_tasks(account.api_user_id, token, "todos")):
            try:
                task = _normalize_todo(raw, position=idx)
                if not task.completed and _include_todo(
                    task,
                    target_date,
                    local_today=local_today,
                ):
                    normalized.append(task)
            except (KeyError, ValueError, TypeError) as e:
                logger.warning(
                    "Failed to normalize Habitica todo (%s: %s); skipping",
                    type(e).__name__,
                    e,
                )

        if is_user_today(target_date, local_today=local_today):
            for idx, raw in enumerate(
                _fetch_tasks(account.api_user_id, token, "dailys")
            ):
                try:
                    task = _normalize_daily(raw, position=idx)
                    if raw.get("isDue") is True and not task.completed:
                        normalized.append(task)
                except (KeyError, ValueError, TypeError) as e:
                    logger.warning(
                        "Failed to normalize Habitica daily (%s: %s); skipping",
                        type(e).__name__,
                        e,
                    )

        normalized.sort(
            key=lambda t: (
                -int(t.type == "daily"),
                t.position,
                t.id,
            )
        )
        return normalized
    except HabiticaError:
        raise
    except requests.Timeout as e:
        raise HabiticaTimeoutError("Habitica request timed out") from e
    except requests.RequestException as e:
        raise HabiticaProviderError("Habitica provider error") from e
    except ImproperlyConfigured:
        raise
    except Exception as e:
        raise HabiticaProviderError("Habitica provider error") from e
    finally:
        del token


def complete_task(account, task_id: str) -> None:
    """Score up one Habitica todo or daily.

    The view validates that ``task_id`` is a canonical hyphenated UUID
    before calling this function. The id is percent-encoded into the path
    (``urllib.parse.quote(..., safe="")``). Exact ``.`` and ``..`` are
    rejected here so a direct caller cannot rely on ``requests``
    normalising the path.
    """
    if task_id in (".", ".."):
        raise ValueError("invalid task id")
    token = account.get_token()
    try:
        response = requests.post(
            f"{settings.HABITICA_BASE_URL}/tasks/"
            f"{urllib.parse.quote(task_id, safe='')}/score/up",
            headers=_headers(account.api_user_id, token),
            json={},
            timeout=settings.HABITICA_REQUEST_TIMEOUT,
            # See verify_credentials: x-api-key is a CUSTOM header, so requests
            # does not strip it across hosts the way it strips Authorization.
            allow_redirects=False,
        )
        _raise_for_status(response)
    except HabiticaError:
        raise
    except requests.Timeout as e:
        raise HabiticaTimeoutError("Habitica request timed out") from e
    except requests.RequestException as e:
        raise HabiticaProviderError("Habitica provider error") from e
    except ImproperlyConfigured:
        raise
    except Exception as e:
        raise HabiticaProviderError("Habitica provider error") from e
    finally:
        del token


def _task_request(account, token: str, method: str, task_id: str, action: str = ""):
    response = requests.request(
        method,
        f"{settings.HABITICA_BASE_URL}/tasks/{urllib.parse.quote(task_id, safe='')}{action}",
        headers=_headers(account.api_user_id, token),
        timeout=settings.HABITICA_REQUEST_TIMEOUT,
        # See verify_credentials: x-api-key must not follow a redirect.
        allow_redirects=False,
        **({"json": {}} if method == "POST" else {}),
    )
    _raise_for_status(response)
    return response


def set_task_completed(
    account, task_id: str, completed: bool, *, is_today: bool, before_write: Callable[[], None]
) -> bool:
    """Bring one todo or daily to ``completed``; ``False`` when it cannot follow.

    Habitica scores a daily for its current day only, so a daily is left alone
    unless ``is_today``. The task is read first, because scoring a task that is
    already in the wanted state is an error there. ``before_write`` runs right
    before the score request, whose result can be lost.
    """
    if task_id in (".", ".."):
        raise ValueError("invalid task id")
    token = account.get_token()
    try:
        task = _task_request(account, token, "GET", task_id).json()["data"]
        if task["type"] == "daily" and not is_today:
            return False
        if bool(task.get("completed")) == completed:
            return True
        before_write()
        try:
            _task_request(
                account, token, "POST", task_id, "/score/up" if completed else "/score/down"
            )
        except HabiticaAuthError as e:
            # The read has just accepted these credentials. Habitica also
            # answers 401 when the task reached the wanted state meanwhile.
            raise HabiticaProviderError("Habitica refused the score") from e
        return True
    except HabiticaError:
        raise
    except requests.Timeout as e:
        raise HabiticaTimeoutError("Habitica request timed out") from e
    except (requests.RequestException, KeyError, TypeError, ValueError) as e:
        raise HabiticaProviderError("Habitica provider error") from e
    finally:
        del token


@dataclass(frozen=True)
class ActivityHistory:
    """Raw task histories with what is needed to put their entries on days."""

    # ``timezoneOffset`` as Habitica keeps it: minutes behind UTC, like JavaScript.
    timezone_offset: int
    day_start: int
    # When Habitica's day turned over ("cron"); it keeps at least 60 days.
    turnovers: tuple[datetime, ...]
    # Task type and history by task ID. Group tasks are absent: Habitica keeps
    # no history for them.
    tasks: dict[str, tuple[str, list]]


def _read(account, token: str, path: str, params: dict):
    response = requests.get(
        f"{settings.HABITICA_BASE_URL}{path}",
        params=params,
        headers=_headers(account.api_user_id, token),
        timeout=settings.HABITICA_REQUEST_TIMEOUT,
        # See verify_credentials: x-api-key must not follow a redirect.
        allow_redirects=False,
    )
    _raise_for_status(response)
    return response.json()["data"]


def _turnover(raw) -> datetime | None:
    """One ``history.exp`` date: an ISO string, or epoch ms once compressed."""
    if type(raw) in (int, float):
        return datetime.fromtimestamp(raw / 1000, UTC)
    if not isinstance(raw, str):
        return None
    moment = datetime.fromisoformat(raw)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def fetch_activity_history(account, task_types: set[str]) -> ActivityHistory:
    """Read the history of all tasks of ``task_types`` ("habit", "daily").

    The day turnovers are read last, so a turnover that follows a tick in the
    returned histories by a moment is not missed.
    """
    token = account.get_token()
    try:
        tasks = {}
        for task_type in sorted(task_types):
            for task in _read(account, token, "/tasks/user", {"type": f"{task_type}s"}):
                if not (task.get("group") or {}).get("id"):
                    tasks[str(task["id"])] = (task_type, list(task.get("history") or []))
        user = _read(account, token, "/user", {"userFields": "history,preferences"})
        preferences = user["preferences"]
        return ActivityHistory(
            timezone_offset=int(preferences.get("timezoneOffset") or 0),
            day_start=int(preferences.get("dayStart") or 0),
            turnovers=tuple(
                moment
                for entry in user["history"]["exp"]
                if entry and (moment := _turnover(entry.get("date"))) is not None
            ),
            tasks=tasks,
        )
    except HabiticaError:
        raise
    except requests.Timeout as e:
        raise HabiticaTimeoutError("Habitica request timed out") from e
    except (requests.RequestException, AttributeError, LookupError, TypeError, ValueError) as e:
        raise HabiticaProviderError("Habitica provider error") from e
    finally:
        del token


@dataclass(frozen=True)
class PairableItem:
    """A Habit or Daily whose completions Day Forge can follow."""

    id: str
    title: str
    type: str


def fetch_pairable_items(account) -> list[PairableItem]:
    """List the user's own Dailies, and the Habits that have a "+"."""
    token = account.get_token()
    try:
        items = []
        for task_type in ("daily", "habit"):
            params = {"type": f"{task_type}s", "history": "false"}
            for task in _read(account, token, "/tasks/user", params):
                if (task.get("group") or {}).get("id"):
                    continue
                if task_type == "habit" and task.get("up") is False:
                    continue
                items.append(PairableItem(str(task["id"]), str(task["text"]), task_type))
        return items
    except HabiticaError:
        raise
    except requests.Timeout as e:
        raise HabiticaTimeoutError("Habitica request timed out") from e
    except (requests.RequestException, AttributeError, LookupError, TypeError, ValueError) as e:
        raise HabiticaProviderError("Habitica provider error") from e
    finally:
        del token
