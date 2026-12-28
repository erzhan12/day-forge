import { describe, it, expect } from "vitest"
import { mount } from "@vue/test-utils"
import StreakCounter from "../src/components/StreakCounter.vue"

describe("StreakCounter", () => {
  it("shows a zero streak", () => {
    const wrapper = mount(StreakCounter, {
      props: { streak: 0, threshold: 0.8 },
    })
    expect(wrapper.text()).toContain("0-day streak")
  })

  it("shows a positive streak", () => {
    const wrapper = mount(StreakCounter, {
      props: { streak: 12, threshold: 0.8 },
    })
    expect(wrapper.text()).toContain("12-day streak")
  })

  it("tooltip reflects threshold", () => {
    const wrapper = mount(StreakCounter, {
      props: { streak: 5, threshold: 0.7 },
    })
    expect(wrapper.attributes("title")).toBe(
      "Days with ≥ 70% completion",
    )
  })
})
