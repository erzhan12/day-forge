import { describe, expect, it } from "vitest"
import { pushMotionSample, swipeReleaseVelocityPxMs } from "../src/utils/swipeVelocity"

describe("swipeReleaseVelocityPxMs (feature 0119)", () => {
  it("returns zero velocity when release shares the same timestamp as every sample", () => {
    const samples = pushMotionSample([], { clientY: 0, timeStamp: 0 })
    const withMove = pushMotionSample(samples, { clientY: 8, timeStamp: 0 })
    const velocity = swipeReleaseVelocityPxMs(withMove, { clientY: 8, timeStamp: 0 })
    expect(velocity).toBe(0)
  })

  it("exceeds the dismiss velocity threshold inside the sample window", () => {
    let samples = pushMotionSample([], { clientY: 0, timeStamp: 0 })
    samples = pushMotionSample(samples, { clientY: 18, timeStamp: 50 })
    expect(swipeReleaseVelocityPxMs(samples, { clientY: 18, timeStamp: 75 })).toBeGreaterThan(0.11)
  })

  it("measures velocity over the sample window, not only the last frame", () => {
    const samples = pushMotionSample(
      [],
      { clientY: 0, timeStamp: 0 },
    )
    const withMove = pushMotionSample(samples, { clientY: 5, timeStamp: 40 })
    const velocity = swipeReleaseVelocityPxMs(withMove, { clientY: 10, timeStamp: 80 })
    expect(velocity).toBeCloseTo(0.125, 3)
  })
})