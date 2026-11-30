import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { enableAutoUnmount, mount } from "@vue/test-utils"
import { nextTick, ref } from "vue"
import { ScheduleContainerKey, ScheduleDragKey, ScheduleUndoKey } from "../src/composables/scheduleContext"
import { makeCategories } from "./helpers/schedule"

vi.mock("../src/composables/useSchedule", () => ({
  useSchedule: () => ({
    updateBlock: vi.fn(),
    deleteBlock: vi.fn(),
    reorderBlocks: vi.fn(),
  }),
}))
vi.mock("@inertiajs/vue3", () => ({
  usePage: () => ({ props: { ui_preferences: { theme: "dark_4a" } } }),
}))

import TimelineMobile from "../src/components/TimelineMobile.vue"
import { inUpperThird, nowDirection, upperThirdDelta } from "../src/utils/mobileNowScroll"
import { timeToMinutes, type ScheduleWindowBounds } from "../src/utils/scheduleTime"
import type { TimeBlock } from "../src/types"

enableAutoUnmount(afterEach)

const AREA = { top: 56, bottom: 615 } // 375 x 667: header 56, dock 52
const box = (top: number, height = 52) => ({ top, bottom: top + height })

describe("mobileNowScroll geometry (feature 0114, SPEC 11.4)", () => {
  it("calls an element above, below or visible against the area between header and dock", () => {
    expect(nowDirection(box(-100), AREA)).toBe("above")
    expect(nowDirection(box(4, 52), AREA)).toBe("above") // bottom 56 = header edge, fully hidden
    expect(nowDirection(box(700), AREA)).toBe("below")
    expect(nowDirection(box(615), AREA)).toBe("below")
    expect(nowDirection(box(30), AREA)).toBeNull() // partly under the header still shows
    expect(nowDirection(box(300), AREA)).toBeNull()
    expect(nowDirection(box(580), AREA)).toBeNull() // partly above the dock still shows
  })

  it("knows the upper third of the visible area", () => {
    // 559 px area: the upper third ends at 56 + 186.33.
    expect(inUpperThird(box(70), AREA)).toBe(true)
    expect(inUpperThird(box(56), AREA)).toBe(true)
    expect(inUpperThird(box(200), AREA)).toBe(false)
    expect(inUpperThird(box(40), AREA)).toBe(false)
    expect(inUpperThird(box(400), AREA)).toBe(false)
  })

  it("scrolls by zero when already in the upper third and otherwise centres the element in it", () => {
    expect(upperThirdDelta(box(100), AREA)).toBe(0)
    // Target top = 56 + (186.33 - 52) / 2 = 123.17.
    expect(upperThirdDelta(box(500), AREA)).toBeCloseTo(500 - 123.17, 1)
    expect(upperThirdDelta(box(-300), AREA)).toBeCloseTo(-300 - 123.17, 1)
  })
})

const DATE = "2026-11-27"
const WINDOW: ScheduleWindowBounds = {
  start: "05:00", end: "22:00", startMinutes: timeToMinutes("05:00"), endMinutes: timeToMinutes("22:00"),
}
const m = (hhmm: string) => timeToMinutes(hhmm)
function block(id: number, title: string, start: string, end: string): TimeBlock {
  return { id, title, start_time: start, end_time: end, category: "health", is_completed: false, sort_order: id }
}
const DAY = [block(1, "Kick-off", "13:55", "14:20"), block(2, "Lunch Walk", "16:05", "17:05")]

// getBoundingClientRect has no layout in jsdom: the current row, header and dock report these boxes.
const geometry = { current: box(400), header: { top: 0, bottom: 56 }, dock: { top: 615, bottom: 667 } }
let scrollTo: ReturnType<typeof vi.fn>

function rectOf(b: { top: number; bottom: number }) {
  return { ...b, left: 0, right: 375, width: 375, height: b.bottom - b.top, x: 0, y: b.top, toJSON: () => ({}) } as DOMRect
}

function mountList(nowMinutes: number | null, nowDate: string | null = DATE, date = DATE) {
  return mount(TimelineMobile, {
    props: { date, blocks: DAY, window: WINDOW, disabled: false, categories: makeCategories(), nowMinutes, nowDate },
    attachTo: document.body,
    global: {
      stubs: {
        teleport: true,
        TransitionGroup: false,
        Transition: false,
      },
      provide: {
        [ScheduleUndoKey]: { pushUndo: vi.fn() },
        [ScheduleDragKey]: {
          startDrag: vi.fn(), isDragging: ref(false), dragBlockId: ref(null), shiftedBlockIds: ref(new Set()),
        },
        [ScheduleContainerKey]: ref(null),
      },
    },
  })
}

async function settle() {
  await nextTick()
  await new Promise((resolve) => requestAnimationFrame(() => resolve(null)))
  await nextTick()
}

beforeEach(() => {
  geometry.current = box(400)
  scrollTo = vi.fn()
  vi.stubGlobal("scrollTo", scrollTo)
  Object.defineProperty(window, "scrollY", { value: 1000, configurable: true })
  Object.defineProperty(window, "innerHeight", { value: 667, configurable: true })
  document.body.insertAdjacentHTML("beforeend",
    '<header data-testid="mobile-header"></header><div data-testid="command-bar"></div>')
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    if (this.matches("[data-now-current]")) return rectOf(geometry.current)
    if (this.matches('[data-testid="mobile-header"]')) return rectOf(geometry.header)
    if (this.matches('[data-testid="command-bar"]')) return rectOf(geometry.dock)
    return rectOf({ top: 0, bottom: 0 })
  })
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  document.body.innerHTML = ""
})

describe("autoscroll to now on the phone list (feature 0114, SPEC 11.4)", () => {
  it("scrolls the current row into the upper third when today opens", async () => {
    mountList(m("16:35"))
    await settle()
    expect(scrollTo).toHaveBeenCalledTimes(1)
    const arg = scrollTo.mock.calls[0][0] as { top: number; behavior: string }
    expect(arg.top).toBeCloseTo(1000 + 400 - 123.17, 1)
    expect(arg.behavior).toBe("smooth")
  })

  it("does not move when the current row is already in the upper third", async () => {
    geometry.current = box(100)
    mountList(m("16:35"))
    await settle()
    expect(scrollTo).not.toHaveBeenCalled()
  })

  it("marks the current block, free row or Now line as the scroll target", async () => {
    for (const [time, selector] of [["16:35", ".mobile-block-row--now"], ["15:10", ".mobile-gap-row--now"], ["04:30", '[data-testid="mobile-now-line"]']]) {
      const w = mountList(m(time))
      await settle()
      expect(w.get("[data-now-current]").find(selector).exists() || w.get("[data-now-current]").element.matches(selector)).toBe(true)
      expect(w.findAll("[data-now-current]")).toHaveLength(1)
      w.unmount()
    }
  })

  it("scrolls instantly under prefers-reduced-motion", async () => {
    vi.stubGlobal("matchMedia", vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }))
    mountList(m("16:35"))
    await settle()
    expect((scrollTo.mock.calls[0][0] as { behavior: string }).behavior).toBe("instant")
  })

  it("does nothing off-today", async () => {
    const w = mountList(m("16:35"), null)
    await settle()
    expect(scrollTo).not.toHaveBeenCalled()
    expect(w.find("[data-now-current]").exists()).toBe(false)
    expect(w.find('[data-testid="mobile-now-button"]').exists()).toBe(false)
  })

  it("does not scroll again on the minute tick, but does when today is opened again", async () => {
    const w = mountList(m("16:35"))
    await settle()
    await w.setProps({ nowMinutes: m("16:36") })
    await settle()
    expect(scrollTo).toHaveBeenCalledTimes(1)
    await w.setProps({ nowMinutes: null, nowDate: null, date: "2026-11-28" })
    await settle()
    await w.setProps({ nowMinutes: m("16:40"), nowDate: DATE, date: DATE })
    await settle()
    expect(scrollTo).toHaveBeenCalledTimes(2)
  })
})

describe("Now button on the phone list (feature 0114, SPEC 11.4)", () => {
  const button = (w: ReturnType<typeof mountList>) => w.find('[data-testid="mobile-now-button"]')

  it("shows nothing while the current row is visible", async () => {
    geometry.current = box(100)
    const w = mountList(m("16:35"))
    await settle()
    expect(button(w).exists()).toBe(false)
  })

  it("says Now ↓ when the current row is below and Now ↑ when it is above, and follows scrolling", async () => {
    geometry.current = box(100)
    const w = mountList(m("16:35"))
    await settle()
    geometry.current = box(900)
    window.dispatchEvent(new Event("scroll"))
    await settle()
    expect(button(w).text()).toBe("Now ↓")
    expect(button(w).attributes("aria-label")).toBe("Scroll to now, below")
    geometry.current = box(-400)
    window.dispatchEvent(new Event("scroll"))
    await settle()
    expect(button(w).text()).toBe("Now ↑")
    expect(button(w).attributes("aria-label")).toBe("Scroll to now, above")
    geometry.current = box(300)
    window.dispatchEvent(new Event("scroll"))
    await settle()
    expect(button(w).exists()).toBe(false)
  })

  it("scrolls the current row into the upper third when tapped", async () => {
    geometry.current = box(100)
    const w = mountList(m("16:35"))
    await settle()
    geometry.current = box(900)
    window.dispatchEvent(new Event("scroll"))
    await settle()
    await button(w).trigger("click")
    const arg = scrollTo.mock.calls.at(-1)![0] as { top: number; behavior: string }
    expect(arg.top).toBeCloseTo(1000 + 900 - 123.17, 1)
    expect(arg.behavior).toBe("smooth")
  })

  it("is not there off-today or on a day without a current row marker", async () => {
    geometry.current = box(900)
    const w = mountList(m("16:35"), "2026-11-26")
    await settle()
    window.dispatchEvent(new Event("scroll"))
    await settle()
    expect(button(w).exists()).toBe(false)
  })
})
