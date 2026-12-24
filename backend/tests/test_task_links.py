"""Links between day blocks and external task items (feature 0130)."""

import datetime
import json

import pytest
from django.core import signing
from schedules.categories import ordered_categories
from schedules.models import BlockTaskLink, Schedule, TimeBlock
from schedules.provenance import restore_proof
from schedules.task_links import link_block

pytestmark = pytest.mark.django_db

DAY = "2027-01-15"
TODO = "todoist"
ITEM = "8bXyz_1"


@pytest.fixture
def day(user):
    ordered_categories(user)
    schedule = Schedule.objects.create(user=user, date=DAY, status=Schedule.Status.ACTIVE)
    block = TimeBlock.objects.create(
        schedule=schedule,
        title="Pay rent",
        category="personal",
        start_time=datetime.time(10, 0),
        end_time=datetime.time(10, 30),
    )
    link_block(schedule, block, TODO, ITEM)
    return schedule, block


def call(client, method, url, **body):
    return getattr(client, method)(url, json.dumps(body), content_type="application/json")


def page(client):
    return client.get(f"/schedule/{DAY}/", headers={"X-Inertia": "true"}).json()["props"]


def restore(client, revision, blocks, day=DAY):
    return call(
        client,
        "post",
        f"/api/schedules/{day}/blocks/restore/",
        expected_revision=revision,
        blocks=blocks,
    )


def linked_title(payload):
    titles = {block["id"]: block["title"] for block in payload["blocks"]}
    return [titles[link["block_id"]] for link in payload["task_links"]]


def test_links_travel_flat_beside_blocks(auth_client, day):
    _, block = day
    wire = [{"block_id": block.pk, "provider": TODO, "external_id": ITEM}]
    wire[0] |= {"sync": "synced", "sync_reason": None}
    props = page(auth_client)
    assert props["task_links"] == wire
    assert not any(isinstance(value, (dict, list)) for value in props["blocks"][0].values())
    response = call(
        auth_client, "patch", f"/api/blocks/{block.pk}/", expected_revision=0, title="Rent"
    )
    assert response.json()["task_links"] == wire
    # The single-block fields of a PATCH carry the same proof as the day list.
    assert response.json()["restore_proof"] == response.json()["blocks"][0]["restore_proof"]


def test_deleting_the_block_clears_the_link_and_undo_brings_it_back(auth_client, day):
    schedule, block = day
    before = page(auth_client)
    deleted = call(auth_client, "delete", f"/api/blocks/{block.pk}/", expected_revision=0)
    assert deleted.json()["task_links"] == []
    assert BlockTaskLink.objects.get().block_id is None
    undone = restore(auth_client, deleted.json()["revision"], before["blocks"])
    assert undone.status_code == 200, undone.content
    assert linked_title(undone.json()) == ["Pay rent"]
    assert undone.json()["blocks"][0]["id"] != block.pk


def test_chained_undo_with_older_ids_keeps_the_link(auth_client, day):
    _, block = day
    first = page(auth_client)
    moved = call(
        auth_client,
        "patch",
        f"/api/blocks/{block.pk}/",
        expected_revision=0,
        start_time="11:00",
        end_time="11:30",
    ).json()
    deleted = call(
        auth_client, "delete", f"/api/blocks/{block.pk}/", expected_revision=moved["revision"]
    ).json()
    one = restore(auth_client, deleted["revision"], moved["blocks"]).json()
    # The next Undo entry still names the block ID from before the first restore.
    two = restore(auth_client, one["revision"], first["blocks"]).json()
    assert linked_title(one) == linked_title(two) == ["Pay rent"]
    assert two["blocks"][0]["start_time"] == "10:00"


def test_undo_of_adding_the_item_again_leaves_no_link(auth_client, day):
    schedule, block = day
    deleted = call(auth_client, "delete", f"/api/blocks/{block.pk}/", expected_revision=0).json()
    again = TimeBlock.objects.create(
        schedule=schedule,
        title="Rent",
        category="personal",
        start_time=datetime.time(12, 0),
        end_time=datetime.time(12, 30),
    )
    link_block(schedule, again, TODO, ITEM)
    assert BlockTaskLink.objects.get().block_id == again.pk
    undone = restore(auth_client, deleted["revision"], deleted["blocks"])
    assert undone.json()["task_links"] == [] and undone.json()["blocks"] == []


def test_restore_attaches_one_item_to_one_block(auth_client, day):
    schedule, block = day
    copy = TimeBlock.objects.create(
        schedule=schedule,
        title="Copy",
        category="personal",
        start_time=datetime.time(12, 0),
        end_time=datetime.time(12, 30),
    )
    blocks = page(auth_client)["blocks"]
    blocks[1]["restore_proof"] = restore_proof(copy, BlockTaskLink.objects.get().pk)
    blocks[0]["start_time"] = "09:45"
    undone = restore(auth_client, 0, blocks)
    assert undone.status_code == 200, undone.content
    assert linked_title(undone.json()) == ["Pay rent"]


def test_restore_ignores_a_link_of_another_day(auth_client, user, day):
    link = BlockTaskLink.objects.get()
    other = Schedule.objects.create(user=user, date="2027-01-16")
    block = TimeBlock.objects.create(
        schedule=other,
        title="Other",
        category="personal",
        start_time=datetime.time(9, 0),
        end_time=datetime.time(9, 30),
    )
    entry = {
        "id": block.pk,
        "title": "Other",
        "start_time": "09:05",
        "end_time": "09:30",
        "restore_proof": restore_proof(block, link.pk),
    }
    undone = restore(auth_client, 0, [entry], day="2027-01-16")
    assert undone.status_code == 200 and undone.json()["task_links"] == []
    link.refresh_from_db()
    assert link.block_id == day[1].pk


def test_old_and_forged_proofs(auth_client, day):
    schedule, block = day
    signer = signing.Signer(salt="schedules.timeblock.restore-origin.v1")
    old = signer.sign_object([schedule.pk, block.pk, block.title, block.origin])
    blocks = page(auth_client)["blocks"]
    forged = [{**blocks[0], "restore_proof": blocks[0]["restore_proof"][:-1] + "x"}]
    assert restore(auth_client, 0, forged).status_code == 400
    extra = signer.sign_object([schedule.pk, block.pk, block.title, block.origin, 1, 2])
    assert restore(auth_client, 0, [{**blocks[0], "restore_proof": extra}]).status_code == 400
    undone = restore(
        auth_client, 0, [{**blocks[0], "start_time": "09:55", "restore_proof": old}]
    )
    assert undone.status_code == 200 and undone.json()["task_links"] == []


def test_a_dangling_block_id_is_no_link(auth_client, day):
    """An older image deletes a block without clearing the link (rollback)."""
    BlockTaskLink.objects.update(block_id=999_999)
    assert page(auth_client)["task_links"] == []


def test_restore_in_any_order_links_the_right_block(auth_client, day):
    schedule, _ = day
    TimeBlock.objects.create(
        schedule=schedule,
        title="Later",
        category="personal",
        start_time=datetime.time(12, 0),
        end_time=datetime.time(12, 30),
    )
    blocks = page(auth_client)["blocks"]
    blocks[1]["end_time"] = "12:45"
    undone = restore(auth_client, 0, blocks[::-1])
    assert undone.status_code == 200, undone.content
    assert linked_title(undone.json()) == ["Pay rent"]
