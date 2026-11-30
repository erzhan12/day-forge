import { describe, expect, it } from "vitest"
import { mobileBlocksMatchDragSnapshot } from "../src/utils/mobileListDragSnapshot"
import type { TimeBlock } from "../src/types"

function tb(id: number, start: string, end: string, sort: number): TimeBlock {
  return {
    id,
    title: "t",
    start_time: start,
    end_time: end,
    category: "work",
    is_completed: false,
    sort_order: sort,
  }
}

describe("mobileBlocksMatchDragSnapshot (feature 0119)", () => {
  const snap = [tb(1, "10:00", "10:30", 1), tb(2, "11:00", "11:30", 2)]

  it("detects start or end or sort changes", () => {
    expect(mobileBlocksMatchDragSnapshot(snap, snap)).toBe(true)
    expect(mobileBlocksMatchDragSnapshot([tb(1, "10:05", "10:30", 1), snap[1]!], snap)).toBe(false)
    expect(mobileBlocksMatchDragSnapshot([snap[0]!, tb(2, "11:00", "11:35", 2)], snap)).toBe(false)
    expect(mobileBlocksMatchDragSnapshot([snap[0]!, tb(2, "11:00", "11:30", 3)], snap)).toBe(false)
  })

  it("fails when a block is added or removed", () => {
    expect(mobileBlocksMatchDragSnapshot([snap[0]!], snap)).toBe(false)
    expect(mobileBlocksMatchDragSnapshot([...snap, tb(3, "12:00", "12:30", 3)], snap)).toBe(false)
  })
})