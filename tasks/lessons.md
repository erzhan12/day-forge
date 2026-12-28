# Lessons learned

Short rules from past bugs and corrections. Review them at session start. The incident behind each older rule is in [docs/archive/LESSONS_HISTORY.md](../docs/archive/LESSONS_HISTORY.md). Add a new lesson in one to three lines: the pattern and how to prevent it.

## Schedule, Undo and drag

- **Time axis:** users compare gap heights by eye. Before shrinking or flooring a time-based element, keep the durations they compare proportional; a label does not replace relative size.
- **Drag across async work:** before a drop, compare the live blocks with the drag-start snapshot (ID set, then `start_time`, `end_time`, `sort_order` of the neighbours) and abort if they differ. Keep both `useDrag.blocksExternallyMutated` and the controller's mutation phase.
- **Reactive snapshots:** `structuredClone` throws on Vue and Inertia proxies. Copy plain rows as `useUndo.snapshotBlocks()` does. A copy does not make its revision current.
- **Undo on touch screens:** every Undo entry needs a visible control with the same gate as the shortcut. Check it on a mobile viewport after an AI write, a deletion and a draft.
- **Rejected duration:** keep it out of `chain_effective`, but keep the attempted end and its provenance for a metadata follow-up. Test the planner outcome and the saved result.

## AI chat

- **Repeated block titles are intentional** (`LeverX[2]`, repeated `Momentum`). Do not report a suggestion or an add as a defect because the title is already on the day.
- **Pending and executable actions** are two formats: name them apart in the prompt. Only unset optional values (null, `""`, `0`) may be dropped at the provider boundary; keep real targets, unknown keys and action types strict, and keep the raw audit text.
- **Relative-placement guards** ignore relation words inside quoted known titles. Mask only those titles, not the whole command.
- **Unknown outcomes:** store the terminal HTTP result in the same transaction as the schedule write, and replay it before the stale-revision check. The client keeps the exact original body; an unknown result is not a failed turn, and a recovered snapshot must not rewind newer edits or recreate Undo.
- **Live model comparisons:** recorded replies are not gold answers. Give each arm and repetition the same frozen state, score changes against what the user authorized, and count parse failures, wrong fields, missed and unauthorized actions separately.

## External sources

- **Failed refresh:** keep the last rows in the controller and also in the panel; show the error banner next to them. Test both.
- **Disconnect** must advance the resource epoch and abort mutations, so a late GET, rollback or account read cannot bring the old source back.
- **Account state:** a bare status or a network failure does not prove that an account is connected. Use `meta.account_state` and `meta.resource_state`. For a plan-approved exception, also test its missing precondition.

## Browser and UI

- **Confirmations** use the shared DOM dialog, never `window.confirm`. Cover Cancel, focus restoration, a changed target and a double confirm; keep dialog keys away from page shortcuts. Never repeat a destructive click before checking its outcome.
- **Long text and narrow screens:** wrap provider titles in errors (`overflow-wrap: anywhere`) and settings rows. Compare `scrollWidth` with `clientWidth` in a real browser at desktop and mobile widths; JSDOM cannot prove the fit.
- **Logout** must also clear the Inertia history key, on session expiry too. Check Back in a fresh tab.
- **Document PiP:** an advertised API or passing unit tests do not prove that a real window opened or closed. Check in native Chrome, save only fixture screenshots, or record the limit.
- **Stale processes:** restart a `--noreload` server and rebuild assets before checking a change.

## Tests

- **Concurrency:** wait for the other writer with a bounded `Future` join, not a sleep. Check that removing the guard still fails the test.
- **Admin mixins** reused by an inline must accept the optional `obj`. Render the change and add pages with empty and filled inlines, set `extra=0` on inspection-only inlines, and check that a POST changes nothing.
- **Removed compatibility defaults:** give fixtures a complete catalog (one sink, one new-block default) and keep separate malformed-catalog tests. Do not weaken an unrelated assertion.

## Release and rollback

- **Non-null fields** need a persistent database default, because an older image inserts without them. Test an old ORM INSERT and an old-image first request on the new schema. An image rollback keeps the new schema.
- **Durable chat and an older image:** pause AI with an empty `LLM_API_KEY` during the rollback, and recover frozen requests only after the upgrade. Fixture services that reuse the web image need their own healthcheck.
- **Release handshake:** reject stale API writes before the view, keep the user's input and never replay the write automatically. Keep the release identity in the image. Keep the redirect of a stale POST, and run the stale-GET check after `MessageMiddleware`. Test the full middleware stack.
- **Rollback rehearsal:** copy an active SQLite database with its backup API and work only on the copy. Keep the same database, secrets and staticfiles across images, isolate integrations with dummy settings, and publish only a loopback proxy at `127.0.0.1`. Report public probes, sandbox checks and production smoke separately.
