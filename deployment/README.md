# Deploying day-forge

Target: `dayforge.habitreward.org` on the shared habitreward DigitalOcean droplet,
behind the central Caddy that already lives in the **habit_reward** repo's compose.

The production image starts `day_forge.asgi:application` with uvicorn. The Deploy workflow calls `.github/workflows/ci.yml` before image build and push. That reusable workflow runs backend lint and tests, frontend type checking and tests, a production build, a production dependency audit, and the SSH host-key pinning check. The Docker entrypoint applies existing migrations and collects static files on each start; it does not create migrations. Run `make makemigrations` during development when models change and include the resulting migration files in the image.

## First deploy order (blocking)

Complete **before** expecting a green CI health-check:

1. DNS A record (`dayforge` → droplet IP)
2. GitHub Actions secrets (below)
3. Droplet firewall + **DOCKER-USER** iptables (restrict public `:8006`; ufw alone is insufficient)
4. **Bind-mount ownership** — `sudo chown -R 1000:1000 "$DEPLOY_PATH/data" "$DEPLOY_PATH/staticfiles"` (container uid `app` = 1000; required for SQLite + collectstatic)
5. **Central Caddy block** in habit_reward + reload (§4 below)
6. Push to `main` or run **Deploy** workflow manually

Steps 1–5 are required: the workflow's HTTPS probe hits Caddy, not the app port
directly. §3b bind-mount ownership is a **one-time** host prep step before first deploy.

## One-time setup

### 1. DNS (Namecheap)
Add an **A record**: host `dayforge` → the droplet's public IP. (Subdomain of
`habitreward.org`, so it inherits the zone.)

### 2. GitHub Actions secrets (repo → Settings → Secrets → Actions)
| Secret | Example / note |
|---|---|
| `SSH_PRIVATE_KEY` | deploy key for the droplet |
| `SERVER_HOST` | droplet public IP |
| `SSH_KNOWN_HOSTS` | verified pinned SSH host key(s), keyed by the exact `SERVER_HOST` value |
| `SSH_USER` | e.g. `deploy` — must own `$DEPLOY_PATH` and be able to `mkdir`/`scp` there (see §3b one-time `chown`) |
| `DEPLOY_PATH` | e.g. `/home/deploy/day-forge` |
| `DJANGO_SECRET_KEY` | 50+ random chars |
| `ALLOWED_HOSTS` | `dayforge.habitreward.org` |
| `CSRF_TRUSTED_ORIGINS` | `https://dayforge.habitreward.org` |
| `CALDAV_ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `TODOIST_ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `HABITICA_ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `HABITICA_CLIENT_ID` | maintainer Habitica user ID for the `x-client` header (`{HABITICA_CLIENT_ID}-DayForge`) |
| `EXTERNAL_TASKS_POLL_INTERVAL_SECONDS` | external task + calendar background refresh interval in seconds; default `60`, set `0` to disable |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` / `GOOGLE_OAUTH_REDIRECT_URI` | from the Google Cloud console OAuth (Web) client; redirect URI = `https://dayforge.habitreward.org/api/calendar/google/callback/` |
| `GOOGLE_OAUTH_TOKEN_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `LLM_API_KEY` | OpenRouter key (required for OpenRouter-backed AI) |
| `LLM_BASE_URL` | `https://openrouter.ai/api/v1` |
| `LLM_MODEL` | OpenRouter model id (command/chat) |
| `LLM_DRAFT_MODEL` | OpenRouter model id (draft) |
| `ANTHROPIC_API_KEY` | **Optional.** Direct Anthropic key when Django admin **LLM provider configuration** uses provider `anthropic`. Unset ⇒ deploy unchanged; OpenRouter stays on `LLM_API_KEY`. Deploy never fails when this secret is empty. Wholesale `.env` rewrite — omit in CI erases any previous value on the droplet. |
| `HABIT_REWARD_ENCRYPTION_KEY` | **Optional.** Fernet key for the stored habit-reward API keys (feature 0131), generated like the ones above. Unset ⇒ the feature is off and the deploy is unchanged. Wholesale `.env` rewrite: omit in CI erases it on the droplet. |
| `DJANGO_SUPERUSER_USERNAME` / `_EMAIL` / `_PASSWORD` | admin login — `$` and `'` are fine (CI writes single-quoted `.env` with `\'` escaping) |

> `CALDAV_ENCRYPTION_KEY` is **required** for a `DEBUG=0` boot even if nobody uses
> Apple Calendar (`calendar_sync.E001` blocks startup otherwise).
> `TODOIST_ENCRYPTION_KEY` is also **required** for a `DEBUG=0` boot even if nobody
> uses Todoist (`todoist_sync.E001` blocks startup otherwise).
> `HABITICA_ENCRYPTION_KEY` and `HABITICA_CLIENT_ID` are **required** for a
> `DEBUG=0` boot even if nobody uses Habitica (`habitica_sync.E001` blocks startup
> otherwise).
> **LLM routing (feature 0116):** provider family, per-purpose models, timeouts,
> `chat_max_tokens` / `draft_max_tokens`, and shared `reasoning_effort` live in the
> singleton Django admin row. Env vars above remain fallbacks when admin fields are
> blank. Anthropic calls omit `temperature`; OpenRouter keeps `temperature=0`. See
> [README configuration](../README.md#llm-provider-configuration-admin).
>
> Polling was renamed from `TODOIST_POLL_INTERVAL_SECONDS` to
> `EXTERNAL_TASKS_POLL_INTERVAL_SECONDS`; unset env now defaults to `60`, so set
> `EXTERNAL_TASKS_POLL_INTERVAL_SECONDS=0` explicitly to keep polling off.
> **All four** `GOOGLE_OAUTH_*` vars (client id, client secret, redirect uri, token
> key) are **required** for a `DEBUG=0` boot even if nobody connects Google
> Calendar — `gcal_sync.E001` blocks startup if any is unset/malformed (a
> stricter divergence from CalDAV/Todoist, whose checks cover only the
> encryption key). A Google-less prod env must still set all four.

#### `SSH_KNOWN_HOSTS` host-key pin

**Pin the Ed25519 key alone (recommended):** modern OpenSSH always offers it, and one
verified line is easy to inspect and rotate. Capture exactly that one key **once** to a
file, using the exact value stored in `SERVER_HOST`, and fingerprint **that same file** —
never a second live scan (re-scanning would fingerprint a different capture than the one
you paste, so an intermittent on-path attacker could poison the stored line while a later
clean scan passes the check):

```bash
ssh-keyscan -t ed25519 "$SERVER_HOST" > /tmp/dayforge_known_hosts   # capture ONCE, ed25519 only
ssh-keygen -lf /tmp/dayforge_known_hosts                            # fingerprint the captured file
```

Read the authoritative fingerprint **on the droplet itself** — reached via an
already-trusted SSH session or, if you have no prior trusted connection, the provider
console (DigitalOcean web console):

```bash
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Compare only the `SHA256:…` field of each fingerprint (the trailing comment differs —
the captured line is keyed by IP, the droplet's `.pub` carries a host comment — so the
full lines will not be byte-identical even for a matching key). The `SHA256:…` values
must match before you paste the **exact contents of `/tmp/dayforge_known_hosts`** (the
single verified `<ip> ssh-ed25519 AAAA...` line) into the secret. Do not capture the key
over an untrusted network and pin it without this check — that only bakes in TOFU once.

Only pin ECDSA/RSA in addition if the client might negotiate them; if you do, scan those
types **into the same file** and **verify every added line's `SHA256:` fingerprint**
against the droplet's `/etc/ssh/ssh_host_ecdsa_key.pub` / `ssh_host_rsa_key.pub` before
pasting. Never paste an unverified line — an unverified ECDSA/RSA entry captured over a
hostile network becomes a second, un-attested trust anchor, reintroducing the TOFU gap
this pin removes.

Each entry's host field must be the exact `SERVER_HOST` string used by the workflow
(the droplet IP on implicit port 22); hostname-keyed or `[host]:port` entries will not
match and will block deployment. Hashed (`ssh-keyscan -H`) entries are supported, but
plaintext IP entries are easier to inspect and rotate. Runtime `ssh-keyscan` is
forbidden in the deploy workflow.

Treat host-key rotation like `SSH_PRIVATE_KEY` rotation, in this order:

1. On the droplet, regenerate the host keys (`sudo rm /etc/ssh/ssh_host_*_key* && sudo
   ssh-keygen -A`) and **reload sshd so the new keys take effect** (`sudo systemctl
   restart ssh`) — until sshd restarts it keeps serving the *old* key from memory.
2. Recapture from a trusted machine and verify the new fingerprints (same capture-once /
   fingerprint-the-file / compare-`SHA256` procedure as above).
3. Replace the `SSH_KNOWN_HOSTS` secret with the new line(s).
4. Run the next deployment.

Between the sshd restart (step 1) and the secret update (step 3) the droplet presents a
key the pinned secret does not list, so any deploy in that window **fails closed** at
host-key verification — this is the intended safety behavior, not a bug. Keep the window
short (do steps 1–3 back to back) and avoid triggering a deploy mid-rotation.

Provision `SSH_KNOWN_HOSTS` **before the first deploy**: the deploy job's very first
remote action (the §3b `mkdir`/`chown` directory setup over SSH) already runs under the
pinned host key, so a missing pin fails the job before any droplet setup happens.

### Droplet host ports (habit_reward shared VPS)

Other apps on the same droplet already bind these published ports — pick a free one for any new service:

| Port | Service |
|---|---|
| 8001 | fitness-challenge |
| 8002 | lang_bot |
| 8006 | day_forge_web |
| 8007 | progrev-stories |
| 8008 | lexi_web |
| **8009** | **day_forge_mcp** (this app's MCP proxy) |

Do not republish day-forge MCP on 8007 — that port belongs to progrev-stories.

### 3. Restrict public access to `:8006` and `:8009` (ufw + DOCKER-USER)

The web container publishes `8006:8006` on `0.0.0.0` so the central Caddy can reach
`host.docker.internal:8006` via the Docker bridge gateway. The MCP proxy (feature 0089)
likewise publishes `8009:8009` for `host.docker.internal:8009`. **Do not** switch either
to `127.0.0.1:…` as the primary fix — on Linux, Caddy in habit_reward's compose
reaches the host through the bridge gateway, not loopback, and localhost-only binds
break the Caddy → app path.

**UFW alone is not enough:** Docker publishes ports through iptables (`DOCKER` chain)
and traffic to `droplet-ip:8006` / `:8009` often bypasses ufw entirely. Keep ufw for
SSH/80/443, then add **DOCKER-USER** rules (evaluated before Docker's own ACCEPT rules):

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp
sudo ufw deny 8006/tcp        # belt-and-suspenders; pair with DOCKER-USER below
sudo ufw deny 8009/tcp
sudo ufw enable

# Allow established/related, loopback, and Docker-private-source → host :8006/:8009
# (Caddy path). habit_reward's central Caddy runs on a Compose `br-*` bridge, NOT
# `docker0` — use source-CIDR allow (covers default bridge + user-defined compose
# networks). Drop other inbound to those ports (internet scanners).
sudo iptables -I DOCKER-USER 1 -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN
sudo iptables -I DOCKER-USER 2 -i lo -j RETURN
sudo iptables -I DOCKER-USER 3 -s 172.16.0.0/12 -p tcp --dport 8006 -j RETURN
sudo iptables -I DOCKER-USER 4 -p tcp --dport 8006 -j DROP
sudo iptables -I DOCKER-USER 5 -s 172.16.0.0/12 -p tcp --dport 8009 -j RETURN
sudo iptables -I DOCKER-USER 6 -p tcp --dport 8009 -j DROP

# Persist across reboot (pick what the droplet already uses):
#   Debian/Ubuntu: sudo apt install -y iptables-persistent && sudo netfilter-persistent save
#   or document equivalent in habit_reward's droplet runbook.
```

**Verify from off-host** (laptop, not SSH'd into the droplet):

```bash
curl -s -o /dev/null -w "%{http_code}\n" --max-time 5 http://<DROPLET_IP>:8006/accounts/login/
curl -s -o /dev/null -w "%{http_code}\n" --max-time 5 http://<DROPLET_IP>:8009/mcp/health
# Expected: timeout or connection refused — NOT 200/301 from the containers.

curl -fsS -o /dev/null -w "%{http_code}\n" https://dayforge.habitreward.org/accounts/login/
curl -fsS https://dayforge.habitreward.org/mcp/health
# Expected: 200 / {"status":"ok"} — Caddy → host.docker.internal:8006/:8009 still works.
```

### 3b. Bind-mount permissions

The container runs as **uid 1000** (`app`). Ensure `$DEPLOY_PATH/data` (and
`staticfiles`) are writable by that uid on the host, e.g.:

```bash
mkdir -p "$DEPLOY_PATH/data" "$DEPLOY_PATH/staticfiles"
sudo chown -R 1000:1000 "$DEPLOY_PATH/data" "$DEPLOY_PATH/staticfiles"
```

### 4. Wire the subdomain into the central Caddy (habit_reward repo)
The central Caddy is deployed from the habit_reward repository
(`deployment/caddy/Caddyfile`). Its deploy re-extracts the committed file, so
anything edited by hand on the droplet is dropped the next time Caddy is
deployed there. **Never hand-edit Caddy on the server.**

For a first-time setup, open a pull request in habit_reward that adds a
`dayforge.habitreward.org` block based on `deployment/caddy/dayforge.caddy`,
and let that repository's Caddy deploy apply it.

`deployment/caddy/dayforge.caddy` is the reference for Day Forge's routing. The
habit_reward block may differ in its other directives (`tls`, `handle_errors`,
log format), but these two routes must match:

- `handle /mcp*` → `host.docker.internal:8009` (MCP container)
- catch-all `handle` → `host.docker.internal:8006` with
  `header_up X-Forwarded-Proto https` (Django)

Every routing change in `dayforge.caddy` needs a matching pull request in
habit_reward, merged and deployed there **before** the Day Forge deploy that
depends on it. habit_reward's Caddy deploy reloads Caddy; do not reload by hand
with a locally edited file.

If `/mcp/health` returns a 404 while `/accounts/login/` returns 200, the
`/mcp*` route is most likely missing from the central Caddyfile, so the request
fell through to Django. Compare the two files and fix it with a pull request in
habit_reward.

## Deploying

Push to `main` or run the **Deploy** workflow manually. Shared CI validation must pass before the workflow builds and pushes **two** images to GHCR (`day-forge:<sha>` and `day-forge-mcp:<sha>`). The deploy job connects over pinned SSH, writes `.env` (including `DOCKER_IMAGE` and `DOCKER_IMAGE_MCP` — the file is rewritten wholesale, so omit = erase), then runs `docker compose pull` and `docker compose up -d`. The final job checks `https://dayforge.habitreward.org/accounts/login/` and `/mcp/health`, and prints the HTTP status when the MCP probe fails. The `/mcp*` route lives in habit_reward's central Caddyfile, not in this repository; see [step 4](#4-wire-the-subdomain-into-the-central-caddy-habit_reward-repo) for the rule that keeps it in step with `deployment/caddy/dayforge.caddy`, and [docs/mcp.md](../docs/mcp.md) for the server itself.

After the containers start, the deploy removes old local Day Forge images for
both `DOCKER_IMAGE` and `DOCKER_IMAGE_MCP`. For each repo it keeps the running
SHA-tagged image and the two newest SHA-tagged images for rollback. The `latest`
tag, manually named tags, and images from other apps are left alone. Cleanup errors are logged without failing the deploy; the next
deploy retries. GHCR tags are unaffected. Check host usage with `df -h /` and
`docker system df` after deployment.

### Verifying GitHub Actions upgrades

Keep actions pinned to full commit SHAs and compare each pin with the upstream
release tag. A successful PR validation run exercises `setup-uv`, but the
`docker/login-action` step runs during Deploy's `build-and-push` job. After
upgrading it, wait for image publication, deployment and the HTTPS health-check.

Claude Code Review intentionally skips draft, fork and Dependabot PRs. A green
validation check on an action-update PR therefore does not prove the reviewer
works. After a Claude action upgrade, use an eligible non-draft PR in this
repository, check the action version in its workflow log, and confirm that the
reviewer actually posts its result. A documentation-only PR can provide this
check when no eligible PR is open; keep the existing workflow guards intact.

The Claude action pins the PR revision it reviews. If the branch changes while
the action is preparing its checkout, it can reject the outdated run. Check
the run for the latest head instead of treating an older result as current.

## Frontend release identity

The frontend build receives `RELEASE_VERSION` from the workflow's full Git SHA. Vite embeds it in the JS bundle and writes `.vite/release.json`; Django uses that packaged identity for Inertia and API compatibility checks. Production startup refuses missing or incomplete build assets. Runtime `.env` does not select the release identity.

For a manual image build from a clean checkout matching the chosen commit:

```sh
docker build -f deployment/docker/Dockerfile --build-arg RELEASE_VERSION=<commit-sha> -t day-forge:<commit-sha> .
```

Use the same image for backend and frontend. Keep the baked metadata directory with the image; it is read from `frontend/dist`, not the staticfiles bind mount. Content-hashed files receive immutable cache headers. Returning to an earlier image restores its identity and asset references, even while newer hashed files remain in staticfiles.

An old tab refreshes on its next Inertia navigation. A stale JSON request returns `409 frontend_outdated` before its view executes; the new UI offers Reload and warns about unsent text. The action is not repeated automatically. Legacy headerless writes are also refused. See [the local release rehearsal](../docs/FRONTEND_RELEASE_VERIFICATION.md).

## Rollback

On the droplet, pin the previous image tag in `.env` (`DOCKER_IMAGE=...`) and run
`docker compose pull && docker compose up -d`.

Images older than the scheduled backups (issue #223) do not contain
`scripts/backup_sqlite.py`, so the `backup` service restarts in a loop on them.
After rolling back that far, run `docker compose stop backup`; the next deploy
starts it again. The same holds for `habit_reward` on images older than feature
0131's second part, which lack `scripts/habit_reward_worker.py`: run
`docker compose stop habit_reward`.

Check schema compatibility before returning an older image. An image rollback
does not reverse migrations or undo writes made after deployment. Do not run a
backward migration on the working database merely to match an older tag. If a
release needs database restoration, plan for writes made since the backup.

### Rolling back across the block history (feature 0140)

Keep `schedules_timeblockevent` and migration `schedules.0015`. An older image
works on this schema, but it records no changes, and its Undo gives blocks new
IDs, so the history has a gap for that time. It also cannot delete an account
that has block events: the delete fails on the foreign key and rolls back.
Delete the account after returning to the newer image.

Keep migration `schedules.0016` too. Its two planning columns have database
defaults, so an older image can still create settings rows.

### Rolling back across the durable-chat boundary (PR #252)

Keep `ai_chatrequest` and migration `ai.0007_chatrequest` when rolling back the
image. Never reverse this migration after request identities have been used.
A pre-252 image does not implement durable request recovery, even if the table
is still present. Set `LLM_API_KEY=` for that temporary rollback and recreate the
web container. Manual schedule writes remain available; AI returns 503. Do not
retry unresolved AI turns through the old protocol. Restore the configured key
when returning to a release that supports durable request IDs, then recover the
original frozen request. The frontend-version guard rejects a new bundle's writes
against the old release, but a freshly loaded old bundle cannot enforce the new
chat contract itself.

The isolated rehearsal verifies migration 0006 → 0007, exact HTTP replay, a
different-body conflict, AI-disabled image rollback, preserved receipts and manual
writes, and replay after returning to the new image. Build an old image from
`7a86acac2b83d1ced1485292de8a0b3b222a895d` and a new image from the desired release,
using the production Dockerfile and each source commit's full `RELEASE_VERSION`.
Then run:

```sh
uv run python deployment/scripts/rehearse_chat_requests.py \
  --source-db db/day_forge.db --output-dir /tmp/day-forge-chat-rehearsal-example \
  --old-image day-forge-rehearsal:pr252-old \
  --old-version 7a86acac2b83d1ced1485292de8a0b3b222a895d \
  --new-image day-forge-rehearsal:pr252-new --new-version <new-image-commit-sha>
```

The source must be a local SQLite file. The runner backs it up without changing
it and requires a new private directory under `/tmp`. To create a real pending
migration from an already-migrated source, it reverses 0007 only in the sandbox
and only when that copied request table is empty; otherwise it refuses the run.
The copied database, secrets and logs stay private. Only sanitized `evidence.json`
belongs in the report. Containers use uvicorn, Redis and an internal network with
a fixed local AI fixture; no paid provider calls or production connections occur.
Only the proxy is exposed on `127.0.0.1:8010`. Containers stop after the run.

PR #245 adds no migration. Rollback to PR #244 retains saved writes, but that old
backend has no frontend-version API guard. Refresh open tabs before continuing
to write after returning to a pre-245 image. Two releases with the new guard
negotiate stale tabs in both directions.

### Container rehearsal on a database copy

The pending-intent boundary adds `ai.0008_pendingintent`. Keep this table when
rolling back an image. A release without `ai/pending_intents.py` cannot enforce
saved continuation scopes, even if it supports durable request IDs. Pause AI
with `LLM_API_KEY=` while running that older release, and restore the key only
after returning to compatible code. A reverse migration deletes saved intents;
it is not part of image rollback. The [post-PR262 report](../docs/POST_PR262_RELEASE_VERIFICATION.md)
records the published-release checks, defects and the corrected container run.

Build old/new images with their immutable `RELEASE_VERSION` values. Set
`OLD_IMAGE`, `NEW_IMAGE`, `OLD_RELEASE` and `NEW_RELEASE` to those images and
their baked-in versions, then run:

```sh
uv run python deployment/scripts/rehearse_pending_intents.py \
  --source-db db/day_forge.db --output-dir /tmp/day-forge-pending-rehearsal-example \
  --old-image "$OLD_IMAGE" --old-version "$OLD_RELEASE" \
  --new-image "$NEW_IMAGE" --new-version "$NEW_RELEASE"
```

The runner shares the existing isolated Compose harness and fixed provider. It
checks `ai.0007 → ai.0008`, restart, open-scope replay, image rollback with paused
AI, a write during rollback, stale continuation, partial accepted IDs and
reupgrade. Regression probes cover derived endpoints, an omitted question and
relative placement. The unpatched PR262 image fails the start-only probe.
If the source already has `0008`, only its private copy may reverse that
migration, after verifying the intent table is empty. A nonempty table is
rejected. Live SQL checks run inside the web container so they use its journal.
The previous release already supports durable requests: its paused AI request
legitimately adds a terminal 503 receipt; existing receipts must remain unchanged.

### Gap preference migration and image rollback

`rehearse_block_gap.py` checks `templates_mgr.0005 → 0006`, the follow-up
database default in `0007`, saved values 0/10/20, restart, old-image writes,
first preferences creation by old code, and reupgrade. It uses a pre-0006
local backup and refuses a source that already has the gap column. It never
reverses migrations to discard customized gaps. AI and polling stay disabled;
no provider service is configured.

Keep the migrated schema during image rollback. Migration `0007` is necessary
before returning to code predating PR #265: that code omits the new NOT NULL
column on INSERT. Its first preferences creation otherwise returns 500.
The database default supplies 10 while retaining stored 0/20 for reupgrade.
The old app still uses its fixed 10-minute policy and does not expose the gap.

Build the exact source revisions from the [recorded gap rehearsal](../docs/BLOCK_GAP_MIGRATION_REHEARSAL.md)
using the production Dockerfile and the matching `RELEASE_VERSION`:

```sh
GAP_BUILD_ROOT=$(mktemp -d /tmp/day-forge-gap-build-XXXXXX)
GAP_OLD_RELEASE=560e03fbdd7757eb872f0535710d24a1ea622c0e
GAP_NEW_RELEASE=592d8483dd90eec9a1a9a75ada9d8012cca15853
mkdir "$GAP_BUILD_ROOT/old" "$GAP_BUILD_ROOT/new"
git archive "$GAP_OLD_RELEASE" | tar -x -C "$GAP_BUILD_ROOT/old"
git archive "$GAP_NEW_RELEASE" | tar -x -C "$GAP_BUILD_ROOT/new"
docker build -f "$GAP_BUILD_ROOT/old/deployment/docker/Dockerfile" \
  --build-arg RELEASE_VERSION="$GAP_OLD_RELEASE" \
  -t day-forge-rehearsal:gap-before-265 "$GAP_BUILD_ROOT/old"
docker build -f "$GAP_BUILD_ROOT/new/deployment/docker/Dockerfile" \
  --build-arg RELEASE_VERSION="$GAP_NEW_RELEASE" \
  -t day-forge-rehearsal:gap-db-default "$GAP_BUILD_ROOT/new"
docker pull redis:7-alpine
docker pull caddy:2-alpine
uv run python deployment/scripts/rehearse_block_gap.py \
  --source-db /path/to/pre-gap-backup.sqlite3 \
  --output-dir /tmp/day-forge-gap-rehearsal-new \
  --old-image day-forge-rehearsal:gap-before-265 --old-version "$GAP_OLD_RELEASE" \
  --new-image day-forge-rehearsal:gap-db-default --new-version "$GAP_NEW_RELEASE" \
  --port 8014
```

The source is read through SQLite's backup API. Original row hashes compare
all legacy columns across AddField; gap values are verified independently.
Only the proxy has a host port, bound to loopback. Containers/networks stop
on success and failure. The output directory retains private database copies,
secrets and logs for inspection; remove it after retaining sanitized evidence.

### Original release rehearsal images

Start Docker and build the images before running the rehearsal. GHCR images may
require separate package-read credentials; local builds use the same production
Dockerfile. These commands use PR #244, PR #245, and a second release identity
of the PR #245 source:

```sh
mkdir /tmp/day-forge-pr244-source
git archive a0fed3845f1bf01b6f50f9f0100f4355faaeec64 | tar -x -C /tmp/day-forge-pr244-source
mkdir /tmp/day-forge-pr245-source
git archive afc94f658f4f09e293bfd922fdc6aca271da8ffb | tar -x -C /tmp/day-forge-pr245-source
docker build -f /tmp/day-forge-pr244-source/deployment/docker/Dockerfile \
  -t day-forge-rehearsal:pr244 /tmp/day-forge-pr244-source
docker build -f /tmp/day-forge-pr245-source/deployment/docker/Dockerfile \
  --build-arg RELEASE_VERSION=afc94f658f4f09e293bfd922fdc6aca271da8ffb \
  -t day-forge-rehearsal:pr245 /tmp/day-forge-pr245-source
docker build -f /tmp/day-forge-pr245-source/deployment/docker/Dockerfile \
  --build-arg RELEASE_VERSION=rehearsal-compatible \
  -t day-forge-rehearsal:compatible /tmp/day-forge-pr245-source
docker pull redis:7-alpine
docker pull caddy:2-alpine
uv run python deployment/scripts/rehearse_release.py \
  --source-db db/day_forge.db --output-dir /tmp/day-forge-rehearsal-example \
  --old-image day-forge-rehearsal:pr244 \
  --new-image day-forge-rehearsal:pr245 \
  --new-version afc94f658f4f09e293bfd922fdc6aca271da8ffb \
  --compatible-image day-forge-rehearsal:compatible \
  --compatible-version rehearsal-compatible
```

Build PR #245 from its exact source when reproducing the recorded release. Do
not label later application code with that SHA. Use a new output directory under
`/tmp`; the runner refuses to overwrite one. It reads the source through SQLite's
backup API and writes only inside the private output directory. The source can
be a local database or an already-downloaded backup; it is never a production
connection.

The runner starts uvicorn with the image entrypoint, real Redis, a shared
staticfiles directory, and the production 250 MiB web memory limit. Only the
proxy is published on `127.0.0.1:8009`. The web and Redis containers use an
internal network, AI and polling are disabled, and integration keys are dummy
values. The localhost HTTP proxy supplies the HTTPS-forwarding header so the
application keeps its production cookie and redirect settings. This does not
test TLS termination; the public deployment probe covers actual HTTPS.

The checks cover legacy upgrade, compatible rollback, explicit legacy-image
rollback, authenticated writes, stale/headerless write rejection, session
continuity, Logout, asset availability, and preservation of original rows. A
separate database copy rehearses migration 0009 → 0010 and idempotent startup.
That migration exercise is independent of the image rollback.

Add `--keep-running` to inspect the sandbox in a browser. It prints the local
test login and the exact Compose cleanup command. Open its `127.0.0.1` URL to
keep browser cookies separate from a development app on `localhost`.
Without that flag, or after a failure, the runner stops its containers.
The output directory retains a
database copy and private logs: remove it when finished. Only the sanitized
`evidence.json` belongs in a report. See [the recorded rehearsal](../docs/DEPLOYMENT_REHEARSAL_PR245.md).

## Backups

SQLite is the supported production database for this single-host deploy
(issue #223). Keep the database on the droplet's local disk, never on a network
filesystem, run one uvicorn worker, and keep write transactions short with no
network calls inside them.

### Scheduled backups

The `backup` service (`day_forge_backup`) runs from the web image and starts
with every deploy. Once a day it copies `data/day_forge.db` into
`data/backups/day_forge-<UTC time>.sqlite3` through SQLite's backup API, checks
the copy with `PRAGMA integrity_check`, and keeps the newest 14 copies. A
failed attempt is retried after an hour. The container turns `unhealthy` when
the newest copy is older than 26 hours. Nothing alerts on that and Docker does
not restart it, so check the status below now and then.

The copies live on the same disk as the database, so they protect against bad
writes and a broken file, not against losing the droplet. Pull one off the host
from time to time (below).

Old copies are removed after each new one. If that fails, the new copy still
counts as a good backup: the only sign is a `prune failed` line in
`docker logs day_forge_backup`, the container stays healthy, and copies can
pile up on the disk.

```bash
# Status and recent runs
ssh <user>@<host> 'docker ps --filter name=day_forge_backup --format "{{.Status}}"; docker logs --tail 20 day_forge_backup'
# List copies (data/backups is 0700 and the copies 0600, owned by uid 1000)
ssh <user>@<host> 'docker exec day_forge_backup ls -l /app/db/backups'
# Take one now (for example, before a risky release or a migration)
ssh <user>@<host> 'docker exec day_forge_backup python scripts/backup_sqlite.py once'
# Pull a finished copy to your machine (never a *.partial file)
ssh <user>@<host> 'docker exec day_forge_backup cat /app/db/backups/<file>' > <file>
# Then check it locally: python backend/scripts/backup_sqlite.py verify ./<file>
```

A deploy restarts the daemon without forcing a backup, so take one with `once`
before a release that migrates the database. Manual copies count toward the 14
kept, so each one pushes out the oldest copy.

`depends_on: service_healthy` only orders startup: backups wait for web when
the stack starts, and keep running if web turns unhealthy later.

Never `cp` the live `day_forge.db`: committed data can still be in
`day_forge.db-wal`, and a copy taken during a write can be torn. The backup
copies are self-contained files (no `-wal`).

### Restore

Before you start, check the free space with `df -h <DEPLOY_PATH>/data`. The copy
set aside in step 1, the fresh copy in step 2 and the temporary file in step 4
each need room for a full database on the live database's disk.

1. Set the chosen copy aside under a name that rotation ignores, then check that
   file. In the other order, a scheduled backup can rotate the chosen copy away
   between the check and the copy.
   ```bash
   docker exec day_forge_backup cp /app/db/backups/<file> /app/db/backups/day_forge-restore.sqlite3
   docker exec day_forge_backup python scripts/backup_sqlite.py verify /app/db/backups/day_forge-restore.sqlite3
   ```
2. Take a fresh copy of the current state, so the restore can be undone. Do this
   after step 1: `once` also rotates old copies away.
   ```bash
   docker exec day_forge_backup python scripts/backup_sqlite.py once
   ```
3. Stop the writers: `cd <DEPLOY_PATH> && docker compose stop web backup habit_reward`. Only these three open the database; `mcp` reaches it through the web API.
4. Replace the database and drop its WAL files. `data/` belongs to uid 1000
   (the container user, see 3b), so run the block as that user:
   ```bash
   cd <DEPLOY_PATH>/data
   sudo -u '#1000' sh -c 'cp backups/day_forge-restore.sqlite3 day_forge.db.restore && mv day_forge.db.restore day_forge.db && rm -f day_forge.db-wal day_forge.db-shm'
   ```
5. Start again: `docker compose up -d`. The web entrypoint applies any newer
   migrations. The older copy may lack recent habit-reward deliveries; sending
   them again is safe, because habit-reward answers 409 for a completed day. Writes made after the copy's time are lost; see Rollback.
6. When the app works, delete `backups/day_forge-restore.sqlite3`; rotation
   never removes it.
7. Reload every Day Forge tab that was open before the restore. Block IDs newer
   than the copy are given out again, so Undo in an old tab could change a
   different block.

`backend/tests/test_backup_sqlite.py` rehearses this restore on a WAL database
whose newest commit exists only in the `-wal` file.

## habit-reward worker

The `habit_reward` service (`day_forge_habit_reward`) runs from the web image
and starts with every deploy. Every 5 minutes it runs
`manage.py sync_habit_reward` as a short process (about 85 MB while it runs),
which sends completions of paired Habitica items, and days on which a WHOOP step
goal was reached (feature 0145), to habit-reward. Without
`HABIT_REWARD_ENCRYPTION_KEY` it only idles. The container turns `unhealthy`
when no run has succeeded for 15 minutes; Docker does not restart it.

Rollback to an image older than feature 0145: remove the step goal in Settings
first, or its entry in the pair list afterwards. The older image asks Habitica
for items of the unknown type `steps`, and no Habitica pair is sent until then.

First start:

1. Check that the droplet has at least 150 MB available: `free -m`.
2. Add the `HABIT_REWARD_ENCRYPTION_KEY` secret and run the **Deploy** workflow.
3. In Settings → Integrations → habit-reward, save the API key from the
   habit-reward Telegram bot and pair one test habit. Day Forge cannot undo a
   completion (you can, in habit-reward), so tick the item once and check the result before adding the rest.

```bash
# Status and recent runs (problems per account are on the Settings page)
ssh <user>@<host> 'docker ps --filter name=day_forge_habit_reward --format "{{.Status}}"; docker logs --tail 20 day_forge_habit_reward'
# Run now
ssh <user>@<host> 'docker exec day_forge_habit_reward python manage.py sync_habit_reward'
# Stop sending until the next deploy
ssh <user>@<host> 'cd <DEPLOY_PATH> && docker compose stop habit_reward'
```
