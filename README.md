<p align="center"><img src="frontend/public/logo.svg" alt="Day Forge logo" width="160"></p>

# Day Forge

Day Forge is a daily schedule assistant with templates, manual editing, AI chat and drafts, external calendar and task integrations, and daily reviews.

- **Backend:** Django 5.x, Python 3.14, SQLite, managed with [`uv`](https://github.com/astral-sh/uv)
- **Frontend:** Vue 3 + TypeScript + Inertia.js, served via Vite
- **AI:** OpenAI-compatible chat-completions (configurable model/base URL)

The production image starts `day_forge.asgi:application` with uvicorn. The WSGI/sync gunicorn warning in older feature plans applies to other runners, not the deployment in `deployment/`.

## Prerequisites

- Python 3.14 (pinned in `.python-version`)
- [`uv`](https://docs.astral.sh/uv/) for Python dependency management
- Node.js 22.24.0 and npm for the frontend (the CI version; supported: 22.22.2+, 24.15.0+, or 26+)
- (Optional) Docker + Docker Compose

## Quick Start (Local)

Day Forge needs two terminals in development. Django serves the API on port 8006; Vite serves the frontend on port 5173 and proxies API calls to Django.

```bash
# One-time setup
make install
make migrate
make superuser
make seed SEED_USER=your_username
```

```bash
# Terminal 1: Django backend
make run
```

```bash
# Terminal 2: Vite dev server
make frontend-dev
```

Then visit **http://localhost:5173/** and log in.

- Admin (templates, rules, schedules): http://localhost:8006/admin/
- API reference: [docs/api.md](docs/api.md)

## Quick Start (Docker)

```bash
docker compose build
docker compose run web uv run python manage.py migrate
docker compose run web uv run python manage.py createsuperuser
docker compose run web uv run python manage.py seed_templates --user your_username
docker compose up
```

The root Docker stack runs the development server with `DEBUG=1`. The production stack is in `deployment/`.

## Deploy

The deployment configuration targets `dayforge.habitreward.org` on the shared habitreward droplet behind Caddy. The Deploy workflow calls the same validation workflow used by pull requests, then builds and pushes a container image, deploys it over pinned SSH, and probes the HTTPS login page. The [deployment runbook](deployment/README.md) covers host setup, secrets, rollback, and backups. [Feature 0016](docs/features/0016_deploy_PLAN.md) records the original deployment design.

Production assets use content-hashed filenames and a release ID baked into the image. Deploy passes the Git SHA as the frontend build argument. Manual image builds must provide `--build-arg RELEASE_VERSION=<commit-sha>`. A standalone `DEBUG=0` run needs `make frontend-build` first; use `RELEASE_VERSION=<commit-sha> make frontend-build` to identify backend-only changes as a new release. See [the release verification report](docs/FRONTEND_RELEASE_VERIFICATION.md) for old-tab and rollback behavior.

## Configuration

Day Forge reads configuration from environment variables. The most common ones:

| Variable | Purpose | Default |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Django secret key (required in production) | insecure dev fallback |
| `DEBUG` | `1` for dev, `0` for production | `1` |
| `ALLOWED_HOSTS` | Comma-separated hostnames (production only) | — |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated origins incl. scheme (production only) | — |
| `REDIS_URL` | Cache / rate-limit backend (`RedisCache`). **Required when AI is enabled** — non-blank `LLM_API_KEY` (OpenRouter) or admin Anthropic provider with `ANTHROPIC_API_KEY` (`ai.E001`); LocMem fallback otherwise. | — |
| `LLM_API_KEY` | OpenAI-compatible API key for OpenRouter / default provider. Empty ⇒ OpenRouter AI returns 503 unless admin selects Anthropic and `ANTHROPIC_API_KEY` is set. Manual editing still works. | — |
| `ANTHROPIC_API_KEY` | Direct Anthropic API key when Django admin **LLM provider configuration** sets provider to Anthropic. Ignored for OpenRouter; setting it alone does not enable AI. | — |
| `LLM_BASE_URL` | OpenAI-compatible base URL | `https://api.openai.com/v1` |
| `LLM_MODEL` | Model used by chat (env fallback when admin chat model is blank) | `gpt-4o-mini` |
| `LLM_DRAFT_MODEL` | Model used by `generate-draft` (env fallback when admin draft model is blank) | `gpt-4o` |
| `LLM_CHAT_MAX_TOKENS` | Optional chat output token cap (env fallback when admin `chat_max_tokens` is blank) | omit on wire |
| `LLM_DRAFT_MAX_TOKENS` | Optional draft output token cap (env fallback when admin `draft_max_tokens` is blank) | omit on wire (Anthropic uses 8192 when unset) |
| `LLM_REQUEST_TIMEOUT` | Hard timeout for chat LLM HTTP calls (seconds) | `15` |
| `LLM_DRAFT_REQUEST_TIMEOUT` | Hard timeout for the draft LLM call (seconds); a full draft takes longer than a chat reply | `60` |
| `LLM_DRAFT_RATE_LIMIT_PER_HOUR` | Per-user limit on `/generate-draft/` | `10` |
| `LLM_CHAT_RATE_LIMIT_PER_HOUR` | Per-user limit on `/chat/` | `60` |
| `ANALYTICS_STREAK_THRESHOLD` | Daily completion ratio needed for streak credit | `0.8` |

The full list (history days, chat caps, schema caps, capture-prompt path, etc.) lives in [.claude/rules/project.md](.claude/rules/project.md).

> **Set `REDIS_URL` when AI is enabled.** The AI rate-limit counters live in `CACHES['default']`; Redis (Django's built-in `RedisCache`) makes them atomic and shared across workers via Redis `INCR`. The Django system check `ai.E001` blocks startup on an ineffective cache backend (`LocMemCache` / `FileBasedCache` / `DummyCache`) whenever a resolved provider API key is configured (`LLM_API_KEY` for OpenRouter, or `ANTHROPIC_API_KEY` when admin selects Anthropic), **independent of `DEBUG`**. `REDIS_URL` is **required for AI-enabled deploys** and recommended otherwise (shared rate limits + CalDAV event-cache perf); when unset, Day Forge falls back to per-process `LocMemCache`, which only boots cleanly with AI disabled. For production, use a TLS-enabled Redis URL (`rediss://…`) with auth in the connection string per your provider's docs, and keep credentials out of version control.

### LLM provider configuration (admin)

Operators can edit the singleton **LLM provider configuration** in Django admin (`/admin/ai/llmproviderconfig/`, feature 0116). API keys stay in the environment only.

| Admin field | Purpose |
| --- | --- |
| `llm_provider` | `openrouter` (default) or `anthropic` |
| `chat_model`, `draft_model` | Per-purpose model ids |
| `chat_request_timeout`, `draft_request_timeout` | Seconds (blank → matching `LLM_*_TIMEOUT` env, then code default) |
| `chat_max_tokens`, `draft_max_tokens` | Output caps (blank → `LLM_CHAT_MAX_TOKENS` / `LLM_DRAFT_MAX_TOKENS` when set, else omit / Anthropic default) |
| `reasoning_effort` | Shared effort: blank (omit on wire), `low`, `medium`, or `high` — OpenRouter sends `reasoning: {effort}`; Anthropic sends `output_config: {effort}` |

**Precedence:** for each setting, non-blank admin value wins, then the matching environment variable, then the code default in `settings.py` / provider defaults.

**Wire shapes:** OpenRouter chat completions use `temperature=0`. Since feature 0124 they send the strict JSON Schema response format (`response_format: json_schema` with `strict: true` and `provider.require_parameters: true`) when the model's OpenRouter catalog entry lists `structured_outputs`; otherwise, or after the provider rejects the schema, they fall back to the JSON object response format (`json_object`). Anthropic Messages API calls **must not** send `temperature` (Anthropic SDK 2.8+ rejects it). See [docs/features/0116_PLAN.md](docs/features/0116_PLAN.md).

## Development

```bash
# Backend
uv run python backend/manage.py runserver 8006              # Dev server
uv run python backend/manage.py runserver 8006 --noreload   # No autoreload (debuggers, manual smoke)
make makemigrations               # Only when models change
make migrate                      # Apply existing migrations
make seed SEED_USER=your_username

# Frontend
cd frontend && npm run dev          # Vite dev server (HMR)
cd frontend && npm run build        # Production build

# Lint / type-check
uv run ruff check backend/ mcp_server/
uv run ruff check backend/ --fix
cd frontend && npm run type-check
```

## Testing

```bash
# Backend (pytest)
uv run pytest backend/tests/ -q
uv run pytest backend/tests/test_file.py -v

# Frontend (vitest)
cd frontend && npm test
```

Backend fixtures use a fast password hasher configured only in `backend/tests/conftest.py`. API tests use `force_login`; login and password-seeding tests request `production_password_hashers` to exercise real password verification. A separate test loads production settings in a fresh Python process to check that the fast hasher cannot leak into the application configuration.

Pull requests run `.github/workflows/ci.yml`. Deployment calls the same workflow before building or publishing an image. It checks backend lint and tests, frontend types and tests, the production build, production npm vulnerabilities, and deployment SSH host-key pinning. PR checks have read-only repository access and do not require deployment secrets. Configure required checks in GitHub separately after the workflow has run.

To run the application checks locally from the repository root:

```bash
make check
make frontend-build
npm --prefix frontend audit --omit=dev --audit-level=high
```

`make check` runs backend lint, a check that every model change has a migration, backend tests, frontend type checking and tests, and `make spec-check`, which validates `openspec/` strictly and checks every spec anchor against the code. It needs the OpenSpec CLI: `npm install -g @fission-ai/openspec@2.0.0`. The separate build and audit commands above cover the remaining application checks from CI. A separate weekly workflow, `.github/workflows/dependency-audit.yml`, checks the production Python packages for known vulnerabilities. The CI workflow also checks SSH host-key pinning in `.github/workflows/deploy.yml`.

End-to-end Playwright scripts are documented in [frontend/scripts/playwright/README.md](frontend/scripts/playwright/README.md). Some scripts call the real LLM or external providers and create data. Read the script guide before running `make e2e`.

An iPhone widget with the day's WHOOP steps, for the Scriptable app, is in [scripts/scriptable](scripts/scriptable/README.md).

## Architecture

```
backend/
  day_forge/          Django project (settings, URLs, ASGI/WSGI)
  schedules/          Schedule and block APIs, mutation planning and persistence
  templates_mgr/      Templates, rules, preferences, seed command
  ai/                 Chat and draft services, AIInteraction audit records
  analytics/          Current statistics and reviewed snapshots
  common/             Shared integration and HTTP infrastructure
  *_sync/             Calendar and task integrations
  tests/              pytest test suite
frontend/
  src/pages/          Inertia page components (Login, Schedule, Settings, Analytics)
  src/components/     Reusable Vue components
  src/composables/    Schedule page owner, revision state, integrations, AI
  src/utils/          theme.ts, themes.ts, etc.
db/                   SQLite database (gitignored)
docs/
  api.md              JSON API reference
  features/           Feature plans and reviews; see features/README.md
```

## Key Documents

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): current code map and data flow.
- [RULES.md](RULES.md): index of current invariants in `.claude/rules/`.
- [docs/api.md](docs/api.md): JSON API reference.
- [tasks/todo.md](tasks/todo.md): open decisions that span features (tracked work is in GitHub Issues). [docs/REFACTORING_PLAN.md](docs/REFACTORING_PLAN.md): refactor status.
- [tasks/lessons.md](tasks/lessons.md): bugs and corrections to review before coding.
- [docs/features/README.md](docs/features/README.md): how to read historical feature plans and reviews.
- [PHASES.md](PHASES.md) and [day_forge_prd.md](day_forge_prd.md): original roadmap and product requirements.

## Privacy Notes

- User commands and chat turns are logged to `AIInteraction` for audit (PRD §6.5). Avoid entering passwords or API keys in prompts.
- Fresh chat commands send the prior client transcript as untrusted provider context. Bound clarifications send the latest turn and a server-owned pending summary instead. Clear the thread before discussing anything sensitive. The UI keeps its thread in memory; the server retains audit records, durable receipts and pending-intent data. See [the pending-intent contract](docs/AI_PENDING_INTENT.md).
- Prior client turns are flattened into a single user-role message under an "Untrusted prior transcript" header. They are not forwarded as privileged `assistant` messages. `backend/tests/test_ai_service_chat.py` covers this boundary.
