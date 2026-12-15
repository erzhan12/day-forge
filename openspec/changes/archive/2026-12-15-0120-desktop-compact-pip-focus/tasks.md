# 0120 — compact desktop PiP and sticky indicator button

- [x] OpenSpec change `0120-desktop-compact-pip-focus` (proposal, spec deltas, tasks) and `docs/features/0120_PLAN.md`
- [x] `PIP_WIDTH` / `PIP_HEIGHT` 240 / 52 and Dark 4a one-line `PIP_STYLES` (`scaleX`, 2 px bar, reduced-motion)
- [x] `FocusIndicatorView.vue` one-line capsule; remaining copy via `formatRemainingMinutes`; no in-window controls
- [x] Sticky `DateNavigator` (`top: 0`, `--bg-panel`, z-index 20, 1 px `#34363B`)
- [x] `ShowIndicatorButton.vue` 32×32 PiP icon, `aria-pressed`, hide when unsupported, Alt+I with input filter
- [x] Tests: sizing constants, shortcut ignored in inputs, hidden unsupported state; existing focus-indicator tests green
- [x] `make check`, `make spec-check`, `make frontend-build`
