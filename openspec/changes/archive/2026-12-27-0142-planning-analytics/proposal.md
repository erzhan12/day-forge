# 0142 — planning report on the Analytics page

## Why

The planning report is readable only through the export and MCP (#453). See [docs/features/0142_PLAN.md](../../../docs/features/0142_PLAN.md).

## What Changes

- The Analytics page shows the report for a day and for 7, 30 or 90 days.
- A day without a schedule renders as an empty day instead of 404.
- The report also names the start of the history, the first planned end and the action of each change.

## Capabilities

- `analytics`: ADDED planning report views, MODIFIED page access and page props.
- `export/planning-report`: ADDED data for the page.

## Impact

No migration and no package.
