"""Block change history and stable identity through Undo (feature 0140)."""

import datetime
import json
import uuid

import pytest
from ai.service import AIChatResult
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import IntegrityError, OperationalError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone
from schedules import history, mutations
from schedules.categories import delete_category, ordered_categories
from schedules.models import (
    BlockTaskLink,
    Schedule,
    TimeBlock,
    TimeBlockEvent,
    UserScheduleSettings,
)
from schedules.mutations import execute_schedule_maintenance, execute_schedule_mutation
from schedules.task_links import link_block

pytestmark = pytest.mark.django_db

DAY = "2027-01-15"
LONG_AGO = datetime.datetime(2027, 1, 14, 18, 30, 5, 123456, tzinfo=datetime.UTC)
Source = TimeBlockEvent.Source


def call(client, method, url, **body):
    return getattr(client, method)(url, json.dumps(body), content_type="application/json")


def add(client, revision, title, hour, *, url="blocks/", day=DAY):
    response = call(
        client,
        "post",
        f"/api/schedules/{day}/{url}",
        expected_revision=revision,
        title=title,
        category="personal",
        start_time=f"{hour:02d}:00",
        end_time=f"{hour:02d}:30",
    )
    assert response.status_code == 201, response.content
    return response.json()


def patch(client, block_id, revision, **fields):
    response = call(
        client, "patch", f"/api/blocks/{block_id}/", expected_revision=revision, **fields
    )
    assert response.status_code == 200, response.content
    return response.json()


def delete(client, block_id, revision):
    response = call(client, "delete", f"/api/blocks/{block_id}/", expected_revision=revision)
    assert response.status_code == 200, response.content
    return response.json()


def restore(client, revision, blocks, day=DAY):
    response = call(
        client,
        "post",
        f"/api/schedules/{day}/blocks/restore/",
        expected_revision=revision,
        blocks=blocks,
    )
    assert response.status_code == 200, response.content
    return response.json()


def rows():
    return list(
        TimeBlockEvent.objects.order_by("id").values_list("revision", "block_id", "kind", "source")
    )


def replay():
    """The day's blocks as the events describe them."""
    blocks = {}
    for event in TimeBlockEvent.objects.order_by("id"):
        if event.kind == TimeBlockEvent.Kind.DELETED:
            stored = {k: v for k, v in event.before.items() if k != "created_at"}
            assert blocks.pop(event.block_id) == stored
        elif event.kind == TimeBlockEvent.Kind.CREATED:
            assert event.block_id not in blocks
            blocks[event.block_id] = event.after
        else:
            current = blocks[event.block_id]
            assert {field: current[field] for field in event.before} == event.before
            blocks[event.block_id] = {**current, **event.after}
    return blocks


def current():
    return {block.pk: history.block_values(block) for block in TimeBlock.objects.all()}


@pytest.fixture
def day(user):
    ordered_categories(user)
    UserScheduleSettings.objects.create(user=user, time_zone="Asia/Almaty")
    return Schedule.objects.create(user=user, date=DAY, status=Schedule.Status.ACTIVE)


@pytest.fixture
def two(auth_client, day):
    """Two blocks with a creation time that a rewrite would visibly change."""
    first = add(auth_client, 0, "First", 9)
    second = add(auth_client, 1, "Second", 11)
    TimeBlock.objects.update(created_at=LONG_AGO)
    return first["id"], second["id"], second


# --- What is recorded ---------------------------------------------------------


def test_create_update_delete_are_recorded(auth_client, day):
    before = timezone.now()
    block_id = add(auth_client, 0, "Focus", 9)["id"]
    patch(auth_client, block_id, 1, start_time="09:15", is_completed=True)
    created_at = TimeBlock.objects.get().created_at
    delete(auth_client, block_id, 2)

    created, updated, deleted = TimeBlockEvent.objects.order_by("id")
    values = {
        "title": "Focus",
        "start_time": "09:00:00",
        "end_time": "09:30:00",
        "category": "personal",
        "is_completed": False,
        "origin": "manual",
    }
    assert (created.kind, created.before, created.after) == ("created", None, values)
    assert updated.before == {"start_time": "09:00:00", "is_completed": False}
    assert updated.after == {"start_time": "09:15:00", "is_completed": True}
    assert deleted.after is None
    assert deleted.before == {
        **values,
        "start_time": "09:15:00",
        "is_completed": True,
        "created_at": created_at.isoformat(),
    }
    for revision, event in enumerate((created, updated, deleted), start=1):
        assert (event.schedule_id, event.block_id, event.revision) == (day.pk, block_id, revision)
        assert (event.source, event.time_zone) == (Source.MANUAL, "Asia/Almaty")
        assert before <= event.at <= timezone.now()


def test_a_day_without_settings_records_utc_and_creates_no_settings(user, day):
    UserScheduleSettings.objects.all().delete()
    execute_schedule_mutation(
        user.pk,
        day.pk,
        0,
        lambda ctx: TimeBlock.objects.create(
            schedule=ctx.schedule, title="A", start_time="09:00", end_time="10:00"
        )
        and None,
        source=Source.MANUAL,
    )
    assert TimeBlockEvent.objects.get().time_zone == "UTC"
    assert not UserScheduleSettings.objects.exists()


def test_import_is_recorded_as_calendar(auth_client, day):
    add(auth_client, 0, "Meeting", 9, url="blocks/from-event/")
    event = TimeBlockEvent.objects.get()
    assert (event.source, event.after["origin"]) == (Source.CALENDAR, "calendar")


def test_one_reorder_shares_a_revision_and_skips_order_only_changes(auth_client, two):
    first, second, _ = two
    TimeBlockEvent.objects.all().delete()
    response = call(
        auth_client,
        "post",
        "/api/blocks/reorder/",
        expected_revision=2,
        updates=[
            {"id": first, "start_time": "10:00", "end_time": "10:30", "sort_order": 0},
            {"id": second, "start_time": "11:30", "end_time": "12:00", "sort_order": 1},
        ],
    )
    assert response.json()["revision"] == 3
    assert rows() == [(3, first, "updated", "manual"), (3, second, "updated", "manual")]
    assert "sort_order" not in TimeBlockEvent.objects.first().after

    response = call(
        auth_client,
        "post",
        "/api/blocks/reorder/",
        expected_revision=3,
        updates=[{"id": first, "start_time": "10:00", "end_time": "10:30", "sort_order": 5}],
    )
    assert response.json()["revision"] == 4
    assert TimeBlockEvent.objects.count() == 2


def test_nothing_is_recorded_without_an_accepted_change(auth_client, two):
    first, _, page = two
    TimeBlockEvent.objects.all().delete()
    patch(auth_client, first, 2, title="First")
    restore(auth_client, 2, page["blocks"])
    stale = call(auth_client, "patch", f"/api/blocks/{first}/", expected_revision=0, title="X")
    overlap = call(
        auth_client, "patch", f"/api/blocks/{first}/", expected_revision=2, end_time="11:15"
    )
    assert (stale.status_code, overlap.status_code) == (409, 400)
    assert not TimeBlockEvent.objects.exists()


def test_deleting_a_category_records_the_remap_and_rolls_back_with_it(
    auth_client, user, two, monkeypatch
):
    first, second, _ = two
    TimeBlockEvent.objects.all().delete()
    category = next(c for c in ordered_categories(user) if c.slug == "personal")

    def broken(*args, **kwargs):
        raise RuntimeError("later step failed")

    with monkeypatch.context() as patched:
        patched.setattr("schedules.categories.Template.objects.select_for_update", broken)
        with pytest.raises(RuntimeError):
            delete_category(user, category)
    assert not TimeBlockEvent.objects.exists()

    delete_category(user, category)
    assert rows() == [
        (3, first, "updated", "category_delete"),
        (3, second, "updated", "category_delete"),
    ]
    assert TimeBlockEvent.objects.first().after == {"category": "other"}


def test_a_status_only_writer_cannot_change_blocks(user, day):
    result = execute_schedule_mutation(
        user.pk, day.pk, 0, lambda ctx: ctx.schedule.mark_reviewed_if_active() and None, source=None
    )
    assert result.changed and not TimeBlockEvent.objects.exists()

    def write(ctx):
        TimeBlock.objects.create(
            schedule=ctx.schedule, title="A", start_time="09:00", end_time="10:00"
        )

    with pytest.raises(ValueError, match="Unknown source"):
        execute_schedule_maintenance(user.pk, day.pk, lambda ctx: None, source="manaul")
    with pytest.raises(ValueError, match="name its source"):
        execute_schedule_maintenance(user.pk, day.pk, write, source=None)
    assert not TimeBlock.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_a_busy_retry_leaves_one_set_of_events(auth_client, day, monkeypatch):
    original = mutations.record_events
    calls = []

    def busy_once(*args, **kwargs):
        original(*args, **kwargs)
        calls.append(1)
        if len(calls) == 1:
            raise OperationalError("database is locked")

    monkeypatch.setattr(mutations, "record_events", busy_once)
    block_id = add(auth_client, 0, "Focus", 9)["id"]
    assert len(calls) == 2
    assert rows() == [(1, block_id, "created", "manual")]


def test_replay_gives_the_current_blocks(auth_client, user, day):
    a = add(auth_client, 0, "A", 9)
    add(auth_client, 1, "Import", 11, url="blocks/from-event/")
    c = add(auth_client, 2, "C", 13)
    reordered = call(
        auth_client,
        "post",
        "/api/blocks/reorder/",
        expected_revision=3,
        updates=[
            {"id": a["id"], "start_time": "13:00", "end_time": "13:30", "sort_order": 0},
            {"id": c["id"], "start_time": "09:00", "end_time": "09:30", "sort_order": 0},
        ],
    ).json()
    c = restore(auth_client, reordered["revision"], c["blocks"])
    c["id"] = next(block["id"] for block in c["blocks"] if block["title"] == "C")
    moved = patch(auth_client, a["id"], 5, start_time="09:10", title="A2")
    removed = delete(auth_client, c["id"], 6)
    undone = restore(auth_client, removed["revision"], moved["blocks"])
    undone = restore(auth_client, undone["revision"], c["blocks"])
    # A restore that names no proof is a new block with an unknown origin.
    restore(
        auth_client,
        undone["revision"],
        [{"title": "Raw", "start_time": "07:00", "end_time": "08:00"}],
    )
    assert replay() == current()
    delete_category(user, next(x for x in ordered_categories(user) if x.slug == "personal"))
    assert replay() == current()


def test_replay_covers_a_chat_turn_that_adds_updates_and_deletes(auth_client, two, monkeypatch):
    first, second, _ = two

    async def provider(*args):
        return AIChatResult(
            raw_response_text="{}",
            parsed_actions=[
                {"type": "add", "title": "Walk", "category": "personal",
                 "start_time": "14:00", "end_time": "14:30"},
                {"type": "update", "task_id": first, "changes": {"category": "work"}},
                {"type": "remove", "task_id": second},
            ],
            explanation="Done.",
            ask=None,
        )

    monkeypatch.setattr("ai.views.run_chat", provider)
    text = "Add Walk at 14:00 for 30 minutes, set First to work and delete Second"
    response = call(
        auth_client,
        "post",
        f"/api/ai/schedules/{DAY}/chat/",
        request_id=str(uuid.uuid4()),
        expected_revision=2,
        messages=[{"role": "user", "content": text}],
    )
    assert response.status_code == 200, response.content
    added = TimeBlock.objects.get(title="Walk").pk
    assert rows()[2:] == [
        (3, first, "updated", "ai_chat"),
        (3, second, "deleted", "ai_chat"),
        (3, added, "created", "ai_chat"),
    ]
    assert replay() == current()


# --- Undo keeps identity ------------------------------------------------------


def identity():
    return dict(TimeBlock.objects.values_list("pk", "created_at"))


def test_undo_keeps_ids_and_creation_times(auth_client, two):
    first, second, page = two
    before = identity()
    moved = patch(auth_client, first, 2, start_time="09:10")
    undone = restore(auth_client, moved["revision"], page["blocks"])
    assert identity() == before
    assert undone["blocks"] == page["blocks"]
    # The untouched block has no event of its own.
    assert rows()[2:] == [(3, first, "updated", "manual"), (4, first, "updated", "undo")]


def test_undo_of_a_delete_brings_the_same_block_back(auth_client, two):
    first, _, page = two
    before = identity()
    deleted = delete(auth_client, first, 2)
    restore(auth_client, deleted["revision"], page["blocks"])
    assert identity() == before
    assert rows()[2:] == [(3, first, "deleted", "manual"), (4, first, "created", "undo")]


def test_undo_of_an_add_removes_only_that_block(auth_client, two):
    _, _, page = two
    before = identity()
    added = add(auth_client, 2, "Third", 14)
    restore(auth_client, added["revision"], page["blocks"])
    assert identity() == before
    assert rows()[2:] == [
        (3, added["id"], "created", "manual"),
        (4, added["id"], "deleted", "undo"),
    ]


def test_a_chain_of_undos_keeps_identity(auth_client, two):
    first, second, page = two
    before = identity()
    moved = patch(auth_client, first, 2, start_time="09:10")
    one = delete(auth_client, first, moved["revision"])
    other = delete(auth_client, second, one["revision"])
    undone = restore(auth_client, other["revision"], one["blocks"])
    undone = restore(auth_client, undone["revision"], moved["blocks"])
    undone = restore(auth_client, undone["revision"], page["blocks"])
    assert undone["blocks"] == page["blocks"]
    assert identity() == before


def test_a_block_deleted_twice_keeps_its_creation_time(auth_client, two):
    first, _, page = two
    before = identity()
    revision = 2
    for _ in range(2):
        revision = delete(auth_client, first, revision)["revision"]
        revision = restore(auth_client, revision, page["blocks"])["revision"]
    assert identity() == before


def test_swapped_times_are_restored_to_the_right_blocks(auth_client, two):
    first, second, page = two
    before = identity()
    response = call(
        auth_client,
        "post",
        "/api/blocks/reorder/",
        expected_revision=2,
        updates=[
            {"id": first, "start_time": "11:00", "end_time": "11:30", "sort_order": 0},
            {"id": second, "start_time": "09:00", "end_time": "09:30", "sort_order": 0},
        ],
    )
    undone = restore(auth_client, response.json()["revision"], page["blocks"])
    assert undone["blocks"] == page["blocks"]
    assert identity() == before


def test_undo_of_swapping_two_look_alike_blocks(auth_client, day):
    """Equal values are not enough: the blocks have traded places."""
    first = add(auth_client, 0, "Momentum", 9)
    page = add(auth_client, 1, "Momentum", 11)
    second = page["id"]
    link_block(day, TimeBlock.objects.get(pk=first["id"]), "todoist", "item-1")
    page = auth_client.get(f"/schedule/{DAY}/", headers={"X-Inertia": "true"}).json()["props"]
    TimeBlock.objects.filter(pk=first["id"]).update(created_at=LONG_AGO)
    before = identity()
    swapped = call(
        auth_client,
        "post",
        "/api/blocks/reorder/",
        expected_revision=2,
        updates=[
            {"id": first["id"], "start_time": "11:00", "end_time": "11:30", "sort_order": 0},
            {"id": second, "start_time": "09:00", "end_time": "09:30", "sort_order": 0},
        ],
    ).json()
    undone = restore(auth_client, swapped["revision"], page["blocks"])
    assert undone["revision"] == swapped["revision"] + 1
    assert undone["blocks"] == page["blocks"]
    assert undone["task_links"] == page["task_links"]
    assert identity() == before
    assert replay() == current()


@pytest.mark.parametrize("times", [("09:00", "09:30"), ("10:00", "10:30")])
def test_undo_restores_the_sort_order(auth_client, two, times):
    first, _, page = two
    moved = call(
        auth_client,
        "post",
        "/api/blocks/reorder/",
        expected_revision=2,
        updates=[{"id": first, "start_time": times[0], "end_time": times[1], "sort_order": 7}],
    ).json()
    assert TimeBlock.objects.get(pk=first).sort_order == 7
    undone = restore(auth_client, moved["revision"], page["blocks"])
    assert undone["revision"] == moved["revision"] + 1
    assert TimeBlock.objects.get(pk=first).sort_order == 0


def test_a_mixed_restore_keeps_returns_and_adds(auth_client, two):
    first, second, page = two
    before = identity()
    deleted = delete(auth_client, first, 2)
    raw = {"title": "Raw", "start_time": "07:00", "end_time": "08:00"}
    undone = restore(auth_client, deleted["revision"], [*page["blocks"], raw])
    added = next(block["id"] for block in undone["blocks"] if block["title"] == "Raw")
    assert added not in before
    assert {pk: at for pk, at in identity().items() if pk != added} == before
    assert (4, added, "created", "undo") in rows()
    assert replay() == current()


def test_the_creation_time_comes_from_the_latest_deletion_of_this_day(auth_client, user, two):
    """An ID can have had other owners before SQLite reset its counter."""
    first, _, page = two
    other = Schedule.objects.create(user=user, date="2027-01-16")
    old = history.block_values(TimeBlock.objects.get(pk=first))
    old["created_at"] = "2020-01-01T00:00:00+00:00"
    common = {"block_id": first, "kind": "deleted", "source": "manual", "before": old}
    common |= {"at": timezone.now(), "time_zone": "UTC"}
    TimeBlockEvent.objects.create(schedule_id=page["schedule"]["id"], revision=0, **common)
    deleted = delete(auth_client, first, 2)
    TimeBlockEvent.objects.create(schedule=other, revision=9, **common)
    restore(auth_client, deleted["revision"], page["blocks"])
    assert TimeBlock.objects.get(pk=first).created_at == LONG_AGO


def test_a_block_without_a_deleted_event_gets_the_current_time(auth_client, two):
    """An older image deletes blocks without recording it."""
    first, _, page = two
    started = timezone.now()
    TimeBlock.objects.filter(pk=first).delete()
    restore(auth_client, 2, page["blocks"])
    assert TimeBlock.objects.get(pk=first).created_at >= started


def test_a_taken_id_never_overwrites_another_day(auth_client, user, two):
    first, _, page = two
    deleted = delete(auth_client, first, 2)
    other = Schedule.objects.create(user=user, date="2027-01-16")
    TimeBlock.objects.create(
        pk=first,
        schedule=other,
        title="Other day",
        start_time=datetime.time(9, 0),
        end_time=datetime.time(10, 0),
    )
    undone = restore(auth_client, deleted["revision"], page["blocks"])
    assert [block["title"] for block in undone["blocks"]] == ["First", "Second"]
    assert undone["blocks"][0]["id"] != first
    assert TimeBlock.objects.get(title="First").created_at == LONG_AGO
    kept = TimeBlock.objects.get(pk=first)
    assert (kept.schedule_id, kept.title) == (other.pk, "Other day")


def test_a_restore_without_proof_is_a_new_block(auth_client, two):
    first, second, page = two
    plain = [
        {k: v for k, v in block.items() if k != "restore_proof"} for block in page["blocks"]
    ]
    undone = restore(auth_client, 2, plain)
    assert not {first, second} & {block["id"] for block in undone["blocks"]}
    assert set(TimeBlock.objects.values_list("origin", flat=True)) == {"unknown"}


def test_a_restore_without_proof_that_equals_the_day_changes_nothing(auth_client, two):
    """No proof means origin ``unknown``, so only such a day can be equal."""
    _, _, page = two
    TimeBlock.objects.update(origin="unknown")
    before = identity()
    events = rows()
    plain = [
        {k: v for k, v in block.items() if k != "restore_proof"} for block in page["blocks"]
    ]
    assert restore(auth_client, 2, plain)["revision"] == 2
    assert identity() == before
    assert rows() == events


def test_an_automatic_id_does_not_take_one_the_restore_brings_back(auth_client, user, day, two):
    first, second, _ = two
    link_block(day, TimeBlock.objects.get(pk=first), "todoist", "item-1")
    link_block(day, TimeBlock.objects.get(pk=second), "todoist", "item-2")
    page = auth_client.get(f"/schedule/{DAY}/", headers={"X-Inertia": "true"}).json()["props"]
    revision = delete(auth_client, first, 2)["revision"]
    revision = delete(auth_client, second, revision)["revision"]
    # After a reset, another day got the first ID and the second is next in line.
    TimeBlock.objects.create(
        pk=first,
        schedule=Schedule.objects.create(user=user, date="2027-01-16"),
        title="Other day",
        start_time=datetime.time(9, 0),
        end_time=datetime.time(10, 0),
    )
    set_id_counter(first)
    undone = restore(auth_client, revision, page["blocks"])
    ids = {block["title"]: block["id"] for block in undone["blocks"]}
    assert ids["Second"] == second
    assert ids["First"] not in (first, second)
    links = dict(BlockTaskLink.objects.values_list("external_id", "block_id"))
    assert links == {"item-1": ids["First"], "item-2": second}


def test_undo_updates_the_origin_of_a_kept_block(auth_client, two):
    """The proof decides the origin, also when the row stays."""
    first, _, page = two
    TimeBlock.objects.filter(pk=first).update(origin="unknown", title="Changed")
    restore(auth_client, 2, page["blocks"])
    assert TimeBlock.objects.get(pk=first).origin == "manual"


def test_undo_keeps_the_task_link_and_its_sync_state(auth_client, day, two):
    first, _, _ = two
    link_block(day, TimeBlock.objects.get(pk=first), "todoist", "item-1")
    renamed = patch(auth_client, first, 2, title="Linked")
    moved = patch(auth_client, first, renamed["revision"], start_time="09:10")
    undone = restore(auth_client, moved["revision"], renamed["blocks"])
    assert undone["task_links"] == renamed["task_links"]
    assert BlockTaskLink.objects.get().block_id == first


# --- Block IDs are never reused -----------------------------------------------


def id_counter():
    with connection.cursor() as cursor:
        cursor.execute("SELECT seq FROM sqlite_sequence WHERE name = 'schedules_timeblock'")
        return [seq for (seq,) in cursor.fetchall()]


def set_id_counter(value):
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sqlite_sequence SET seq = %s WHERE name = 'schedules_timeblock'", [value]
        )


def rebuild_block_table():
    """What a Django migration that alters ``TimeBlock`` does on SQLite."""
    with connection.schema_editor() as editor:
        editor._remake_table(TimeBlock)


def migrate():
    call_command("migrate", verbosity=0, interactive=False)


@pytest.mark.django_db(transaction=True)
def test_migrate_keeps_the_id_counter_above_the_history(auth_client, two):
    first, second, _ = two
    revision = delete(auth_client, second, 2)["revision"]
    rebuild_block_table()
    assert id_counter() == [first]
    migrate()
    assert id_counter() == [second]
    migrate()
    assert id_counter() == [second]
    assert add(auth_client, revision, "Third", 14)["id"] > second

    set_id_counter(second + 100)
    migrate()
    assert id_counter() == [second + 100]


@pytest.mark.django_db(transaction=True)
def test_migrate_restores_a_missing_id_counter(auth_client, two):
    _, second, _ = two
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM sqlite_sequence WHERE name = 'schedules_timeblock'")
    migrate()
    assert id_counter() == [second]


@pytest.mark.django_db(transaction=True)
def test_undo_after_a_rebuild_does_not_take_a_look_alike_for_the_original(auth_client, two):
    _, second, page = two
    revision = delete(auth_client, second, 2)["revision"]
    rebuild_block_table()
    migrate()
    look_alike = add(auth_client, revision, "Second", 15)
    restore(auth_client, look_alike["revision"], page["blocks"])
    assert TimeBlock.objects.get(title="Second").created_at == LONG_AGO
    assert rows()[-2:] == [
        (5, second, "created", "undo"),
        (5, look_alike["id"], "deleted", "undo"),
    ]


# --- Schema -------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_an_older_image_cannot_leave_events_of_a_deleted_account(auth_client, user, day):
    add(auth_client, 0, "Private title", 9)
    # The previous image does not collect the events it does not know.
    with pytest.raises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM schedules_timeblock")
        cursor.execute("DELETE FROM schedules_schedule")
    assert Schedule.objects.exists() and TimeBlock.objects.exists()

    get_user_model().objects.get(pk=user.pk).delete()
    assert not TimeBlockEvent.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_0015_keeps_existing_blocks_and_older_models_can_still_insert(user):
    old_target = [("schedules", "0014_block_task_link_sync")]
    executor = MigrationExecutor(connection)
    executor.migrate(old_target)
    try:
        old_apps = executor.loader.project_state(old_target).apps
        OldBlock = old_apps.get_model("schedules", "TimeBlock")
        schedule = old_apps.get_model("schedules", "Schedule").objects.create(
            user_id=user.pk, date=datetime.date(2027, 1, 15), revision=3
        )

        def insert(title, hour):
            return OldBlock.objects.create(
                schedule_id=schedule.pk,
                title=title,
                start_time=datetime.time(hour, 0),
                end_time=datetime.time(hour, 30),
            ).pk

        existing = insert("Existing", 9)
        before = OldBlock.objects.filter(pk=existing).values().get()

        executor = MigrationExecutor(connection)
        executor.migrate([("schedules", "0015_time_block_event")])
        assert OldBlock.objects.filter(pk=existing).values().get() == before
        # During a deploy the previous image still writes to the new schema.
        assert insert("From the old image", 11) > existing
        assert not TimeBlockEvent.objects.exists()
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
