import type { TimeBlock } from "../types"
import { timeToMinutes } from "../utils/scheduleTime"

/** Start minute for a list drag drop (feature 0119): down → after target's end; up → target's start. */
export function mobileDropStartMinutes(
  targetBlock: TimeBlock,
  startIndex: number,
  targetIndex: number,
): number {
  if (targetIndex > startIndex) {
    return timeToMinutes(targetBlock.end_time)
  }
  return timeToMinutes(targetBlock.start_time)
}