import { describe, expect, it } from "vitest"
import { mobileDropStartMinutes } from "../src/utils/mobileListDragDrop"
import { timeToMinutes } from "../src/utils/scheduleTime"
import type { TimeBlock } from "../src/types"

function block(id: number, start: string, end: string): TimeBlock {
  return {
    id,
    title: `B${id}`,
    start_time: start,
    end_time: end,
    category: "work",
    is_completed: false,
    sort_order: id,
  }
}

describe("mobileDropStartMinutes (feature 0119)", () => {
  it("uses the target block end time when dragging down", () => {
    const target = block(2, "11:00", "11:30")
    expect(mobileDropStartMinutes(target, 0, 1)).toBe(timeToMinutes("11:30"))
  })

  it("uses the target block start time when dragging up", () => {
    const target = block(1, "10:00", "10:30")
    expect(mobileDropStartMinutes(target, 1, 0)).toBe(timeToMinutes("10:00"))
  })
})