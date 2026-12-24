"""Server-authenticated origin and task link for blocks reconstructed by Undo."""

from typing import NamedTuple

from django.core import signing

from schedules.models import TimeBlock

_SALT = "schedules.timeblock.restore-origin.v1"


class RestoredIdentity(NamedTuple):
    origin: str
    link_id: int | None


def restore_proof(block: TimeBlock, link_id: int | None = None) -> str:
    # Sign only stable identity and title. Changes to time/category/completion
    # must not discard the import classification during Undo. A linked block
    # also signs its BlockTaskLink key, because Undo replays old block IDs.
    payload = [block.schedule_id, block.id, block.title, block.origin]
    if link_id is not None:
        payload.append(link_id)
    return signing.Signer(salt=_SALT).sign_object(payload)


def identity_from_restore_proof(
    proof: str, schedule_id: int, block_id: int, title: str
) -> RestoredIdentity | None:
    """Verified origin and task link, or ``None`` for a proof of another block.

    A proof without a fifth element (an unlinked block, or one signed before
    feature 0130) restores without a link.
    """
    try:
        signed_schedule, signed_block_id, signed_title, origin, *rest = signing.Signer(
            salt=_SALT
        ).unsign_object(proof)
    except (signing.BadSignature, ValueError, TypeError):
        return None
    if (
        signed_schedule != schedule_id
        or block_id != signed_block_id
        or signed_title != title
        or origin not in TimeBlock.Origin.values
        or len(rest) > 1
    ):
        return None
    return RestoredIdentity(origin, rest[0] if rest else None)
