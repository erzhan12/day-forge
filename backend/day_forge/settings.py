import os
from pathlib import Path

from dotenv import load_dotenv

from day_forge.frontend_release import DEVELOPMENT_VERSION, load_frontend_release

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

load_dotenv(PROJECT_ROOT / ".env")

DEBUG = os.environ.get("DEBUG", "1") == "1"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "django-insecure-dev-only-key-do-not-use-in-production"
    else:
        raise RuntimeError("DJANGO_SECRET_KEY environment variable is required in production.")

if DEBUG:
    ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
else:
    ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "inertia",
    "schedules",
    "templates_mgr",
    "ai",
    "analytics",
    "calendar_sync",
    "todoist_sync",
    "habitica_sync",
    "gcal_sync",
    "whoop_sync",
    "habit_reward_sync",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "common.middleware.ReleaseInertiaMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "common.middleware.InertiaIdentityMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "common.middleware.FrontendVersionMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "day_forge.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "day_forge.context_processors.vite_dev_mode",
            ],
        },
    },
]

WSGI_APPLICATION = "day_forge.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": PROJECT_ROOT / "db" / "day_forge.db",
        # Seconds a writer waits for SQLite's single writer lock before
        # "database is locked". 5 is also sqlite3's default; it is pinned here
        # so that raising it is a deliberate change. Kept short on purpose:
        # a longer wait holds the request and its thread longer, and the WHOOP
        # refresh lock is sized from it (whoop_sync PERSIST_BUDGET_SECONDS).
        # Transactions stay DEFERRED: reads must not reserve the writer. Writes
        # reserve it first (the schedule executor, common.db.write_transaction).
        "OPTIONS": {"timeout": 5},
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
FRONTEND_BUILD_DIR = Path(os.environ.get("FRONTEND_BUILD_DIR", PROJECT_ROOT / "frontend" / "dist"))
STATICFILES_DIRS = [FRONTEND_BUILD_DIR]
STATIC_ROOT = PROJECT_ROOT / "staticfiles"
# Vite content hashes use URL-safe base64 rather than Django's hex convention.
WHITENOISE_IMMUTABLE_FILE_TEST = r"/assets/[^/]+-[A-Za-z0-9_-]{8,}\.(?:js|css)$"
# WhiteNoise has no entry for .webmanifest and would serve it as
# application/octet-stream; declare the W3C media type explicitly.
WHITENOISE_MIMETYPES = {".webmanifest": "application/manifest+json"}

# Inertia
FRONTEND_RELEASE = None if DEBUG else load_frontend_release(FRONTEND_BUILD_DIR)
INERTIA_VERSION = FRONTEND_RELEASE.version if FRONTEND_RELEASE else DEVELOPMENT_VERSION
INERTIA_LAYOUT = "base.html"
INERTIA_SSR_ENABLED = False
# Login rotates the key so Back cannot restore authenticated page snapshots.
INERTIA_ENCRYPT_HISTORY = True

# CSRF for Inertia (X-XSRF-TOKEN header)
CSRF_COOKIE_NAME = "XSRF-TOKEN"
CSRF_HEADER_NAME = "HTTP_X_XSRF_TOKEN"
if DEBUG:
    CSRF_TRUSTED_ORIGINS = ["http://localhost:5173", "http://localhost:8006"]
else:
    CSRF_TRUSTED_ORIGINS = [
        h for h in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if h
    ]

# Cookie security
CSRF_COOKIE_HTTPONLY = False  # frontend JS reads XSRF-TOKEN cookie
SESSION_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31_536_000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    # TLS terminates at the shared Caddy reverse proxy, which forwards plain
    # HTTP with `X-Forwarded-Proto: https`. Without this, SECURE_SSL_REDIRECT
    # (set just above) sees every proxied request as insecure and 301-loops.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    USE_X_FORWARDED_HOST = True

# Auth
LOGIN_URL = "/accounts/login/"

# Contact address printed on the public /privacy/ and /terms/ pages. Optional:
# when empty the templates fall back to pointing the reader at the support
# address on the Google OAuth consent screen, so an unconfigured deploy never
# renders a blank or placeholder mailto link. Kept out of the source tree on
# purpose — the pages are public, so the address is published to crawlers.
LEGAL_CONTACT_EMAIL = os.environ.get("LEGAL_CONTACT_EMAIL", "").strip()

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Cache / rate-limit backend. The two AI rate-limit buckets
# (``ai_draft_rl`` / ``ai_chat_rl``, see
# ``ai.views._consume_rate_limit``) and the ``caldav_events:*`` keys both
# live in ``CACHES['default']``. Production-shaped deploys point
# ``REDIS_URL`` at a shared Redis so the counters are atomic (Redis
# ``INCR``) and global across workers. When ``REDIS_URL`` is unset we fall
# back to ``LocMemCache`` — the conventional dev backend the test suite
# assumes (pinned in ``conftest.py``). That fallback only boots cleanly
# when AI is disabled: the ``ai.E001`` system check blocks startup on an
# ineffective backend (LocMem / FileBased / Dummy) whenever a provider key
# is configured for the active LLM provider (see ``ai.llm_config``), independent
# of ``DEBUG``.
# ``.strip()`` so a whitespace-only value (stray trailing space in .env,
# or a templated/CI var that resolves to blank) falls back to LocMem and
# trips ``ai.E001`` loudly when AI is enabled — rather than selecting
# RedisCache with a blank LOCATION that only fails on the first cache hit.
# Mirrors ``ai.llm_config.any_llm_provider_key_configured()`` in ``ai/checks.py``.
REDIS_URL = os.environ.get("REDIS_URL", "").strip()
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
            # Namespace keys so a Redis shared with another app doesn't
            # collide on ``caldav_events:*`` /
            # ``todoist_tasks:*``.
            "KEY_PREFIX": "dayforge",
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        }
    }

# LLM (OpenAI-compatible; swap base URL for OpenRouter, etc.)
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-4o-mini")
LLM_REQUEST_TIMEOUT = float(os.environ.get("LLM_REQUEST_TIMEOUT", "15"))
LLM_MAX_COMMAND_CHARS = int(os.environ.get("LLM_MAX_COMMAND_CHARS", "500"))
# Heavier model used for draft generation (PRD §15.3). Defaults to gpt-4o
# (~5-10x cost of LLM_MODEL) since drafts shape a whole day from history
# and benefit from the larger context window.
LLM_DRAFT_MODEL = os.environ.get("LLM_DRAFT_MODEL", "gpt-4o")
# Per-attempt timeout (seconds) for the draft provider call only (issue #222).
# A full draft (up to ai.schemas.MAX_DRAFT_ACTIONS = 60 adds) is ~1.8k-2.9k
# output tokens, about 20-50 s at 60-100 tokens/s, so the 15 s chat
# LLM_REQUEST_TIMEOUT would cut it off. The OpenAI SDK retries a timeout
# (max_retries=2 by default), so the worst-case wall time is about three
# times this value plus backoff; the async view holds no DB lock meanwhile.
LLM_DRAFT_REQUEST_TIMEOUT = float(os.environ.get("LLM_DRAFT_REQUEST_TIMEOUT", "60"))
if LLM_DRAFT_REQUEST_TIMEOUT <= 0:
    raise ValueError(
        "LLM_DRAFT_REQUEST_TIMEOUT must be a positive number; "
        f"got {LLM_DRAFT_REQUEST_TIMEOUT!r}"
    )
# Independent fixed-window counter for the draft endpoint. Drafts are
# billed against a separate budget so a misbehaving auto-trigger loop
# can't drain the chat budget too. Default 10/hr is well above realistic
# usage (one auto + one or two manual regenerates per day).
LLM_DRAFT_RATE_LIMIT_PER_HOUR = int(
    os.environ.get("LLM_DRAFT_RATE_LIMIT_PER_HOUR", "10")
)
# Number of past schedules included in the draft context (PRD §6.2).
LLM_HISTORY_DAYS = int(os.environ.get("LLM_HISTORY_DAYS", "7"))
# Set to a writable file path to capture the rendered LLM draft user_message
# on every generate-draft call. Used by the Phase 6 Test 7 e2e script
# (frontend/scripts/playwright/draft-prompt-history-suffix.mjs) to verify
# the prompt content end-to-end without manually patching service.py. Empty
# string disables capture (default). Default-off so production deployments
# never write the prompt to disk.
LLM_DRAFT_CAPTURE_PROMPT_PATH = os.environ.get("LLM_DRAFT_CAPTURE_PROMPT_PATH", "")

# Chat (feature 0007) uses a rate-limit bucket independent from drafts,
# with the same shared-cache requirement enforced by ai.E001.
# A "task" typically takes 3-5 chat turns, so the budget is set such that
# ~12 distinct tasks/hour fit comfortably without leaving accidental
# headroom for runaway loops.
LLM_CHAT_RATE_LIMIT_PER_HOUR = int(
    os.environ.get("LLM_CHAT_RATE_LIMIT_PER_HOUR", "60")
)
# Hard cap on len(messages[]) per request. Protects against runaway
# transcript size if the client never resets the thread.
LLM_CHAT_MAX_TURNS = int(os.environ.get("LLM_CHAT_MAX_TURNS", "40"))
# Hard cap on the sum of len(content) across all messages — caps prompt
# cost regardless of how many short turns the user piles on. Default is
# 8× LLM_MAX_COMMAND_CHARS so the user can comfortably build up a
# multi-turn brief without bumping into the limit on a normal session.
LLM_CHAT_MAX_TOTAL_CHARS = int(
    os.environ.get(
        "LLM_CHAT_MAX_TOTAL_CHARS", str(LLM_MAX_COMMAND_CHARS * 8)
    )
)
# Schema caps on the model's per-turn output. Truncated provider responses
# or runaway questions surface as a parse error (502) rather than a UI
# overflow.
LLM_CHAT_MAX_ASK_CHARS = int(os.environ.get("LLM_CHAT_MAX_ASK_CHARS", "300"))
# Cap on the LLM's ``explanation`` field — applies to BOTH the chat envelope
# (feature 0007) and the shared action-envelope validator. The
# default 300 is intentionally tighter than the previous hardcoded 500 in
# ``schemas.py``; the system prompt asks for a one-sentence explanation, so
# anything beyond 300 is already a deviation from the requested format.
LLM_MAX_EXPLANATION_CHARS = int(
    os.environ.get("LLM_MAX_EXPLANATION_CHARS", "300")
)

# Validate the chat-related caps at import time so a misconfigured deploy
# fails worker boot loudly instead of silently producing degenerate
# behaviour (e.g. an unreachable rate limit, a turn cap of zero that
# rejects every request, a transcript char cap of zero that 400s every
# message). Mirrors the ``ANALYTICS_STREAK_*`` precedent below.
# Scope: only the settings introduced in feature 0007. Pre-existing LLM
# settings (``LLM_HISTORY_DAYS``,
# ``LLM_REQUEST_TIMEOUT``, etc.) are intentionally NOT validated here —
# they have shipped without validation since Phase 4 and tightening them
# in this PR would be scope creep that could break tolerated deploy
# configurations.
for _name, _value in (
    ("LLM_CHAT_RATE_LIMIT_PER_HOUR", LLM_CHAT_RATE_LIMIT_PER_HOUR),
    ("LLM_CHAT_MAX_TURNS", LLM_CHAT_MAX_TURNS),
    ("LLM_CHAT_MAX_TOTAL_CHARS", LLM_CHAT_MAX_TOTAL_CHARS),
    ("LLM_CHAT_MAX_ASK_CHARS", LLM_CHAT_MAX_ASK_CHARS),
    ("LLM_MAX_EXPLANATION_CHARS", LLM_MAX_EXPLANATION_CHARS),
):
    if _value <= 0:
        raise ValueError(
            f"{_name} must be a positive integer; got {_value!r}"
        )
del _name, _value

# ---------------------------------------------------------------------------
# CalDAV / Apple Calendar (feature 0011)
# ---------------------------------------------------------------------------
# Fernet symmetric encryption key (URL-safe base64, 32 bytes). No insecure
# default — empty value is tolerated only when DEBUG=True. The
# ``calendar_sync.E001`` system check blocks DEBUG=False startup if unset
# and ``calendar_sync.crypto`` raises ImproperlyConfigured at use time.
CALDAV_ENCRYPTION_KEY = os.environ.get("CALDAV_ENCRYPTION_KEY", "")
# Default base URL used by the connect-flow when the user doesn't provide
# one. Echoed back via GET /api/calendar/account/ so the frontend never
# hardcodes the default.
CALDAV_DEFAULT_BASE_URL = os.environ.get(
    "CALDAV_DEFAULT_BASE_URL", "https://caldav.icloud.com/"
)
# Hard cap on each CalDAV HTTP call. Same risk profile as
# LLM_REQUEST_TIMEOUT — a hung iCloud connection must not pin a worker.
CALDAV_REQUEST_TIMEOUT = float(os.environ.get("CALDAV_REQUEST_TIMEOUT", "10"))
# Per-(user, date) event-list cache window. Versioned keys (see
# calendar_sync/cache.py) keep correctness intact regardless of backend;
# the ``calendar_sync.W001`` check warns when the backend is non-shared.
CALDAV_CACHE_TTL_SECONDS = int(os.environ.get("CALDAV_CACHE_TTL_SECONDS", "300"))
CALDAV_CONNECT_RATE_LIMIT_PER_HOUR = int(
    os.environ.get("CALDAV_CONNECT_RATE_LIMIT_PER_HOUR", "20")
)
# Match the ANALYTICS_STREAK_* import-time validation pattern: fail
# loudly on a misconfigured deploy rather than silently producing
# zero-TTL caches (every request a cache miss, hammering iCloud).
if CALDAV_CACHE_TTL_SECONDS <= 0:
    raise ValueError(
        "CALDAV_CACHE_TTL_SECONDS must be a positive integer; "
        f"got {CALDAV_CACHE_TTL_SECONDS!r}"
    )
if CALDAV_CONNECT_RATE_LIMIT_PER_HOUR <= 0:
    raise ValueError(
        "CALDAV_CONNECT_RATE_LIMIT_PER_HOUR must be a positive integer; "
        f"got {CALDAV_CONNECT_RATE_LIMIT_PER_HOUR!r}"
    )
if CALDAV_REQUEST_TIMEOUT <= 0:
    raise ValueError(
        "CALDAV_REQUEST_TIMEOUT must be a positive number; "
        f"got {CALDAV_REQUEST_TIMEOUT!r}"
    )

# ---------------------------------------------------------------------------
# Todoist (feature 0020)
# ---------------------------------------------------------------------------
# Fernet symmetric encryption key (URL-safe base64, 32 bytes) for the
# personal API token at rest. No insecure default — empty is tolerated only
# when DEBUG=True. ``todoist_sync.E001`` blocks DEBUG=False startup if unset
# or malformed; ``todoist_sync.crypto`` raises ImproperlyConfigured at use.
TODOIST_ENCRYPTION_KEY = os.environ.get("TODOIST_ENCRYPTION_KEY", "")
# API host — analog of CALDAV_DEFAULT_BASE_URL. Default is the real API host
# (NOT the developer.todoist.com docs host, which 404s/returns HTML).
# service.py builds every request URL from this base.
TODOIST_BASE_URL = os.environ.get(
    "TODOIST_BASE_URL", "https://api.todoist.com/api/v1"
)
# Hard cap on each Todoist HTTP call. Same risk profile as
# CALDAV_REQUEST_TIMEOUT — a hung connection must not pin a worker.
TODOIST_REQUEST_TIMEOUT = float(os.environ.get("TODOIST_REQUEST_TIMEOUT", "10"))
# Per-(user, date) task-list cache window. Versioned keys (see
# todoist_sync/cache.py) keep correctness regardless of backend; the
# ``todoist_sync.W001`` check warns when the backend is non-shared.
TODOIST_CACHE_TTL_SECONDS = int(os.environ.get("TODOIST_CACHE_TTL_SECONDS", "300"))
TODOIST_CONNECT_RATE_LIMIT_PER_HOUR = int(
    os.environ.get("TODOIST_CONNECT_RATE_LIMIT_PER_HOUR", "20")
)
# Same import-time positive-value guards as the CALDAV_* block: fail loudly
# on a misconfigured deploy (ValueError, NOT ImproperlyConfigured).
if TODOIST_CACHE_TTL_SECONDS <= 0:
    raise ValueError(
        "TODOIST_CACHE_TTL_SECONDS must be a positive integer; "
        f"got {TODOIST_CACHE_TTL_SECONDS!r}"
    )
if TODOIST_CONNECT_RATE_LIMIT_PER_HOUR <= 0:
    raise ValueError(
        "TODOIST_CONNECT_RATE_LIMIT_PER_HOUR must be a positive integer; "
        f"got {TODOIST_CONNECT_RATE_LIMIT_PER_HOUR!r}"
    )
if TODOIST_REQUEST_TIMEOUT <= 0:
    raise ValueError(
        "TODOIST_REQUEST_TIMEOUT must be a positive number; "
        f"got {TODOIST_REQUEST_TIMEOUT!r}"
    )

# ---------------------------------------------------------------------------
# Habitica (feature 0024)
# ---------------------------------------------------------------------------
HABITICA_ENCRYPTION_KEY = os.environ.get("HABITICA_ENCRYPTION_KEY", "")
HABITICA_CLIENT_ID = os.environ.get("HABITICA_CLIENT_ID", "")
HABITICA_BASE_URL = os.environ.get(
    "HABITICA_BASE_URL", "https://habitica.com/api/v3"
).rstrip("/")
HABITICA_REQUEST_TIMEOUT = float(os.environ.get("HABITICA_REQUEST_TIMEOUT", "10"))
HABITICA_CACHE_TTL_SECONDS = int(os.environ.get("HABITICA_CACHE_TTL_SECONDS", "300"))
HABITICA_CONNECT_RATE_LIMIT_PER_HOUR = int(
    os.environ.get("HABITICA_CONNECT_RATE_LIMIT_PER_HOUR", "20")
)
if HABITICA_CACHE_TTL_SECONDS <= 0:
    raise ValueError(
        "HABITICA_CACHE_TTL_SECONDS must be a positive integer; "
        f"got {HABITICA_CACHE_TTL_SECONDS!r}"
    )
if HABITICA_CONNECT_RATE_LIMIT_PER_HOUR <= 0:
    raise ValueError(
        "HABITICA_CONNECT_RATE_LIMIT_PER_HOUR must be a positive integer; "
        f"got {HABITICA_CONNECT_RATE_LIMIT_PER_HOUR!r}"
    )
if HABITICA_REQUEST_TIMEOUT <= 0:
    raise ValueError(
        "HABITICA_REQUEST_TIMEOUT must be a positive number; "
        f"got {HABITICA_REQUEST_TIMEOUT!r}"
    )

# ---------------------------------------------------------------------------
# User-customizable categories (feature 0063 / 0064 follow-up)
# ---------------------------------------------------------------------------
# Per-user fixed-window budget for category *mutations* (POST create,
# PATCH/DELETE detail, POST swap on /api/user/categories/*). One shared
# counter (``category_mutation_rl:<user_id>``) bounds all four write verbs;
# GET reads are never counted. Higher than the 20/hr connect budgets because
# category edits are cheap, self-scoped operations a user runs interactively
# while reorganizing — 60/hr still blocks scripted abuse. Same import-time
# positive-value guard as the *_CONNECT_RATE_LIMIT_PER_HOUR settings.
CATEGORY_MUTATION_RATE_LIMIT_PER_HOUR = int(
    os.environ.get("CATEGORY_MUTATION_RATE_LIMIT_PER_HOUR", "60")
)
if CATEGORY_MUTATION_RATE_LIMIT_PER_HOUR <= 0:
    raise ValueError(
        "CATEGORY_MUTATION_RATE_LIMIT_PER_HOUR must be a positive integer; "
        f"got {CATEGORY_MUTATION_RATE_LIMIT_PER_HOUR!r}"
    )

# Background external-task refresh while the left task rail is open.
# ``0`` disables polling; default 60 seconds.
#
# The 0024 plan locked this at 10s, but the poll calls ``refreshTasks``, which
# sends ``refresh=1`` and therefore BYPASSES the server cache on every tick.
# Habitica costs two upstream calls per tick (``type=todos`` + ``type=dailys``),
# so 10s meant 12 calls/min per open tab against Habitica's ~30/min per-user
# limit — two tabs came close, three exceeded it, and there is no client-side
# backoff to recover from the resulting 429s. 60s gives 2 calls/min/tab, which
# stays safe with several tabs open while keeping polled data genuinely fresh
# (the alternative — dropping ``refresh=1`` — would cap freshness at the 300s
# cache TTL and make polling largely pointless).
EXTERNAL_TASKS_POLL_INTERVAL_SECONDS = int(
    os.environ.get("EXTERNAL_TASKS_POLL_INTERVAL_SECONDS", "60")
)
if EXTERNAL_TASKS_POLL_INTERVAL_SECONDS < 0:
    raise ValueError(
        "EXTERNAL_TASKS_POLL_INTERVAL_SECONDS must be a non-negative integer; "
        f"got {EXTERNAL_TASKS_POLL_INTERVAL_SECONDS!r}"
    )

# ---------------------------------------------------------------------------
# Google Calendar (feature 0022)
# ---------------------------------------------------------------------------
# OAuth 2.0 Web-application client credentials, issued in the Google Cloud
# console. ``GOOGLE_OAUTH_CLIENT_SECRET`` is never logged; the redirect URI is
# server-config only (never client-provided). All four are a hard boot
# dependency in production — ``gcal_sync.E001`` blocks DEBUG=False startup if
# the token key OR any of these client vars is unset, even if no user has
# connected Google. An optional-Google staging env must set all four or stay
# DEBUG=True.
GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
GOOGLE_OAUTH_REDIRECT_URI = os.environ.get("GOOGLE_OAUTH_REDIRECT_URI", "")
# Fernet symmetric key (URL-safe base64, 32 bytes) for refresh/access tokens
# at rest. No insecure default — empty is tolerated only when DEBUG=True;
# ``gcal_sync.E001`` blocks DEBUG=False startup if unset or malformed, and
# ``gcal_sync.crypto`` raises ImproperlyConfigured at use time.
GOOGLE_OAUTH_TOKEN_KEY = os.environ.get("GOOGLE_OAUTH_TOKEN_KEY", "")
# REST base + OAuth endpoints — analogs of CALDAV_DEFAULT_BASE_URL. service.py
# builds every request URL from these so a self-hosted proxy ships without a
# code change.
GOOGLE_CALENDAR_API_BASE = os.environ.get(
    "GOOGLE_CALENDAR_API_BASE", "https://www.googleapis.com/calendar/v3"
)
GOOGLE_OAUTH_TOKEN_URI = os.environ.get(
    "GOOGLE_OAUTH_TOKEN_URI", "https://oauth2.googleapis.com/token"
)
GOOGLE_OAUTH_AUTH_URI = os.environ.get(
    "GOOGLE_OAUTH_AUTH_URI", "https://accounts.google.com/o/oauth2/v2/auth"
)
# Space-separated read-only scopes. ``calendar.readonly`` covers calendarList
# enumeration + events read and CANNOT write; ``openid`` + ``userinfo.email``
# make Google return a verifiable id_token carrying ``sub`` + ``email`` for
# account identity. Request the CANONICAL scope strings (not the short ``email``
# alias) so the requested set equals Google's returned set and oauthlib does
# not raise "Scope has changed". Parsed internally with ``.split()`` so each
# scope flows separately through ``Flow.from_client_config(..., scopes=...)``.
GOOGLE_OAUTH_SCOPE = os.environ.get(
    "GOOGLE_OAUTH_SCOPE",
    "https://www.googleapis.com/auth/calendar.readonly "
    "openid https://www.googleapis.com/auth/userinfo.email",
)
# Hard cap on each Google HTTP call (mirror CALDAV_REQUEST_TIMEOUT) — a hung
# connection must not pin a worker.
GOOGLE_REQUEST_TIMEOUT = float(os.environ.get("GOOGLE_REQUEST_TIMEOUT", "10"))
# Per-(user, account, date) event-list cache window. Versioned keys (see
# gcal_sync/cache.py) keep correctness regardless of backend; the
# ``gcal_sync.W001`` check warns when the backend is non-shared.
GOOGLE_CACHE_TTL_SECONDS = int(os.environ.get("GOOGLE_CACHE_TTL_SECONDS", "300"))
# Same import-time positive-value guards as the CALDAV_*/TODOIST_* blocks:
# fail loudly on a misconfigured deploy (ValueError, NOT ImproperlyConfigured).
if GOOGLE_CACHE_TTL_SECONDS <= 0:
    raise ValueError(
        "GOOGLE_CACHE_TTL_SECONDS must be a positive integer; "
        f"got {GOOGLE_CACHE_TTL_SECONDS!r}"
    )
if GOOGLE_REQUEST_TIMEOUT <= 0:
    raise ValueError(
        "GOOGLE_REQUEST_TIMEOUT must be a positive number; "
        f"got {GOOGLE_REQUEST_TIMEOUT!r}"
    )

# ---------------------------------------------------------------------------
# WHOOP (feature 0107)
# ---------------------------------------------------------------------------
# OAuth client of the WHOOP developer app. Optional at boot, unlike Google:
# with all four empty WHOOP is disabled; once any is set, ``whoop_sync.E001``
# requires all four and a valid Fernet key. The redirect URI is server config
# only. The token key is WHOOP's own Fernet key (never shared with another
# provider); rotating it means reconnecting WHOOP.
WHOOP_OAUTH_CLIENT_ID = os.environ.get("WHOOP_OAUTH_CLIENT_ID", "")
WHOOP_OAUTH_CLIENT_SECRET = os.environ.get("WHOOP_OAUTH_CLIENT_SECRET", "")
WHOOP_OAUTH_REDIRECT_URI = os.environ.get("WHOOP_OAUTH_REDIRECT_URI", "")
WHOOP_OAUTH_TOKEN_KEY = os.environ.get("WHOOP_OAUTH_TOKEN_KEY", "")
# Fixed provider endpoints and scopes (not env-configurable).
WHOOP_OAUTH_AUTH_URI = "https://api.prod.whoop.com/oauth/oauth2/auth"
WHOOP_OAUTH_TOKEN_URI = "https://api.prod.whoop.com/oauth/oauth2/token"
WHOOP_API_BASE = "https://api.prod.whoop.com/developer"
WHOOP_OAUTH_SCOPE = "offline read:recovery read:cycles read:sleep read:workout"
WHOOP_USER_AGENT = "day-forge"
# Hard cap on each WHOOP HTTP call; also sizes the refresh lock.
WHOOP_REQUEST_TIMEOUT = float(os.environ.get("WHOOP_REQUEST_TIMEOUT", "10"))
if WHOOP_REQUEST_TIMEOUT <= 0:
    raise ValueError(
        "WHOOP_REQUEST_TIMEOUT must be a positive number; "
        f"got {WHOOP_REQUEST_TIMEOUT!r}"
    )

# ---------------------------------------------------------------------------
# habit-reward (feature 0131)
# ---------------------------------------------------------------------------
# Fernet key for the users' habit-reward API keys. Optional at boot: empty keeps
# the feature off; ``habit_reward_sync.E001`` rejects a malformed value.
HABIT_REWARD_ENCRYPTION_KEY = os.environ.get("HABIT_REWARD_ENCRYPTION_KEY", "")
HABIT_REWARD_BASE_URL = os.environ.get("HABIT_REWARD_BASE_URL", "https://habitreward.org").rstrip(
    "/"
)
if not HABIT_REWARD_BASE_URL.startswith("https://"):
    # Every request carries the user's API key.
    raise ValueError("HABIT_REWARD_BASE_URL must start with https://")
HABIT_REWARD_REQUEST_TIMEOUT = float(os.environ.get("HABIT_REWARD_REQUEST_TIMEOUT", "10"))
if HABIT_REWARD_REQUEST_TIMEOUT <= 0:
    raise ValueError(
        "HABIT_REWARD_REQUEST_TIMEOUT must be a positive number; "
        f"got {HABIT_REWARD_REQUEST_TIMEOUT!r}"
    )

# Analytics / streak. Validated at import time so a misconfigured value
# fails the worker boot loudly instead of silently producing ``streak=0``
# forever. ``ANALYTICS_STREAK_THRESHOLD`` is the per-day completion ratio
# required for a day to count toward the streak; ``ANALYTICS_STREAK_WINDOW_DAYS``
# caps the backward calendar walk so an old account doesn't trigger an
# O(account-age) scan.
ANALYTICS_STREAK_THRESHOLD = float(os.environ.get("ANALYTICS_STREAK_THRESHOLD", "0.8"))
if not (0.0 <= ANALYTICS_STREAK_THRESHOLD <= 1.0):
    raise ValueError(
        "ANALYTICS_STREAK_THRESHOLD must be a float in [0.0, 1.0]; "
        f"got {ANALYTICS_STREAK_THRESHOLD!r}"
    )
ANALYTICS_STREAK_WINDOW_DAYS = int(os.environ.get("ANALYTICS_STREAK_WINDOW_DAYS", "30"))
if ANALYTICS_STREAK_WINDOW_DAYS <= 0:
    raise ValueError(
        "ANALYTICS_STREAK_WINDOW_DAYS must be a positive integer; "
        f"got {ANALYTICS_STREAK_WINDOW_DAYS!r}"
    )
