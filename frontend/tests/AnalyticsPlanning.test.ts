import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { reactive } from "vue"

const { router } = vi.hoisted(() => ({ router: { reload: vi.fn(), push: vi.fn(), visit: vi.fn() } }))
const page = reactive({ url: "/analytics/2027-01-14/", props: {} })
vi.mock("@inertiajs/vue3", () => ({
  Link: { props: ["href"], template: '<a :href="href"><slot /></a>' },
  router,
  usePage: () => page,
}))

import Analytics from "../src/pages/Analytics.vue"
import type { PlanningBlock, PlanningDay, PlanningReport } from "../src/utils/planningReport"
import { makeCategories } from "./helpers/schedule"
import { makeDay, makeDays, makePlanningBlock, makeReport } from "./helpers/planning"

enableAutoUnmount(afterEach)

const TODAY = "2027-01-14"
let answer: { status: number; data: unknown }
const fetchSpy = vi.fn()

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2027-01-14T12:00:00Z") })
  vi.clearAllMocks()
  page.url = `/analytics/${TODAY}/`
  fetchSpy.mockImplementation(() => Promise.resolve({
    ok: answer.status < 400, status: answer.status, text: () => Promise.resolve(JSON.stringify(answer.data)),
  }))
  vi.stubGlobal("fetch", fetchSpy)
})
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

async function show(report: PlanningReport, url = page.url, date = TODAY) {
  answer = { status: 200, data: report }
  page.url = url
  const wrapper = mount(Analytics, {
    attachTo: document.body,
    props: {
      review: null, schedule: null, blocks: [], date, categories: makeCategories(),
      streak: { current: 0, threshold: 0.8, window_days: 30 },
    },
  })
  await flushPromises()
  return wrapper
}
const showDay = (day: PlanningDay, blocks: PlanningBlock[] = [], overrides: Partial<PlanningReport> = {}) =>
  show(makeReport([day], { blocks, ...overrides }), `/analytics/${day.date}/`, day.date)
const showPeriod = (days: number, make?: (date: string, index: number) => PlanningDay, overrides: Partial<PlanningReport> = {}) =>
  show(makeReport(makeDays(TODAY, days === 7 ? 14 : days, make), overrides), `/analytics/${TODAY}/?view=period&days=${days}`)

describe("day view", () => {
  it("leads with the share, then the changes, groups and blocks", async () => {
    const wrapper = await showDay(makeDay("2027-01-13", { ahead: 3, on_the_go: 2 }), [
      makePlanningBlock(), makePlanningBlock({ title: "Groceries", group: "on_the_go", deleted: true }),
    ])
    expect(wrapper.get(".hero-pct").text()).toBe("60%")
    expect(wrapper.get(".hero-of").text()).toBe("3 of 5 counted blocks")
    expect(wrapper.findAll("h2").map((heading) => heading.text())).toEqual([
      "Planning", "Plan changes", "Done by group", "Blocks", "Completion", "By category", "Skipped", "Notes",
    ])
    expect(wrapper.get(".waffle").attributes("aria-label")).toBe("Planned ahead, On the go (deleted)")
    expect(wrapper.find(".note").exists()).toBe(false)
  })

  it("opens and closes the details of a block", async () => {
    const wrapper = await showDay(makeDay("2027-01-13", { ahead: 1 }), [makePlanningBlock({ created_at: "2027-01-12T21:45:00+05:00" })])
    const button = wrapper.get(".blk-btn")
    const detail = wrapper.get(".blk-detail")
    expect(button.attributes("aria-expanded")).toBe("false")
    expect(detail.attributes("inert")).toBeDefined()
    await button.trigger("click")
    expect(button.attributes("aria-expanded")).toBe("true")
    expect(button.attributes("aria-controls")).toBe(detail.attributes("id"))
    expect(detail.attributes("inert")).toBeUndefined()
    expect(detail.text()).toContain("Jan 12, 21:45")
    await button.trigger("click")
    expect(button.attributes("aria-expanded")).toBe("false")
  })

  it.each([
    ["an empty day", makeDay("2027-01-13"), "No blocks", "Nothing was planned or added"],
    ["AI drafts only", makeDay("2027-01-13", { ai_draft: 4 }), "No share", "All 4 blocks on this day came from an AI draft"],
    ["unrecorded blocks only", makeDay("2027-01-13", { unknown: 4 }), "No share", "None of the 4 blocks"],
    ["AI drafts and unrecorded blocks", makeDay("2027-01-13", { ai_draft: 1, unknown: 4 }), "No share", "Neither is counted"],
  ])("explains why %s has no share", async (_name, day, title, text) => {
    const wrapper = await showDay(day)
    expect(wrapper.get(".hero-none").text()).toBe(title)
    expect(wrapper.get(".share-card").text()).toContain(text)
    expect(wrapper.find(".hero-pct").exists()).toBe(false)
  })

  it("shows a day without planned blocks as 0%", async () => {
    const wrapper = await showDay(makeDay("2027-01-13", { on_the_go: 5 }))
    expect(wrapper.get(".hero-pct").text()).toBe("0%")
  })

  const UNRECORDED = { history_complete: false }
  it.each([
    ["before the history", makeDay("2026-12-20", { unknown: 3 }, UNRECORDED), "2026-12-27", "Planning history starts on December 27, 2026"],
    ["on its first day", makeDay("2026-12-27", { ahead: 4, unknown: 3 }, UNRECORDED), "2026-12-27", "History of that first day is partial"],
    ["when it has not started", makeDay("2027-01-13", { unknown: 3 }, UNRECORDED), null, "Planning history has not started yet"],
    ["with a gap", makeDay("2027-01-13", { ahead: 4, unknown: 1 }, UNRECORDED), "2026-12-27", "Partial history: 1 block on this day has no recorded history and is not counted"],
    ["with lost changes", makeDay("2027-01-13", { ahead: 4 }, UNRECORDED), "2026-12-27", "Partial history: some changes on this day were not recorded"],
    ["with few blocks", makeDay("2027-01-13", { ahead: 2 }), "2026-12-27", "Based on 2 blocks"],
    ["today", makeDay(TODAY, { ahead: 5 }), "2026-12-27", "Today is still in progress"],
  ])("adds one note to a day %s", async (_name, day, history_start, text) => {
    const wrapper = await showDay(day, [], { history_start })
    expect(wrapper.findAll(".note")).toHaveLength(1)
    expect(wrapper.get(".note").text()).toContain(text)
  })

  it("links to the days around, but not to tomorrow", async () => {
    const wrapper = await showDay(makeDay(TODAY))
    expect(wrapper.get(".datenav a").attributes("href")).toBe("/analytics/2027-01-13/")
    expect(wrapper.get(".datenav button").attributes("disabled")).toBeDefined()
    await wrapper.setProps({ date: "2027-01-12" })
    expect(wrapper.findAll(".datenav a").map((link) => link.attributes("href"))).toEqual(["/analytics/2027-01-11/", "/analytics/2027-01-13/"])
  })
})

describe("loading and errors", () => {
  it("keeps the rest of the page when the report fails", async () => {
    answer = { status: 500, data: {} }
    const wrapper = mount(Analytics, { props: {
      review: null, schedule: null, blocks: [], date: TODAY, categories: makeCategories(),
      streak: { current: 0, threshold: 0.8, window_days: 30 },
    } })
    expect(wrapper.get('[role="status"]').text()).toBe("Loading planning report…")
    await flushPromises()
    expect(wrapper.get(".report-error").text()).toContain("could not be loaded")
    expect(wrapper.find(".completion-bar").exists()).toBe(true)
    answer = { status: 200, data: makeReport([makeDay(TODAY, { ahead: 1 })]) }
    await wrapper.get(".report-error button").trigger("click")
    await flushPromises()
    expect(wrapper.find(".report-error").exists()).toBe(false)
    expect(wrapper.get(".hero-pct").text()).toBe("100%")
  })
})

describe("period view", () => {
  it("switches the view through the address", async () => {
    const wrapper = await showDay(makeDay(TODAY))
    await wrapper.findAll(".seg button")[1].trigger("click")
    expect(router.push).toHaveBeenCalledWith(expect.objectContaining({ url: `/analytics/${TODAY}/?view=period&days=7` }))
    answer = { status: 200, data: makeReport(makeDays(TODAY, 30)) }
    page.url = `/analytics/${TODAY}/?view=period&days=30`
    await flushPromises()
    expect(fetchSpy.mock.lastCall![0]).toBe(`/api/export/planning/${TODAY}/?days=30&format=json`)
    expect(wrapper.get("h1").text()).toBe("Dec 16, 2026 – Jan 14, 2027")
    expect(wrapper.findAll(".seg button[aria-pressed='true']").map((button) => button.text())).toEqual(["Period", "30 days"])
    expect(wrapper.find(".completion-bar").exists()).toBe(false)
    await wrapper.findAll(".seg button")[0].trigger("click")
    expect(router.push).toHaveBeenLastCalledWith(expect.objectContaining({ url: `/analytics/${TODAY}/` }))
  })

  it("shows seven days and compares them with the seven before", async () => {
    const wrapper = await showPeriod(7, (date, index) => makeDay(date, index < 7 ? { ahead: 1, on_the_go: 3 } : { ahead: 3, on_the_go: 1 }))
    expect(fetchSpy.mock.calls[0][0]).toContain("days=14")
    expect(wrapper.get(".hero-pct").text()).toBe("75%")
    expect(wrapper.get(".share-card").text()).toContain("Previous 7 days: 25% (7 of 28)")
    expect(wrapper.findAll(".col")).toHaveLength(7)
    expect(wrapper.find(".weeks").exists()).toBe(false)
  })

  it("leaves out a comparison without a share", async () => {
    const wrapper = await showPeriod(7, (date, index) => makeDay(date, index < 7 ? { unknown: 2 } : { ahead: 2 }))
    expect(wrapper.text()).not.toContain("Previous 7 days")
  })

  it("explains the days before the history and marks partial days", async () => {
    const wrapper = await showPeriod(30, (date) => date < "2026-12-27"
      ? makeDay(date, { unknown: 2 }, { history_complete: false })
      : makeDay(date, { ahead: 2 }, { history_complete: date !== "2027-01-05" }))
    const notes = wrapper.findAll(".note").map((note) => note.text())
    expect(notes[0]).toContain("Planning history starts on December 27, 2026. 11 days in this period are before that.")
    expect(notes[1]).toContain("Partial history on Jan 5")
    expect(wrapper.findAll(".partial-mk")).toHaveLength(1)
    expect(wrapper.findAll(".week")).toHaveLength(5)
    expect(wrapper.findAll(".week")[0].text()).toContain("No share")
  })

  it("labels only Mondays under 90 days, and every third one on a phone", async () => {
    const wrapper = await showPeriod(90)
    const labels = wrapper.findAll(".xl > span")
    expect(labels).toHaveLength(13)
    expect(labels.every((label) => /^[A-Z][a-z]{2} \d+$/.test(label.text()))).toBe(true)
    expect(labels.filter((label) => label.classes("sparse"))).toHaveLength(8)
  })

  it("opens the table by default on a phone only", async () => {
    expect((await showPeriod(90)).get("details").attributes("open")).toBeUndefined()
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("max-width"), addEventListener: vi.fn(), removeEventListener: vi.fn() }))
    expect((await showPeriod(90)).get("details").attributes("open")).toBeDefined()
  })

  it("opens a day from the chart and moves the focus to its title", async () => {
    const wrapper = await showPeriod(7)
    await wrapper.findAll(".col")[2].trigger("click")
    expect(router.visit).toHaveBeenCalledWith("/analytics/2027-01-10/", expect.objectContaining({ preserveState: true }))
    router.visit.mock.lastCall![1].onSuccess()
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.get("h1").element)
  })

  it("moves between the days with the arrow keys and one tab stop", async () => {
    const wrapper = await showPeriod(30)
    const columns = wrapper.findAll(".col")
    expect(columns.filter((column) => column.attributes("tabindex") === "0")).toHaveLength(1)
    await columns[29].trigger("keydown", { key: "ArrowLeft" })
    await flushPromises()
    expect(document.activeElement).toBe(columns[28].element)
    expect(wrapper.get(".ro-text").text()).toContain("Wed Jan 13")
    await columns[28].trigger("keydown", { key: "Home" })
    expect(wrapper.get(".ro-text").text()).toContain("Wed Dec 16")
    expect(router.visit).not.toHaveBeenCalled()
  })

  it("selects a narrow column on the first tap and opens it on the second", async () => {
    const wrapper = await showPeriod(90)
    const tap = async (index: number) => {
      const column = wrapper.findAll(".col")[index]
      column.element.dispatchEvent(Object.assign(new Event("pointerdown", { bubbles: true }), { pointerType: "touch" }))
      ;(column.element as HTMLElement).focus()
      await column.trigger("click")
    }
    await tap(10)
    expect(router.visit).not.toHaveBeenCalled()
    expect(wrapper.findAll(".col")[10].classes()).toContain("is-selected")
    await tap(11)
    expect(router.visit).not.toHaveBeenCalled()
    await tap(11)
    expect(router.visit).toHaveBeenCalledOnce()
  })
})
