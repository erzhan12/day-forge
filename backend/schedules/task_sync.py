"""Bring an external task item to the state of its linked block (feature 0130).

The request names no target state: the block's checkbox decides. One lease per
link keeps two tabs from writing the same item twice. No transaction is open
while the provider answers.
"""

import logging
import uuid
from datetime import timedelta

from common.db import write_transaction
from common.http import parse_json_object
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from habit_reward_sync.sync import record_daily_click
from habitica_sync import cache as habitica_cache
from habitica_sync import service as habitica
from habitica_sync.models import HabiticaAccount
from todoist_sync import cache as todoist_cache
from todoist_sync import service as todoist
from todoist_sync.models import TodoistAccount

from schedules.models import BlockTaskLink
from schedules.task_links import serialize_task_link, sync_state
from schedules.window import user_local_date_readonly

logger = logging.getLogger(__name__)

LEASE_MARGIN_SECONDS = 15

# First match wins, so subclasses come before their base.
_FAILURES = (
    ((habitica.HabiticaAuthError, todoist.TodoistAuthError), "credentials"),
    ((habitica.HabiticaNotFoundError, todoist.TodoistNotFoundError), "not_found"),
    ((habitica.HabiticaRateLimitError, todoist.TodoistRateLimitError), "rate_limited"),
    ((HabiticaAccount.DoesNotExist, TodoistAccount.DoesNotExist), "disconnected"),
    ((habitica.HabiticaError, todoist.TodoistError, ImproperlyConfigured), "unavailable"),
)


class _LeaseLost(Exception):
    """Another request took the link over, or the item was added again."""


def _lease_seconds(provider: str) -> int:
    timeout = (
        settings.TODOIST_REQUEST_TIMEOUT
        if provider == BlockTaskLink.Provider.TODOIST
        else settings.HABITICA_REQUEST_TIMEOUT
    )
    # One read and one write, each with a connect and a read timeout.
    return 4 * timeout + LEASE_MARGIN_SECONDS


def _own_link(user, block_id: int) -> BlockTaskLink | None:
    link = (
        BlockTaskLink.objects.filter(block_id=block_id, schedule__user=user)
        .select_related("block", "schedule")
        .first()
    )
    # The column has no constraint: a dangling ID is no link.
    return link if link is not None and link.block is not None else None


def _claim(user, block_id: int, *, retry: bool) -> tuple[BlockTaskLink | None, bool]:
    """The link, and whether this request may now call the provider.

    A stored failure needs ``retry``: a page that shows an older ``pending``
    must not repeat it by itself.
    """
    with write_transaction():
        link = _own_link(user, block_id)
        now = timezone.now()
        if link is None:
            return None, False
        state = sync_state(link, link.block.is_completed, now)
        if state != "pending" and not (retry and state == "failed"):
            return link, False
        link.lease_token = uuid.uuid4()
        link.lease_until = now + timedelta(seconds=_lease_seconds(link.provider))
        link.save(update_fields=["lease_token", "lease_until"])
        return link, True


def _write(link: BlockTaskLink, **fields) -> None:
    """Update the link while this request still holds its lease."""
    updated = BlockTaskLink.objects.filter(pk=link.pk, lease_token=link.lease_token).update(
        **fields
    )
    if not updated:
        raise _LeaseLost


def _apply(user, link: BlockTaskLink, completed: bool) -> str | None:
    """Update the provider; return why the item cannot follow, if so."""
    if link.provider == BlockTaskLink.Provider.TODOIST:
        account = TodoistAccount.objects.get(user=user)

        def before_close(due: str | None) -> None:
            _write(link, synced_completed=None, provider_due=due)

        try:
            followed = todoist.set_task_completed(
                account,
                link.external_id,
                completed,
                day=link.schedule.date,
                closed_due=link.provider_due,
                before_write=before_close,
            )
        finally:
            # Also after a lost answer: the write may have reached the provider.
            todoist_cache.invalidate_tasks(account)
        return None if followed else "recurring_moved"
    account = HabiticaAccount.objects.get(user=user)
    scored_at = None

    def before_score() -> None:
        nonlocal scored_at
        _write(link, synced_completed=None)
        scored_at = timezone.now()

    try:
        followed = habitica.set_task_completed(
            account,
            link.external_id,
            completed,
            is_today=link.schedule.date == user_local_date_readonly(user),
            before_write=before_score,
        )
    finally:
        habitica_cache.invalidate_tasks(account)
    # Only when this request ticked the item, not when it already was.
    if completed and scored_at is not None:
        record_daily_click(user, link.external_id, scored_at)
    return None if followed else "daily_other_day"


def _sync(user, link: BlockTaskLink) -> None:
    completed = link.block.is_completed
    result = {"attempted_completed": completed, "lease_token": None, "lease_until": None}
    try:
        try:
            result |= {"sync_outcome": _apply(user, link, completed), "synced_completed": completed}
        except _LeaseLost:
            raise
        except Exception as exc:
            outcome = next((code for types, code in _FAILURES if isinstance(exc, types)), None)
            if outcome is None or isinstance(exc, ImproperlyConfigured):
                # The class name only: the text could hold a provider secret.
                logger.error("Task sync failed for link %s: %s", link.pk, type(exc).__name__)
            result["sync_outcome"] = outcome or "unavailable"
        _write(link, **result)
    except _LeaseLost:
        logger.info("Task sync for link %s lost its lease", link.pk)


@login_required
@require_http_methods(["POST"])
def sync_block_task(request: HttpRequest, pk: int) -> JsonResponse:
    """Sync one linked block's item and return its link with the new state.

    A provider failure is part of the state, not an HTTP error. ``pending``
    in the reply means the checkbox changed meanwhile: the client asks again.
    """
    data, error = parse_json_object(request, allow_empty=True)
    if error is not None:
        return error
    link, claimed = _claim(request.user, pk, retry=data.get("retry") is True)
    if claimed:
        _sync(request.user, link)
        link = _own_link(request.user, pk)
    if link is None:
        return JsonResponse({"errors": {"detail": "Not found."}}, status=404)
    return JsonResponse(
        {"task_link": serialize_task_link(link, link.block.is_completed, timezone.now())}
    )
