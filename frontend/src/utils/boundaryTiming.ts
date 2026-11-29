import type { TimeBlock } from "../types"
import { timeToMinutes } from "./scheduleTime"
import { zonedDateTime } from "./date"

/** Minutes until the next schedule boundary strictly after `afterMinute`, or null. */
export function nextBoundaryMinute(
  blocks: TimeBlock[],
  afterMinute: number,
): number | null {
  let best: number | null = null
  for (const block of blocks) {
    for (const t of [block.start_time, block.end_time]) {
      const m = timeToMinutes(t)
      if (m <= afterMinute) continue
      if (best === null || m < best) best = m
    }
  }
  return best
}

/** Wall-clock milliseconds until `targetMinutes` on today's civil date in `timeZone`. */
export function msUntilMinutesBoundary(
  instant: Date,
  timeZone: string,
  targetMinutes: number,
): number {
  const sample = zonedDateTime(instant, timeZone)
  const nowMinutes = sample.minutes
  if (targetMinutes <= nowMinutes) return 0

  const deltaMinutes = targetMinutes - nowMinutes
  const secondsIntoMinute = readSecondsInZone(instant, timeZone)
  const ms =
    (deltaMinutes - 1) * 60_000 + Math.max(0, (60 - secondsIntoMinute) * 1000)
  return Math.max(0, ms)
}

function readSecondsInZone(instant: Date, timeZone: string): number {
  try {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone,
      second: "numeric",
    }).formatToParts(instant)
    const sec = Number(parts.find((p) => p.type === "second")?.value ?? "0")
    return Number.isFinite(sec) ? sec : 0
  } catch {
    return instant.getUTCSeconds()
  }
}