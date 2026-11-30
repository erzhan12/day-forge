# 0118 — design notes

- **Tokens** live in `frontend/src/styles/mobile-motion.css`, imported from `app.css`, active only under `html[data-theme="dark_4a"]` at `max-width: 640px`.
- **Press scale** uses `.df-mobile-pressable` (`:active` → `scale(var(--press-scale))`); checkboxes are excluded.
- **Current-block progress** replaces the width-based gradient with compositor `scaleX` via `useMobileLinearScaleX` (Web Animations API, linear to slot end, retarget on minute tick and visibility return).
- **Sheets** share one `Transition` (`mobile-sheet`); `motion="text"` selects `--duration-sheet` (400 ms), forms default to `--duration-drawer` (500 ms).
- **Gestures (part 2)** will attach to toast/sheet roots and reuse `--ease-out` snap-back tokens; no hooks added in part 1 beyond plain DOM roots.