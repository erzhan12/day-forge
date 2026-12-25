"""Settings endpoints for habit-reward (feature 0131). Session only.

Every successful write answers with the whole status, so the page never merges.
"""

import re

from common.db import write_transaction
from common.http import parse_json_object
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured
from django.db.models import OuterRef, Subquery
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from habitica_sync import service as habitica
from habitica_sync.models import HabiticaAccount
from schedules.ratelimit import consume_rate_limit, rate_limited_response
from schedules.window import user_time_zone_readonly

from habit_reward_sync.models import HabitRewardAccount, HabitRewardDelivery, HabitRewardLink
from habit_reward_sync.sync import is_enabled, reward_payload

MAX_LINKS_PER_USER = 100
# Live Habitica reads per user. Its own limit is shared with the scheduled sync.
READS_PER_HOUR = 120
MAX_HABIT_ID = 2**31 - 1
# Printable ASCII without spaces: the key becomes an HTTP header value.
_API_KEY = re.compile(r"[\x21-\x7e]{1,255}")

_NOT_ENABLED = "habit-reward is not set up on this server."
_NO_HABITICA = "Connect Habitica first."
_MISCONFIGURED = "The stored credentials cannot be used. Contact the administrator."


def _error(detail: str, status: int) -> JsonResponse:
    return JsonResponse({"errors": {"detail": detail}}, status=status)


def _delivery_payload(delivery: HabitRewardDelivery | None) -> dict | None:
    if delivery is None:
        return None
    return {
        "date": delivery.target_date.isoformat(),
        "state": delivery.state,
        "problem": delivery.problem or None,
        "habit_name": delivery.habit_name or None,
        "streak": delivery.streak,
        "reward": reward_payload(delivery),
    }


def _links_payload(user) -> list[dict]:
    newest = HabitRewardDelivery.objects.filter(link=OuterRef("pk")).order_by("-target_date")
    links = list(
        HabitRewardLink.objects.filter(user=user)
        .annotate(last_id=Subquery(newest.values("pk")[:1]))
        .order_by("pk")
    )
    deliveries = HabitRewardDelivery.objects.in_bulk([x.last_id for x in links if x.last_id])
    return [
        {
            "id": link.pk,
            "task_id": link.task_id,
            "task_type": link.task_type,
            "habit_id": link.habit_id,
            "pause_reason": link.pause_reason or None,
            "last": _delivery_payload(deliveries.get(link.last_id)),
        }
        for link in links
    ]


def _status(user) -> JsonResponse:
    account = HabitRewardAccount.objects.filter(user=user).first()
    zone = str(user_time_zone_readonly(user))
    reward_zone = account.reward_time_zone if account else ""
    return JsonResponse(
        {
            "enabled": is_enabled(),
            "connected": account is not None,
            "paused": account is not None and account.is_paused,
            "problem": (account.problem or None) if account else None,
            "habitica_zone_differs": account is not None and account.habitica_zone_differs,
            "reward_time_zone": reward_zone if reward_zone and reward_zone != zone else None,
            "last_checked_at": (
                account.last_checked_at.isoformat() if account and account.last_checked_at else None
            ),
            "links": _links_payload(user),
        }
    )


@login_required
@require_http_methods(["GET", "POST", "DELETE"])
def account(request: HttpRequest) -> JsonResponse:
    if request.method == "GET":
        return _status(request.user)
    if request.method == "DELETE":
        # The pairs stay, so that connecting again does not mean typing IDs again.
        HabitRewardAccount.objects.filter(user=request.user).delete()
        return _status(request.user)

    if not is_enabled():
        return _error(_NOT_ENABLED, 503)
    data, error = parse_json_object(request, error_field="detail")
    if error is not None:
        return error
    api_key = data.get("api_key")
    api_key = api_key.strip() if isinstance(api_key, str) else ""
    if not _API_KEY.fullmatch(api_key):
        return _error("Enter the API key.", 400)
    try:
        with write_transaction():
            row = HabitRewardAccount.objects.filter(user=request.user).first()
            if row is None:
                row = HabitRewardAccount(user=request.user)
                # Marks made while disconnected are not sent in one go.
                HabitRewardLink.objects.filter(user=request.user).update(
                    active_since=timezone.now()
                )
            row.set_api_key(api_key)
            row.is_paused = False
            row.problem = ""
            row.reward_time_zone = ""
            # A run that still uses the old key loses its lease.
            row.lease_token = row.lease_until = None
            row.save()
    except ImproperlyConfigured:
        return _error(_MISCONFIGURED, 500)
    return _status(request.user)


def _read_items(
    user,
) -> tuple[HabiticaAccount, list[habitica.PairableItem], None] | tuple[None, None, JsonResponse]:
    account = HabiticaAccount.objects.filter(user=user).first()
    if account is None:
        return None, None, _error(_NO_HABITICA, 409)
    if not consume_rate_limit(f"habit_reward_items_rl:{user.pk}", READS_PER_HOUR):
        return None, None, rate_limited_response()
    try:
        return account, habitica.fetch_pairable_items(account), None
    except ImproperlyConfigured:
        return None, None, _error(_MISCONFIGURED, 500)
    except habitica.HabiticaAuthError:
        # Not 401: that would mean the Day Forge session.
        return None, None, _error("Habitica refused the credentials. Reconnect Habitica.", 502)
    except habitica.HabiticaError:
        return None, None, _error("Habitica is unavailable. Try again later.", 502)


@login_required
@require_http_methods(["GET"])
def items(request: HttpRequest) -> JsonResponse:
    """The Habits and Dailies that can be paired, with their titles."""
    _, found, error = _read_items(request.user)
    if error is not None:
        return error
    return JsonResponse({"items": [{"id": i.id, "title": i.title, "type": i.type} for i in found]})


def _pair_refusal(user, task_id: str, habit_id: int) -> JsonResponse | None:
    mine = HabitRewardLink.objects.filter(user=user)
    if mine.filter(task_id=task_id).exists():
        return _error("This Habitica item already has a pair.", 409)
    if mine.filter(habit_id=habit_id).exists():
        return _error("This habit ID already has a pair.", 409)
    if mine.count() >= MAX_LINKS_PER_USER:
        return _error(f"You can have at most {MAX_LINKS_PER_USER} pairs.", 409)
    return None


@login_required
@require_http_methods(["POST"])
def links(request: HttpRequest) -> JsonResponse:
    if not is_enabled():
        return _error(_NOT_ENABLED, 503)
    data, error = parse_json_object(request, error_field="detail")
    if error is not None:
        return error
    task_id, habit_id = data.get("task_id"), data.get("habit_id")
    if not isinstance(task_id, str) or not task_id:
        return _error("Choose a Habitica item.", 400)
    if type(habit_id) is not int or not 1 <= habit_id <= MAX_HABIT_ID:
        return _error("Enter the habit ID as a positive whole number.", 400)
    # Before the live read, so that a refused pair does not use up its limit.
    refusal = _pair_refusal(request.user, task_id, habit_id)
    if refusal is not None:
        return refusal
    habitica_account, found, error = _read_items(request.user)
    if error is not None:
        return error
    item = next((i for i in found if i.id == task_id), None)
    if item is None:
        return _error("Habitica no longer has this item.", 400)
    with write_transaction():
        # Again: another request may have added a pair during the read.
        refusal = _pair_refusal(request.user, task_id, habit_id)
        if refusal is not None:
            return refusal
        HabitRewardLink.objects.create(
            user=request.user,
            habitica_user_id=habitica_account.api_user_id,
            task_id=item.id,
            task_type=item.type,
            habit_id=habit_id,
            active_since=timezone.now(),
        )
    return _status(request.user)


@login_required
@require_http_methods(["DELETE"])
def link_detail(request: HttpRequest, pk: int) -> JsonResponse:
    HabitRewardLink.objects.filter(user=request.user, pk=pk).delete()
    return _status(request.user)


@login_required
@require_http_methods(["POST"])
def resume_link(request: HttpRequest, pk: int) -> JsonResponse:
    """Activate a paused pair from now on; what it missed is not sent.

    An active pair stays as it is, also without Habitica.
    """
    if not is_enabled():
        return _error(_NOT_ENABLED, 503)
    with write_transaction():
        link = HabitRewardLink.objects.filter(user=request.user, pk=pk).first()
        if link is None:
            return _error("Not found.", 404)
        if link.pause_reason:
            habitica_account = HabiticaAccount.objects.filter(user=request.user).first()
            if habitica_account is None:
                return _error(_NO_HABITICA, 409)
            link.pause_reason = ""
            link.active_since = timezone.now()
            # The next run pauses it again if this account lacks the item.
            link.habitica_user_id = habitica_account.api_user_id
            link.save(update_fields=["pause_reason", "active_since", "habitica_user_id"])
    return _status(request.user)
