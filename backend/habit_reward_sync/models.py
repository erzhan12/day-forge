from django.conf import settings
from django.db import models

from habit_reward_sync import crypto


class HabitRewardAccount(models.Model):
    """One user's habit-reward API key and the state of their sync (feature 0131)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="habit_reward_account",
    )
    # Fernet ciphertext. Never serialised, never rendered in __str__ or admin.
    api_key_encrypted = models.BinaryField()
    # habit-reward refused the key: nothing is sent until a new one is saved.
    is_paused = models.BooleanField(default=False)
    # Why the last run could not finish, or empty. Cleared by the next good run.
    problem = models.CharField(max_length=32, blank=True, default="")
    # The zone habit-reward keeps for this user, learned from its answers.
    reward_time_zone = models.CharField(max_length=64, blank=True, default="")
    # Whether Habitica's stored UTC offset differs from the saved zone.
    habitica_zone_differs = models.BooleanField(default=False)
    # The Habitica day its last turnover opened, and the hour its days start.
    habitica_day = models.DateField(null=True, blank=True)
    habitica_day_start = models.PositiveSmallIntegerField(null=True, blank=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    lease_token = models.UUIDField(null=True, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"HabitRewardAccount(user={self.user_id})"

    __repr__ = __str__

    def get_api_key(self) -> str:
        """Service-boundary only (``habit_reward_sync.sync``)."""
        return crypto.decrypt_api_key(bytes(self.api_key_encrypted))

    def set_api_key(self, plaintext: str) -> None:
        self.api_key_encrypted = crypto.encrypt_api_key(plaintext)


class HabitRewardLink(models.Model):
    """A Habitica Habit or Daily, or a WHOOP step goal, paired with one habit."""

    # The ``task_id`` of the steps pair (feature 0145), so a user has at most one.
    STEPS_TASK_ID = "whoop-steps"

    class TaskType(models.TextChoices):
        HABIT = "habit"
        DAILY = "daily"
        STEPS = "steps"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="habit_reward_links",
    )
    # The Habitica account the item belongs to. Empty for the steps pair.
    habitica_user_id = models.CharField(max_length=128)
    task_id = models.CharField(max_length=64)
    task_type = models.CharField(max_length=8, choices=TaskType.choices)
    habit_id = models.PositiveIntegerField()
    # Marks made earlier are never sent. Reset when a paused pair is resumed.
    active_since = models.DateTimeField()
    # Empty while the pair is active.
    pause_reason = models.CharField(max_length=16, blank=True, default="")
    # Only the steps pair has these two. The steps themselves are never stored.
    step_goal = models.PositiveIntegerField(null=True, blank=True)
    # Why the last WHOOP read failed, or empty. The database default lets an
    # older image insert rows after a rollback.
    problem = models.CharField(max_length=16, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "task_id"], name="habit_reward_one_per_task"),
            models.UniqueConstraint(fields=["user", "habit_id"], name="habit_reward_one_per_habit"),
        ]

    def __str__(self) -> str:
        return f"HabitRewardLink({self.pk}, habit={self.habit_id})"


class HabitRewardDelivery(models.Model):
    """One completion of a pair on one date. The date never changes."""

    class State(models.TextChoices):
        WAITING = "waiting"
        DONE = "done"
        # The mark was removed, or grew too old, before it was sent.
        CANCELLED = "cancelled"

    link = models.ForeignKey(HabitRewardLink, on_delete=models.CASCADE, related_name="deliveries")
    target_date = models.DateField()
    # The span of the marks behind this date. A Daily's mark inside it keeps the
    # date, also when Habitica's day turns over after the mark was recorded.
    first_marked_at = models.DateTimeField()
    last_marked_at = models.DateTimeField()
    state = models.CharField(max_length=9, choices=State.choices, default=State.WAITING)
    # Why the last attempt failed, or empty.
    problem = models.CharField(max_length=16, blank=True, default="")
    habit_name = models.CharField(max_length=255, blank=True, default="")
    streak = models.PositiveIntegerField(null=True, blank=True)
    # Whether the completion won a reward (feature 0139). Null: not known, as for
    # every delivery sent before the feature or answered with 409.
    got_reward = models.BooleanField(null=True, blank=True)
    # The database default lets an older image insert rows after a rollback.
    reward_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    pieces_earned = models.PositiveIntegerField(null=True, blank=True)
    pieces_required = models.PositiveIntegerField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["link", "target_date"], name="habit_reward_one_per_date"
            ),
        ]

    def __str__(self) -> str:
        return f"HabitRewardDelivery(link={self.link_id}, {self.target_date}, {self.state})"
