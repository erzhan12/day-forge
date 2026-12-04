# 0120 — design notes

Design, locked values, and trade-offs live in [docs/features/0120_PLAN.md](../../../docs/features/0120_PLAN.md). SPEC §12 and §13 on Linear YER-135 / GitHub #356 are the source of truth.

- PiP styles stay in `PIP_STYLES` (the PiP document has no app stylesheet).
- Progress uses the same linear-to-slot-end `scaleX` idea as mobile (`useMobileLinearScaleX`), implemented on the fill node from `progressPercent` and `remainingMinutes` so the view does not take a `TimeBlock`.
- Motion tokens for the header icon are declared on the button, not by expanding `mobile-motion.css` past 640 px.
- Unsupported browsers omit the control entirely; Alt+I is a no-op because `supported` is false.
