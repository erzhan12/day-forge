import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"

const { visit } = vi.hoisted(() => ({ visit: vi.fn() }))
vi.mock("@inertiajs/vue3", () => ({
  router: { visit },
  Link: { template: "<a><slot /></a>" },
}))

import DateNavigator from "../src/components/DateNavigator.vue"

/** Declarations of the rule whose whole selector is `selector`. */
function ruleBody(source: string, selector: string): string {
  const start = source.indexOf(`\n${selector} {`)
  if (start === -1) throw new Error(`No rule for ${selector}`)
  return source.slice(source.indexOf("{", start) + 1, source.indexOf("}", start))
}

describe("DateNavigator", () => {
  it("uses the saved-zone today supplied by the page", async () => {
    const wrapper = mount(DateNavigator, {
      props: { date: "2026-03-07", today: "2026-03-08" },
    })
    await wrapper.get(".today-btn").trigger("click")
    expect(visit).toHaveBeenLastCalledWith("/schedule/2026-03-08/")
    await wrapper.setProps({ today: "2026-03-07" })
    expect(wrapper.find(".today-btn").exists()).toBe(false)
  })

  it("moves one civil day across DST boundaries", async () => {
    const wrapper = mount(DateNavigator, {
      props: { date: "2026-03-08", today: "2026-03-08" },
    })
    await wrapper.findAll(".nav-btn")[2].trigger("click")
    expect(visit).toHaveBeenLastCalledWith("/schedule/2026-03-09/")
    await wrapper.findAll(".nav-btn")[0].trigger("click")
    expect(visit).toHaveBeenLastCalledWith("/schedule/2026-03-07/")
  })

  it("sticks to the top of the schedule column", () => {
    const src = readFileSync(
      resolve(__dirname, "../src/components/DateNavigator.vue"),
      "utf8",
    )
    // Read only the rule blocks for the header itself, so a declaration on
    // another selector cannot satisfy the check.
    const header = ruleBody(src, ".date-navigator")
    expect(header).toMatch(/(^|[\s;])position:\s*sticky;/)
    expect(header).toMatch(/(^|[\s;])top:\s*0;/)
    expect(header).toMatch(/(^|[\s;])z-index:\s*20;/)

    const dark4a = ruleBody(src, 'html[data-theme="dark_4a"] .date-navigator')
    expect(dark4a).toMatch(/(^|[\s;])background:\s*#1b1d20;/i)
    expect(dark4a).toMatch(/(^|[\s;])border-bottom-color:\s*#34363b;/i)
  })
})
