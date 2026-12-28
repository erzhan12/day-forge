"""Public ``/privacy/`` and ``/terms/`` pages.

These two routes are the only page routes in the project that are *not*
``@login_required`` besides ``root_redirect``. The Google OAuth consent
screen for the ``dayforge.habitreward.org`` deployment links to them, so
an anonymous fetch must return the document itself — not a 302 to the
login page, which is what Google's reviewer would otherwise see.

The disclosure assertions are deliberately coarse (a handful of load-bearing
phrases, not the full prose): they exist so that rewording the pages cannot
silently drop a statement the consent-screen review depends on, while
leaving normal copy edits free.
"""

import re

import pytest
from django.conf import settings
from django.test import override_settings
from django.urls import reverse

LEGAL_URLS = ["/privacy/", "/terms/"]


def _text(response):
    return response.content.decode()


def _prose(response):
    """Body with runs of whitespace collapsed to single spaces.

    The templates hard-wrap their paragraphs, so a phrase assertion against
    the raw body breaks on wherever the line happens to end. Collapsing
    first keeps the assertions about wording rather than line width.
    """
    return re.sub(r"\s+", " ", _text(response))


class TestPublicAccess:
    # Only the authenticated case carries ``django_db``. The anonymous cases
    # deliberately do not: these views touch no model, and an unmarked test
    # makes pytest-django fail loudly the moment one starts issuing queries
    # (a login gate reintroduced, a template that reads ``request.user``).
    # Marking them for consistency would trade that canary for nothing.

    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_anonymous_get_returns_200(self, client, url):
        # The whole point of the feature: no session, no redirect.
        response = client.get(url)
        assert response.status_code == 200

    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_anonymous_get_does_not_redirect_to_login(self, client, url):
        response = client.get(url, follow=False)
        # The page itself, not a bounce to /accounts/login/. Checking the
        # Location header (``in response`` looks at response headers) as well
        # as the status catches a redirect issued with any other 3xx, which a
        # bare ``!= 302`` would wave through.
        assert response.status_code == 200
        assert "Location" not in response

    @pytest.mark.parametrize("url", LEGAL_URLS)
    @pytest.mark.django_db
    def test_authenticated_get_returns_200(self, auth_client, url):
        # Signed-in users reach the same page (e.g. via the footer links).
        assert auth_client.get(url).status_code == 200

    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_head_is_allowed(self, client, url):
        # Crawlers and link checkers probe with HEAD; Django's
        # require_http_methods does not fold HEAD into GET, so it has to be
        # listed explicitly on the view.
        assert client.head(url).status_code == 200

    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_post_is_rejected(self, client, url):
        assert client.post(url).status_code == 405

    def test_reverse_names_resolve(self):
        assert reverse("privacy") == "/privacy/"
        assert reverse("terms") == "/terms/"


class TestRendering:
    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_renders_a_standalone_html_document(self, client, url):
        # Not an Inertia page: no data-page payload, no app bundle. A
        # regression to inertia_render here would make the page depend on a
        # frontend build and render blank without JS.
        body = _text(client.get(url))
        assert body.lstrip().startswith("<!DOCTYPE html>")
        assert "data-page" not in body
        assert "/src/app.ts" not in body

    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_maintainer_comments_never_reach_the_rendered_page(self, client, url):
        # Django's ``{# … #}`` is single-line only: a multi-line note written
        # that way is not parsed as a comment and renders verbatim into a
        # public page (it did, once — hence this test). Multi-line notes must
        # use ``{% comment %}``. Unrendered tag markers would betray either
        # mistake, as would the settings names those notes cite.
        body = _text(client.get(url))
        assert "{#" not in body
        assert "{%" not in body
        for internal in ("settings.py", "CACHE_TTL_SECONDS", "STATICFILES_DIRS", "INERTIA_LAYOUT"):
            assert internal not in body

    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_pages_cross_link_and_link_home(self, client, url):
        body = _text(client.get(url))
        assert 'href="/privacy/"' in body
        assert 'href="/terms/"' in body
        assert 'href="/"' in body

    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_shows_the_revision_date(self, client, url):
        from schedules.legal_views import LEGAL_LAST_UPDATED

        assert LEGAL_LAST_UPDATED in _text(client.get(url))

    def test_revision_date_keeps_the_documented_format(self):
        # "D Month YYYY", per the comment on the constant. Catches a blank or
        # placeholder value, which would otherwise render as a bare "Last
        # updated:" on both public pages.
        from schedules.legal_views import LEGAL_LAST_UPDATED

        assert re.fullmatch(r"\d{1,2} [A-Z][a-z]+ \d{4}", LEGAL_LAST_UPDATED)

    def test_titles_are_distinct(self, client):
        assert "<title>Privacy Policy — Day Forge</title>" in _text(client.get("/privacy/"))
        assert "<title>Terms of Service — Day Forge</title>" in _text(client.get("/terms/"))


class TestContactAddress:
    @override_settings(LEGAL_CONTACT_EMAIL="ops@example.com")
    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_configured_address_renders_as_a_mailto(self, client, url):
        assert 'href="mailto:ops@example.com"' in _text(client.get(url))

    @override_settings(LEGAL_CONTACT_EMAIL="")
    @pytest.mark.parametrize("url", LEGAL_URLS)
    def test_unset_address_falls_back_without_a_blank_mailto(self, client, url):
        # An unconfigured deploy must not publish `mailto:` with nothing
        # after it — the fallback sentence points at the consent screen.
        response = client.get(url)
        assert "mailto:" not in _text(response)
        assert "Google OAuth consent screen" in _prose(response)


class TestPrivacyDisclosures:
    """Statements the Google review (and the CLAUDE.md privacy notes) rely on."""

    @pytest.fixture
    def body(self, client):
        return _prose(client.get("/privacy/"))

    def test_names_every_stored_credential_integration(self, body):
        for provider in ("CalDAV", "Todoist", "Habitica", "Google Calendar", "WHOOP"):
            assert provider in body

    def test_states_what_whoop_data_is_read_and_where_it_goes(self, body):
        assert (
            "With them Day Forge reads your WHOOP sleep, recovery, cycle strain, workouts"
            " and step count when you, or an app you gave your export token,"
            " request a day (for example your own MCP connector to Claude); it returns"
            " them to whoever asked and does not store those readings."
        ) in body

    def test_states_what_a_step_goal_reads_stores_and_sends(self, body):
        assert (
            "Only if you set a step goal for habit-reward does the server also read your"
            " sleep times and step count by itself; it then stores the dates on which you"
            " reached the goal, not the number of steps."
        ) in body
        assert (
            "sends habit-reward the habit ID and the date once you reach the goal, never"
            " the number of steps"
        ) in body

    def test_states_what_habit_reward_receives_and_when(self, body):
        assert "your habit-reward API key" in body
        assert "even when Day Forge is closed" in body
        assert "the habit ID and the date of each completion" in body

    def test_states_credentials_are_encrypted_at_rest(self, body):
        assert "encrypted at rest" in body

    def test_discloses_transcript_and_pending_summary_egress(self, body):
        assert "prior conversation" in body
        assert "server-built summary" in body
        assert "Clearing the visible thread does not delete server records" in body
        assert "clear the thread" in body.lower()

    def test_discloses_draft_history_egress(self, body):
        assert "Draft generation" in body

    def test_discloses_imported_title_redaction_and_schedule_metadata(self, body):
        assert "Imported calendar event titles are replaced with a" in body
        assert "generic label in schedule context and chat history" in body
        assert "its time and category can be used" in body
        assert "Text you enter in a" in body

    def test_discloses_task_title_egress_on_add_to_day(self, body):
        assert "not added to AI prompts until you add a task to your day" in body
        assert "sends its title to the AI provider" in body

    def test_discloses_that_a_linked_block_changes_the_task(self, body):
        assert "also through the block you added it as, sends that change" in body

    def test_states_ai_messages_are_logged_verbatim(self, body):
        assert "verbatim" in body

    def test_carries_the_google_limited_use_disclosure(self, body):
        assert "Google API Services User Data Policy" in body
        assert "Limited Use" in body

    def test_declares_google_scopes_and_read_only_access(self, body):
        assert "calendar.readonly" in body
        assert "userinfo.email" in body

    def test_explains_how_to_revoke_google_access(self, body):
        assert "myaccount.google.com/permissions" in body

    def test_covers_deletion(self, body):
        assert "Retention and deletion" in body

    def test_discloses_the_block_change_history(self, body):
        text = " ".join(body.split())
        assert "A change history of those blocks" in text
        assert "creation time) stay in the change history" in text
        assert "deletes it from the database" not in text

    def test_discloses_what_the_export_token_can_read(self, body):
        text = " ".join(body.split())
        assert "whoever holds it can read your schedule, your planning report" in text
        assert "your WHOOP summary and step count" in text
        assert "includes the titles and times of blocks you deleted" in text

    def test_cache_window_prose_matches_the_settings_it_describes(self, body):
        # The page tells readers events are cached "five minutes by default".
        # Pinning the prose to the two settings it paraphrases turns the
        # maintainer note in privacy.html into an enforced invariant: change
        # either default and this fails, instead of the policy quietly
        # becoming untrue.
        assert "five minutes by default" in body
        assert settings.GOOGLE_CACHE_TTL_SECONDS == 300
        assert settings.CALDAV_CACHE_TTL_SECONDS == 300


class TestTermsDisclosures:
    @pytest.fixture
    def body(self, client):
        return _prose(client.get("/terms/"))

    def test_disclaims_ai_output(self, body):
        assert "AI-generated content" in body

    def test_disclaims_warranties(self, body):
        assert "without warranties" in body

    def test_states_the_service_is_provided_as_is(self, body):
        assert "as is" in body.lower()

    def test_states_the_account_holder_owns_their_credentials(self, body):
        assert "responsible for keeping your password" in body

    def test_makes_no_uptime_or_backup_promise(self, body):
        assert "no uptime commitment" in body
        assert "Backups are not guaranteed" in body

    def test_links_to_the_privacy_policy(self, body):
        assert "Privacy Policy" in body
