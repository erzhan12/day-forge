"""Send completions of paired Habitica items to habit-reward (feature 0131).

A completion in habit-reward cannot be taken back with an API key, so every
doubt is resolved towards not sending: a mark must be ``SETTLE`` old and must
still stand in the history read by the same run. No transaction is open while
a service answers.

WHOOP steps (feature 0145) are a second source. A day whose steps reach the goal
gets a delivery; the step count itself is never stored, logged or sent.
"""

import logging
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta, tzinfo

from common.db import write_transaction
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import OperationalError
from django.db.models import Q
from django.utils import timezone
from habitica_sync import service as habitica
from habitica_sync.models import HabiticaAccount
from schedules.models import UserScheduleSettings
from schedules.window import (
    resolve_time_zone,
    user_local_date_readonly,
    user_time_zone_readonly,
)
from whoop_sync import service as whoop
from whoop_sync.day import load_settled_steps
from whoop_sync.models import WhoopAccount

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
# WHOOP cannot be read. A goal reached before that is still sent.
WHOOP_PAUSES = ("whoop_missing", "whoop_auth")


class _LeaseLost(Exception):
    """Another run took the account over."""


def is_enabled() -> bool:
    return bool(settings.HABIT_REWARD_ENCRYPTION_KEY)


# ── Clicks in Day Forge ─────────────────────────────────────────────────────


def record_daily_click(user, task_id: str) -> None:
    """Remember that Day Forge is about to tick a Daily for the user's today.

    Without this a turnover later the same day would make the tick look like an
    answer about yesterday. Call it before the request to Habitica, whose answer
    can be lost: if no tick follows, the next runs find none and cancel the
    delivery. Never fails the click itself.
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
        now = timezone.now()
        # One request, with a connect and a read timeout.
        latest = now + timedelta(seconds=2 * settings.HABITICA_REQUEST_TIMEOUT)
        with write_transaction():
            link = links.first()
            if link is not None:
                _mark(link, today, now - CLOCK_SKEW, latest + CLOCK_SKEW)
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
    if account is None or not _habitica_links(user).exists():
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
        # The steps need 5 WHOOP reads and at most one token refresh. The rest
        # is for more pages and a repeated read.
        + 2 * 10 * settings.WHOOP_REQUEST_TIMEOUT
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


def _sendable_links(user):
    return HabitRewardLink.objects.filter(
        Q(pause_reason="") | Q(task_type=TaskType.STEPS, pause_reason__in=WHOOP_PAUSES), user=user
    )


def _habitica_links(user):
    return _active_links(user).exclude(task_type=TaskType.STEPS)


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
            marks.append((known.target_date if known else daily_mark_date(moment, day), moment))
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
    with write_transaction():
        _update_account(
            account,
            habitica_zone_differs=offset != timedelta(minutes=-history.timezone_offset),
            habitica_day=max(map(day.date_of, history.turnovers), default=None),
            habitica_day_start=history.day_start,
        )
        for link in _habitica_links(account.user):
            task_type, entries = history.tasks.get(link.task_id, (None, []))
            if (
                link.habitica_user_id != habitica_account.api_user_id
                or task_type != link.task_type
            ):
                link.pause_reason = "missing"
                link.save(update_fields=["pause_reason"])
                continue
            _reconcile_link(link, entries, day, read_at)


# ── WHOOP steps ─────────────────────────────────────────────────────────────


def cancel_missed_steps(user, now: datetime) -> None:
    """Drop days before a steps pair's new start. Today's delivery stays, because
    a day with a delivery is not looked at again."""
    today = now.astimezone(user_time_zone_readonly(user)).date()
    HabitRewardDelivery.objects.filter(
        link__user=user,
        link__task_type=TaskType.STEPS,
        state=State.WAITING,
        target_date__lt=today,
    ).update(state=State.CANCELLED, problem="")


def reopen_waiting_steps(link: HabitRewardLink, now: datetime) -> None:
    """Forget days that wait to be sent, so that a higher goal decides about them."""
    yesterday = now.astimezone(user_time_zone_readonly(link.user)).date() - timedelta(days=1)
    link.deliveries.filter(state=State.WAITING, target_date__gte=yesterday).delete()


def _record_goal(
    account: HabitRewardAccount, link: HabitRewardLink, day: date, read_at: datetime
) -> None:
    """Remember that the goal was reached, unless the user changed the pair meanwhile."""
    with write_transaction():
        _require_lease(account)
        same = _active_links(account.user).filter(
            pk=link.pk, step_goal=link.step_goal, active_since=link.active_since
        )
        if same.exists():
            HabitRewardDelivery.objects.get_or_create(
                link=link,
                target_date=day,
                defaults={"first_marked_at": read_at, "last_marked_at": read_at},
            )


def _check_steps(account: HabitRewardAccount, link: HabitRewardLink, zone: tzinfo) -> None:
    """Look at today and yesterday until each has a delivery.

    Every failure stays with the pair: the account's ``problem`` speaks for
    habit-reward and Habitica.
    """
    read_at = timezone.now()
    today = read_at.astimezone(zone).date()
    first = link.active_since.astimezone(zone).date()
    known = set(link.deliveries.values_list("target_date", flat=True))
    days = [d for d in (today, today - timedelta(days=1)) if d >= first and d not in known]
    whoop_account = WhoopAccount.objects.filter(user=account.user).first()
    pause = problem = ""
    if whoop_account is None:
        pause, days = "whoop_missing", []
    for day in days:
        try:
            steps = load_settled_steps(whoop_account, day, zone, today)
            if steps is not None and steps >= link.step_goal:
                _record_goal(account, link, day, read_at)
        except _LeaseLost:
            raise
        except (whoop.WhoopAuthError, ImproperlyConfigured):
            # Not repeated every 5 minutes: only connecting WHOOP again helps.
            pause, problem = "whoop_auth", ""
            break
        except (whoop.WhoopError, OperationalError):
            problem = "unavailable"
        except Exception as e:
            # The class name only: the text could hold a step count.
            logger.error("WHOOP steps of pair %s failed: %s", link.pk, type(e).__name__)
            problem = "internal"
    # A pair resumed meanwhile keeps its fresh state.
    _require_lease(account)
    HabitRewardLink.objects.filter(
        pk=link.pk, pause_reason="", active_since=link.active_since
    ).update(problem=problem, pause_reason=pause)


# ── Sending ─────────────────────────────────────────────────────────────────


def _due(account: HabitRewardAccount, zone: tzinfo, read_at: datetime, task_types: set[str]):
    """Waiting deliveries that may be sent now, oldest date first."""
    waiting = HabitRewardDelivery.objects.filter(
        link__in=_sendable_links(account.user),
        link__task_type__in=task_types,
        state=State.WAITING,
    )
    reward_zone = resolve_time_zone(account.reward_time_zone) if account.reward_time_zone else zone
    today = timezone.now().astimezone(reward_zone).date()
    oldest = today - timedelta(days=MAX_AGE_DAYS)
    waiting.filter(target_date__lt=oldest).update(state=State.CANCELLED, problem="expired")
    # Nobody takes back a reached step goal, so it does not have to settle.
    settled = Q(last_marked_at__lte=read_at - SETTLE) | Q(link__task_type=TaskType.STEPS)
    return waiting.filter(
        settled, target_date__gte=oldest, target_date__lte=today
    ).select_related("link").order_by("target_date", "pk")[:MAX_SENDS_PER_RUN]


def _save_result(account: HabitRewardAccount, delivery: HabitRewardDelivery, **fields) -> None:
    with write_transaction():
        _update_account(account, last_checked_at=timezone.now())
        HabitRewardDelivery.objects.filter(pk=delivery.pk).update(**fields)


def _send_due(
    account: HabitRewardAccount, zone: tzinfo, read_at: datetime, task_types: set[str]
) -> str:
    """Send what is due; return the account's problem, or empty."""
    due = list(_due(account, zone, read_at, task_types))
    if not due:
        return ""
    api_key = account.get_api_key()
    for delivery in due:
        # The user may have changed something since Habitica was read. A pair that
        # was resumed, reconnected or got another goal is left to the next run.
        _require_lease(account)
        link = _sendable_links(account.user).filter(
            pk=delivery.link_id,
            active_since__lte=read_at,
            step_goal=delivery.link.step_goal,
        )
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


def _guarded(account: HabitRewardAccount, step: Callable[..., str], *args) -> str:
    """Run one step and turn an unexpected failure into a problem."""
    try:
        return step(account, *args)
    except _LeaseLost:
        raise
    except ImproperlyConfigured:
        return "configuration"
    except Exception as e:
        # The class name only: the text could hold a secret or an item title.
        logger.error("habit-reward sync of account %s failed: %s", account.pk, type(e).__name__)
        return "internal"


def _read_habitica(
    account: HabitRewardAccount, task_types: set[str], zone: tzinfo, read_at: datetime
) -> str:
    habitica_account = HabiticaAccount.objects.filter(user=account.user).first()
    if habitica_account is None:
        return "habitica_disconnected"
    try:
        history = habitica.fetch_activity_history(habitica_account, task_types)
    except habitica.HabiticaAuthError:
        return "habitica_credentials"
    except habitica.HabiticaError:
        return "habitica_unavailable"
    _reconcile(account, habitica_account, history, zone, read_at)
    return ""


def _run(account: HabitRewardAccount) -> str:
    links = list(_sendable_links(account.user))
    steps_link = next((link for link in links if link.task_type == TaskType.STEPS), None)
    habitica_types = {link.task_type for link in links} - {TaskType.STEPS}
    if not habitica_types:
        # Habitica is not read, so its day is no longer known.
        _update_account(account, habitica_day=None)
    if not links:
        return ""
    # Without a saved zone the date of a mark would be a guess.
    if not UserScheduleSettings.objects.filter(user=account.user).exists():
        return "no_time_zone"
    zone = user_time_zone_readonly(account.user)
    # A goal that was reached stays reached, so it may be sent without a new
    # read. Marks in Habitica may not.
    sendable = {TaskType.STEPS}
    if steps_link is not None and not steps_link.pause_reason:
        _check_steps(account, steps_link, zone)
    problem = ""
    read_at = timezone.now()
    if habitica_types:
        problem = _guarded(account, _read_habitica, habitica_types, zone, read_at)
        if not problem:
            sendable |= habitica_types
    return _send_due(account, zone, read_at, sendable) or problem


def sync_account(account_id: int) -> str | None:
    """Run one account's sync. ``None`` when it is paused or already running."""
    account = _claim(account_id)
    if account is None:
        return None
    try:
        problem = _guarded(account, _run)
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
