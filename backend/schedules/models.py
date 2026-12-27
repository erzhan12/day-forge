import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower, Trim

from schedules.validators import validate_five_minute_granularity


class Schedule(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        REVIEWED = "reviewed", "Reviewed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="schedules",
    )
    date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    revision = models.PositiveBigIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["user", "date"], name="unique_user_date"),
        ]

    def __str__(self):
        return f"{self.date} ({self.status})"

    def mark_active_on_edit(self) -> bool:
        """Promote a schedule to ``active`` on a forward-mutating edit.

        Flips ``draft → active`` (first user engagement after auto-draft)
        OR ``reviewed → active`` (any edit on a reviewed day unfreezes
        the analytics snapshot). No-op when already ``active``.

        Returns True if the status was flipped.

        Wiring rule: every **forward-mutating** schedule endpoint (create,
        update, delete, reorder, AI command with ≥1 action) calls this
        right before returning a 200. ``restore_blocks`` (the undo target)
        and ``ai_generate_draft`` are explicitly excluded — restoring is
        not a fresh edit, and a draft staying ``draft`` is the whole
        point of the badge.

        **Implementation must be a DB-conditional UPDATE, not a
        Python-side check on ``self.status``.** During Phase 6 a
        concurrent ``mark_reviewed`` may have flipped the row to
        ``reviewed`` between the time this instance was loaded and the
        time we're called — the in-memory ``self.status`` would still
        say ``active`` and a Python-side guard would short-circuit the
        flip, leaving the DB row frozen-reviewed with stale snapshot
        data. The conditional UPDATE evaluates its WHERE clause against
        the current DB state at lock-acquisition time, so it correctly
        re-flips the row regardless of what the Python instance thinks.
        """
        updated = (
            type(self)
            .objects.filter(
                pk=self.pk,
                status__in=[self.Status.DRAFT, self.Status.REVIEWED],
            )
            .update(status=self.Status.ACTIVE)
        )
        if updated:
            # Sync in-memory copy so any caller that re-reads ``self.status``
            # without a refetch sees the new value.
            self.status = self.Status.ACTIVE
            return True
        return False

    def mark_reviewed_if_active(self) -> bool:
        """Flip ``active → reviewed`` to freeze the analytics snapshot.

        Refuses on ``draft`` (a never-edited day cannot be reviewed —
        analytics would be meaningless on auto-draft data the user never
        touched) and is a no-op on already-reviewed.

        Symmetric with ``mark_active_on_edit``: also a DB-conditional
        UPDATE for consistency. Although mark_reviewed's caller holds
        ``select_for_update`` so staleness isn't a risk here in practice,
        keeping a single transition pattern across both helpers reduces
        cognitive load and prevents future call sites from accidentally
        bypassing the lock.
        """
        updated = (
            type(self)
            .objects.filter(
                pk=self.pk,
                status=self.Status.ACTIVE,
            )
            .update(status=self.Status.REVIEWED)
        )
        if updated:
            self.status = self.Status.REVIEWED
            return True
        return False


class UserScheduleSettings(models.Model):
    """Per-user scheduling policy, intentionally separate from UI preferences.

    ``QuerySet.update`` and bulk operations bypass ``save``/``full_clean``;
    they must not be used for this model because they can bypass the
    five-minute-grid invariant. The database constraint still protects order.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="schedule_settings"
    )
    day_start = models.TimeField(default=datetime.time(6, 0))
    day_end = models.TimeField(default=datetime.time(23, 0))
    time_zone = models.CharField(max_length=64, default="UTC")
    # What counts as "planned ahead" in the planning report (feature 0140). The
    # database defaults let the previous image keep inserting rows.
    planning_lead_minutes = models.PositiveSmallIntegerField(
        default=120, db_default=120, validators=[MaxValueValidator(24 * 60)]
    )
    planning_morning_time = models.TimeField(
        default=datetime.time(9, 0), db_default=datetime.time(9, 0)
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(day_start__lt=F("day_end")),
                name="schedule_window_start_lt_end",
            )
        ]

    def clean(self):
        super().clean()
        # Imported inside clean() to avoid a circular import: schedules.window
        # imports UserScheduleSettings at module load. The grid/seconds rule
        # lives in exactly one place (check_time_on_grid) so this model surface
        # and the string-based validate_window can never drift.
        from schedules.window import check_time_on_grid, validate_time_zone

        errors = {}
        for field in ("day_start", "day_end"):
            value = getattr(self, field)
            # ``is not None`` — datetime.time(0, 0) is falsy, so a bare
            # truthiness test would silently skip the grid check for a
            # midnight-based value (e.g. time(0, 0, 30)).
            if value is not None:
                grid_error = check_time_on_grid(value)
                if grid_error:
                    errors[field] = grid_error
        if (
            self.day_start is not None
            and self.day_end is not None
            and self.day_start >= self.day_end
        ):
            errors["day_end"] = "Must be later than day_start; overnight windows are not supported."
        try:
            validate_time_zone(self.time_zone)
        except ValidationError as exc:
            # ``exc.messages`` is a list; the sibling window entries in this dict
            # are plain strings (and the API layer echoes a string too), so take
            # the single message to keep the ``time_zone`` error shape consistent.
            errors["time_zone"] = exc.messages[0]
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user} schedule window ({self.day_start}-{self.day_end})"


class Category(models.Model):
    """A user's immutable category slug and editable display metadata."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="categories"
    )
    slug = models.CharField(max_length=32)
    label = models.CharField(max_length=64)
    color_id = models.CharField(max_length=16)
    sort_order = models.IntegerField(default=0)
    is_sink = models.BooleanField(default=False)
    is_new_block_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["user", "slug"], name="unique_user_category_slug"),
            models.UniqueConstraint(
                Lower(Trim("label")), "user", name="unique_user_category_label_ci"
            ),
            models.UniqueConstraint(
                fields=["user"], condition=Q(is_sink=True), name="one_sink_category_per_user"
            ),
            models.UniqueConstraint(
                fields=["user"],
                condition=Q(is_new_block_default=True),
                name="one_default_category_per_user",
            ),
            models.CheckConstraint(
                condition=Q(is_sink=False) | Q(slug="other"), name="sink_category_uses_other_slug"
            ),
        ]

    def __str__(self):
        return f"{self.user}:{self.slug}"


class TimeBlock(models.Model):
    class Origin(models.TextChoices):
        MANUAL = "manual", "Manual"
        CALENDAR = "calendar", "Calendar import"
        UNKNOWN = "unknown", "Legacy or unverified"

    schedule = models.ForeignKey(Schedule, related_name="time_blocks", on_delete=models.CASCADE)
    title = models.CharField(max_length=255)
    origin = models.CharField(max_length=8, choices=Origin.choices, default=Origin.MANUAL)
    start_time = models.TimeField(validators=[validate_five_minute_granularity])
    end_time = models.TimeField(validators=[validate_five_minute_granularity])
    category = models.CharField(max_length=32, default="other")
    is_completed = models.BooleanField(default=False)
    sort_order = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_time", "sort_order"]
        constraints = [
            models.CheckConstraint(
                condition=Q(start_time__lt=F("end_time")),
                name="timeblock_start_lt_end",
            ),
        ]
        indexes = [
            models.Index(fields=["schedule", "start_time", "end_time", "sort_order"]),
        ]

    def __str__(self):
        return f"{self.title} ({self.start_time}-{self.end_time})"

    def clean(self):
        super().clean()
        if (
            self.start_time
            and self.end_time
            and isinstance(self.start_time, datetime.time)
            and isinstance(self.end_time, datetime.time)
            and self.start_time >= self.end_time
        ):
            raise ValidationError("start_time must be before end_time.")


class BlockTaskLink(models.Model):
    """One external task item placed on one day as a block (feature 0130).

    A link is live only while ``block`` names a current block of its schedule.
    Deleting the block clears it; adding the item again reuses the row. A signed
    restore proof carries this row's primary key (``schedules.provenance``), and
    Undo attaches it again.

    ``db_constraint=False``: ``SET_NULL`` is done by Django, so an older image
    after a rollback would fail on the foreign key when it deletes a linked
    block. Readers therefore treat a dangling ID as "no block".
    """

    class Provider(models.TextChoices):
        TODOIST = "todoist", "Todoist"
        HABITICA = "habitica", "Habitica"

    schedule = models.ForeignKey(
        Schedule, related_name="task_links", on_delete=models.CASCADE, db_constraint=False
    )
    block = models.OneToOneField(
        TimeBlock,
        related_name="task_link",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_constraint=False,
    )
    provider = models.CharField(max_length=8, choices=Provider.choices)
    external_id = models.CharField(max_length=64)

    # Sync state, owned by ``schedules.task_sync``. Every column is nullable, so
    # an older image can still insert rows after a rollback.
    #
    # The completion the item is known to have; ``None`` while a write to the
    # provider has started but its result is unknown.
    synced_completed = models.BooleanField(null=True, blank=True)
    # Why the last attempt did not reach the item, and the state it aimed for.
    sync_outcome = models.CharField(max_length=16, null=True, blank=True)
    attempted_completed = models.BooleanField(null=True, blank=True)
    # A recurring Todoist task's due value before this link closed it.
    provider_due = models.CharField(max_length=64, null=True, blank=True)
    lease_token = models.UUIDField(null=True, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "provider", "external_id"],
                name="unique_schedule_task_link",
            ),
        ]

    def __str__(self):
        return f"{self.provider}:{self.external_id} on schedule {self.schedule_id}"


class TimeBlockEvent(models.Model):
    """One recorded change of one block (feature 0140). Rows are never edited.

    ``schedules.history`` writes them inside the schedule mutation executor. The
    events of one operation share the day's ``revision``. ``block_id`` is a plain
    number, so the history outlives the block.

    ``schedule`` keeps its database constraint on purpose: an older image does
    not know this table, so its delete of an account fails instead of leaving
    block titles behind.
    """

    class Kind(models.TextChoices):
        CREATED = "created", "Created"
        UPDATED = "updated", "Updated"
        DELETED = "deleted", "Deleted"

    class Source(models.TextChoices):
        MANUAL = "manual", "Manual"
        CALENDAR = "calendar", "Calendar import"
        AI_CHAT = "ai_chat", "AI chat"
        AI_DRAFT = "ai_draft", "AI draft"
        UNDO = "undo", "Undo"
        CATEGORY_DELETE = "category_delete", "Category deletion"
        MAINTENANCE = "maintenance", "Maintenance"

    schedule = models.ForeignKey(Schedule, related_name="block_events", on_delete=models.CASCADE)
    block_id = models.BigIntegerField()
    revision = models.PositiveBigIntegerField()
    kind = models.CharField(max_length=8, choices=Kind.choices)
    source = models.CharField(max_length=16, choices=Source.choices)
    # Created: ``after`` has every value. Deleted: ``before`` has every value and
    # the block's ``created_at``. Updated: both have only the changed values.
    before = models.JSONField(null=True)
    after = models.JSONField(null=True)
    at = models.DateTimeField()
    # The user's zone at that moment; block times are local wall times.
    time_zone = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "revision", "block_id"], name="unique_block_event"
            ),
        ]
        indexes = [
            models.Index(fields=["schedule", "block_id", "id"], name="block_event_by_block"),
        ]

    def __str__(self):
        return f"{self.kind} block {self.block_id} at revision {self.revision}"


class PersonalExportToken(models.Model):
    """One revocable, read-only credential per user for the daily export API.

    Only the SHA-256 digest of the full raw credential is persisted (see
    ``schedules.export_tokens``); the raw value is returned once, at
    creation, and never stored. ``token_digest`` is unique so a lookup by
    digest cannot resolve more than one owner.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="export_token"
    )
    token_digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user} export token ({self.created_at:%Y-%m-%d})"
