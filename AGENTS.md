# AGENTS.md

Guidance for coding agents working in Day Forge. Read `tasks/lessons.md` at the start of a session. Check the worktree before editing because local refactor work may be uncommitted.

## Current project

Day Forge runs on Django 5 and Python 3.14 with SQLite and `uv`. The frontend uses Vue 3, TypeScript, Inertia.js, and Vite. Production runs the Django ASGI app with uvicorn; see `deployment/README.md` for the deployment runbook. Redis is required whenever AI is enabled, including local development. Preserve the startup checks and provider/privacy guards described in the matching rule file and README.

## Commands

From the repository root:

- Install dependencies: `make install` (`uv sync` and `npm ci --no-audit --no-fund`).
- Apply existing migrations: `make migrate`. Use `make makemigrations` only when changing models.
- Create an admin user: `make superuser`.
- Seed templates for an existing user: `make seed SEED_USER=username`. `SEED_USER` is required; the target fails before Django starts when it is empty.
- Start development servers in separate terminals: `make run` (Django on port 8006) and `make frontend-dev` (Vite on port 5173).
- Run local application checks: `make check`. This runs backend lint, the missing-migration check and tests, `npm run type-check`, frontend tests, and `make spec-check` (OpenSpec strict validation plus anchor check; needs the `openspec` 2.0.0 CLI).
- Build production frontend assets: `make frontend-build`.

The reusable PR/deploy workflow in `.github/workflows/ci.yml` also runs `npm audit --omit=dev --audit-level=high`, a production build, and a deployment SSH pinning check. See `README.md` for local equivalents. Playwright smoke scripts may contact external services; read `frontend/scripts/playwright/README.md` before running them. They share test-user rate limits and run serially.

## Current architecture

- `backend/day_forge/`: Django settings, URLs, and ASGI entry point.
- `backend/schedules/`: schedules, blocks, API, revision guarded mutations, planning, and persistence.
- `backend/templates_mgr/`: templates, rules, preferences, and the seed command.
- `backend/ai/`: chat and draft services, request validation, and AI interaction records.
- `backend/analytics/`: current daily statistics and reviewed snapshots.
- `backend/{calendar_sync,gcal_sync,todoist_sync,habitica_sync,whoop_sync,habit_reward_sync}/`: external integrations; `backend/common/` holds shared infrastructure.
- `frontend/src/pages/`: Inertia pages for login, schedule, settings, and analytics.
- `frontend/src/composables/useSchedulePageController.ts`: schedule page state and mutation owner; `useScheduleRevision.ts` holds the canonical revision and blocks.
- `backend/tests/` and `frontend/tests/`: application tests.

`openspec/specs/` holds the per-capability behavior specs; new features and other behavior-changing work add an OpenSpec change next to their numbered plan (see `docs/features/README.md`). `docs/ARCHITECTURE.md` maps the current code. `docs/api.md` defines the API. `docs/features/README.md` explains the status of feature plans. `PHASES.md` is the original roadmap and is historical; tracked work is in GitHub Issues, and `tasks/todo.md` keeps open decisions that span features.

## Rules

Development rules live in `.claude/rules/`. Codex does not load them by path, so always read `workflow.md`, then the file for the area you change:

| Area / paths | Rule file |
| --- | --- |
| OpenSpec, `docs/features/`, spec anchors | `.claude/rules/openspec.md` |
| `deployment/`, `.github/`, Docker, Caddy, static assets | `.claude/rules/repo-deploy.md` |
| Schedule mutations, revisions, window validation | `.claude/rules/schedule-writes.md` |
| Analytics, review snapshots, notes, streak | `.claude/rules/analytics.md` |
| Daily export, planning report and the personal export token | `.claude/rules/export.md` |
| `backend/ai/`, chat, draft, pending intent, replay guard | `.claude/rules/ai-safety.md` |
| Page ownership, Undo, Inertia release, theme bootstrap | `.claude/rules/frontend-undo.md` |
| Calendar, Google, Todoist, Habitica, WHOOP, habit-reward, external rail | `.claude/rules/integrations.md` |
| PiP, notifications, Dark 4a, Settings typography | `.claude/rules/ui.md` |
| Playwright smoke, seeders, SQLite lock tests | `.claude/rules/testing.md` |
| Environment variables, legal pages, key-rotation notes | `.claude/rules/project.md` |

Add new pitfalls to the matching rule file; [RULES.md](RULES.md) is only the index. Historical decisions are in [docs/archive/RULES_HISTORY.md](docs/archive/RULES_HISTORY.md). Files with `paths:` load automatically in Claude Code for matching files; `workflow.md` is always loaded.

## Workflow

Define the task, research the code and the matching rule file, then present a plan and get confirmation before changing code. When you learn a pitfall or a non-obvious contract, add it briefly (with file paths) to the matching `.claude/rules/<area>.md` file and remove rules that no longer apply.

## Task tracking (GitHub Issues + Trello)
- **Technical tasks, bugs, security findings, cleanup, review findings, deferred P2/P3, and PR-linked work** go to **GitHub Issues** in this repository. Before starting non-trivial work, find the matching GitHub issue (or create one if none exists).
- Every GitHub Issue (bugs, tech debt, deferred P2/P3, review findings, nightly-queue findings) gets its own card on the Trello board **Projects** (`https://trello.com/b/PKAlh7cS/projects`). The card has 1–3 lines and a link to the Issue, with labels for the repo (`day-forge`) and priority (P0–P3). Trello cards and GitHub Issues match one-to-one; details live only in the Issue. Large features and ideas also live on this board.
- **Branch naming & PR linking:** Use category prefixes `feature/`, `fix/`, `docs/`, or `chores/` (plural `chores/`, not `chore/`), including the GitHub issue number where applicable (e.g., `fix/123-short-slug`, `feature/45-short-slug`, `chores/78-cleanup`). Reference the issue in the PR body with `Fixes #N` when the PR completes it or `Refs #N` when partial.
- **Legacy task ids in PRs:** If the work comes from an older Linear task or a Trello card, also put its `YER-NNN` in the PR body next to `Fixes #N` / `Refs #N`, so the GitHub/Trello/Linear sync can link the PR to that issue and card.
- **Deferred review findings** (P2/P3, follow-ups): create a GitHub issue in this repository (short problem + where in code + link to the PR comment) and include its `#N` in the report. Each Issue gets its own Trello card on **Projects**: 1–3 lines + a link to the Issue, with labels for `day-forge` and P0–P3. Trello cards and Issues match one-to-one; details live only in the Issue.
