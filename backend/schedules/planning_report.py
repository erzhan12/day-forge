"""How days were planned, computed on read from the block history (feature 0140).

Nothing is stored: a changed setting also changes the report of past days. The
rules are in ``docs/features/0140_PLAN.md``, part 2.
"""

import datetime
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import chain, groupby

from django.db import transaction

from schedules.history import block_values
from schedules.models import Schedule, TimeBlockEvent, UserScheduleSettings
from schedules.window import resolve_time_zone

Kind = TimeBlockEvent.Kind
Source = TimeBlockEvent.Source

GROUPS = ("ahead", "on_the_go", "afterwards", "unknown", "ai_draft")
# The groups the planned share is computed from.
_SHARE_GROUPS = ("ahead", "on_the_go", "afterwards")
CHANGES = (
    "moved",
    "postponed",
    "corrected",
    "resized",
    "deleted_before_start",
    "deleted_after_start",
)
# These rewrite blocks for reasons that have nothing to do with a plan.
_NOT_A_PLAN_CHANGE = {Source.CATEGORY_DELETE, Source.MAINTENANCE}


@dataclass
class _Block:
    """One block from its creation to its deletion. An ID can have several."""

    values: dict
    created: TimeBlockEvent | None = None
    deleted: bool = False
    changes: list[dict] = field(default_factory=list)


# --- Reading the history ------------------------------------------------------


def _without_created_at(values: dict | None) -> dict | None:
    if values is None:
        return None
    return {key: value for key, value in values.items() if key != "created_at"}


def _operations(events) -> list[list[TimeBlockEvent]]:
    """The events of one write share the day's revision."""
    return [list(group) for _, group in groupby(events, key=lambda event: event.revision)]


def _is_reverse(undo: list[TimeBlockEvent], operation: list[TimeBlockEvent]) -> bool:
    def by_block(events, before, after):
        return {
            event.block_id: (
                _without_created_at(getattr(event, before)),
                _without_created_at(getattr(event, after)),
            )
            for event in events
        }

    return by_block(undo, "after", "before") == by_block(operation, "before", "after")


def _standing(operations: list[list[TimeBlockEvent]]) -> list[list[TimeBlockEvent]]:
    """Drop operations that an Undo reversed exactly, together with the Undo."""
    standing: list[list[TimeBlockEvent]] = []
    for operation in operations:
        if (
            operation[0].source == Source.UNDO
            and standing
            and _is_reverse(operation, standing[-1])
        ):
            standing.pop()
        else:
            standing.append(operation)
    return standing


def _is_complete(events, current: dict[int, dict]) -> bool:
    """Whether the events alone explain the current blocks, without a gap."""
    blocks: dict[int, dict] = {}
    for event in events:
        known = blocks.get(event.block_id)
        if event.kind == Kind.CREATED:
            if known is not None:
                return False
            blocks[event.block_id] = event.after
        elif known is None or any(
            known.get(name) != value for name, value in _without_created_at(event.before).items()
        ):
            return False
        elif event.kind == Kind.DELETED:
            del blocks[event.block_id]
        else:
            blocks[event.block_id] = {**known, **event.after}
    return blocks == current


# --- Rules --------------------------------------------------------------------


def _instant(date: datetime.date, time: str, time_zone: str) -> datetime.datetime:
    """The UTC moment of a local wall time; ``fold=0`` settles clock changes."""
    local = datetime.datetime.combine(
        date, datetime.time.fromisoformat(time), tzinfo=resolve_time_zone(time_zone)
    )
    return local.astimezone(datetime.UTC)


def _lead(date: datetime.date, created: TimeBlockEvent) -> datetime.timedelta:
    return _instant(date, created.after["start_time"], created.time_zone) - created.at


def _group(date, created: TimeBlockEvent | None, lead_minutes: int, morning: datetime.time) -> str:
    if created is None:
        return "unknown"
    if created.source == Source.AI_DRAFT:
        return "ai_draft"
    lead = _lead(date, created)
    if lead <= datetime.timedelta(0):
        return "afterwards"
    if lead >= datetime.timedelta(minutes=lead_minutes):
        return "ahead"
    if created.at < _instant(date, morning.isoformat(), created.time_zone):
        return "ahead"
    return "on_the_go"


def _change_kind(date, event: TimeBlockEvent, before: dict, after: dict | None) -> str | None:
    """What an event did to the plan, by its time against the old and new start."""
    old_start = _instant(date, before["start_time"], event.time_zone)
    if after is None:
        return "deleted_before_start" if event.at < old_start else "deleted_after_start"
    if before["start_time"] != after["start_time"]:
        if event.at < old_start:
            return "moved"
        new_start = _instant(date, after["start_time"], event.time_zone)
        return "postponed" if event.at < new_start else "corrected"
    return "resized" if before["end_time"] != after["end_time"] else None


# --- One day ------------------------------------------------------------------


def _hhmm(time: str) -> str:
    return time[:5]


def _local(at: datetime.datetime, time_zone: str) -> str:
    return at.astimezone(resolve_time_zone(time_zone)).isoformat(timespec="seconds")


def _change(event: TimeBlockEvent, kind: str, before: dict, after: dict | None) -> dict:
    change = {
        # The changes of one action share the day's revision.
        "operation": event.revision,
        "kind": kind,
        "at": _local(event.at, event.time_zone),
        "source": event.source,
        "from": f"{_hhmm(before['start_time'])}-{_hhmm(before['end_time'])}",
        "to": None,
    }
    if after is not None:
        change["to"] = f"{_hhmm(after['start_time'])}-{_hhmm(after['end_time'])}"
    return change


def _earlier_values(events: list[TimeBlockEvent], current: dict[int, dict]) -> dict[int, dict]:
    """Values of blocks that the history first meets in an update or a deletion.

    Found by walking back from what is known at the end: updates store only the
    fields they changed.
    """
    values = dict(current)
    for event in reversed(events):
        if event.kind == Kind.CREATED:
            values.pop(event.block_id, None)
        elif event.kind == Kind.DELETED:
            values[event.block_id] = _without_created_at(event.before)
        elif event.block_id in values:
            values[event.block_id] = {**values[event.block_id], **event.before}
    return values


def _follow(date, events: list[TimeBlockEvent], current: dict[int, dict]) -> list[_Block]:
    """The current blocks and the deleted ones, each with its plan changes."""
    latest = {
        block_id: _Block(values) for block_id, values in _earlier_values(events, current).items()
    }
    blocks = list(latest.values())
    for event in events:
        block = latest.get(event.block_id)
        if event.kind == Kind.CREATED and (block is None or event.source != Source.UNDO):
            # A restored block without a known past keeps an unknown creation.
            created = None if event.source == Source.UNDO else event
            latest[event.block_id] = _Block(event.after, created=created)
            blocks.append(latest[event.block_id])
            continue
        if block is None:
            continue
        before = {**block.values, **_without_created_at(event.before or {})}
        if event.kind == Kind.DELETED:
            after = None
            block.deleted = True
        else:
            after = {**before, **event.after}
            if block.deleted:
                # A restore of another snapshot brought the same block back, so
                # its deletion no longer stands.
                block.deleted = False
                block.changes = [c for c in block.changes if c["to"] is not None]
        kind = _change_kind(date, event, before, after)
        if kind is not None and event.source not in _NOT_A_PLAN_CHANGE:
            block.changes.append(_change(event, kind, before, after))
        block.values = after or before

    reported = [block for block in blocks if block.deleted]
    for block_id, values in current.items():
        block = latest.get(block_id)
        if block is None or block.deleted:
            block = _Block(values)
        block.values = values
        reported.append(block)
    return sorted(reported, key=lambda block: (block.values["start_time"], block.deleted))


def _block_payload(date, block: _Block, group: str) -> dict:
    created, values = block.created, block.values
    return {
        "title": values["title"],
        "start_time": _hhmm(values["start_time"]),
        "end_time": _hhmm(values["end_time"]),
        "category": values["category"],
        "is_completed": values["is_completed"],
        "deleted": block.deleted,
        "group": group,
        "source": created.source if created else None,
        "created_at": _local(created.at, created.time_zone) if created else None,
        "planned_start": _hhmm(created.after["start_time"]) if created else None,
        "planned_end": _hhmm(created.after["end_time"]) if created else None,
        "lead_minutes": (
            _lead(date, created) // datetime.timedelta(minutes=1) if created else None
        ),
        "changes": block.changes,
    }


def _planned_share(groups: dict) -> int | None:
    total = sum(groups[name]["blocks"] for name in _SHARE_GROUPS)
    return round(100 * groups["ahead"]["blocks"] / total) if total else None


def _day_report(
    date, events, current: dict[int, dict], lead_minutes: int, morning: datetime.time
) -> tuple[dict, list[dict]]:
    standing = list(chain.from_iterable(_standing(_operations(events))))
    blocks = _follow(date, standing, current)

    groups = {name: {"blocks": 0, "completed": 0, "deleted": 0} for name in GROUPS}
    changed = {kind: {"operations": set(), "blocks": 0} for kind in CHANGES}
    payload = []
    for block in blocks:
        group = _group(date, block.created, lead_minutes, morning)
        groups[group]["blocks"] += 1
        groups[group]["deleted"] += block.deleted
        groups[group]["completed"] += block.values["is_completed"] and not block.deleted
        for kind in {change["kind"] for change in block.changes}:
            changed[kind]["blocks"] += 1
        for change in block.changes:
            changed[change["kind"]]["operations"].add(change["operation"])
        payload.append(_block_payload(date, block, group))
    day = {
        "date": date.isoformat(),
        "history_complete": _is_complete(events, current),
        "planned_share": _planned_share(groups),
        "groups": groups,
        "changes": {
            kind: {"operations": len(count["operations"]), "blocks": count["blocks"]}
            for kind, count in changed.items()
        },
        "change_operations": len(set().union(*(c["operations"] for c in changed.values()))),
    }
    return day, payload


# --- The report ---------------------------------------------------------------


def _total(days: list[dict]) -> dict:
    def add_up(section: str) -> dict:
        return {
            name: {key: sum(day[section][name][key] for day in days) for key in counts}
            for name, counts in days[0][section].items()
        }

    groups = add_up("groups")
    return {
        "history_complete": all(day["history_complete"] for day in days),
        "planned_share": _planned_share(groups),
        "groups": groups,
        "changes": add_up("changes"),
        "change_operations": sum(day["change_operations"] for day in days),
    }


def _history_start(user) -> str | None:
    """The local date of the first recorded event: older blocks are ``unknown``."""
    events = TimeBlockEvent.objects.filter(schedule__user=user).order_by("id")
    first = events.values_list("at", "time_zone").first()
    return _local(*first)[:10] if first else None


def build_report(user, first: datetime.date, last: datetime.date) -> dict:
    """The report for ``first``..``last``; the blocks are listed for one day only.

    One read snapshot holds the settings, blocks and events, so a write cannot
    fall between them. Never creates rows and never reserves the SQLite writer.
    """
    with transaction.atomic():
        rules = (
            UserScheduleSettings.objects.filter(user=user).first() or UserScheduleSettings()
        )
        schedules = {
            schedule.date: schedule
            for schedule in Schedule.objects.filter(
                user=user, date__range=(first, last)
            ).prefetch_related("time_blocks")
        }
        events = defaultdict(list)
        for event in TimeBlockEvent.objects.filter(schedule__in=schedules.values()).order_by("id"):
            events[event.schedule_id].append(event)
        history_start = _history_start(user)

    lead_minutes, morning = rules.planning_lead_minutes, rules.planning_morning_time
    days = []
    for offset in range((last - first).days + 1):
        date = first + datetime.timedelta(days=offset)
        schedule = schedules.get(date)
        current = (
            {block.pk: block_values(block) for block in schedule.time_blocks.all()}
            if schedule
            else {}
        )
        history = events[schedule.pk] if schedule else []
        day, blocks = _day_report(date, history, current, lead_minutes, morning)
        days.append(day)
    report = {
        "from": first.isoformat(),
        "to": last.isoformat(),
        "settings": {
            "planning_lead_minutes": lead_minutes,
            "planning_morning_time": morning.strftime("%H:%M"),
        },
        "history_start": history_start,
        "total": _total(days),
        "days": days,
    }
    if first == last:
        report["blocks"] = blocks
    return report


# --- Markdown -----------------------------------------------------------------


def _label(name: str) -> str:
    return "AI draft" if name == "ai_draft" else name.replace("_", " ")


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _groups_line(groups: dict) -> str:
    parts = []
    for name, count in groups.items():
        if not count["blocks"]:
            continue
        details = [f"{count['completed']} done"]
        if count["deleted"]:
            details.append(f"{count['deleted']} deleted")
        parts.append(f"{_label(name)} {count['blocks']} ({', '.join(details)})")
    return " · ".join(parts) or "none"


def _changes_line(summary: dict) -> str:
    parts = [
        f"{_label(kind)} {_count(count['blocks'], 'block')} "
        f"in {_count(count['operations'], 'operation')}"
        for kind, count in summary["changes"].items()
        if count["blocks"]
    ]
    return " · ".join(parts) or "none"


def _share(summary: dict) -> str:
    share = summary["planned_share"]
    return "n/a" if share is None else f"{share}%"


def _duration(minutes: int) -> str:
    hours, rest = divmod(abs(minutes), 60)
    days, hours = divmod(hours, 24)
    parts = [f"{value}{unit}" for value, unit in ((days, "d"), (hours, "h"), (rest, "m")) if value]
    text = " ".join(parts) or "0m"
    return f"{text} {'after' if minutes < 0 else 'before'} the start"


def _moment(at: str) -> str:
    return at[:16].replace("T", " ")


def _block_lines(block: dict) -> list[str]:
    box = "[x]" if block["is_completed"] else "[ ]"
    # One line per block, whatever the title holds.
    title = " ".join(block["title"].split())
    line = f"- {box} {block['start_time']}-{block['end_time']} {title} · {_label(block['group'])}"
    if block["created_at"]:
        line += (
            f" · created {_moment(block['created_at'])}, {_duration(block['lead_minutes'])}"
            f" ({_label(block['source'])})"
        )
        if block["planned_start"] != block["start_time"]:
            line += f", first planned for {block['planned_start']}"
    if block["deleted"]:
        line += " · deleted"
    lines = [line]
    for change in block["changes"]:
        times = change["from"] if change["to"] is None else f"{change['from']} → {change['to']}"
        lines.append(
            f"  - {_label(change['kind'])} {_moment(change['at'])}: {times}"
            f" ({_label(change['source'])})"
        )
    return lines


def format_report(report: dict) -> str:
    total, rules = report["total"], report["settings"]
    one_day = report["from"] == report["to"]
    period = report["to"] if one_day else f"{report['from']} to {report['to']}"
    summary = [
        f"planned ahead: {_share(total)}",
        f"blocks: {_groups_line(total['groups'])}",
        f"changes: {_changes_line(total)}",
        (
            f"ahead means {rules['planning_lead_minutes']} min or more before the start, "
            f"or before {rules['planning_morning_time']} on that day"
        ),
    ]
    if not total["history_complete"]:
        summary.append("history is incomplete: some changes were not recorded")
    sections = [f"## day-forge planning · {period}", "\n".join(summary)]
    if one_day:
        lines = [line for block in report["blocks"] for line in _block_lines(block)]
    else:
        lines = [
            f"- {day['date']}: planned ahead {_share(day)} · {_groups_line(day['groups'])}"
            f" · {_count(day['change_operations'], 'change')}"
            + ("" if day["history_complete"] else " · incomplete history")
            for day in report["days"]
            if any(count["blocks"] for count in day["groups"].values())
        ]
    if lines:
        sections.append("\n".join(lines))
    return "\n\n".join(sections)
