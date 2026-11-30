import { describe, expect, it } from "vitest"
import {
  closestMobileRowIndex,
  mobileListDropOffsetTop,
  mobileListSlotPitch,
} from "../src/utils/mobileListDragHitTest"

const sampleRows = () => [
  { id: 1, top: 100, bottom: 152, mid: 126, offsetTop: 100, height: 52 },
  { id: 2, top: 168, bottom: 220, mid: 194, offsetTop: 168, height: 52 },
  { id: 3, top: 236, bottom: 288, mid: 262, offsetTop: 236, height: 52 },
]

describe("mobile list drag hit-testing (feature 0119)", () => {
  it("returns startIndex when release is within the original slot", () => {
    const rows = sampleRows()
    expect(closestMobileRowIndex(126, rows, 0, 0)).toBe(0)
    expect(closestMobileRowIndex(140, rows, 0, 1)).toBe(0)
    expect(closestMobileRowIndex(100, rows, 0, 1)).toBe(0)
  })

  it("includes the dragged row's original band when picking a far slot", () => {
    const rows = sampleRows()
    expect(closestMobileRowIndex(260, rows, 0, 0)).toBe(2)
    expect(closestMobileRowIndex(194, rows, 0, 2)).toBe(1)
  })

  it("uses measured offsetTop for drop travel and slot pitch", () => {
    const rows = sampleRows()
    expect(mobileListSlotPitch(rows, 0)).toBe(68)
    expect(mobileListDropOffsetTop(rows, 0, 2)).toBe(136)
  })
})