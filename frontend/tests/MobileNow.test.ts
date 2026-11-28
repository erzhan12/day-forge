import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { enableAutoUnmount, mount } from "@vue/test-utils"
import { ref } from "vue"
import { ScheduleContainerKey, ScheduleDragKey, ScheduleUndoKey } from "../src/composables/scheduleContext"
import { makeCategories } from "./helpers/schedule"

vi.mock("../src/composables/useSchedule", () => ({
  useSchedule: () => ({ updateBlock: vi.fn(), deleteBlock: vi.fn() }),
}))
vi.mock("@inertiajs/vue3", () => ({
  usePage: () => ({ props: { ui_preferences: { theme: "dark_4a" } } }),
}))

import TimelineMobile from "../src/components/TimelineMobile.vue"
import { buildMobileRows } from "../src/utils/mobileRows"
import { currentMobileBlock, mobileBlockProgress, NOW_FALLBACK_COLOR } from "../src/utils/mobileNow"
import { timeToMinutes, type ScheduleWindowBounds } from "../src/utils/scheduleTime"
import type { TimeBlock } from "../src/types"

enableAutoUnmount(afterEach)

const DATE = "2026-11-27"
const WINDOW: ScheduleWindowBounds = {
  start: "05:00", end: "22:00", startMinutes: timeToMinutes("05:00"), endMinutes: timeToMinutes("22:00"),
}

function block(id: number, title: string, start: string, end: string, extra: Partial<TimeBlock> = {}): TimeBlock {
  return { id, title, start_time: start, end_time: end, category: "health", is_completed: false, sort_order: id, ...extra }
}

const DAY: TimeBlock[] = [
  block(1, "Kick-off", "13:55", "14:20", { category: "personal", is_completed: true }),
  block(2, "Lunch Walk", "16:05", "17:05"),
  block(3, "English", "17:05", "17:50", { category: "work" }),
]

const m = (hhmm: string) => timeToMinutes(hhmm)

function mountList(blocks: TimeBlock[], nowMinutes: number | null, nowDate: string | null = DATE) {
  return mount(TimelineMobile, {
    props: { date: DATE, blocks, window: WINDOW, disabled: false, categories: makeCategories(), nowMinutes, nowDate },
    global: {
      stubs: { teleport: true },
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

beforeEach(() => vi.clearAllMocks())

describe("mobileBlockProgress (feature 0114)", () => {
  const walk = block(2, "Lunch Walk", "16:05", "17:05")

  it("reports whole minutes left and the elapsed share, half-open [start, end)", () => {
    expect(mobileBlockProgress(walk, m("16:05"))).toEqual({ remainingMinutes: 60, elapsedPercent: 0 })
    expect(mobileBlockProgress(walk, m("16:35"))).toEqual({ remainingMinutes: 30, elapsedPercent: 50 })
    expect(mobileBlockProgress(walk, m("17:04"))).toEqual({ remainingMinutes: 1, elapsedPercent: 98.3 })
    expect(mobileBlockProgress(walk, m("17:05"))).toBeNull()
    expect(mobileBlockProgress(walk, m("16:04"))).toBeNull()
  })

  it("never reports less than 1m left while inside the slot", () => {
    const short = block(9, "Ping", "11:40", "11:45")
    for (let now = m("11:40"); now < m("11:45"); now += 1) {
      expect(mobileBlockProgress(short, now)?.remainingMinutes).toBeGreaterThanOrEqual(1)
    }
  })
})

describe("currentMobileBlock (feature 0114)", () => {
  const rows = buildMobileRows(DAY, WINDOW)

  it("picks the block whose half-open range holds now, and the next one at the exact end", () => {
    expect(currentMobileBlock(rows, m("16:35"), DATE, DATE)?.title).toBe("Lunch Walk")
    expect(currentMobileBlock(rows, m("17:04"), DATE, DATE)?.title).toBe("Lunch Walk")
    expect(currentMobileBlock(rows, m("17:05"), DATE, DATE)?.title).toBe("English")
  })

  it("is null in a free gap, off-today, and for another day than the clock's", () => {
    expect(currentMobileBlock(rows, m("15:10"), DATE, DATE)).toBeNull()
    expect(currentMobileBlock(rows, m("16:35"), null, DATE)).toBeNull()
    expect(currentMobileBlock(rows, null, DATE, DATE)).toBeNull()
    expect(currentMobileBlock(rows, m("16:35"), "2026-11-26", DATE)).toBeNull()
  })

  it("resolves overlapping blocks to the earlier start, then sort order", () => {
    const overlap = buildMobileRows([block(5, "B", "10:00", "11:00"), block(4, "A", "09:30", "10:30")], WINDOW)
    expect(currentMobileBlock(overlap, m("10:10"), DATE, DATE)?.title).toBe("A")
  })
})

describe("current block row on the phone (feature 0114, SPEC 11.4 mode A)", () => {
  function row(w: ReturnType<typeof mountList>, title: string) {
    return w.findAll('[data-testid="mobile-block-row"]').find((r) => r.text().includes(title))!
  }

  it("marks only the current block with the elapsed share, category colour, bar and 'Xm left'", () => {
    const w = mountList(DAY, m("16:35"))
    const walk = row(w, "Lunch Walk")
    expect(walk.classes()).toContain("mobile-block-row--now")
    const style = walk.attributes("style") ?? ""
    expect(style).toContain("--now-elapsed: 50%")
    expect(style).toContain("--now-color: #059669")
    expect(walk.get('[data-testid="mobile-now-left"]').text()).toBe("30m left")
    expect(walk.get('[data-testid="mobile-now-progress"]').attributes("aria-hidden")).toBe("true")
    expect(w.findAll(".mobile-block-row--now")).toHaveLength(1)
    expect(w.findAll('[data-testid="mobile-now-left"]')).toHaveLength(1)
    expect(row(w, "English").classes()).not.toContain("mobile-block-row--now")
  })

  it("places 'Xm left' after the title and before ×, so the title is what ellipsizes", () => {
    const w = mountList(DAY, m("16:35"))
    const kids = Array.from(row(w, "Lunch Walk").get(".block-row").element.children).map((el) => el.className)
    const title = kids.findIndex((c) => c.includes("title"))
    const left = kids.findIndex((c) => c.includes("now-left"))
    const del = kids.findIndex((c) => c.includes("delete-btn"))
    expect(title).toBeGreaterThan(-1)
    expect(left).toBeGreaterThan(title)
    expect(del).toBeGreaterThan(left)
  })

  it("formats long remainders like durations and never draws a Now line or coral border class", () => {
    const w = mountList([block(1, "Deep work", "16:05", "18:00")], m("16:55"))
    expect(w.get('[data-testid="mobile-now-left"]').text()).toBe("1h 5m left")
    expect(w.find('[data-testid="now-line-4a"]').exists()).toBe(false)
    expect(w.find('[data-testid="mobile-now-line"]').exists()).toBe(false)
  })

  it("keeps the tick and strikethrough on a completed block that still holds now", () => {
    const done = block(7, "Done early", "16:05", "17:05", { is_completed: true })
    const w = mountList([done], m("16:35"))
    const r = row(w, "Done early")
    expect(r.classes()).toContain("mobile-block-row--now")
    expect((r.get("input.df-checkbox").element as HTMLInputElement).checked).toBe(true)
    expect(r.get(".title").classes()).toContain("title-completed")
    expect(r.get(".time-block").classes()).toContain("completed")
    expect(r.get('[data-testid="mobile-now-left"]').text()).toBe("30m left")
  })

  it("falls back to #9CA3AF when the block has no category colour", () => {
    const w = mountList([block(8, "Loose", "16:05", "17:05", { category: "" })], m("16:35"))
    expect(w.get(".mobile-block-row--now").attributes("style")).toContain(`--now-color: ${NOW_FALLBACK_COLOR}`)
    expect(NOW_FALLBACK_COLOR).toBe("#9CA3AF")
  })

  it("shows nothing off-today or without a clock", () => {
    for (const w of [mountList(DAY, m("16:35"), null), mountList(DAY, null, null), mountList(DAY, m("16:35"), "2026-11-26")]) {
      expect(w.find(".mobile-block-row--now").exists()).toBe(false)
      expect(w.find('[data-testid="mobile-now-left"]').exists()).toBe(false)
      expect(w.find('[data-testid="mobile-now-progress"]').exists()).toBe(false)
    }
  })

  it("shows nothing while now is in a free gap", () => {
    const w = mountList(DAY, m("15:10"))
    expect(w.find(".mobile-block-row--now").exists()).toBe(false)
  })

  it("follows the minute tick and hands over to the next block at the exact end", async () => {
    const w = mountList(DAY, m("16:35"))
    await w.setProps({ nowMinutes: m("16:36") })
    expect(w.get('[data-testid="mobile-now-left"]').text()).toBe("29m left")
    await w.setProps({ nowMinutes: m("17:05") })
    expect(row(w, "Lunch Walk").classes()).not.toContain("mobile-block-row--now")
    expect(row(w, "English").classes()).toContain("mobile-block-row--now")
    expect(row(w, "English").get('[data-testid="mobile-now-left"]').text()).toBe("45m left")
    expect(row(w, "English").attributes("style")).toContain("--now-elapsed: 0%")
  })
})
