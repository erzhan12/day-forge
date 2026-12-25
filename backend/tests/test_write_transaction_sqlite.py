"""SQLite write transactions outside the schedule executor take the writer at BEGIN.

A deferred ``BEGIN`` lets another connection commit between this transaction's
first read and its first write; the upgrade then fails with "database is
locked" at once, whatever the busy timeout. Issue #223.
"""

import datetime
import secrets
from unittest.mock import patch

import pytest
from calendar_sync.models import TravelRule
from common.db import write_transaction
from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.db import connection, transaction
from django.test import Client
from django.utils import timezone
from gcal_sync import service as gcal_service
from gcal_sync import views as gcal_views
from gcal_sync.models import GoogleCalendarAccount
from habitica_sync.models import HabiticaAccount
from todoist_sync.models import TodoistAccount
from whoop_sync import service as whoop_service
from whoop_sync import views as whoop_views
from whoop_sync.models import WhoopAccount

from tests.test_schedule_mutations_sqlite import copied_database, run_on_copy  # noqa: F401
from tests.whoop_helpers import WHOOP_SETTINGS

FERNET_KEY = Fernet.generate_key().decode()


def test_deferred_atomic_fails_but_write_transaction_keeps_the_writer(copied_database):  # noqa: F811
    run_on_copy(copied_database, """
import sqlite3
from django.contrib.auth.models import User
from django.db import OperationalError, connection, transaction
from common.db import write_transaction
user = User.objects.create_user(username='writer')
other = sqlite3.connect(sys.argv[1], timeout=0.1, isolation_level=None)
competing = "UPDATE auth_user SET first_name = 'other' WHERE id = ?"

# The failure this helper exists for: read, independent commit, write.
try:
    with transaction.atomic():
        User.objects.get(pk=user.pk)
        other.execute(competing, (user.pk,))
        User.objects.filter(pk=user.pk).update(last_name='deferred')
except OperationalError as exc:
    assert 'locked' in str(exc).lower(), exc
else:
    raise AssertionError('A deferred BEGIN should lose its stale snapshot')

with write_transaction():
    User.objects.get(pk=user.pk)
    try:
        other.execute(competing, (user.pk,))
    except sqlite3.OperationalError as exc:
        assert 'locked' in str(exc).lower(), exc
    else:
        raise AssertionError('An independent writer committed inside write_transaction')
    User.objects.filter(pk=user.pk).update(last_name='immediate')
assert connection.transaction_mode is None, connection.transaction_mode

# The writer is free again once the transaction ends.
other.execute("UPDATE auth_user SET first_name = 'after' WHERE id = ?", (user.pk,))
other.close()
user.refresh_from_db()
assert (user.first_name, user.last_name) == ('after', 'immediate')
""")


def test_todoist_connect_survives_an_independent_commit_mid_transaction(copied_database):  # noqa: F811
    run_on_copy(copied_database, f"""
import sqlite3
from unittest.mock import patch
from django.contrib.auth.models import User
from django.test import Client
from todoist_sync.models import TodoistAccount
settings.TODOIST_ENCRYPTION_KEY = {FERNET_KEY!r}
user = User.objects.create_user(username='todoist-race')
# Reconnect: get_or_create only reads, so the first write is the later save().
existing = TodoistAccount(user=user)
existing.set_token('old-token')
existing.save()
client = Client()
client.force_login(user)
other = sqlite3.connect(sys.argv[1], timeout=0.1, isolation_level=None)
outcomes = []
original = TodoistAccount.set_token
def set_token_then_compete(self, token):
    original(self, token)
    try:
        other.execute("UPDATE auth_user SET first_name = 'other' WHERE id = ?", (user.pk,))
        outcomes.append('committed')
    except sqlite3.OperationalError as exc:
        outcomes.append(str(exc))
with patch('todoist_sync.service.verify_credentials', return_value=None), \\
        patch.object(TodoistAccount, 'set_token', set_token_then_compete):
    response = client.post(
        '/api/todoist/account/', data={{'token': 'secret-abc'}},
        content_type='application/json',
    )
other.close()
assert response.status_code == 200, response.content
assert outcomes == ['database is locked'], outcomes
assert TodoistAccount.objects.get(user=user).get_token() == 'secret-abc'
""")


def test_write_transaction_nests_as_a_savepoint(transactional_db):
    seen = []

    def capture(execute, sql, params, many, context):
        seen.append(sql)
        return execute(sql, params, many, context)

    with connection.execute_wrapper(capture), transaction.atomic():
        with write_transaction():
            User.objects.create_user(username="nested")
    begins = [sql for sql in seen if sql.startswith("BEGIN")]
    assert begins == ["BEGIN"]
    assert any(sql.startswith("SAVEPOINT") for sql in seen)
    assert User.objects.filter(username="nested").exists()


def test_write_transaction_restores_mode_when_begin_fails(transactional_db):
    connection.ensure_connection()
    configured = connection.transaction_mode

    def refuse_begin(execute, sql, params, many, context):
        if sql.startswith("BEGIN"):
            raise RuntimeError("begin refused")
        return execute(sql, params, many, context)

    with connection.execute_wrapper(refuse_begin), pytest.raises(RuntimeError):
        with write_transaction():
            raise AssertionError("body must not run")
    assert connection.transaction_mode == configured


def test_write_transaction_restores_mode_when_the_body_fails(transactional_db):
    connection.ensure_connection()
    configured = connection.transaction_mode

    with pytest.raises(RuntimeError, match="body failed"):
        with write_transaction():
            # Restored right after BEGIN, not only when the block exits.
            assert connection.transaction_mode == configured
            User.objects.create_user(username="rolled-back")
            raise RuntimeError("body failed")
    assert connection.transaction_mode == configured
    assert not User.objects.filter(username="rolled-back").exists()


def test_sqlite_busy_timeout_stays_short(settings):
    # A longer wait holds the request and its thread longer, and the WHOOP
    # refresh lock is sized from it. Checked on settings: sqlite3's own default is also 5 seconds,
    # so the connection would not show a deleted option.
    assert settings.DATABASES["default"]["OPTIONS"]["timeout"] == 5


# ---- Read-then-write sites outside the executor -----------------------------


@pytest.fixture
def begins(transactional_db):
    if connection.vendor != "sqlite":
        pytest.skip("SQLite transaction mode")
    statements = []

    def capture(execute, sql, params, many, context):
        if sql.startswith("BEGIN"):
            statements.append(sql)
        return execute(sql, params, many, context)

    with connection.execute_wrapper(capture):
        yield statements


@pytest.fixture
def member(transactional_db):
    return User.objects.create_user(username="sqlite-writer")


@pytest.fixture
def member_client(member):
    client = Client()
    client.force_login(member)
    return client


def test_caldav_connect_begins_immediate(settings, member, member_client, begins):
    settings.CALDAV_ENCRYPTION_KEY = FERNET_KEY
    with patch("calendar_sync.service.verify_credentials", return_value=None):
        response = member_client.post(
            "/api/calendar/account/",
            data={"apple_id": "alice@example.com", "password": secrets.token_hex(8)},
            content_type="application/json",
        )
    assert response.status_code == 200
    assert begins == ["BEGIN IMMEDIATE"]


def test_todoist_connect_begins_immediate(settings, member, member_client, begins):
    settings.TODOIST_ENCRYPTION_KEY = FERNET_KEY
    with patch("todoist_sync.service.verify_credentials", return_value=None):
        response = member_client.post(
            "/api/todoist/account/", data={"token": "secret-abc"},
            content_type="application/json",
        )
    assert response.status_code == 200
    assert TodoistAccount.objects.filter(user=member).exists()
    assert begins == ["BEGIN IMMEDIATE"]


def test_habitica_connect_begins_immediate(settings, member, member_client, begins):
    settings.HABITICA_ENCRYPTION_KEY = FERNET_KEY
    settings.HABITICA_CLIENT_ID = "maintainer-user"
    with patch("habitica_sync.service.verify_credentials", return_value=None):
        response = member_client.post(
            "/api/habitica/account/",
            data={"api_user_id": "uid", "api_token": "secret-token"},
            content_type="application/json",
        )
    assert response.status_code == 200
    assert HabiticaAccount.objects.filter(user=member).exists()
    assert begins == ["BEGIN IMMEDIATE"]


def _google_settings(settings):
    settings.GOOGLE_OAUTH_TOKEN_KEY = FERNET_KEY
    settings.GOOGLE_OAUTH_CLIENT_ID = "client-id"
    settings.GOOGLE_OAUTH_CLIENT_SECRET = "client-secret"
    settings.GOOGLE_OAUTH_REDIRECT_URI = "https://app.test/api/calendar/google/callback/"


def test_google_callback_begins_immediate(settings, member, member_client, begins):
    _google_settings(settings)
    session = member_client.session
    session["gcal_oauth_state"] = "st"
    session.save()
    begins.clear()
    info = {
        "google_account_id": "sub-9", "email": "bob@gmail.com", "refresh_token": "r-1",
        "access_token": "a-1", "expiry": timezone.now() + datetime.timedelta(hours=1),
    }
    with patch.object(gcal_views.service, "exchange_code", return_value=info):
        response = member_client.get("/api/calendar/google/callback/?state=st&code=c")
    assert "google=connected" in response["Location"]
    # The account upsert comes first; the later plain BEGIN is the session
    # save, whose first statement is already a write.
    assert begins[0] == "BEGIN IMMEDIATE", begins


def test_google_token_persist_begins_immediate(settings, member, begins):
    _google_settings(settings)
    account = GoogleCalendarAccount(user=member, google_account_id="sub-1", email="a@b.c")
    account.set_refresh_token("refresh-abc")
    account.save()
    begins.clear()
    gcal_service._persist_refreshed_tokens(
        account.pk, "fresh", timezone.now() + datetime.timedelta(hours=1), None
    )
    assert begins == ["BEGIN IMMEDIATE"]


def test_whoop_callback_begins_immediate(settings, member, member_client, begins):
    for name, value in WHOOP_SETTINGS.items():
        setattr(settings, name, value)
    session = member_client.session
    session["whoop_oauth_state"] = "st"
    session.save()
    begins.clear()
    grant = whoop_service.TokenGrant(
        "access", "refresh", timezone.now() + datetime.timedelta(hours=1), "offline"
    )
    with patch.object(whoop_views.service, "exchange_code", return_value=grant):
        response = member_client.get("/api/whoop/callback/?state=st&code=c")
    assert response.status_code == 200
    assert WhoopAccount.objects.filter(user=member).exists()
    # The account upsert comes first; the later plain BEGIN is the session
    # save, whose first statement is already a write.
    assert begins[0] == "BEGIN IMMEDIATE", begins


def test_whoop_token_persist_begins_immediate(settings, member, begins):
    for name, value in WHOOP_SETTINGS.items():
        setattr(settings, name, value)
    account = WhoopAccount(user=member)
    account.set_refresh_token("refresh")
    account.save()
    begins.clear()
    grant = whoop_service.TokenGrant(
        "access", "rotated", timezone.now() + datetime.timedelta(hours=1), "offline"
    )
    whoop_service._persist_grant(account.pk, grant)
    assert begins == ["BEGIN IMMEDIATE"]


def test_travel_rule_swap_begins_immediate(member, member_client, begins):
    first = TravelRule.objects.create(user=member, keyword="gym", order=0)
    second = TravelRule.objects.create(user=member, keyword="office", order=1)
    begins.clear()
    response = member_client.post(
        "/api/calendar/travel-rules/swap/", data={"a": first.pk, "b": second.pk},
        content_type="application/json",
    )
    assert response.status_code == 200, response.content
    first.refresh_from_db()
    assert first.order == 1
    assert begins == ["BEGIN IMMEDIATE"]
