export type MobileRowLayoutSample = {
  id: number
  top: number
  bottom: number
  mid: number
  offsetTop: number
  height: number
}

/** Edge distance to a row band (drag-start layout, not translated). */
export function distanceToRowBand(clientY: number, row: MobileRowLayoutSample): number {
  if (clientY < row.top) return row.top - clientY
  if (clientY > row.bottom) return clientY - row.bottom
  return 0
}

export const MOBILE_LIST_DRAG_INDEX_HYSTERESIS_PX = 12

/**
 * Target index from original row layout (includes the dragged row's start slot).
 * Dead zones on start and current targets reduce jitter (feature 0119).
 */
export function closestMobileRowIndex(
  clientY: number,
  rows: MobileRowLayoutSample[],
  startIndex: number,
  currentTargetIndex: number,
  hysteresisPx = MOBILE_LIST_DRAG_INDEX_HYSTERESIS_PX,
): number {
  if (rows.length === 0) return Math.max(0, startIndex)

  const start = rows[startIndex]
  if (
    start &&
    clientY >= start.top - hysteresisPx &&
    clientY <= start.bottom + hysteresisPx
  ) {
    return startIndex
  }

  if (
    currentTargetIndex >= 0 &&
    currentTargetIndex < rows.length &&
    currentTargetIndex !== startIndex
  ) {
    const current = rows[currentTargetIndex]
    if (
      current &&
      clientY >= current.top - hysteresisPx &&
      clientY <= current.bottom + hysteresisPx
    ) {
      return currentTargetIndex
    }
  }

  let closest = startIndex
  let best = Number.POSITIVE_INFINITY
  rows.forEach((row, idx) => {
    const dist = distanceToRowBand(clientY, row)
    if (dist < best) {
      best = dist
      closest = idx
    }
  })
  return closest
}

/** Measured step to the next block row in the list (height + gaps / siblings). */
export function mobileListSlotPitch(
  rows: MobileRowLayoutSample[],
  fromIndex: number,
  listGapPx = 8,
): number {
  if (fromIndex < 0 || fromIndex >= rows.length) return listGapPx + 52
  if (fromIndex < rows.length - 1) {
    return rows[fromIndex + 1]!.offsetTop - rows[fromIndex]!.offsetTop
  }
  return rows[fromIndex]!.height + listGapPx
}

export function mobileListDropOffsetTop(
  rows: MobileRowLayoutSample[],
  startIndex: number,
  targetIndex: number,
): number {
  const from = rows[startIndex]
  const to = rows[targetIndex]
  if (!from || !to) return 0
  return to.offsetTop - from.offsetTop
}