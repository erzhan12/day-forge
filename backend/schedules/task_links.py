"""Links between a day's blocks and external task items (feature 0130).

Every writer runs inside the schedule mutation executor, under the User lock.
"""

from collections.abc import Iterable

from django.utils import timezone

from schedules.models import BlockTaskLink

# The item cannot follow the block, and trying again would not help.
SKIPPED_OUTCOMES = frozenset({"daily_other_day", "recurring_moved"})


def live_links(schedule, blocks) -> list[BlockTaskLink]:
    """The day's links whose block is among ``blocks``; a dangling ID is no link."""
    block_ids = {block.pk for block in blocks}
    return [
        link
        for link in BlockTaskLink.objects.filter(
            schedule_id=schedule.pk, block_id__isnull=False
        ).order_by("pk")
        if link.block_id in block_ids
    ]


def is_linked(schedule, blocks, provider: str, external_id: str) -> bool:
    return any(
        link.provider == provider and link.external_id == external_id
        for link in live_links(schedule, blocks)
    )


def link_block(schedule, block, provider: str, external_id: str) -> None:
    """Point the item's link at ``block``, reusing the row of a deleted block."""
    BlockTaskLink.objects.update_or_create(
        schedule=schedule,
        provider=provider,
        external_id=external_id,
        defaults={
            "block": block,
            "synced_completed": block.is_completed,
            "sync_outcome": None,
            "attempted_completed": None,
            "provider_due": None,
            "lease_token": None,
            "lease_until": None,
        },
    )


def reattach_links(schedule, restored: Iterable[tuple[object, int | None]]) -> None:
    """Attach verified link keys to the blocks Undo has just created.

    A key is used once, so two valid proofs from different snapshots cannot
    attach one item to two blocks.
    """
    used = set()
    for block, link_id in restored:
        if link_id is None or link_id in used:
            continue
        used.add(link_id)
        BlockTaskLink.objects.filter(pk=link_id, schedule=schedule).update(block=block)


def sync_state(link: BlockTaskLink, is_completed: bool, now) -> str:
    """How the item stands to the block's checkbox.

    ``pending`` means nobody has tried this state yet, so the page starts a
    sync by itself. A failed attempt is repeated only when the user asks.
    """
    if link.lease_until is not None and link.lease_until > now:
        return "syncing"
    if link.synced_completed == is_completed:
        return "skipped" if link.sync_outcome in SKIPPED_OUTCOMES else "synced"
    if link.sync_outcome is not None and link.attempted_completed == is_completed:
        return "failed"
    return "pending"


def serialize_task_link(link: BlockTaskLink, is_completed: bool, now) -> dict:
    state = sync_state(link, is_completed, now)
    return {
        "block_id": link.block_id,
        "provider": link.provider,
        "external_id": link.external_id,
        "sync": state,
        "sync_reason": link.sync_outcome if state in ("skipped", "failed") else None,
    }


def serialize_task_links(links: Iterable[BlockTaskLink], blocks) -> list[dict]:
    completed = {block.pk: block.is_completed for block in blocks}
    now = timezone.now()
    return [serialize_task_link(link, completed[link.block_id], now) for link in links]
