---
paths:
  - "deployment/**"
  - ".github/**"
  - "Dockerfile"
  - "docker-compose.yml"
  - ".dockerignore"
  - "frontend/public/**"
  - "backend/templates/base.html"
  - "backend/day_forge/settings.py"
  - "backend/day_forge/asgi.py"
  - "docs/features/0060_PLAN.md"
  - "backend/scripts/backup_sqlite.py"
  - "backend/scripts/habit_reward_worker.py"
  - "backend/tests/test_backup_sqlite.py"
---

## Repository, secrets, and deployment

Secrets, GitHub Actions SHA pins, the image-retention CI check, and the no-merge-without-instruction rule live in [workflow.md](workflow.md).

- Production is the `deployment/` stack. TLS terminates at Caddy, so the forwarded-proto setting and production health-check headers are required. Build Vite assets and run `collectstatic` before serving them through WhiteNoise. Files in `frontend/public/` become public static assets; links in `backend/templates/base.html` need working development and production URLs. See `deployment/README.md`.
- The production Caddy config is deployed from the habit_reward repository, and its deploy overwrites manual server edits. A routing change in `deployment/caddy/dayforge.caddy` (`/mcp*` → `:8009`, catch-all → `:8006`) needs a matching pull request there, merged and deployed before the Day Forge deploy that depends on it; never hand-edit Caddy on the server. A 404 from `/mcp/health` most likely means that route is missing upstream. See step 4 of `deployment/README.md`.
- SQLite is the supported production database for this single-host deploy (#223): local disk only (never NFS), one uvicorn worker, short write transactions with no network calls inside. The `backup` compose service runs `backend/scripts/backup_sqlite.py daemon` from the web image with `entrypoint` overridden, because the web entrypoint runs `migrate` and `collectstatic`. Keep that script stdlib-only (no Django import). Backups go through SQLite's backup API into `data/backups/` (on-host only, by the owner's choice); never `cp` the live file, since commits can still be in `-wal`. Restore steps: `deployment/README.md` § Backups.
- The `habit_reward` compose service (feature 0131) follows the same pattern: web image, own `entrypoint`, stdlib-only loop in `backend/scripts/habit_reward_worker.py`. It starts `manage.py sync_habit_reward` as a child process per run, so Django's memory is free between runs on the 1 GB server. It writes to the database: stop it together with `web` and `backup` before a restore.
- A red `Dependency audit` run (weekly, and on pull requests that change `uv.lock`) means a production Python package has a known vulnerability. Upgrade only that package with `uv lock -P <name>`; a full `uv lock --upgrade` also brings major versions nobody asked for. If no fixed version exists, add `--ignore-vuln` with a reason and a review date. `urllib3-future` (from `caldav`) copies itself over `urllib3` at the first Python start, and the audit knows no advisories for it: upgrade both together and read its changelog. `backend/tests/test_dependency_contracts.py` covers stored tokens and Google sign-in, which other tests mock. `pytest` stays below 9.2, which breaks tests that change settings.
