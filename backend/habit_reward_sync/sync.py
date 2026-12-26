"""Send completions of paired Habitica items to habit-reward (feature 0131).

A completion in habit-reward cannot be taken back with an API key, so every
doubt is resolved towards not sending: a mark must be ``SETTLE`` old and must
still stand in the history read by the same run. A Habitica-only Daily mark
seen before that morning's cron is held, and its date is corrected when the
yesterday-prompt turnover appears. No transaction is open while either service
answers.
"""

import logging
import uuid
from datetime import date, datetime, timedelta, tzinfo

from common.db import write_transaction
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from habitica_sync import service as habitica
from habitica_sync.models import HabiticaAccount
from schedules.models import UserScheduleSettings
from schedules.window import (
    resolve_time_zone,
    user_local_date_readonly,
    user_time_zone_readonly,
)

from habit_reward_sync import client
from habit_reward_sync.marks import HabiticaDay, daily_mark_date, daily_marks, habit_marks
from habit_reward_sync.models import HabitRewardAccount, HabitRewardDelivery, HabitRewardLink

logger = logging.getLogger(__name__)

SETTLE = timedelta(minutes=2)
# habit-reward accepts a completion up to this many days back.
MAX_AGE_DAYS = 7
MAX_SENDS_PER_RUN = 20
# Older knowledge about Habitica's day is not shown. Runs come every 5 minutes.
FRESH_FOR = timedelta(minutes=20)
# Our clock and Habitica's may differ by this much around a click.
CLOCK_SKEW = timedelta(seconds=5)

State = HabitRewardDelivery.State
TaskType = HabitRewardLink.TaskType


class _LeaseLost(Exception):
    """Another run took the account over."""


def is_enabled() -> bool:
    return bool(settings.HABIT_REWARD_ENCRYPTION_KEY)


# ── Clicks in Day Forge ─────────────────────────────────────────────────────


def record_daily_click(user, task_id: str) -> None:
    """Remember that Day Forge is about to tick a Daily.

    Usually the user's civil today: without this a turnover later the same day
    would make the tick look like an answer about yesterday. When Habitica has
    not cronned yet (``new_day_due``), Habitica still scores the previous day,
    so the click is recorded for that day — claiming today would let a failed
    click's window steal a later yesterday-prompt tick. Call it before the
    request to Habitica, whose answer can be lost: if no tick follows, the next
    runs find none and cancel the delivery. Never fails the click itself.
    """
    if not is_enabled():
        return
    try:
        links = HabitRewardLink.objects.filter(
            user=user, task_id=task_id, task_type=TaskType.DAILY, pause_reason=""
        )
        if not links.exists():
            return
        today = user_local_date_readonly(user)
        # Habitica scores the day it has not cronned yet. Claiming civil today
        # would steal a later yesterday-prompt tick inside the click window.
        target = today
        if new_day_due(user):
            account = HabitRewardAccount.objects.filter(user=user).first()
            if account is not None and account.habitica_day is not None:
                target = account.habitica_day
        now = timezone.now()
        # One request, with a connect and a read timeout.
        latest = now + timedelta(seconds=2 * settings.HABITICA_REQUEST_TIMEOUT)
        with write_transaction():
            link = links.first()
            if link is not None:
                _mark(link, target, now - CLOCK_SKEW, latest + CLOCK_SKEW)
    except Exception as e:
        logger.warning("habit-reward click was not recorded: %s", type(e).__name__)


def _mark(link: HabitRewardLink, target_date: date, first: datetime, last: datetime) -> None:
    """Record a standing mark for a date. A date that was sent stays sent."""
    delivery, created = HabitRewardDelivery.objects.get_or_create(
        link=link,
        target_date=target_date,
        defaults={"first_marked_at": first, "last_marked_at": last},
    )
    # An expired mark can never be sent, so it is not revived either.
    if created or delivery.problem == "expired":
        return
    delivery.first_marked_at = min(delivery.first_marked_at, first)
    delivery.last_marked_at = max(delivery.last_marked_at, last)
    if delivery.state == State.CANCELLED:
        delivery.state = State.WAITING
        delivery.problem = ""
    delivery.save(update_fields=["first_marked_at", "last_marked_at", "state", "problem"])


# ── Habitica's new day ──────────────────────────────────────────────────────


def new_day_due(user) -> bool:
    """Whether Habitica still shows an earlier day, as far as a recent run knows.

    Until its own app is opened, a Daily ticked the day before stays ticked
    there and cannot be ticked from Day Forge.
    """
    if not is_enabled():
        return False
    now = timezone.now()
    account = HabitRewardAccount.objects.filter(
        user=user, last_checked_at__gte=now - FRESH_FOR, problem="", habitica_day__isnull=False
    ).first()
    if account is None or not _active_links(user).exists():
        return False
    day = HabiticaDay(user_time_zone_readonly(user), account.habitica_day_start or 0, ())
    return day.date_of(now) > account.habitica_day


# ── Won rewards ─────────────────────────────────────────────────────────────


def reward_payload(delivery: HabitRewardDelivery) -> dict | None:
    """The result of the reward draw, or ``None`` when it is not known."""
    if delivery.got_reward is None:
        return None
    return {
        "won": delivery.got_reward,
        "name": delivery.reward_name or None,
        "pieces_earned": delivery.pieces_earned,
        "pieces_required": delivery.pieces_required,
    }


def rewards_for_day(user, day: date) -> list[dict]:
    """The known results of the user's completions for one day (feature 0139)."""
    if not is_enabled():
        return []
    deliveries = HabitRewardDelivery.objects.filter(
        link__user=user, target_date=day, state=State.DONE, got_reward__isnull=False
    ).order_by("sent_at", "pk")
    return [{"habit_name": d.habit_name or None, "reward": reward_payload(d)} for d in deliveries]


# ── One run ─────────────────────────────────────────────────────────────────


def _lease_duration() -> timedelta:
    # Each request has a connect and a read timeout.
    return timedelta(
        seconds=2 * 3 * settings.HABITICA_REQUEST_TIMEOUT
        + 2 * MAX_SENDS_PER_RUN * settings.HABIT_REWARD_REQUEST_TIMEOUT
        + 60
    )


def _claim(account_id: int) -> HabitRewardAccount | None:
    with write_transaction():
        account = HabitRewardAccount.objects.filter(pk=account_id, is_paused=False).first()
        now = timezone.now()
        if account is None or (account.lease_until is not None and account.lease_until > now):
            return None
        account.lease_token = uuid.uuid4()
        account.lease_until = now + _lease_duration()
        account.save(update_fields=["lease_token", "lease_until"])
        return account


def _update_account(account: HabitRewardAccount, **fields) -> None:
    """Write while this run holds the lease. A new API key drops the lease."""
    updated = HabitRewardAccount.objects.filter(
        pk=account.pk, lease_token=account.lease_token
    ).update(**fields)
    if not updated:
        raise _LeaseLost


def _require_lease(account: HabitRewardAccount) -> None:
    held = HabitRewardAccount.objects.filter(pk=account.pk, lease_token=account.lease_token)
    if not held.exists():
        raise _LeaseLost


def _active_links(user):
    return HabitRewardLink.objects.filter(user=user, pause_reason="")


def _reconcile_link(
    link: HabitRewardLink, history: list, day: HabiticaDay, read_at: datetime
) -> None:
    """Bring the link's deliveries in line with the marks that stand now."""
    since = max(link.active_since, read_at - timedelta(days=MAX_AGE_DAYS + 2))
    deliveries = list(link.deliveries.filter(last_marked_at__gte=since))
    if link.task_type == TaskType.HABIT:
        marks = list(habit_marks(history, since, link.active_since, day).items())
    else:
        marks = []
        for moment in daily_marks(history, since):
            known = next(
                (d for d in deliveries if d.first_marked_at <= moment <= d.last_marked_at), None
            )
            computed = daily_mark_date(moment, day)
            if known is not None:
                # A failed Day Forge click near midnight must not claim a tick
                # that belongs to the next Habitica day.
                if (
                    day.date_of(moment) != known.target_date
                    and computed != known.target_date
                ):
                    known = None
                # A Habitica-only mark locked before the yesterday-prompt cron
                # still has equal first/last times; recalculate while waiting.
                elif (
                    known.state == State.WAITING
                    and known.first_marked_at == known.last_marked_at
                    and computed != known.target_date
                ):
                    known = None
            marks.append((known.target_date if known is not None else computed, moment))
    for target, moment in marks:
        _mark(link, target, moment, moment)
    # A click recorded while Habitica was being read is missing from the
    # history. It is not due yet either, so the next run decides about it.
    link.deliveries.filter(state=State.WAITING, last_marked_at__lte=read_at - SETTLE).exclude(
        target_date__in={target for target, _ in marks}
    ).update(state=State.CANCELLED, problem="")


def _reconcile(
    account: HabitRewardAccount,
    habitica_account: HabiticaAccount,
    history: habitica.ActivityHistory,
    zone: tzinfo,
    read_at: datetime,
) -> None:
    day = HabiticaDay(zone, history.day_start, history.turnovers)
    offset = read_at.astimezone(zone).utcoffset()
    habitica_day = max(map(day.date_of, history.turnovers), default=None)
    with write_transaction():
        _update_account(
            account,
            habitica_zone_differs=offset != timedelta(minutes=-history.timezone_offset),
            habitica_day=habitica_day,
            habitica_day_start=history.day_start,
        )
        # Keep the in-memory row in step: _due holds Habitica-only Daily marks
        # until habitica_day catches up with a possible yesterday prompt.
        account.habitica_day = habitica_day
        account.habitica_day_start = history.day_start
        for link in _active_links(account.user):
            task_type, entries = history.tasks.get(link.task_id, (None, []))
            if (
                link.habitica_user_id != habitica_account.api_user_id
                or task_type != link.task_type
            ):
                link.pause_reason = "missing"
                link.save(update_fields=["pause_reason"])
                continue
            _reconcile_link(link, entries, day, read_at)


def _due(account: HabitRewardAccount, zone: tzinfo, read_at: datetime):
    """Waiting deliveries that may be sent now, oldest date first."""
    waiting = HabitRewardDelivery.objects.filter(
        link__in=_active_links(account.user), state=State.WAITING
    )
    reward_zone = resolve_time_zone(account.reward_time_zone) if account.reward_time_zone else zone
    today = timezone.now().astimezone(reward_zone).date()
    oldest = today - timedelta(days=MAX_AGE_DAYS)
    waiting.filter(target_date__lt=oldest).update(state=State.CANCELLED, problem="expired")
    due = list(
        waiting.filter(
            target_date__gte=oldest, target_date__lte=today, last_marked_at__lte=read_at - SETTLE
        )
        .select_related("link")
        .order_by("target_date", "pk")[:MAX_SENDS_PER_RUN]
    )
    # Habitica-only Daily marks use equal first/last times. When a prior
    # turnover exists and Habitica's day is still before the stored date, cron
    # of a yesterday prompt may still be pending — hold the send.
    return [
        delivery
        for delivery in due
        if not (
            delivery.link.task_type == TaskType.DAILY
            and delivery.first_marked_at == delivery.last_marked_at
            and account.habitica_day is not None
            and account.habitica_day < delivery.target_date
        )
    ]


def _save_result(account: HabitRewardAccount, delivery: HabitRewardDelivery, **fields) -> None:
    with write_transaction():
        _update_account(account, last_checked_at=timezone.now())
        HabitRewardDelivery.objects.filter(pk=delivery.pk).update(**fields)


def _send_due(account: HabitRewardAccount, zone: tzinfo, read_at: datetime) -> str:
    """Send what is due; return the account's problem, or empty."""
    due = list(_due(account, zone, read_at))
    if not due:
        return ""
    api_key = account.get_api_key()
    for delivery in due:
        # The user may have changed something since Habitica was read. A pair that
        # was resumed or reconnected meanwhile is reconciled by the next run.
        _require_lease(account)
        link = _active_links(account.user).filter(pk=delivery.link_id, active_since__lte=read_at)
        if not link.exists():
            continue
        try:
            done = client.complete_habit(api_key, delivery.link.habit_id, delivery.target_date)
        except client.RewardAuthError:
            _save_result(account, delivery, problem="credentials")
            _update_account(account, is_paused=True)
            return "credentials"
        except client.RewardUnavailableError as e:
            logger.info("habit-reward delivery %s will be repeated: %s", delivery.pk, e)
            _save_result(account, delivery, problem="unavailable")
            return "unavailable"
        except client.RewardRefusedError as e:
            logger.warning("habit-reward delivery %s: %s", delivery.pk, e)
            _save_result(account, delivery, problem=e.reason)
            HabitRewardLink.objects.filter(pk=delivery.link_id).update(pause_reason=e.reason)
            continue
        _save_result(
            account,
            delivery,
            state=State.DONE,
            problem="",
            habit_name=done.habit_name,
            streak=done.streak,
            got_reward=done.got_reward,
            reward_name=done.reward_name,
            pieces_earned=done.pieces_earned,
            pieces_required=done.pieces_required,
            sent_at=timezone.now(),
        )
        if done.time_zone:
            _update_account(account, reward_time_zone=done.time_zone)
    return ""


def _run(account: HabitRewardAccount) -> str:
    task_types = set(_active_links(account.user).values_list("task_type", flat=True))
    if not task_types:
        # Habitica is not read, so its day is no longer known.
        _update_account(account, habitica_day=None)
        return ""
    # Without a saved zone the date of a mark would be a guess.
    if not UserScheduleSettings.objects.filter(user=account.user).exists():
        return "no_time_zone"
    zone = user_time_zone_readonly(account.user)
    habitica_account = HabiticaAccount.objects.filter(user=account.user).first()
    if habitica_account is None:
        return "habitica_disconnected"
    read_at = timezone.now()
    try:
        history = habitica.fetch_activity_history(habitica_account, task_types)
    except habitica.HabiticaAuthError:
        return "habitica_credentials"
    except habitica.HabiticaError:
        return "habitica_unavailable"
    _reconcile(account, habitica_account, history, zone, read_at)
    return _send_due(account, zone, read_at)


def sync_account(account_id: int) -> str | None:
    """Run one account's sync. ``None`` when it is paused or already running."""
    account = _claim(account_id)
    if account is None:
        return None
    try:
        try:
            problem = _run(account)
        except _LeaseLost:
            raise
        except ImproperlyConfigured:
            problem = "configuration"
        except Exception as e:
            # The class name only: the text could hold a secret or an item title.
            logger.error("habit-reward sync of account %s failed: %s", account.pk, type(e).__name__)
            problem = "internal"
        _update_account(
            account,
            problem=problem,
            last_checked_at=timezone.now(),
            lease_token=None,
            lease_until=None,
        )
    except _LeaseLost:
        logger.info("habit-reward sync of account %s lost its lease", account.pk)
        return None
    return problem
