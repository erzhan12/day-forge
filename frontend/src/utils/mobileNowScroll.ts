// Geometry for the phone list's autoscroll and Now button (feature 0114, SPEC
// 11.4). Boxes are viewport coordinates (getBoundingClientRect). The "area" is
// the strip between the sticky header's bottom edge and the chat dock's top.

export interface Box { top: number; bottom: number }

export type NowDirection = "above" | "below"

/** Where the current row lies against the visible area; null when any part shows. */
export function nowDirection(el: Box, area: Box): NowDirection | null {
  if (el.bottom <= area.top) return "above"
  if (el.top >= area.bottom) return "below"
  return null
}

function upperThirdBottom(area: Box): number {
  return area.top + (area.bottom - area.top) / 3
}

/** True when the whole row sits in the upper third of the visible area. */
export function inUpperThird(el: Box, area: Box): boolean {
  return el.top >= area.top && el.bottom <= upperThirdBottom(area)
}

/** Pixels to scroll down (negative: up) to centre the row in the upper third; 0 when it is there. */
export function upperThirdDelta(el: Box, area: Box): number {
  if (inUpperThird(el, area)) return 0
  const height = el.bottom - el.top
  const targetTop = area.top + (upperThirdBottom(area) - area.top - height) / 2
  return el.top - targetTop
}
