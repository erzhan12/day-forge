# 0114 — mobile current-time indicator tasks

## 1. Current block, mode A (PR1)
- [x] `utils/mobileNow.ts` (`currentMobileBlock`, `mobileBlockProgress`, `nowAccentColor`) with unit tests
- [x] `TimelineMobile` takes `nowMinutes` / `nowDate`; `Schedule.vue` passes them
- [x] `MobileBlockRow`: 18% fill, 2 px bar, `Xm left` before ×, `#D1D5DB` time and duration, completed block unchanged otherwise
- [x] `TimeBlock` `after-title` slot
- [x] `mobile-now-block.mjs` (390×844 and 375×667, clock fixed at 16:35) and screenshots against `mobile-now.png`
- [x] Remove the doubled list padding found in that pass: rows now keep SPEC 11.3's 16 px side margins and 12 px top

## 2. Free row and Now line, modes B and C (PR2)
- [ ] `Free now · Xm left` with a dashed `#FD7562` border; a current free row never collapses
- [ ] 20 px Now line with a `#17181A` on `#FD7562` capsule, only when no row holds now
- [ ] Modes A, B and C are mutually exclusive; the joint minute belongs to the next row

## 3. Autoscroll and the Now button (PR3)
- [ ] Current element to the top third on opening today and on returning with the arrows
- [ ] `Now ↓` / `Now ↑` above the dock, hidden while the chat is focused; `prefers-reduced-motion` scrolls instantly

## 4. Close-out (PR4)
- [ ] `mobile-now-block.mjs` covers A, B, C, autoscroll and the button at both viewports
- [ ] `make check`, archive 0114
