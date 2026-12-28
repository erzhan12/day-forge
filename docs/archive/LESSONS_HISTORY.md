# Lessons history

Full incident notes that `tasks/lessons.md` summarized until 2026-12-28. Historical: file names and behavior may have changed since. The current short rules are in [tasks/lessons.md](../../tasks/lessons.md).

## Compressing a time axis must keep the quantity the user reads

Feature 0106 capped every free gap in the Dark 4a timeline at 60 px so the day
fit without scrolling. That followed the design spec, but the owner used gap
height to judge how much free time the day had, and 70- and 170-minute gaps
became identical rows. Feature 0110 restored the true scale between blocks and
kept the cap only on edge gaps, spacers and the block floor. Before shrinking
or flooring a time-based element, ask which durations the user compares by
eye and keep those proportional; a duration label alone does not replace
relative size. Record the trade-off (here: the day scrolls again) in the plan.

## Python defaults do not support old ORM inserts after image rollback

Adding a non-null field with a Python default backfills existing rows but can
leave no persistent SQL default. A pre-field image then fails when it creates
the first preferences row for a user, although updates to existing rows work.
Keep a database default through a forward migration. Test a historical ORM
INSERT against the upgraded schema and an actual old-image first-use HTTP
request, alongside preservation of explicit zero and custom values. Image
rollback retains the upgraded schema; reversing the field migration loses data.

## Concurrency tests must wait for completion, not elapsed time

The SQLite snapshot test assumed a writer commit finished within a 100 ms sleep.
Slow commits can therefore fail the test without violating the snapshot contract.
After the reader captures the old Schedule, start the independent writer and
join its Future with a bounded timeout before reading blocks. This preserves
the required ordering and propagates writer failures. Check a deliberately
slow commit and verify that removing the read snapshot still fails the test.

## Shared admin permission mixins must accept inline arguments

Django calls a model admin's `has_add_permission(request)` but passes
`has_add_permission(request, obj)` for an inline. A shared inspection-only
mixin must accept the optional object even when it always returns False.
Direct permission-method tests missed the resulting schedule inspection 500.
Render the real change page with empty and nonempty inlines, and verify that
POST remains forbidden and leaves the schedule unchanged.
Check every shared mixin reused by an inline: fixing Schedule's mixin did not
fix the separate preferences policy mixin in User admin. Cover both add/change
User forms and a valid User POST that must ignore injected preferences fields.
Permission denial alone can leave inert editable controls in an empty OneToOne
inline. Set `extra=0` on inspection-only inlines and assert both rendered controls
and persistence: an ignored POST does not prove the form is visibly read-only.

## Pending metadata and executable actions need distinct wording

The prompt's unqualified "An add has task_id=null" referred to pending proposals,
but live replies copied it into executable actions and failed strict validation.
Name the two formats explicitly. At the chat provider boundary, only an add's
null target can be discarded without changing authority; keep non-null targets,
other unknown keys and other action types strict, and retain raw audit text.

Relative-placement guards must ignore relation words inside quoted known task
names. Mask only literal names, since masking a quoted whole command could hide
a real condition. Check invalid placement, corrected continuation, provider-error
recovery, and unchanged neighbours through the real parser and HTTP endpoint.

## Bounded provider titles still need wrapping in error messages

A valid 255-character title without spaces expanded a 320 px page to 3217 px when
the draft error embedded it in plain text. Keep the identifying title and wrap the
message with overflow-wrap: anywhere. Verify scrollWidth against clientWidth in a
real browser at desktop and mobile widths; service bounds and JSDOM cannot prove
that the rendered error fits. Rebuild production assets and reload before checking
the CSS fix.

## A retained request table cannot teach an old image a new protocol

An image rollback across the durable-chat boundary preserves receipts but the
old view does not know how to replay them. Pause AI with an empty LLM_API_KEY
during that rollback, keep manual writes available, and recover frozen requests
only after returning to the supporting image. Rehearse both the disabled old AI
path and exact replay after reupgrade. Fixture services that reuse the web image
also need their own healthcheck; the inherited web probe checks the wrong port.

## Unknown AI outcomes need a frozen body and a durable commit receipt

Audit success is best effort and cannot deduplicate a write. Store the terminal
HTTP result in the same transaction as schedule mutations, fence lease takeovers,
and keep completed UUID identities independent of Schedule deletion. A replay
must precede stale-revision rejection. On the client, retain the exact original
body before sending; an unknown result must not become a synthetic failed turn.
Recovery storage needs an app-root account/Login boundary because the Schedule
owner may already be disposed. Recovered older snapshots cannot rewind newer
manual changes or recreate Undo after reload.

## Release handshakes must cover API writes and preserve auth redirects

Inertia version checks alone miss custom fetch mutations and legacy bundles without
new headers. Reject stale writes before the view, preserve user input, and never
replay them automatically. Keep the immutable release identity in the image with
its hashed assets so runtime environment changes cannot misidentify a rollback.
The installed inertia-django also checks stale POST responses: refreshing a
POST-only Logout URL as GET produces 405. Preserve its redirect and negotiate the
version on the subsequent GET. Early stale-GET handling must still run after
MessageMiddleware because inertia-django preserves flash messages on refresh.
Test the complete middleware stack as well as the isolated guard.

## Rehearse image rollback independently of database migration reversal

Use SQLite's backup API for an active source, and test only on a private copy.
Keep the same database, secrets and staticfiles across image changes so the test
can expose lost writes or stale release metadata. A normal image rollback does
not reverse migrations. Exercise a pending migration on a second copy and check
both preserved fields and idempotent startup. Isolate copied integrations with
dummy configuration and an internal web network; publish only a loopback proxy.
Docker Desktop needs a separate edge network on that proxy for host access.
Use the sandbox's 127.0.0.1 URL to avoid sharing localhost development cookies.
Keep public production probes, authenticated sandbox checks, and authenticated
production smoke distinct in reports.

## Rejected duration and effective chaining have different responsibilities

An invalid duration stays out of `chain_effective` so a later move does not inherit
its unusable interval. A metadata follow-up must still retain the previous
attempted end together with duration provenance. Otherwise validation compares
the old effective interval, misses the conflict, and falsely reports the resize
as applied. Test both the planner outcome and HTTP persistence: metadata succeeds,
time stays unchanged, the result is partial, and the server asks about the conflict.

## Category confirmation and narrow settings layouts need browser checks

Block deletion already used a DOM dialog, but category deletion still called
native confirm. In CUA the click timed out and the dialog API returned no handle;
the category was later found deleted. Do not retry a destructive click without
checking its outcome. Share the DOM confirmation component and cover Cancel,
focus restoration, changed targets, and duplicate confirms. Category rows must
wrap: their original layout reached 459 px inside a 390 px viewport.

## Distinguish an advertised browser API from a completed native feature test

The in-app browser exposes Document PiP, but Show indicator did not produce an
open window even on a fresh visible page with native input. A Login transition
and passing cleanup unit tests cannot prove that an existing PiP window closed.
Keep that browser case open and record the concrete limitation.

The native Chrome app path later opened a real PiP window with ordinary clicks.
Verify retention after Settings by switching back to that separate window.
Compare Chrome's Window menu before and after Logout/session expiry: two windows
became one. Use isolated accounts to verify that reopening after a new login
shows only the new user's block. Save only standalone fixture PiP screenshots;
a full browser screenshot may include unrelated personal tabs. An existing
production session can establish authenticated reads, but not a fresh password
login or safe write smoke under a dedicated test account.

## Silent Undo needs a visible control on touch screens

Suppressing mutation toasts left every Undo entry available only through a keyboard
shortcut. Expose the existing date-scoped `canUndo` and `performUndo` through the
page controller and render a persistent toolbar button. Gate it on the same mutation
state as keyboard Undo. Browser verification must include clicking it after an AI
write, deletion, and draft generation at a mobile viewport.

## Logout must invalidate Inertia history as well as client state

Clearing the session and page composables did not stop Back from rendering cached
private props. Enable Inertia history encryption and clear its key when rendering
Login, including after session expiry. Verify Back in a fresh tab after enabling
encryption; older plaintext history entries cannot be retroactively encrypted.
Restart a development server launched with `--noreload` before validating a changed
checkout. A six-day-old process produced a chat apply error that disappeared on
the current code after restart.

## Live AI comparisons need intent-based expectations and independent state

Recorded completions test how the server handles a particular model reply. Their
expected questions are not gold answers for a live model: `add Gym` permits an
automatic add under the current contract. Replaying `18:00` after the live model
has already added Gym creates a different conversation from the recorded fixture.

Use independent canonical states when comparing one heuristic. Freeze existing
blocks, IDs, clock, and prior transcript for each arm and repetition. Score actual
schedule changes against authorized titles, explicitly requested fields, and
preserved neighbours. Accept declared cosmetic naming variants. Keep parse failures,
wrong fields, missed actions, and unauthorized additions as separate measurements.
Retain the runner and raw evidence; a passing evaluation runner means the experiment
completed, not that every live response met its expectation.

## Preserving data in a controller also requires preserving it in the panel

R08 kept the last successful Todoist/Habitica rows during a failed background refresh, but the panel's `v-if="error"` / `v-else` hid the list. Render the error banner independently of retained rows. Empty failures still show only the error. Test this at both controller and component boundaries.

## Disconnect must invalidate optimistic mutations, not only resource reads

Clearing tasks after a disconnected resource response does not stop a pending completion POST from restoring its removed row on failure. Advance the shared resource epoch and abort mutations when accepting disconnect. A late account read, GET or rollback must not re-establish the previous source.

## Keep destructive-action confirmations inside the page

The in-app browser stalled on `window.confirm` during the R04 block deletion test and required a manual click. Use a DOM dialog for block deletion so browser automation can confirm or cancel it. Preserve keyboard access, focus restoration, and Undo. Stop dialog key events from reaching page shortcuts, and dismiss pending confirmation if its block, date, or mutation state changes.

## Copy reactive snapshots into plain values

Inertia and Vue props can be reactive proxies. `structuredClone` on those proxies throws `DataCloneError`. `useUndo.snapshotBlocks()` copies flat block rows with `map(block => ({ ...block }))`; `useScheduleRevision` owns the canonical snapshot. For nested data, unwrap or copy the relevant values explicitly. Copying a snapshot does not make its revision current.

## Concurrent mutations during drag-and-drop require snapshot validation

When a drag holds state across async boundaries (pointer down → pointer up), concurrent mutations (AI chat, undo, manual edits, cross-tab writes) can land while the operation is in flight. If the drop handler diffs preview state against a drag-start snapshot without validating that snapshot is still current, externally-moved neighbours appear "changed" and get written back at stale coordinates — silent data clobber.

Detect this before applying updates: compare live blocks to the drag-start snapshot (excluding the dragged block). Check ID-set equality first (catches additions/deletions), then verify each neighbour's `start_time`, `end_time`, and `sort_order`. If diverged, abort the operation without posting.

`useDrag.blocksExternallyMutated` guards `endDrag`. The page controller's mutation phase also blocks new drags during AI or reconciliation. Keep both checks when moving ownership between composables.

## A "plan-mandated divergence" still needs its boundary conditions checked

The old Todoist loader treated every non-503 result as proof of a connected account, including a network failure with no HTTP status. That promoted a disconnected source after a failed request. R08 replaces that inference with explicit `meta.account_state` and `meta.resource_state` in `useDatedResource`; a bare status still cannot establish account existence.

When reviewing a plan-approved exception, test its missing precondition as well as its successful path. Include network/parse failures and unrelated authentication failures when mapping a provider result to account state.

## Update fixtures when removing a compatibility default

R12 removed invented frontend category rows after confirming that authenticated page loaders bootstrap a live catalog. Leaf and PiP fixtures that omitted categories then exercised the new error path instead of their intended behavior. Pass a complete realistic catalog with one sink and one new-block default; keep separate malformed-catalog tests. Do not weaken an unrelated UI assertion to accommodate an incomplete fixture.

## Repeated block titles are intentional

A schedule may hold several blocks with the same title (`LeverX[2]`, `LeverX[3]`, repeated `Momentum`). AI chips that suggest adding a block already on the day are expected, not a bug. When reviewing chat suggestions or add actions, do not flag a title collision with an existing block as a defect.
