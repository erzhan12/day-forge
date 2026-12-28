import { describe, expect, it } from "vitest"
import { habiticaHealth } from "../src/utils/habiticaHealth"

const daily = (value: unknown, streak: number | null = null) =>
  ({ type: "daily", value, streak }) as Parameters<typeof habiticaHealth>[0]

describe("habiticaHealth", () => {
  it.each([
    [-1000, "darkred", "Critical"],
    [-20.01, "darkred", "Critical"],
    [-20, "red", "Struggling"],
    [-10.01, "red", "Struggling"],
    [-10, "orange", "Slipping"],
    [-1.01, "orange", "Slipping"],
    [-1, "yellow", "Neutral"],
    [0, "yellow", "Neutral"],
    [0.99, "yellow", "Neutral"],
    [1, "green", "Steady"],
    [4.99, "green", "Steady"],
    [5, "lightblue", "Strong"],
    [9.99, "lightblue", "Strong"],
    [10, "brightblue", "Thriving"],
    [1000, "brightblue", "Thriving"],
  ])("puts a boundary into the higher tier", (value, tier, label) => {
    expect(habiticaHealth(daily(value))).toMatchObject({ tier, label })
  })

  it("has no tier for a todo or without a finite value", () => {
    expect(habiticaHealth({ type: "todo", value: 3 })).toBeNull()
    for (const value of [null, undefined, NaN, Infinity, -Infinity]) {
      expect(habiticaHealth(daily(value))).toBeNull()
    }
  })

  it("keeps a streak from two days on and shows at most one decimal", () => {
    expect(habiticaHealth(daily(-14.08, 2))).toMatchObject({ value: "-14.1", streak: 2 })
    expect(habiticaHealth(daily(-0.01, 1))).toMatchObject({ value: "-0.1", streak: null })
    expect(habiticaHealth(daily(0))).toMatchObject({ value: "0" })
    expect(habiticaHealth(daily(4.1))).toMatchObject({ value: "4.1" })
    // Rounded to the nearest, these would show a value of the next tier.
    expect(habiticaHealth(daily(-10.04))).toMatchObject({ label: "Struggling", value: "-10.1" })
    expect(habiticaHealth(daily(0.99))).toMatchObject({ label: "Neutral", value: "0.9" })
    expect(habiticaHealth(daily(5))).toMatchObject({ value: "5", streak: null })
  })
})
