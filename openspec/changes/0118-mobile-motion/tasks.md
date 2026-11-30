# 0118 — mobile motion tasks

## Part 1 — tokens and non-gesture motion (this PR)
- [x] OpenSpec change `0118-mobile-motion` (proposal, design, tasks, spec deltas)
- [x] `frontend/src/styles/mobile-motion.css` tokens and transition hooks; import from `app.css`
- [x] Undo toast: 400 ms ease enter/exit, scaleX countdown, no keyframes on mobile
- [x] Bottom sheets: drawer 500 ms / text 400 ms `--ease-drawer`; reduced opacity
- [x] Gear menu scale 0.95 from top-right; FAB hide/show and press scale; header/chat pressables
- [x] Chat chip-row measured height expand (200 ms)
- [x] Current-block fill and bar via `useMobileLinearScaleX` (linear, retarget, visibility)
- [x] Now button enter/exit; list `TransitionGroup`; title tooltip; checkbox colour; static free-row border
- [x] `frontend/tests/MobileMotion.test.ts`; update `MobileNow.test.ts` for scaleX fill
- [x] `make check`, `openspec validate --strict`

## Part 2 — gestures (change 0119-mobile-gestures, separate PR)
- [x] Swipe-to-dismiss Undo toast (1:1, 40% / 0.11 px/ms, 200 ms snap-back)
- [x] Swipe-to-close bottom sheets with rubber-band 0.2 and progress-linked dimming
- [x] Touch-drag reorder: 400 ms long-press, lift, neighbour `translateY`, settle `--ease-in-out`
- [ ] Real-device gesture verification per SPEC 11.5 definition of done