"""Append-only change history of time blocks (feature 0140).

The mutation executor compares the day before and after an accepted write and
records the difference in the same transaction, so no writer can skip it.
"""

import datetime
from collections.abc import Iterable

from django.utils import timezone

from schedules.models import TimeBlock, TimeBlockEvent, UserScheduleSettings

# ``sort_order`` is left out: a change of order alone says nothing about a plan.
_FIELDS = ("title", "start_time", "end_time", "category", "is_completed", "origin")


def block_values(block: TimeBlock) -> dict:
    values = {field: getattr(block, field) for field in _FIELDS}
    for field in ("start_time", "end_time"):
        values[field] = values[field].isoformat()
    return values


def capture(blocks: Iterable[TimeBlock]) -> dict[int, tuple[dict, str]]:
    """Values and creation time per block, copied: writers change rows in place."""
    # ``isoformat`` keeps the microseconds that Django's JSON encoder drops.
    return {block.pk: (block_values(block), block.created_at.isoformat()) for block in blocks}


def record_events(schedule, before: dict[int, tuple[dict, str]], blocks, *, source: str) -> None:
    """Store the difference between ``before`` and ``blocks`` at the current revision."""
    after = capture(blocks)
    changes = []
    for block_id in sorted(before.keys() | after.keys()):
        if block_id not in before:
            changes.append((block_id, TimeBlockEvent.Kind.CREATED, None, after[block_id][0]))
        elif block_id not in after:
            values, created_at = before[block_id]
            stored = {**values, "created_at": created_at}
            changes.append((block_id, TimeBlockEvent.Kind.DELETED, stored, None))
        else:
            old, new = before[block_id][0], after[block_id][0]
            changed = [field for field in _FIELDS if old[field] != new[field]]
            if changed:
                changes.append(
                    (
                        block_id,
                        TimeBlockEvent.Kind.UPDATED,
                        {field: old[field] for field in changed},
                        {field: new[field] for field in changed},
                    )
                )
    if not changes:
        return
    now = timezone.now()
    # Not ``get_schedule_settings``: recording must not create a settings row.
    time_zone = (
        UserScheduleSettings.objects.filter(user_id=schedule.user_id)
        .values_list("time_zone", flat=True)
        .first()
    )
    TimeBlockEvent.objects.bulk_create(
        TimeBlockEvent(
            schedule=schedule,
            block_id=block_id,
            revision=schedule.revision,
            kind=kind,
            source=source,
            before=old,
            after=new,
            at=now,
            time_zone=time_zone or "UTC",
        )
        for block_id, kind, old, new in changes
    )


def deleted_created_at(schedule, block_ids: Iterable[int]) -> dict[int, datetime.datetime]:
    """When the deleted blocks were first created, from their latest deletion."""
    events = TimeBlockEvent.objects.filter(
        schedule=schedule, block_id__in=block_ids, kind=TimeBlockEvent.Kind.DELETED
    ).order_by("id")
    # Oldest first, so the latest deletion of a block wins.
    return {
        block_id: datetime.datetime.fromisoformat(before["created_at"])
        for block_id, before in events.values_list("block_id", "before")
    }
