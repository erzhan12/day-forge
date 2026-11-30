import { describe, expect, it } from "vitest"
import { closestMobileRowIndex } from "../src/utils/mobileListDragHitTest"

describe("mobile list drag hit-testing (feature 0119)", () => {
  const rows = [
    { id: 1, mid: 126 },
    { id: 2, mid: 186 },
    { id: 3, mid: 246 },
  ]

  it("ignores the dragged row so the index does not snap back to the start", () => {
    expect(closestMobileRowIndex(126, rows, 1, 0)).toBe(1)
    expect(closestMobileRowIndex(140, rows, 1, 0)).toBe(1)
  })

  it("picks the nearest non-excluded row", () => {
    expect(closestMobileRowIndex(200, rows, 2, 1)).toBe(2)
    expect(closestMobileRowIndex(160, rows, 2, 1)).toBe(0)
  })
})