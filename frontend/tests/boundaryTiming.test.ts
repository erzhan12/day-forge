import { describe, expect, it } from "vitest"
import { nextBoundaryMinute, msUntilMinutesBoundary } from "../src/utils/boundaryTiming"
import type { TimeBlock } from "../src/types"

function block(id: number, start: string, end: string): TimeBlock {
  return {
    id,
    title: `b${id}`,
    start_time: start,
    end_time: end,
    category: "work",
    is_completed: false,
    sort_order: id,
  }
}

describe("boundaryTiming", () => {
  it("nextBoundaryMinute picks the earliest start/end after now", () => {
    const blocks = [block(1, "09:30", "10:00"), block(2, "09:45", "11:00")]
    expect(nextBoundaryMinute(blocks, 570)).toBe(585)
    expect(nextBoundaryMinute(blocks, 585)).toBe(600)
  })

  it("msUntilMinutesBoundary is positive for a future minute", () => {
    const instant = new Date("2026-06-15T09:29:30.000Z")
    const ms = msUntilMinutesBoundary(instant, "UTC", 570)
    expect(ms).toBeGreaterThan(0)
    expect(ms).toBeLessThanOrEqual(60_000)
  })
})