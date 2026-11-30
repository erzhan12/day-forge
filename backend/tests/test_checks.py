"""Tests for the schedules app's system checks."""

from unittest.mock import patch

import pytest
from ai.checks import (
    error_draft_capture_in_production,
    error_locmem_cache_with_ai_in_production,
)
from django.test import override_settings
from schedules.checks import (
    warn_ineffective_cache_for_connect_rate_limits,
    warn_sqlite_in_production,
)

LOCMEM = "django.core.cache.backends.locmem.LocMemCache"
FILEBASED = "django.core.cache.backends.filebased.FileBasedCache"
DUMMY = "django.core.cache.backends.dummy.DummyCache"
REDIS = "django.core.cache.backends.redis.RedisCache"
MEMCACHED = "django.core.cache.backends.memcached.PyMemcacheCache"


class TestLocmemCacheProductionError:
    def test_fires_even_when_debug_true(self):
        """A misconfigured prod with DEBUG=True must not silently bypass
        the rate-limiter check; AI-enabled + LocMem fires regardless of
        DEBUG mode."""
        with override_settings(
            DEBUG=True,
            LLM_API_KEY="sk-test",
            CACHES={"default": {"BACKEND": LOCMEM}},
        ):
            errors = error_locmem_cache_with_ai_in_production(app_configs=None)
        assert len(errors) == 1
        assert errors[0].id == "ai.E001"

    def test_silent_when_ai_disabled(self):
        """No LLM_API_KEY → no AI traffic → no rate-limit bypass risk."""
        with override_settings(
            DEBUG=False,
            LLM_API_KEY="",
            CACHES={"default": {"BACKEND": LOCMEM}},
        ):
            assert error_locmem_cache_with_ai_in_production(app_configs=None) == []

    def test_silent_when_api_key_is_whitespace(self):
        """A whitespace-only key is effectively unset — don't false-alarm."""
        with override_settings(
            DEBUG=False,
            LLM_API_KEY="   ",
            CACHES={"default": {"BACKEND": LOCMEM}},
        ):
            assert error_locmem_cache_with_ai_in_production(app_configs=None) == []

    def test_silent_when_anthropic_key_only_but_provider_openrouter(self, monkeypatch):
        """A stray ANTHROPIC_API_KEY must not trip E001 when provider is OpenRouter."""
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        with override_settings(
            DEBUG=False,
            LLM_API_KEY="",
            CACHES={"default": {"BACKEND": LOCMEM}},
        ):
            assert error_locmem_cache_with_ai_in_production(app_configs=None) == []

    @pytest.mark.django_db
    def test_fires_when_anthropic_provider_and_anthropic_key_only(self, monkeypatch):
        from ai.llm_config import get_llm_provider_config
        from ai.models import LlmProviderConfig

        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        row = get_llm_provider_config()
        row.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        row.save()
        with override_settings(
            DEBUG=False,
            LLM_API_KEY="",
            CACHES={"default": {"BACKEND": LOCMEM}},
        ):
            errors = error_locmem_cache_with_ai_in_production(app_configs=None)
        assert len(errors) == 1
        assert errors[0].id == "ai.E001"

    def test_silent_on_shared_cache_backend(self):
        """Genuinely-shared, atomic backends (Redis / Memcached) are
        silent; only ineffective backends (LocMem / FileBased / Dummy)
        trip ai.E001. (After feature 0015 hardened the check, "any
        non-LocMem backend" is no longer presumed shared — FileBased and
        Dummy now fire too.)"""
        with override_settings(
            DEBUG=False,
            LLM_API_KEY="sk-test",
            CACHES={"default": {"BACKEND": REDIS}},
        ):
            assert error_locmem_cache_with_ai_in_production(app_configs=None) == []

    def test_silent_on_memcached_backend(self):
        """PyMemcacheCache is shared + atomic across workers — must stay
        silent, same as Redis."""
        with override_settings(
            DEBUG=False,
            LLM_API_KEY="sk-test",
            CACHES={"default": {"BACKEND": MEMCACHED}},
        ):
            assert error_locmem_cache_with_ai_in_production(app_configs=None) == []

    def test_errors_when_prod_plus_locmem_plus_ai(self):
        """DEBUG=False + LLM_API_KEY set + LocMem is a blocking case."""
        with override_settings(
            DEBUG=False,
            LLM_API_KEY="sk-test",
            CACHES={"default": {"BACKEND": LOCMEM}},
        ):
            errors = error_locmem_cache_with_ai_in_production(app_configs=None)
        assert len(errors) == 1
        err = errors[0]
        assert err.id == "ai.E001"
        assert "ineffective" in err.msg
        assert "LocMemCache" in err.msg
        assert "Redis" in (err.hint or "")

    def test_errors_when_prod_plus_filebased_plus_ai(self):
        """FileBasedCache has no atomic cross-worker incr (file locks ≠
        Redis INCR), so it must also trip ai.E001. This is the regression
        feature 0015 fixes — FileBased was the silent default before."""
        with override_settings(
            DEBUG=False,
            LLM_API_KEY="sk-test",
            CACHES={"default": {"BACKEND": FILEBASED}},
        ):
            errors = error_locmem_cache_with_ai_in_production(app_configs=None)
        assert len(errors) == 1
        err = errors[0]
        assert err.id == "ai.E001"
        assert "ineffective" in err.msg
        assert "FileBasedCache" in err.msg
        assert "Redis" in (err.hint or "")

    def test_errors_when_dummy_plus_ai(self):
        """DummyCache stores nothing, so every counter read is a miss —
        also ineffective for rate limiting. Fires regardless of DEBUG."""
        with override_settings(
            DEBUG=True,
            LLM_API_KEY="sk-test",
            CACHES={"default": {"BACKEND": DUMMY}},
        ):
            errors = error_locmem_cache_with_ai_in_production(app_configs=None)
        assert len(errors) == 1
        err = errors[0]
        assert err.id == "ai.E001"
        assert "DummyCache" in err.msg


class TestDraftCaptureProductionError:
    def test_silent_when_path_unset(self):
        """Default-off — no error when LLM_DRAFT_CAPTURE_PROMPT_PATH is empty."""
        with override_settings(DEBUG=False, LLM_DRAFT_CAPTURE_PROMPT_PATH=""):
            assert error_draft_capture_in_production(app_configs=None) == []

    def test_silent_when_setting_not_defined(self, monkeypatch, settings):
        """An old .env that doesn't define LLM_DRAFT_CAPTURE_PROMPT_PATH at
        all must not crash the check. ``getattr(settings, ..., "")`` defends
        in depth in case an early-boot path hits the check before settings
        finish loading.

        Uses ``monkeypatch.delattr`` (auto-restored at teardown) instead of
        a raw ``del`` so the absent-attribute state can't leak into
        unrelated tests in the same session.
        """
        settings.DEBUG = False
        monkeypatch.delattr(settings, "LLM_DRAFT_CAPTURE_PROMPT_PATH")
        assert not hasattr(settings, "LLM_DRAFT_CAPTURE_PROMPT_PATH")
        assert error_draft_capture_in_production(app_configs=None) == []

    def test_silent_when_debug_true(self):
        """Dev mode + path set is the intended testing flow — no error."""
        with override_settings(
            DEBUG=True,
            LLM_DRAFT_CAPTURE_PROMPT_PATH="/tmp/draft_prompt_test7.txt",
        ):
            assert error_draft_capture_in_production(app_configs=None) == []

    def test_errors_when_prod_with_path_set(self):
        """DEBUG=False + path set = blocking. The msg / hint must name
        the env var so the operator can resolve without spelunking."""
        with override_settings(
            DEBUG=False,
            LLM_DRAFT_CAPTURE_PROMPT_PATH="/tmp/draft_prompt_test7.txt",
        ):
            errors = error_draft_capture_in_production(app_configs=None)
        assert len(errors) == 1
        err = errors[0]
        assert err.id == "ai.E002"
        assert "LLM_DRAFT_CAPTURE_PROMPT_PATH" in err.msg
        assert "DEBUG=False" in err.msg
        assert "LLM_DRAFT_CAPTURE_PROMPT_PATH" in (err.hint or "")


class TestSqliteProductionWarning:
    def test_silent_when_debug_true(self):
        """In dev mode (DEBUG=True) the check is a no-op even on SQLite."""
        with override_settings(DEBUG=True):
            assert warn_sqlite_in_production(app_configs=None) == []

    def test_warns_when_debug_false_on_sqlite(self):
        """DEBUG=False + SQLite is the production-like footgun we surface."""
        with override_settings(DEBUG=False):
            warnings = warn_sqlite_in_production(app_configs=None)
        assert len(warnings) == 1
        warning = warnings[0]
        assert warning.id == "schedules.W001"
        assert "SQLite" in warning.msg
        assert "writer lock" in warning.msg
        assert "revision" in warning.msg
        assert "controlled conflict" in warning.msg

    def test_silent_when_debug_false_on_postgres(self):
        """On non-SQLite vendors the check should not fire."""
        with override_settings(DEBUG=False):
            with patch(
                "schedules.checks.connections"
            ) as mock_connections:
                mock_connections.__getitem__.return_value.vendor = "postgresql"
                warnings = warn_sqlite_in_production(app_configs=None)
        assert warnings == []


class TestConnectRateLimitCacheWarning:
    """schedules.W002: connect rate-limit counters on an ineffective cache
    backend (feature 0036 follow-up). Fires DEBUG=False on LocMem/FileBased/
    Dummy; silent on shared backends and in DEBUG."""

    @pytest.mark.parametrize("backend", [LOCMEM, FILEBASED, DUMMY])
    def test_w002_fires_on_each_ineffective_backend(self, backend):
        with override_settings(DEBUG=False, CACHES={"default": {"BACKEND": backend}}):
            warnings = warn_ineffective_cache_for_connect_rate_limits(None)
        assert len(warnings) == 1
        warning = warnings[0]
        assert warning.id == "schedules.W002"
        # Lock the operational guidance so a reworded-but-wrong message is
        # caught: the msg must name the per-provider setting family AND the
        # three distinct failure modes (a regression to a flat
        # "all per-worker" summary drops the Dummy/FileBased nuance), and
        # the hint must offer both shared/atomic backends.
        assert "CONNECT_RATE_LIMIT_PER_HOUR" in warning.msg
        assert "LocMemCache" in warning.msg
        assert "DummyCache" in warning.msg and "disabled" in warning.msg
        assert "FileBasedCache" in warning.msg and "non-atomic" in warning.msg
        assert "RedisCache" in warning.hint
        assert "PyMemcacheCache" in warning.hint

    @pytest.mark.parametrize("backend", [REDIS, MEMCACHED])
    def test_w002_silent_on_shared_backend(self, backend):
        with override_settings(DEBUG=False, CACHES={"default": {"BACKEND": backend}}):
            assert warn_ineffective_cache_for_connect_rate_limits(None) == []

    def test_w002_silent_when_debug_true(self):
        with override_settings(DEBUG=True, CACHES={"default": {"BACKEND": LOCMEM}}):
            assert warn_ineffective_cache_for_connect_rate_limits(None) == []

    def test_w002_silent_when_backend_key_absent(self):
        """Known gap: a CACHES['default'] with no BACKEND key reads as ""
        (not in the ineffective set), so the check stays silent even though
        Django would fall back to LocMemCache. Pinned to document the
        behaviour; no fix intended (matches the sibling app checks)."""
        with override_settings(DEBUG=False, CACHES={"default": {"LOCATION": "/tmp"}}):
            assert warn_ineffective_cache_for_connect_rate_limits(None) == []
