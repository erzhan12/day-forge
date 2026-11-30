/** Swipe-to-dismiss thresholds from SPEC 11.5 / issue #350. */
export const MOBILE_SWIPE_CLOSE_RATIO = 0.4
export const MOBILE_SWIPE_VELOCITY_PX_MS = 0.11
export const MOBILE_SWIPE_SNAP_BACK_MS = 200
export const MOBILE_SHEET_RUBBER_BAND = 0.2
export const MOBILE_LIST_DRAG_LONG_PRESS_MS = 400
export const MOBILE_LIST_DRAG_CANCEL_PX = 8
export const MOBILE_LIST_ROW_PITCH_PX = 60

export function rubberBandOffset(dragPx: number, rubber = MOBILE_SHEET_RUBBER_BAND): number {
  if (dragPx <= 0) return dragPx * rubber
  return dragPx
}

export function shouldDismissSwipe(
  dragPx: number,
  heightPx: number,
  velocityPxMs: number,
): boolean {
  if (heightPx <= 0) return false
  return dragPx > heightPx * MOBILE_SWIPE_CLOSE_RATIO || velocityPxMs > MOBILE_SWIPE_VELOCITY_PX_MS
}

export function swipeOverlayOpacity(dragPx: number, heightPx: number, base = 0.55): number {
  if (heightPx <= 0) return base
  const progress = Math.min(1, Math.max(0, dragPx / heightPx))
  return base * (1 - progress * 0.85)
}