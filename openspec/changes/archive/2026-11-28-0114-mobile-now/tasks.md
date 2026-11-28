# 0114 — mobile current-time indicator tasks

## 1. Current block, mode A (PR1)
- [x] `utils/mobileNow.ts` (`currentMobileBlock`, `mobileBlockProgress`, `nowAccentColor`) with unit tests
- [x] `TimelineMobile` takes `nowMinutes` / `nowDate`; `Schedule.vue` passes them
- [x] `MobileBlockRow`: 18% fill, 2 px bar, `Xm left` before ×, `#D1D5DB` time and duration, completed block unchanged otherwise
- [x] `TimeBlock` `after-title` slot
- [x] `mobile-now-block.mjs` (390×844 and 375×667, clock fixed at 16:35) and screenshots against `mobile-now.png`
- [x] Remove the doubled list padding found in that pass: rows now keep SPEC 11.3's 16 px side margins and 12 px top

## 2. Free row and Now line, modes B and C (PR2)
- [x] `resolveMobileNow` gives exactly one mode; the joint minute belongs to the next row
- [x] `Free now · Xm left` with a dashed `#FD7562` border on the current free row (`MobileGapRow`)
- [x] 20 px Now line with a `#17181A` on `#FD7562` capsule, only when no row holds now (`MobileNowLine`)
- [x] Spec delta: ADDED "Mobile current free row" and "Mobile Now line"; MODIFIED "Mobile list layout" (the line is no longer excluded)
- [x] `mobile-now-gap.mjs` at 390×844 and 375×667, screenshots against `mobile-now-gap.png`

## 3. Autoscroll and the Now button (PR3)
- [x] `utils/mobileNowScroll.ts` geometry (`nowDirection`, `inUpperThird`, `upperThirdDelta`)
- [x] `TimelineMobile` scrolls the current element into the upper third once per opening of today; marks it with `data-now-current`
- [x] `MobileNowButton` (`Now ↓` / `Now ↑`, 32 px face, 44 px target) hidden while the chat is focused; `prefers-reduced-motion` scrolls instantly
- [x] Spec delta: ADDED "Mobile autoscroll to now" and "Mobile Now button"
- [x] `mobile-now-scroll.mjs` at 390×844 and 375×667 with screenshots

## 4. Close-out (PR4)
- [x] Final phone pass at 390×844 and 375×667: `mobile-now-block.mjs`, `mobile-now-gap.mjs`, `mobile-now-scroll.mjs`, `mobile-safe-area.mjs`, `mobile-day-fit.mjs`, `dark4a-day-fit.mjs` and `ai-chat-privacy-hint-always-on.mjs` pass
- [x] Safe-area double inset was real: the Dark 4a body kept its bottom inset while the fixed chat dock and the page's dock reserve already include it, leaving a blank strip as tall as the home indicator under the last row; the body bottom inset is dropped at 640 px and below (`mobile-safe-area.mjs` simulates a 47 px / 34 px notch)
- [x] Stale `CommandBar` comment about a focused disclaimer corrected (the hint is only behind ⓘ since 0113)
- [x] `make check`, archive 0114
