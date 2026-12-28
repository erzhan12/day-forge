import datetime
import json
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.core.exceptions import ImproperlyConfigured
from django.test import Client
from habitica_sync import service
from habitica_sync.models import HabiticaAccount
from habitica_sync.schemas import NormalizedHabiticaTask
from schedules.window import get_schedule_settings

from tests._connect_rate_limit_contract import ConnectRateLimitContract

FERNET_KEY = Fernet.generate_key().decode()

# Canonical hyphenated UUID with mixed-case hex (accepted by the validator).
VALID_HABITICA_TASK_ID = "Aaaa1111-Bbbb-4Ccc-8Ddd-EeeeEeee9999"


@pytest.fixture(autouse=True)
def _habitica_settings(settings):
    settings.HABITICA_ENCRYPTION_KEY = FERNET_KEY
    settings.HABITICA_CLIENT_ID = "maintainer-user"
    settings.HABITICA_BASE_URL = "https://habitica.test/api/v3"
    settings.HABITICA_REQUEST_TIMEOUT = 5
    settings.HABITICA_CACHE_TTL_SECONDS = 300


@pytest.fixture
def user(db):
    return User.objects.create_user(username="habitica-view-user", password="x")


@pytest.fixture
def auth_client(user):
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def account(user):
    acc = HabiticaAccount(user=user, api_user_id="habitica-id")
    acc.set_token("habitica-token")
    acc.last_verified_at = datetime.datetime(2026, 7, 22, 9, tzinfo=datetime.UTC)
    acc.save()
    return acc


def _assert_envelope(resp):
    body = resp.json()
    assert "errors" in body
    assert isinstance(body["errors"]["detail"], str)
    assert body["errors"]["detail"]


def test_account_status_includes_user_id_but_no_token(auth_client, account):
    resp = auth_client.get("/api/habitica/account/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["connected"] is True
    assert body["api_user_id"] == "habitica-id"
    assert not any("token" in key.lower() for key in body)


def test_account_status_disconnected_shape(auth_client):
    resp = auth_client.get("/api/habitica/account/")
    assert resp.status_code == 200
    assert resp.json() == {
        "connected": False,
        "last_verified_at": None,
        "api_user_id": None,
    }


def test_post_verifies_and_persists_encrypted_token(auth_client, user):
    with patch("habitica_sync.service.verify_credentials") as verify:
        verify.return_value = None
        resp = auth_client.post(
            "/api/habitica/account/",
            data={"api_user_id": "uid", "api_token": "secret-token"},
            content_type="application/json",
        )

    assert resp.status_code == 200
    verify.assert_called_once_with("uid", "secret-token")
    acc = HabiticaAccount.objects.get(user=user)
    assert acc.api_user_id == "uid"
    assert bytes(acc.api_token_encrypted) != b"secret-token"
    assert acc.get_token() == "secret-token"
    assert resp.json()["api_user_id"] == "uid"


def test_post_validation_errors(auth_client):
    resp = auth_client.post(
        "/api/habitica/account/",
        data={"api_user_id": "", "api_token": ""},
        content_type="application/json",
    )
    assert resp.status_code == 400
    body = resp.json()
    assert "api_user_id" in body["errors"]
    assert "api_token" in body["errors"]


def test_post_auth_failure_maps_to_401(auth_client):
    with patch("habitica_sync.service.verify_credentials") as verify:
        verify.side_effect = service.HabiticaAuthError("bad")
        resp = auth_client.post(
            "/api/habitica/account/",
            data={"api_user_id": "uid", "api_token": "bad"},
            content_type="application/json",
        )
    assert resp.status_code == 401
    _assert_envelope(resp)


def test_tasks_503_without_account(auth_client):
    resp = auth_client.get("/api/habitica/tasks/2026-07-22/")
    assert resp.status_code == 503
    _assert_envelope(resp)


def test_tasks_cache_hit_miss_and_refresh(auth_client, account):
    task = NormalizedHabiticaTask(
        id="a",
        title="A",
        type="todo",
        due_date="2026-07-22",
        completed=False,
    )
    with patch("habitica_sync.service.fetch_tasks_for_date") as fetch:
        fetch.return_value = [task]
        first = auth_client.get("/api/habitica/tasks/2026-07-22/")
        second = auth_client.get("/api/habitica/tasks/2026-07-22/")
        refresh = auth_client.get("/api/habitica/tasks/2026-07-22/?refresh=1")

    assert first.status_code == 200
    assert second.status_code == 200
    assert refresh.status_code == 200
    assert fetch.call_count == 2
    assert first.json()["tasks"] == [
        {
            "id": "a",
            "title": "A",
            "type": "todo",
            "due_date": "2026-07-22",
            "completed": False,
            "value": None,
            "streak": None,
        }
    ]


def test_tasks_return_daily_health_also_from_cache(auth_client, account):
    task = NormalizedHabiticaTask(
        id="d", title="D", type="daily", due_date=None, completed=False, value=-14.1, streak=6
    )
    with patch("habitica_sync.service.fetch_tasks_for_date", return_value=[task]) as fetch:
        fresh = auth_client.get("/api/habitica/tasks/2026-07-22/")
        cached = auth_client.get("/api/habitica/tasks/2026-07-22/")

    assert fetch.call_count == 1
    for response in (fresh, cached):
        [row] = response.json()["tasks"]
        assert (row["value"], row["streak"]) == (-14.1, 6)


def test_tasks_serve_cached_entry_without_daily_health(auth_client, account):
    old = {"id": "d", "title": "D", "type": "daily", "due_date": None, "completed": False}
    with (
        patch("habitica_sync.views.habitica_cache.get_cached_tasks", return_value=[old]),
        patch("habitica_sync.service.fetch_tasks_for_date") as fetch,
    ):
        response = auth_client.get("/api/habitica/tasks/2026-07-22/")

    assert response.status_code == 200
    assert response.json()["tasks"] == [old]
    fetch.assert_not_called()


@pytest.mark.parametrize(
    "instant, expected_today",
    [
        (
            datetime.datetime(2026, 3, 9, 3, 30, tzinfo=datetime.UTC),
            datetime.date(2026, 3, 8),
        ),
        (
            datetime.datetime(2026, 3, 9, 4, 30, tzinfo=datetime.UTC),
            datetime.date(2026, 3, 9),
        ),
    ],
)
def test_dst_local_midnight_selects_habitica_scope(
    auth_client, user, account, instant, expected_today
):
    get_schedule_settings(user)
    user.schedule_settings.time_zone = "America/New_York"
    user.schedule_settings.save()
    with patch("habitica_sync.views.timezone.now", return_value=instant), patch(
        "habitica_sync.service.fetch_tasks_for_date", return_value=[]
    ) as fetch:
        response = auth_client.get("/api/habitica/tasks/2026-03-08/")
    assert response.status_code == 200
    assert fetch.call_args.kwargs["local_today"] == expected_today


def test_timezone_change_during_fetch_rekeys_habitica_cache(auth_client, user, account):
    get_schedule_settings(user)
    observed_dates = []

    def provider(_account, _target_date, *, local_today):
        observed_dates.append(local_today)
        if len(observed_dates) == 1:
            user.schedule_settings.time_zone = "Asia/Qatar"
            user.schedule_settings.save()
        return [
            NormalizedHabiticaTask(
                id=f"task-{len(observed_dates)}",
                title="Task",
                type="todo",
                due_date="2026-05-08",
                completed=False,
            )
        ]

    with patch(
        "habitica_sync.views.timezone.now",
        return_value=datetime.datetime(2026, 5, 7, 22, tzinfo=datetime.UTC),
    ), patch("habitica_sync.service.fetch_tasks_for_date", side_effect=provider):
        first = auth_client.get("/api/habitica/tasks/2026-05-08/")
        second = auth_client.get("/api/habitica/tasks/2026-05-08/")

    assert [first.json()["tasks"][0]["id"], second.json()["tasks"][0]["id"]] == [
        "task-1", "task-2"
    ]
    assert observed_dates == [datetime.date(2026, 5, 7), datetime.date(2026, 5, 8)]


def test_habitica_midnight_rekeys_today_scope(auth_client, user, account):
    get_schedule_settings(user)
    clock = {"now": datetime.datetime(2026, 5, 8, 23, 59, tzinfo=datetime.UTC)}
    with patch(
        "habitica_sync.views.timezone.now", side_effect=lambda: clock["now"]
    ), patch("habitica_sync.service.fetch_tasks_for_date", return_value=[]) as fetch:
        first = auth_client.get("/api/habitica/tasks/2026-05-09/")
        clock["now"] = datetime.datetime(2026, 5, 9, 0, 1, tzinfo=datetime.UTC)
        second = auth_client.get("/api/habitica/tasks/2026-05-09/")

    assert first.status_code == second.status_code == 200
    assert [call.kwargs["local_today"] for call in fetch.call_args_list] == [
        datetime.date(2026, 5, 8), datetime.date(2026, 5, 9)
    ]


def test_habitica_failed_refresh_preserves_cached_tasks(auth_client, account):
    task = NormalizedHabiticaTask(
        id="cached", title="Cached", type="todo", due_date=None, completed=False
    )
    with patch("habitica_sync.service.fetch_tasks_for_date") as fetch:
        fetch.side_effect = [[task], service.HabiticaProviderError("upstream")]
        first = auth_client.get("/api/habitica/tasks/2026-05-07/")
        failed = auth_client.get("/api/habitica/tasks/2026-05-07/?refresh=1")
        cached = auth_client.get("/api/habitica/tasks/2026-05-07/")
    assert first.status_code == 200
    assert failed.status_code == 502
    assert cached.json() == first.json()
    assert fetch.call_count == 2


def test_complete_invalidates_cache(auth_client, account):
    before = account.updated_at
    with patch("habitica_sync.service.complete_task") as complete:
        complete.return_value = None
        resp = auth_client.post(f"/api/habitica/tasks/{VALID_HABITICA_TASK_ID}/complete/")

    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    complete.assert_called_once()
    account.refresh_from_db()
    assert account.updated_at > before


def test_complete_error_mapping(auth_client, account):
    with patch("habitica_sync.service.complete_task") as complete:
        complete.side_effect = service.HabiticaTimeoutError("slow")
        resp = auth_client.post(f"/api/habitica/tasks/{VALID_HABITICA_TASK_ID}/complete/")
    assert resp.status_code == 504
    _assert_envelope(resp)


def test_account_post_maps_improperly_configured_to_500(auth_client, user):
    """A bad Fernet key surfaces on connect BEFORE it can surface anywhere else.

    ``set_token`` encrypts, so this is the first path a misconfigured key
    reaches — exactly what the habitica_sync.E001 hint describes. It must
    return the same config envelope as the tasks/complete views rather than a
    bare 500.
    """
    with patch("habitica_sync.service.verify_credentials"):
        with patch.object(
            HabiticaAccount, "set_token", side_effect=ImproperlyConfigured("bad key")
        ):
            resp = auth_client.post(
                "/api/habitica/account/",
                json.dumps({"api_user_id": "u", "api_token": "t"}),
                content_type="application/json",
            )

    assert resp.status_code == 500
    _assert_envelope(resp)
    # The transaction must roll back — no half-written row.
    assert not HabiticaAccount.objects.filter(user=user).exists()


class TestConnectRateLimit(ConnectRateLimitContract):
    URL = "/api/habitica/account/"
    SLUG = "habitica"
    SETTINGS_ATTR = "HABITICA_CONNECT_RATE_LIMIT_PER_HOUR"
    MOCK_TARGET = "habitica_sync.service.verify_credentials"
    AUTH_ERROR = service.HabiticaAuthError
    valid_body = {"api_user_id": "habitica-user", "api_token": "valid-token"}
    oversized_body = {"api_user_id": "habitica-user", "api_token": "x" * 200_000}
    EXPECTED_VERIFY_ARGS = ("habitica-user", "valid-token")


def test_account_post_rejects_oversized_body(auth_client, user):
    """The body cap short-circuits before JSON parsing or any provider call.

    Mirrors ``test_analytics_views.test_oversized_body_returns_413``.
    """
    big = "x" * 200_000
    with patch("habitica_sync.service.verify_credentials") as verify:
        resp = auth_client.post(
            "/api/habitica/account/",
            json.dumps({"api_user_id": "u", "api_token": big}),
            content_type="application/json",
        )

    assert resp.status_code == 413
    verify.assert_not_called()
    assert not HabiticaAccount.objects.filter(user=user).exists()


def test_tasks_rejects_malformed_date(auth_client, account):
    """A bad date must 400 BEFORE any provider call is attempted."""
    with patch("habitica_sync.service.fetch_tasks_for_date") as fetch:
        resp = auth_client.get("/api/habitica/tasks/not-a-date/")

    assert resp.status_code == 400
    _assert_envelope(resp)
    fetch.assert_not_called()


def test_tasks_maps_improperly_configured_to_500(auth_client, account):
    """A rotated/broken Fernet key surfaces as a config-shaped 500.

    This is the documented key-rotation recovery path in
    `.claude/rules/project.md`; without a test the handler is dead code the
    first time an operator actually rotates the key.
    """
    with patch("habitica_sync.service.fetch_tasks_for_date") as fetch:
        fetch.side_effect = ImproperlyConfigured("bad key")
        resp = auth_client.get("/api/habitica/tasks/2026-07-22/")

    assert resp.status_code == 500
    _assert_envelope(resp)


def test_complete_maps_improperly_configured_to_500(auth_client, account):
    with patch("habitica_sync.service.complete_task") as complete:
        complete.side_effect = ImproperlyConfigured("bad key")
        resp = auth_client.post(f"/api/habitica/tasks/{VALID_HABITICA_TASK_ID}/complete/")

    assert resp.status_code == 500
    _assert_envelope(resp)


def test_complete_503_without_account(auth_client):
    """A valid id with no account is 503, and Habitica is not contacted."""
    with patch("habitica_sync.service.requests.post") as post:
        resp = auth_client.post(f"/api/habitica/tasks/{VALID_HABITICA_TASK_ID}/complete/")

    assert resp.status_code == 503
    body = resp.json()
    assert body["errors"]["detail"] == "No Habitica account configured"
    assert body["code"] == "integration_account_missing"
    assert body["meta"] == {
        "account_state": "disconnected",
        "resource_state": "unavailable",
    }
    post.assert_not_called()


def test_tasks_maps_provider_error_to_502(auth_client, account):
    with patch("habitica_sync.service.fetch_tasks_for_date") as fetch:
        fetch.side_effect = service.HabiticaProviderError("upstream broke")
        resp = auth_client.get("/api/habitica/tasks/2026-07-22/")

    assert resp.status_code == 502
    _assert_envelope(resp)


def test_invalidate_tasks_does_not_clobber_concurrent_token_update(account):
    """A stale in-memory account from an in-flight complete must not revert a
    concurrent token rotation when bumping the cache version.

    This is what forces the column-scoped ``filter(pk=...).update(...)`` in
    ``cache.invalidate_tasks``. A plain ``account.save()`` would write every
    field from the stale instance and undo the rotation — and the
    ``updated_at > before`` assertion above would still pass, so only this
    test discriminates the two implementations.
    """
    from habitica_sync import cache as habitica_cache

    stale_row = HabiticaAccount.objects.get(pk=account.pk)
    original_token = stale_row.get_token()

    fresh = HabiticaAccount.objects.get(pk=account.pk)
    fresh.set_token("new-token-after-reconnect")
    fresh.save()

    habitica_cache.invalidate_tasks(stale_row)

    reloaded = HabiticaAccount.objects.get(pk=account.pk)
    assert reloaded.get_token() == "new-token-after-reconnect"
    assert reloaded.get_token() != original_token
    assert reloaded.updated_at >= fresh.updated_at


def test_invalidate_tasks_does_not_resurrect_deleted_account(account):
    """A stale in-memory account must not be re-inserted after DELETE."""
    from habitica_sync import cache as habitica_cache

    stale_row = HabiticaAccount.objects.get(pk=account.pk)
    pk = stale_row.pk
    HabiticaAccount.objects.filter(pk=pk).delete()

    habitica_cache.invalidate_tasks(stale_row)

    assert not HabiticaAccount.objects.filter(pk=pk).exists()


@pytest.mark.parametrize(
    "path_segment",
    [
        "%3F",
        "%23",
        "..",
        "%2E%2E",
        "%25",
        "A" * 65,
    ],
)
def test_malformed_task_id_returns_400_without_upstream(auth_client, account, path_segment):
    """A malformed id must 400 and must not call the provider."""
    with patch("habitica_sync.service.requests.post") as post:
        resp = auth_client.post(f"/api/habitica/tasks/{path_segment}/complete/")
    assert resp.status_code == 400
    assert resp.json() == {"errors": {"detail": "Invalid task id."}}
    post.assert_not_called()


def test_malformed_task_id_returns_400_without_account(auth_client):
    """Validation runs before the missing-account 503."""
    with patch("habitica_sync.service.requests.post") as post:
        resp = auth_client.post("/api/habitica/tasks/%3F/complete/")
    assert resp.status_code == 400
    assert resp.json() == {"errors": {"detail": "Invalid task id."}}
    post.assert_not_called()


def test_empty_task_id_does_not_match_route(auth_client, account):
    """An empty path segment cannot reach the view (``<str:>`` is ``[^/]+``)."""
    with patch("habitica_sync.service.requests.post") as post:
        resp = auth_client.post("/api/habitica/tasks//complete/")
    assert resp.status_code == 404
    post.assert_not_called()


def test_decoded_slash_does_not_match_route(auth_client, account):
    """A decoded ``/`` is rejected at routing (404), with no provider call."""
    with patch("habitica_sync.service.requests.post") as post:
        resp = auth_client.post("/api/habitica/tasks/foo%2Fbar/complete/")
    assert resp.status_code == 404
    post.assert_not_called()


def test_twice_encoded_slash_returns_400(auth_client, account):
    """``%252F`` reaches the view as a literal percent and is 400."""
    with patch("habitica_sync.service.requests.post") as post:
        resp = auth_client.post("/api/habitica/tasks/foo%252Fbar/complete/")
    assert resp.status_code == 400
    assert resp.json() == {"errors": {"detail": "Invalid task id."}}
    post.assert_not_called()


def test_end_to_end_posts_score_up_with_valid_id(auth_client, account):
    """A valid UUID still reaches exactly ``/tasks/<id>/score/up``."""
    with patch("habitica_sync.service.requests.post") as post:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        post.return_value = mock_resp
        resp = auth_client.post(f"/api/habitica/tasks/{VALID_HABITICA_TASK_ID}/complete/")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert post.call_args.args[0] == (
        f"https://habitica.test/api/v3/tasks/{VALID_HABITICA_TASK_ID}/score/up"
    )


class TestHabiticaTaskIdValidation:
    def test_empty_task_id_is_rejected(self):
        from habitica_sync.schemas import is_valid_task_id

        assert is_valid_task_id("") is False

    def test_valid_mixed_case_uuid_is_accepted(self):
        from habitica_sync.schemas import is_valid_task_id

        assert is_valid_task_id(VALID_HABITICA_TASK_ID) is True
        assert is_valid_task_id(VALID_HABITICA_TASK_ID.lower()) is True

    def test_invalid_uuid_forms_are_rejected(self):
        from habitica_sync.schemas import is_valid_task_id

        unhyphenated = VALID_HABITICA_TASK_ID.replace("-", "")
        assert is_valid_task_id(unhyphenated) is False
        assert is_valid_task_id(f"urn:uuid:{VALID_HABITICA_TASK_ID}") is False
        assert is_valid_task_id("{" + VALID_HABITICA_TASK_ID + "}") is False
        assert is_valid_task_id("11111111-2222-3333-4444-55555555555Z") is False
        assert is_valid_task_id("11111111-2222-3333-4444-5555555555555") is False
