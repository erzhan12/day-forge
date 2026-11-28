# 0114 — design notes

- **One clock.** `useNowMinutes` already yields `nowMinutes` and `nowDate` (null off-today) on a 60 s tick; `Schedule.vue` passes both to `TimelineMobile`. The list does not start its own timer.
- **Pure helpers.** `utils/mobileNow.ts` holds `currentMobileBlock`, `mobileBlockProgress` and `nowAccentColor`. They reuse `findCurrentBlock` and `remainingMinutesForBlock` (half-open, overlap resolved by start then sort order). Stages 2 and 3 extend the same module for the free row, the Now line and the scroll target, so exactly one mode can win.
- **Rendering.** The elapsed fill is a `linear-gradient` on the existing `.time-block` background (`color-mix(in srgb, <colour> 18%, #232428)`), so nothing paints over the title, checkbox or ×. The bar is one absolutely placed 2 px element on the row wrapper. `Xm left` is passed into `TimeBlock` through a named `after-title` slot, which keeps it after the title (the title ellipsizes first) and before ×, in reading order as well as visually.
- **Colour.** The category colour comes from `getCategoryColor`, so a user's palette applies. SPEC 11.4 lists contrast figures for an illustrative palette (Education `#F59E0B`); the app's amber is `#D97706` and Health is `#059669`. The 18% tint stays within the same contrast range because the text colours are fixed.
- **Fallback.** A block with an empty category uses `#9CA3AF` for the fill and the bar.
- **Out of scope here.** Free-row and Now-line modes, autoscroll and the `Now` button.
