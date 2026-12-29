import datetime
import json
from unittest.mock import Mock

import pytest
from django.contrib.auth.hashers import identify_hasher
from django.contrib.auth.models import User
from schedules.models import Schedule, TimeBlock


@pytest.fixture
def time_block(schedule):
    return TimeBlock.objects.create(
        schedule=schedule,
        title="Deep Work",
        start_time="09:00",
        end_time="10:00",
        category="work",
    )


class TestRootRedirect:
    def test_redirects_to_today(self, auth_client):
        resp = auth_client.get("/")
        assert resp.status_code == 302
        assert "/schedule/" in resp.url


@pytest.mark.usefixtures("production_password_hashers")
class TestLoginView:
    def test_get_returns_200(self, client):
        resp = client.get("/accounts/login/")
        assert resp.status_code == 200

    @pytest.mark.django_db
    def test_post_valid_credentials(self, client, user):
        assert identify_hasher(user.password).algorithm == "pbkdf2_sha256"
        resp = client.post(
            "/accounts/login/",
            {"username": "testuser", "password": "testpass123"},
        )
        assert resp.status_code == 302
        assert "/schedule/" in resp.url
        assert client.session["_auth_user_id"] == str(user.pk)

    @pytest.mark.django_db
    def test_post_valid_json_credentials(self, client, user):
        assert identify_hasher(user.password).algorithm == "pbkdf2_sha256"
        resp = client.post(
            "/accounts/login/",
            json.dumps({"username": "testuser", "password": "testpass123"}),
            content_type="application/json",
            HTTP_X_INERTIA="true",
        )
        assert resp.status_code == 302
        assert "/schedule/" in resp.url
        assert client.session["_auth_user_id"] == str(user.pk)

    @pytest.mark.django_db
    def test_post_invalid_credentials(self, client, user):
        resp = client.post(
            "/accounts/login/",
            {"username": "testuser", "password": "wrong"},
            HTTP_X_INERTIA="true",
        )
        assert resp.status_code == 200
        assert resp.json()["props"]["errors"] == {"non_field": "Invalid credentials"}
        assert "_auth_user_id" not in client.session

    @pytest.mark.django_db
    def test_authenticated_user_redirected(self, auth_client):
        resp = auth_client.get("/accounts/login/")
        assert resp.status_code == 302

    @pytest.mark.django_db
    def test_get_sets_csrf_cookie(self, csrf_client):
        resp = csrf_client.get("/accounts/login/")
        assert resp.status_code == 200
        assert "XSRF-TOKEN" in resp.cookies

    @pytest.mark.django_db
    def test_post_with_csrf_token(self, csrf_client, user):
        # GET first to obtain CSRF cookie
        resp = csrf_client.get("/accounts/login/")
        csrf_token = resp.cookies["XSRF-TOKEN"].value
        # POST with CSRF token in header
        resp = csrf_client.post(
            "/accounts/login/",
            {"username": "testuser", "password": "testpass123"},
            headers={"X-XSRF-TOKEN": csrf_token},
        )
        assert resp.status_code == 302
        assert "/schedule/" in resp.url


@pytest.mark.django_db
class TestLoginInputValidation:
    @pytest.mark.parametrize("body", [None, [], 42, 1.5, "credentials", True])
    def test_non_object_json_rejected_before_authentication(self, client, monkeypatch, body):
        authenticate = Mock(return_value=None)
        monkeypatch.setattr("schedules.views.authenticate", authenticate)

        resp = client.post(
            "/accounts/login/",
            json.dumps(body),
            content_type="application/json",
            HTTP_X_INERTIA="true",
        )

        assert resp.status_code == 200
        assert resp.json()["component"] == "Login"
        assert resp.json()["props"]["errors"] == {"non_field": "Invalid request body."}
        assert "_auth_user_id" not in client.session
        authenticate.assert_not_called()

    @pytest.mark.parametrize("field", ["username", "password"])
    @pytest.mark.parametrize("value", [None, [], {}, 42, 1.5, True])
    def test_non_string_credentials_rejected_before_authentication(
        self, client, monkeypatch, field, value
    ):
        authenticate = Mock(return_value=None)
        monkeypatch.setattr("schedules.views.authenticate", authenticate)
        body = {"username": "testuser", "password": "testpass123", field: value}

        resp = client.post(
            "/accounts/login/",
            json.dumps(body),
            content_type="application/json",
            HTTP_X_INERTIA="true",
        )

        assert resp.status_code == 200
        assert resp.json()["component"] == "Login"
        assert resp.json()["props"]["errors"] == {"non_field": "Invalid request body."}
        assert "_auth_user_id" not in client.session
        authenticate.assert_not_called()

    @pytest.mark.parametrize(
        "body", ["{", b"\xff", rb'{"username": "\ud800"}', b'{"username": ' + b"1" * 5000 + b"}"]
    )
    def test_invalid_json_retains_login_error(self, client, monkeypatch, body):
        authenticate = Mock(return_value=None)
        monkeypatch.setattr("schedules.views.authenticate", authenticate)

        resp = client.post(
            "/accounts/login/",
            body,
            content_type="application/json",
            HTTP_X_INERTIA="true",
        )

        assert resp.status_code == 200
        assert resp.json()["component"] == "Login"
        assert resp.json()["props"]["errors"] == {"non_field": "Invalid request body."}
        assert "_auth_user_id" not in client.session
        authenticate.assert_not_called()

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"username": "testuser"},
            {"password": "testpass123"},
            {"username": "", "password": ""},
        ],
    )
    def test_missing_or_empty_strings_retain_invalid_credentials(
        self, client, monkeypatch, body
    ):
        authenticate = Mock(return_value=None)
        monkeypatch.setattr("schedules.views.authenticate", authenticate)

        resp = client.post(
            "/accounts/login/",
            json.dumps(body),
            content_type="application/json",
            HTTP_X_INERTIA="true",
        )

        assert resp.status_code == 200
        assert resp.json()["component"] == "Login"
        assert resp.json()["props"]["errors"] == {"non_field": "Invalid credentials"}
        assert "_auth_user_id" not in client.session
        authenticate.assert_called_once_with(
            resp.wsgi_request,
            username=body.get("username", ""),
            password=body.get("password", ""),
        )


class TestLogoutView:
    @pytest.mark.django_db
    def test_logout_redirects(self, auth_client):
        resp = auth_client.post("/accounts/logout/")
        assert resp.status_code == 302
        assert "/accounts/login/" in resp.url

    @pytest.mark.django_db
    def test_unauthenticated_logout_redirects_to_login(self, client):
        resp = client.post("/accounts/logout/")
        assert resp.status_code == 302
        assert "/accounts/login/" in resp.url


class TestScheduleView:
    @pytest.mark.django_db
    def test_unauthenticated_redirects(self, client):
        resp = client.get("/schedule/2026-04-07/")
        assert resp.status_code == 302
        assert "/accounts/login/" in resp.url

    @pytest.mark.django_db
    def test_authenticated_returns_200(self, auth_client):
        resp = auth_client.get("/schedule/2026-04-07/")
        assert resp.status_code == 200

    @pytest.mark.django_db
    def test_creates_schedule_if_missing(self, auth_client):
        auth_client.get("/schedule/2026-01-15/")
        assert Schedule.objects.filter(date="2026-01-15").exists()

    @pytest.mark.django_db
    def test_invalid_date_returns_400(self, auth_client):
        resp = auth_client.get("/schedule/not-a-date/")
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_html_page_is_private_no_store(self, auth_client):
        resp = auth_client.get("/schedule/2026-04-07/")
        assert resp.status_code == 200
        assert resp["Cache-Control"] == "private, no-store"

    @pytest.mark.django_db
    def test_inertia_partial_reload_is_private_no_store(self, auth_client):
        resp = auth_client.get(
            "/schedule/2026-04-07/",
            HTTP_X_INERTIA="true",
            HTTP_X_INERTIA_PARTIAL_COMPONENT="Schedule",
            HTTP_X_INERTIA_PARTIAL_DATA="schedule,blocks",
        )
        assert resp.status_code == 200
        assert "blocks" in resp.json()["props"]
        assert resp["Cache-Control"] == "private, no-store"

    @pytest.mark.django_db
    def test_invalid_date_is_private_no_store(self, auth_client):
        resp = auth_client.get("/schedule/not-a-date/")
        assert resp.status_code == 400
        assert resp["Cache-Control"] == "private, no-store"

    @pytest.mark.django_db
    def test_unavailable_503_is_private_no_store(self, auth_client, monkeypatch):
        from schedules import views
        from schedules.mutations import ScheduleChanged

        def raise_changed(*args, **kwargs):
            raise ScheduleChanged()

        monkeypatch.setattr(views, "_read_schedule_page", raise_changed)
        resp = auth_client.get("/schedule/2026-04-07/")
        assert resp.status_code == 503
        assert resp["Retry-After"] == "1"
        assert resp["Cache-Control"] == "private, no-store"


class TestCreateBlock:
    @pytest.mark.django_db
    def test_creates_block(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "Meeting",
                "start_time": "14:00",
                "end_time": "15:00",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["title"] == "Meeting"
        assert data["start_time"] == "14:00"
        assert TimeBlock.objects.filter(title="Meeting").exists()

    @pytest.mark.django_db
    def test_invalid_time_returns_400(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "Bad",
                "start_time": "14:03",
                "end_time": "15:00",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400

    @pytest.mark.django_db
    def test_create_block_non_five_minute_time_rejected(
        self, auth_client, schedule
    ):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "Off-grid",
                "start_time": "09:07",
                "end_time": "10:00",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400
        body = resp.json()
        assert "time" in body["errors"]
        assert "5-minute" in body["errors"]["time"]

    @pytest.mark.django_db
    def test_unauthenticated_returns_302(self, client):
        resp = client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({"title": "X", "start_time": "09:00", "end_time": "10:00"}),
            content_type="application/json",
        )
        assert resp.status_code == 302

    @pytest.mark.django_db
    def test_spans_midnight_rejected(self, auth_client, schedule):
        # TimeField has no date component, so 23:00→01:00 fails start<end check
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "Midnight",
                "start_time": "23:00",
                "end_time": "01:00",
                "category": "other",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert "time" in resp.json()["errors"]

    @pytest.mark.django_db
    def test_title_at_max_length_accepted(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "A" * 255,
                "start_time": "14:00",
                "end_time": "15:00",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 201

    @pytest.mark.django_db
    def test_title_over_max_length_rejected(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "A" * 256,
                "start_time": "14:00",
                "end_time": "15:00",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert "title" in resp.json()["errors"]

    @pytest.mark.django_db
    def test_adjacent_blocks_allowed(self, auth_client, schedule):
        resp1 = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "First",
                "start_time": "09:00",
                "end_time": "10:00",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp1.status_code == 201
        resp2 = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "Second",
                "start_time": "10:00",
                "end_time": "11:00",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp2.status_code == 201

    @pytest.mark.django_db
    def test_overlapping_block_returns_400(self, auth_client, time_block):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "Overlap",
                "start_time": "09:30",
                "end_time": "10:30",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert "overlap" in resp.json()["errors"]["time"].lower()

    @pytest.mark.django_db
    def test_create_with_csrf_token(self, csrf_auth_client, schedule):
        # GET login page to obtain CSRF cookie
        resp = csrf_auth_client.get("/accounts/login/")
        csrf_token = resp.cookies["XSRF-TOKEN"].value
        resp = csrf_auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "CSRF Test",
                "expected_revision": schedule.revision,
                "start_time": "14:00",
                "end_time": "15:00",
            }),
            content_type="application/json",
            headers={"X-XSRF-TOKEN": csrf_token},
        )
        assert resp.status_code == 201

    @pytest.mark.django_db
    def test_locks_schedule_row(self, auth_client, schedule, monkeypatch):
        """Regression: ``create_block`` must lock the parent ``Schedule`` row
        so it serializes with ``_apply_draft_sync`` on an empty day.
        Overlap-only ``TimeBlock`` locks acquire zero rows when the schedule
        is empty — see ``ai_views_draft.TestApplyLocksScheduleRow``."""
        from django.db.models import QuerySet
        original = QuerySet.select_for_update
        called = {"v": False}

        def _spy(query, *args, **kwargs):
            if query.model is Schedule:
                called["v"] = True
            return original(query, *args, **kwargs)

        monkeypatch.setattr(QuerySet, "select_for_update", _spy)
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "Meeting",
                "start_time": "14:00",
                "end_time": "15:00",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 201, resp.content
        assert called["v"]

    @pytest.mark.django_db
    def test_non_object_body_returns_400(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps([1, 2, 3]),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert resp.json()["errors"]["body"] == "Request body must be a JSON object."

    @pytest.mark.django_db
    def test_non_string_title_returns_400_not_500(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "start_time": "09:00",
                "end_time": "10:00",
                "title": 123,
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert resp.json()["errors"]["title"] == "Title must be a string."

    @pytest.mark.django_db
    def test_non_string_category_returns_400_not_500(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "start_time": "10:00",
                "end_time": "11:00",
                "title": "x",
                "category": [],
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert resp.json()["errors"]["category"] == "Category must be a string."

    @pytest.mark.django_db
    def test_non_string_start_time_returns_400(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "start_time": 123,
                "end_time": "10:00",
                "title": "x",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert resp.json()["errors"]["start_time"] == "start_time must be a string."

    @pytest.mark.django_db
    def test_non_string_end_time_returns_400(self, auth_client, schedule):
        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "start_time": "09:00",
                "end_time": 123,
                "title": "x",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert resp.json()["errors"]["end_time"] == "end_time must be a string."

    @pytest.mark.django_db
    def test_oversized_body_returns_413(self, auth_client, schedule):
        blocks_before = TimeBlock.objects.filter(schedule=schedule).count()
        status_before = schedule.status

        resp = auth_client.post(
            "/api/schedules/2026-04-07/blocks/",
            json.dumps({
                "title": "x" * 200_000,
                "start_time": "14:00",
                "end_time": "15:00",
                "category": "work",
            }),
            content_type="application/json",
        )
        assert resp.status_code == 413
        assert resp.json()["errors"]["body"] == "Request body too large."

        # Rejection must not create a block or flip the schedule's status.
        assert TimeBlock.objects.filter(schedule=schedule).count() == blocks_before
        schedule.refresh_from_db()
        assert schedule.status == status_before


class TestBlockDetail:
    @staticmethod
    def _mutation_snapshot(time_block):
        """Persisted state which PATCH rejection must leave untouched."""
        time_block.refresh_from_db()
        time_block.schedule.refresh_from_db()
        return (
            time_block.title,
            time_block.start_time,
            time_block.end_time,
            time_block.category,
            time_block.is_completed,
            time_block.sort_order,
            time_block.schedule.status,
        )

    @pytest.mark.django_db
    def test_update_title(self, auth_client, time_block):
        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"title": "Updated"}),
            content_type="application/json",
        )
        assert resp.status_code == 200
        assert resp.json()["title"] == "Updated"
        time_block.refresh_from_db()
        assert time_block.title == "Updated"

    @pytest.mark.django_db
    def test_toggle_completed(self, auth_client, time_block):
        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"is_completed": True}),
            content_type="application/json",
        )
        assert resp.status_code == 200
        assert resp.json()["is_completed"] is True

    @pytest.mark.django_db
    def test_delete_block(self, auth_client, time_block):
        resp = auth_client.delete(f"/api/blocks/{time_block.pk}/")
        assert resp.status_code == 200
        assert resp.json()["ok"] is True
        assert not TimeBlock.objects.filter(pk=time_block.pk).exists()

    @pytest.mark.django_db
    def test_update_malformed_time_returns_400(self, auth_client, time_block):
        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"start_time": "bad"}),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert "errors" in resp.json()

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "payload", [[], None, "oops", 123, True, False, "start_time"]
    )
    def test_patch_non_object_json_rejected_without_mutation(
        self, auth_client, time_block, payload
    ):
        before = self._mutation_snapshot(time_block)

        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps(payload),
            content_type="application/json",
        )

        assert resp.status_code == 400
        assert resp.json() == {
            "errors": {"body": "Request body must be a JSON object."}
        }
        assert self._mutation_snapshot(time_block) == before

    @pytest.mark.django_db
    def test_patch_oversized_body_rejected_without_mutation(self, auth_client, time_block):
        before = self._mutation_snapshot(time_block)

        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"title": "x" * 200_000}),
            content_type="application/json",
        )

        assert resp.status_code == 413
        assert resp.json() == {"errors": {"body": "Request body too large."}}
        assert self._mutation_snapshot(time_block) == before

    @pytest.mark.django_db
    def test_delete_nonexistent_returns_404(self, auth_client):
        resp = auth_client.delete("/api/blocks/99999/")
        assert resp.status_code == 404

    @pytest.mark.django_db
    def test_cannot_patch_other_users_block(self, auth_client):
        """Cross-user PATCH returns 404, not 403, to avoid leaking the
        existence of block IDs outside the caller's own schedule."""
        other = User.objects.create_user(username="other", password="pass")
        other_schedule = Schedule.objects.create(date="2026-04-07", user=other)
        block = TimeBlock.objects.create(
            schedule=other_schedule, title="X", start_time="09:00", end_time="10:00"
        )
        resp = auth_client.patch(
            f"/api/blocks/{block.pk}/",
            json.dumps({"title": "Hacked"}),
            content_type="application/json",
        )
        assert resp.status_code == 404

    @pytest.mark.django_db
    def test_cannot_delete_other_users_block(self, auth_client):
        """Cross-user DELETE returns 404 for the same reason as the PATCH
        test above."""
        other = User.objects.create_user(username="other", password="pass")
        other_schedule = Schedule.objects.create(date="2026-04-07", user=other)
        block = TimeBlock.objects.create(
            schedule=other_schedule, title="X", start_time="09:00", end_time="10:00"
        )
        resp = auth_client.delete(f"/api/blocks/{block.pk}/")
        assert resp.status_code == 404

    @pytest.mark.django_db
    def test_patch_without_csrf_token_rejected(self, csrf_client, user, time_block):
        csrf_client.force_login(user)
        resp = csrf_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"title": "No CSRF"}),
            content_type="application/json",
        )
        assert resp.status_code == 403

    @pytest.mark.django_db
    def test_delete_without_csrf_token_rejected(self, csrf_client, user, time_block):
        csrf_client.force_login(user)
        resp = csrf_client.delete(f"/api/blocks/{time_block.pk}/")
        assert resp.status_code == 403

    @pytest.mark.django_db
    def test_patch_invalid_category_rejected(self, auth_client, time_block):
        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"category": "not-a-category"}),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert "category" in resp.json()["errors"]

    @pytest.mark.django_db
    @pytest.mark.parametrize("bad_category", [[], 42, None])
    def test_non_string_category_returns_400_not_500(
        self, auth_client, time_block, bad_category
    ):
        # [] unhashable (500 without guard); 42 hashable non-str — guard is a pure str check.
        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"category": bad_category}),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert resp.json()["errors"]["category"] == "Category must be a string."

    @pytest.mark.django_db
    def test_patch_sort_order_non_integer_rejected(self, auth_client, time_block):
        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"sort_order": "first"}),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert "sort_order" in resp.json()["errors"]

    @pytest.mark.django_db
    def test_patch_sort_order_out_of_bounds_rejected(self, auth_client, time_block):
        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"sort_order": 2147483647}),
            content_type="application/json",
        )
        assert resp.status_code == 400
        assert "sort_order" in resp.json()["errors"]

    @pytest.mark.django_db
    def test_patch_sort_order_valid(self, auth_client, time_block):
        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"sort_order": 5}),
            content_type="application/json",
        )
        assert resp.status_code == 200
        assert resp.json()["sort_order"] == 5

    @pytest.mark.django_db
    def test_non_time_patch_preserves_concurrent_time_update(
        self, auth_client, time_block, monkeypatch
    ):
        """Slice 7: column-scoped save must not overwrite newer DB times."""
        newer_start = datetime.time(11, 0)
        newer_end = datetime.time(12, 0)
        save_calls: list[list[str] | None] = []
        original_save = TimeBlock.save

        def _save_spy(self, *args, **kwargs):
            TimeBlock.objects.filter(pk=self.pk).update(
                start_time=newer_start,
                end_time=newer_end,
            )
            save_calls.append(kwargs.get("update_fields"))
            return original_save(self, *args, **kwargs)

        monkeypatch.setattr(TimeBlock, "save", _save_spy)

        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"title": "Updated Title", "is_completed": True}),
            content_type="application/json",
        )
        assert resp.status_code == 200

        time_block.refresh_from_db()
        assert time_block.title == "Updated Title"
        assert time_block.is_completed is True
        assert time_block.start_time == newer_start
        assert time_block.end_time == newer_end

        assert len(save_calls) == 1
        assert set(save_calls[0]) == {"title", "is_completed"}

    @pytest.mark.django_db
    def test_non_time_patch_locks_parent_schedule_first(
        self, auth_client, time_block, monkeypatch
    ):
        """Slice 7: every PATCH locks Schedule before the target TimeBlock."""
        from django.db.models.query import QuerySet

        call_order: list[str] = []
        original_qs_sfu = QuerySet.select_for_update

        def qs_sfu_spy(self, *args, **kwargs):
            if self.model is Schedule:
                call_order.append("schedule")
            elif self.model is TimeBlock:
                call_order.append("timeblock")
            return original_qs_sfu(self, *args, **kwargs)

        monkeypatch.setattr(QuerySet, "select_for_update", qs_sfu_spy, raising=True)

        resp = auth_client.patch(
            f"/api/blocks/{time_block.pk}/",
            json.dumps({"title": "Locked"}),
            content_type="application/json",
        )
        assert resp.status_code == 200
        assert call_order == ["schedule", "timeblock"]
