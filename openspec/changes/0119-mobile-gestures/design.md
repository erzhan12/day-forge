# 0119 — design notes

- **Swipe dismiss** lives in `useMobileSwipeDismiss` + `mobileSwipeDismiss.ts` thresholds; wired on `UndoToast` (mobile) and `BottomSheetFrame` (header drag zone).
- **Sheet overlay** opacity follows downward progress during the gesture; button/backdrop close still uses part-1 Vue `Transition` + `useMobileLeaveNotify`.
- **List drag** is `useMobileListDrag` in `TimelineMobile`: time-slot drop via `resolveConflicts` + `reorderBlocks`, visual lift/neighbour offsets on `MobileBlockRow`.
- **Desktop** paths unchanged; gesture context gated by `mobileGesturesEnabled()`.