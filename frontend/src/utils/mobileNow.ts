import type { TimeBlock, UserCategory } from "../types"
import { getCategoryColor } from "./categoryColors"
import type { MobileRow } from "./mobileRows"
import { findCurrentBlock, remainingMinutesForBlock, timeToMinutes } from "./scheduleTime"

// Current-block progress of the Dark 4a phone list (feature 0114, SPEC 11.4
// mode A). "Now" belongs to the half-open [start, end) range of a block, and
// only on the viewed day when that day is today.

/** Fill and bar colour for a block without a category colour. */
export const NOW_FALLBACK_COLOR = "#9CA3AF"

export interface MobileBlockProgress {
  /** Whole minutes to the block's end; at least 1 while inside the slot. */
  remainingMinutes: number
  /** Elapsed share of the block, 0–100, one decimal. */
  elapsedPercent: number
}

export function mobileBlockProgress(block: TimeBlock, nowMinutes: number): MobileBlockProgress | null {
  const remaining = remainingMinutesForBlock(block, nowMinutes)
  if (remaining === null) return null
  const start = timeToMinutes(block.start_time)
  const span = timeToMinutes(block.end_time) - start
  const elapsed = Math.round(((nowMinutes - start) / span) * 1000) / 10
  return { remainingMinutes: Math.max(1, remaining), elapsedPercent: elapsed }
}

/** The block of `rows` that holds now, or null off-today, off-clock or in a gap. */
export function currentMobileBlock(
  rows: MobileRow[],
  nowMinutes: number | null,
  nowDate: string | null,
  viewedDate: string,
): TimeBlock | null {
  if (nowMinutes === null || nowDate === null || nowDate !== viewedDate) return null
  const blocks = rows.flatMap((row) => (row.kind === "block" ? [row.block] : []))
  return findCurrentBlock(blocks, nowMinutes, nowDate)
}

/** Category colour of the current block, or the fallback when it has none. */
export function nowAccentColor(block: TimeBlock, categories?: UserCategory[]): string {
  if (!block.category?.trim()) return NOW_FALLBACK_COLOR
  return getCategoryColor(block.category, undefined, categories) || NOW_FALLBACK_COLOR
}
