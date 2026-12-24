"""Schedule block payload shared by API and Inertia responses."""

from schedules.provenance import restore_proof
from schedules.task_links import live_links, serialize_task_links


def serialize_block(block, *, link_id=None) -> dict:
    return {
        "id": block.id,
        "title": block.title,
        "start_time": block.start_time.strftime("%H:%M"),
        "end_time": block.end_time.strftime("%H:%M"),
        "category": block.category,
        "is_completed": block.is_completed,
        "sort_order": block.sort_order,
        "restore_proof": restore_proof(block, link_id),
    }


def serialize_schedule(schedule) -> dict:
    return {
        "id": schedule.id,
        "date": schedule.date.isoformat(),
        "status": schedule.status,
        "revision": schedule.revision,
    }


def serialize_day(schedule, blocks) -> dict:
    """The day's blocks with their task links, read once per day.

    Links stay a flat list beside ``blocks``: the client compares block values
    with ``===``, so a nested object would make every snapshot look changed.
    """
    links = live_links(schedule, blocks)
    link_ids = {link.block_id: link.pk for link in links}
    return {
        "blocks": [serialize_block(block, link_id=link_ids.get(block.pk)) for block in blocks],
        "task_links": serialize_task_links(links, blocks),
    }


def serialize_schedule_snapshot(schedule, blocks) -> dict:
    """Serialize rows already captured together inside the write transaction."""
    return {
        "schedule": serialize_schedule(schedule),
        **serialize_day(schedule, blocks),
        "revision": schedule.revision,
    }
