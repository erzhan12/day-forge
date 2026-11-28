import type { TimeBlock, UserCategory } from "../types"
import { getCategoryColor } from "./categoryColors"
import type { MobileRow } from "./mobileRows"
import { findCurrentBlock, minutesToTime, remainingMinutesForBlock, timeToMinutes } from "./scheduleTime"

// Current-time indicator of the Dark 4a phone list (feature 0114, SPEC 11.4).
// "Now" belongs to the half-open [start, end) range of a row, and only on the
// viewed day when that day is today. Exactly one mode applies: A inside a
// block, B inside a free row, C (a Now line) when no row holds now.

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

export type MobileNow =
  | { mode: "block"; block: TimeBlock }
  | { mode: "gap"; key: string; remainingMinutes: number }
  /** The line goes before the row `beforeKey`, or last when it is null. */
  | { mode: "line"; beforeKey: string | null; time: string }

/** Which of the three modes holds now, or null off-today. */
export function resolveMobileNow(
  rows: MobileRow[],
  nowMinutes: number | null,
  nowDate: string | null,
  viewedDate: string,
): MobileNow | null {
  if (nowMinutes === null || nowDate === null || nowDate !== viewedDate) return null
  const block = currentMobileBlock(rows, nowMinutes, nowDate, viewedDate)
  if (block) return { mode: "block", block }
  for (const row of rows) {
    if (row.kind !== "gap") continue
    const end = timeToMinutes(row.end_time)
    if (timeToMinutes(row.start_time) <= nowMinutes && nowMinutes < end) {
      return { mode: "gap", key: row.key, remainingMinutes: Math.max(1, end - nowMinutes) }
    }
  }
  const next = rows.find((row) => timeToMinutes(rowStart(row)) > nowMinutes)
  return { mode: "line", beforeKey: next?.key ?? null, time: minutesToTime(nowMinutes) }
}

function rowStart(row: MobileRow): string {
  return row.kind === "block" ? row.block.start_time : row.start_time
}
