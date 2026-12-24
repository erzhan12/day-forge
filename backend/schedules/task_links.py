"""Links between a day's blocks and external task items (feature 0130).

Every writer runs inside the schedule mutation executor, under the User lock.
"""

from collections.abc import Iterable

from schedules.models import BlockTaskLink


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
        defaults={"block": block},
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


def serialize_task_links(links: Iterable[BlockTaskLink]) -> list[dict]:
    return [
        {"block_id": link.block_id, "provider": link.provider, "external_id": link.external_id}
        for link in links
    ]
