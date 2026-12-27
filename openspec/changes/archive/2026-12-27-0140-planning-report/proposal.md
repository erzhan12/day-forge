# 0140 — planning report

## Why

The block history (part 1) records how a plan changes, but nothing reads it (#446). See [docs/features/0140_PLAN.md](../../../docs/features/0140_PLAN.md), part 2.

## What Changes

- Two planning rules in the schedule settings.
- A planning report for 1 to 90 days, as Markdown or JSON.
- The MCP tool `get_planning_report`.
- The export token also reads this report, which holds titles of deleted blocks; Settings and the privacy page say so.

## Capabilities

- `export/planning-report`: ADDED.
- `schedules/day-window`: ADDED planning rules, MODIFIED read and partial update.
- `export/daily-export`: MODIFIED token routes.
- `export/mcp-server`: ADDED the tool, MODIFIED the catalogue.
- `platform/legal-pages`: ADDED export token disclosure.

## Impact

One additive migration (`schedules` 0016) with database defaults. No package.
