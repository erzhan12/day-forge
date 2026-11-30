export type MobileRowLayoutSample = {
  id: number
  mid: number
}

/** Closest row by original layout mids; skips the dragged row (feature 0119). */
export function closestMobileRowIndex(
  clientY: number,
  rows: MobileRowLayoutSample[],
  excludeId: number,
  fallbackIndex: number,
): number {
  if (rows.length === 0) return fallbackIndex
  let closest = fallbackIndex
  let best = Number.POSITIVE_INFINITY
  rows.forEach((row, idx) => {
    if (row.id === excludeId) return
    const dist = Math.abs(clientY - row.mid)
    if (dist < best) {
      best = dist
      closest = idx
    }
  })
  return closest
}