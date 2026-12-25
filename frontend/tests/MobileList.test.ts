import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { nextTick } from "vue"
import { ref } from "vue"
import { ScheduleContainerKey, ScheduleDragKey, ScheduleUndoKey } from "../src/composables/scheduleContext"
import { acceptedMutation } from "./helpers/mutation"
import { makeCategories } from "./helpers/schedule"

const mockUpdateBlock = vi.fn()
const mockDeleteBlock = vi.fn()
const mockReorderBlocks = vi.fn()
vi.mock("../src/composables/useSchedule", () => ({
  useSchedule: () => ({
    updateBlock: mockUpdateBlock,
    deleteBlock: mockDeleteBlock,
    reorderBlocks: mockReorderBlocks,
  }),
}))
vi.mock("@inertiajs/vue3", () => ({
  usePage: () => ({ props: { ui_preferences: { theme: "dark_4a" } } }),
}))

import TimelineMobile from "../src/components/TimelineMobile.vue"
import { MOBILE_LIST_DRAG_LONG_PRESS_MS } from "../src/utils/mobileSwipeDismiss"
import { buildMobileRows } from "../src/utils/mobileRows"
import { DEFAULT_SCHEDULE_WINDOW, timeToMinutes, type ScheduleWindowBounds } from "../src/utils/scheduleTime"
import type { TimeBlock } from "../src/types"

enableAutoUnmount(afterEach)

const DATE = "2026-11-27"
const WINDOW: ScheduleWindowBounds = {
  start: "05:00", end: "22:00", startMinutes: timeToMinutes("05:00"), endMinutes: timeToMinutes("22:00"),
}

function block(id: number, title: string, start: string, end: string, extra: Partial<TimeBlock> = {}): TimeBlock {
  return { id, title, start_time: start, end_time: end, category: "work", is_completed: false, sort_order: id, ...extra }
}

// The agreed mockup day (Fri, Nov 27 2026).
const SKETCH_DAY: TimeBlock[] = [
  block(1, "Lunch", "13:25", "13:50", { is_completed: true }),
  block(2, "Kick-off", "13:55", "14:20", { is_completed: true }),
  block(3, "Lunch Walk", "16:05", "17:05"),
  block(4, "English", "17:05", "17:50"),
  block(5, "My VC Course", "18:00", "19:00"),
]

const pushUndo = vi.fn()
const startDrag = vi.fn()

function mountList(blocks: TimeBlock[], extra: { disabled?: boolean } = {}) {
  return mount(TimelineMobile, {
    props: { date: DATE, blocks, window: WINDOW, disabled: extra.disabled ?? false, categories: makeCategories() },
    global: {
      stubs: {
        teleport: true,
        TransitionGroup: false,
        Transition: false,
      },
      provide: {
        [ScheduleUndoKey]: { pushUndo },
        [ScheduleDragKey]: {
          startDrag, isDragging: ref(false), dragBlockId: ref(null), shiftedBlockIds: ref(new Set()),
        },
        [ScheduleContainerKey]: ref(null),
      },
    },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  mockUpdateBlock.mockReset()
  mockDeleteBlock.mockReset()
  mockReorderBlocks.mockReset()
  document.documentElement.setAttribute("data-theme", "dark_4a")
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: query.includes("max-width: 640px"),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    }),
  })
  if (!HTMLElement.prototype.setPointerCapture) {
    HTMLElement.prototype.setPointerCapture = () => {}
    HTMLElement.prototype.releasePointerCapture = () => {}
  }
})

function listPtr(
  type: string,
  target: Element,
  extra: Partial<PointerEventInit> = {},
): PointerEvent {
  return new PointerEvent(type, {
    bubbles: true,
    pointerId: 1,
    pointerType: "touch",
    ...extra,
  })
}

function mockRowLayout(rows: Array<{ element: Element }>, tops: number[]): void {
  rows.forEach((row, i) => {
    const el = row.element as HTMLElement
    const top = tops[i] ?? 0
    const height = 52
    vi.spyOn(el, "getBoundingClientRect").mockReturnValue({
      top,
      left: 0,
      right: 375,
      bottom: top + height,
      width: 375,
      height,
      x: 0,
      y: top,
      toJSON: () => ({}),
    } as DOMRect)
    Object.defineProperty(el, "offsetTop", { configurable: true, value: top })
  })
}

describe("buildMobileRows (feature 0113)", () => {
  it("returns one whole free row for an empty day", () => {
    expect(buildMobileRows([], WINDOW)).toEqual([
      expect.objectContaining({ kind: "gap", start_time: "05:00", end_time: "22:00", duration_minutes: 1020 }),
    ])
  })

  it("lists edge and inner gaps in time order and none between touching blocks", () => {
    const rows = buildMobileRows(SKETCH_DAY, WINDOW).map((row) =>
      row.kind === "block" ? row.block.title : `${row.start_time}-${row.end_time}`)
    expect(rows).toEqual([
      "05:00-13:25", "Lunch", "13:50-13:55", "Kick-off", "14:20-16:05",
      "Lunch Walk", "English", "17:50-18:00", "My VC Course", "19:00-22:00",
    ])
  })

  it("never splits the trailing gap at the clock and drops inert spacers", () => {
    const rows = buildMobileRows([block(1, "Late", "23:00", "23:30")], DEFAULT_SCHEDULE_WINDOW)
    const gaps = rows.filter((row) => row.kind === "gap")
    expect(new Set(gaps.map((g) => g.key)).size).toBe(gaps.length)
    expect(rows.every((row) => row.kind === "block" || row.duration_minutes > 0)).toBe(true)
  })
})

describe("TimelineMobile (feature 0113)", () => {
  it("re-mounts the list on date change so leave-active rows do not stack the layout", async () => {
    document.documentElement.setAttribute("data-theme", "dark_4a")
    const w = mount(TimelineMobile, {
      props: { date: DATE, blocks: SKETCH_DAY, window: WINDOW, disabled: false, categories: makeCategories() },
      global: {
        stubs: { teleport: true, Transition: false },
        provide: {
          [ScheduleUndoKey]: { pushUndo },
          [ScheduleDragKey]: {
            startDrag, isDragging: ref(false), dragBlockId: ref(null), shiftedBlockIds: ref(new Set()),
          },
          [ScheduleContainerKey]: ref(null),
        },
      },
    })
    expect(w.findAll("li").length).toBeGreaterThan(5)
    await w.setProps({ date: "2026-11-28", blocks: [block(99, "Only", "10:00", "11:00")] })
    await nextTick()
    await nextTick()
    expect(document.querySelectorAll(".mobile-list-leave-active")).toHaveLength(0)
    expect(w.findAll("li").length).toBeLessThan(6)
  })

  it("renders a block row per block and a free row per gap, with no axis or now line", () => {
    const w = mountList(SKETCH_DAY)
    expect(w.findAll('[data-testid="mobile-block-row"]')).toHaveLength(5)
    expect(w.findAll('[data-testid="mobile-gap-row"]')).toHaveLength(5)
    expect(w.find('[data-testid="hour-tick"]').exists()).toBe(false)
    expect(w.find('[data-testid="now-line-4a"]').exists()).toBe(false)
    expect(w.find('[data-testid="timeline-4a"]').exists()).toBe(false)
  })

  it("shows start time, duration and ×, and no end time, for a 5-minute block", () => {
    const w = mountList([block(9, "Short call", "11:40", "11:45")])
    const row = w.get('[data-testid="mobile-block-row"]')
    expect(row.get(".time-badge").text()).toBe("11:40")
    expect(row.find(".time-end").exists()).toBe(false)
    expect(row.get(".duration").text()).toBe("5m")
    expect(row.get(".delete-btn").exists()).toBe(true)
    expect(row.find(".density-compact").exists()).toBe(false)
  })

  it("labels free rows with duration and range", () => {
    const w = mountList(SKETCH_DAY)
    const first = w.findAll('[data-testid="mobile-gap-row"]')[0]
    expect(first.text()).toContain("Free · 8h 25m")
    expect(first.text()).toContain("05:00–13:25")
  })

  it("emits the grid-snapped range when a free row is tapped, and ignores tiny or disabled gaps", async () => {
    const w = mountList(SKETCH_DAY)
    const rows = w.findAll('[data-testid="mobile-gap-row"]')
    await rows[2].trigger("click")
    expect(w.emitted("add-here-4a")).toEqual([[{ start_time: "14:20", end_time: "16:05" }]])
    // 17:50–18:00 snaps to 17:50–18:00; the 5-minute 13:50–13:55 also fits.
    await rows[1].trigger("click")
    expect(w.emitted("add-here-4a")?.[1]).toEqual([{ start_time: "13:50", end_time: "13:55" }])
    const off = mountList(SKETCH_DAY, { disabled: true })
    await off.findAll('[data-testid="mobile-gap-row"]')[0].trigger("click")
    expect(off.emitted("add-here-4a")).toBeUndefined()
    const tiny = mountList([block(1, "A", "09:00", "09:30"), block(2, "B", "09:33", "10:00")])
    const tinyGap = tiny.findAll('[data-testid="mobile-gap-row"]')[1]
    expect(tinyGap.text()).toContain("Free · 3m")
    await tinyGap.trigger("click")
    expect(tiny.emitted("add-here-4a")).toBeUndefined()
  })

  it("deletes on the × tap without a confirmation dialog and registers Undo", async () => {
    mockDeleteBlock.mockResolvedValue(acceptedMutation([], DATE, 2))
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".delete-btn").trigger("click")
    await flushPromises()
    expect(w.find("dialog").exists()).toBe(false)
    expect(mockDeleteBlock).toHaveBeenCalledWith(7)
    expect(pushUndo).toHaveBeenCalledWith(expect.objectContaining({ type: "delete", silent: false, description: "Block deleted" }))
  })

  it("floats a delete failure instead of growing the 52 px row", async () => {
    mockDeleteBlock.mockResolvedValue({ ok: false })
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".delete-btn").trigger("click")
    await flushPromises()
    expect(w.find(".block-error").exists()).toBe(false)
    expect(w.get('[role="alert"]').text()).toBe("Failed to delete")
  })

  it("completes through the shared completion queue", async () => {
    mockUpdateBlock.mockResolvedValue(acceptedMutation([block(7, "Gym", "10:00", "11:00", { is_completed: true })], DATE, 2))
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    const box = w.get('input[type="checkbox"]')
    expect(box.classes()).toContain("df-checkbox")
    await box.setValue(true)
    await flushPromises()
    expect(mockUpdateBlock).toHaveBeenCalledWith(7, { is_completed: true }, expect.anything())
  })

  it("does not start desktop drag from the grip on pointerdown", async () => {
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".drag-handle").trigger("pointerdown")
    expect(startDrag).not.toHaveBeenCalled()
  })

  it("commits reorder after dragging down one row at the target block end time", async () => {
    vi.useFakeTimers()
    const dayBlocks = [block(1, "A", "10:00", "10:30"), block(2, "B", "11:00", "11:30")]
    mockReorderBlocks.mockResolvedValue(acceptedMutation(dayBlocks, DATE, 3))
    const w = mountList(dayBlocks)
    await nextTick()
    const rows = w.findAll('[data-testid="mobile-block-row"]')
    mockRowLayout(rows, [100, 160])
    const list = w.get('[data-testid="timeline-mobile"]').element as HTMLElement
    vi.spyOn(list, "getBoundingClientRect").mockReturnValue({
      top: 0, left: 0, right: 375, bottom: 400, width: 375, height: 400, x: 0, y: 0, toJSON: () => ({}),
    } as DOMRect)
    const grip = rows[0].find(".drag-handle").element
    grip.dispatchEvent(listPtr("pointerdown", grip, { clientY: 105 }))
    await vi.advanceTimersByTimeAsync(MOBILE_LIST_DRAG_LONG_PRESS_MS)
    list.dispatchEvent(listPtr("pointermove", list, { clientY: 186 }))
    list.dispatchEvent(listPtr("pointerup", list, { clientY: 186 }))
    await vi.advanceTimersByTimeAsync(250)
    await flushPromises()
    expect(mockReorderBlocks).toHaveBeenCalled()
    const payload = mockReorderBlocks.mock.calls[0][0] as Array<{ id: number; start_time: string }>
    const moved = payload.find((row) => row.id === 1)
    expect(moved?.start_time).toBe("11:30")
    vi.useRealTimers()
  })

  it("does not reorder after long-press with jitter on the original slot", async () => {
    vi.useFakeTimers()
    const dayBlocks = [block(1, "A", "10:00", "10:30"), block(2, "B", "11:00", "11:30")]
    const w = mountList(dayBlocks)
    await nextTick()
    const rows = w.findAll('[data-testid="mobile-block-row"]')
    mockRowLayout(rows, [100, 168])
    const list = w.get('[data-testid="timeline-mobile"]').element as HTMLElement
    vi.spyOn(list, "getBoundingClientRect").mockReturnValue({
      top: 0, left: 0, right: 375, bottom: 400, width: 375, height: 400, x: 0, y: 0, toJSON: () => ({}),
    } as DOMRect)
    const grip = rows[0].find(".drag-handle").element
    grip.dispatchEvent(listPtr("pointerdown", grip, { clientY: 105 }))
    await vi.advanceTimersByTimeAsync(MOBILE_LIST_DRAG_LONG_PRESS_MS)
    list.dispatchEvent(listPtr("pointermove", list, { clientY: 112 }))
    list.dispatchEvent(listPtr("pointermove", list, { clientY: 108 }))
    list.dispatchEvent(listPtr("pointerup", list, { clientY: 110 }))
    await vi.advanceTimersByTimeAsync(250)
    await flushPromises()
    expect(mockReorderBlocks).not.toHaveBeenCalled()
    vi.useRealTimers()
  })

  it("aborts reorder when the schedule changes during drop settle", async () => {
    vi.useFakeTimers()
    let dayBlocks = [block(1, "A", "10:00", "10:30"), block(2, "B", "11:00", "11:30")]
    const w = mountList(dayBlocks)
    await nextTick()
    const rows = w.findAll('[data-testid="mobile-block-row"]')
    mockRowLayout(rows, [100, 168])
    const list = w.get('[data-testid="timeline-mobile"]').element as HTMLElement
    vi.spyOn(list, "getBoundingClientRect").mockReturnValue({
      top: 0, left: 0, right: 375, bottom: 400, width: 375, height: 400, x: 0, y: 0, toJSON: () => ({}),
    } as DOMRect)
    const grip = rows[0].find(".drag-handle").element
    grip.dispatchEvent(listPtr("pointerdown", grip, { clientY: 105 }))
    await vi.advanceTimersByTimeAsync(MOBILE_LIST_DRAG_LONG_PRESS_MS)
    list.dispatchEvent(listPtr("pointermove", list, { clientY: 194 }))
    list.dispatchEvent(listPtr("pointerup", list, { clientY: 194 }))
    dayBlocks = [block(1, "A", "10:00", "10:30"), block(2, "B", "11:15", "11:45")]
    await w.setProps({ blocks: dayBlocks })
    await vi.advanceTimersByTimeAsync(250)
    await flushPromises()
    expect(mockReorderBlocks).not.toHaveBeenCalled()
    vi.useRealTimers()
  })

  it("does not commit reorder when the gesture is pointercancelled", async () => {
    vi.useFakeTimers()
    const dayBlocks = [block(1, "A", "10:00", "10:30"), block(2, "B", "11:00", "11:30")]
    const w = mountList(dayBlocks)
    await nextTick()
    const rows = w.findAll('[data-testid="mobile-block-row"]')
    mockRowLayout(rows, [100, 160])
    const list = w.get('[data-testid="timeline-mobile"]').element as HTMLElement
    const grip = rows[0].find(".drag-handle").element
    grip.dispatchEvent(listPtr("pointerdown", grip, { clientY: 105 }))
    await vi.advanceTimersByTimeAsync(MOBILE_LIST_DRAG_LONG_PRESS_MS)
    list.dispatchEvent(listPtr("pointercancel", list, {}))
    await flushPromises()
    expect(mockReorderBlocks).not.toHaveBeenCalled()
    vi.useRealTimers()
  })

  it("opens the edit sheet on a tap of the row, not of its controls", async () => {
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".title").trigger("click")
    expect(w.find(".title-input").exists()).toBe(false)
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(true)
    expect((w.get('[data-testid="edit-block-title"]').element as HTMLInputElement).value).toBe("Gym")
    expect((w.get('[data-testid="edit-block-start"]').element as HTMLInputElement).value).toBe("10:00")
    expect((w.get('[data-testid="edit-block-end"]').element as HTMLInputElement).value).toBe("11:00")
    expect((w.get('[data-testid="edit-block-category"]').element as HTMLSelectElement).value).toBe("work")
    await w.get('[data-testid="edit-block-cancel"]').trigger("click")
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(false)

    mockUpdateBlock.mockResolvedValue(acceptedMutation([], DATE, 2))
    await w.get(".check-hit").trigger("click")
    await w.get(".drag-handle").trigger("click")
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(false)
  })

  it("renames from the sheet through updateBlock and registers Undo", async () => {
    mockUpdateBlock.mockResolvedValue(acceptedMutation([block(7, "Gym time", "10:00", "11:00")], DATE, 2))
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".title").trigger("click")
    await w.get('[data-testid="edit-block-title"]').setValue("  Gym time ")
    await w.get('[data-testid="edit-block-form"]').trigger("submit")
    await flushPromises()
    expect(mockUpdateBlock).toHaveBeenCalledWith(7, { title: "Gym time" })
    expect(pushUndo).toHaveBeenCalledWith(expect.objectContaining({ type: "edit", silent: false, description: "Block updated" }))
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(false)
  })

  it("closes without a write when nothing changed", async () => {
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".title").trigger("click")
    await w.get('[data-testid="edit-block-form"]').trigger("submit")
    expect(mockUpdateBlock).not.toHaveBeenCalled()
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(false)
  })

  it("keeps the sheet open with an alert when only the title is cleared", async () => {
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".title").trigger("click")
    await w.get('[data-testid="edit-block-title"]').setValue("   ")
    await w.get('[data-testid="edit-block-form"]').trigger("submit")
    expect(w.get('[role="alert"]').text()).toBe("Title cannot be empty.")
    expect(mockUpdateBlock).not.toHaveBeenCalled()
    await w.get('[data-testid="edit-block-cancel"]').trigger("click")
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(false)
  })

  it("keeps the sheet open with an alert when the rename fails", async () => {
    mockUpdateBlock.mockResolvedValue({ ok: false })
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".title").trigger("click")
    await w.get('[data-testid="edit-block-title"]').setValue("Run")
    await w.get('[data-testid="edit-block-form"]').trigger("submit")
    await flushPromises()
    expect(w.get('[role="alert"]').text()).toBe("Failed to update block")
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(true)
    expect(pushUndo).not.toHaveBeenCalled()
  })

  it("closes the sheet when the block changes under it", async () => {
    const w = mountList([block(7, "Gym", "10:00", "11:00")])
    await w.get(".title").trigger("click")
    await w.setProps({ date: "2026-11-28" })
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(false)
  })
})

describe("edit sheet time and category (feature 0127)", () => {
  const field = (w: ReturnType<typeof mountList>, name: string) => w.get(`[data-testid="edit-block-${name}"]`)
  const value = (w: ReturnType<typeof mountList>, name: string) => (field(w, name).element as HTMLInputElement).value

  async function openSheet(blocks: TimeBlock[]) {
    const w = mountList(blocks)
    await w.get(".title").trigger("click")
    return w
  }
  async function submit(w: ReturnType<typeof mountList>) {
    await field(w, "form").trigger("submit")
    await flushPromises()
  }

  it("moves End with Start and saves times and category in one write", async () => {
    mockUpdateBlock.mockResolvedValue(acceptedMutation([block(7, "Gym", "10:00", "11:30")], DATE, 2))
    const w = await openSheet([block(7, "Gym", "10:00", "11:30")])
    await field(w, "start").setValue("14:00")
    expect(value(w, "end")).toBe("15:30")
    await field(w, "category").setValue("health")
    await submit(w)
    expect(mockUpdateBlock).toHaveBeenCalledTimes(1)
    expect(mockUpdateBlock).toHaveBeenCalledWith(7, { start_time: "14:00", end_time: "15:30", category: "health" })
    expect(pushUndo).toHaveBeenCalledTimes(1)
    expect(w.find('[data-testid="edit-block-form"]').exists()).toBe(false)
  })

  it("changes End alone and keeps the new length for the next Start change", async () => {
    const w = await openSheet([block(7, "Gym", "10:00", "11:00")])
    await field(w, "end").setValue("10:20")
    expect(value(w, "start")).toBe("10:00")
    await field(w, "start").setValue("12:00")
    expect(value(w, "end")).toBe("12:20")
  })

  it("keeps the length when Start passes through a late hour", async () => {
    const w = await openSheet([block(7, "Gym", "10:00", "11:30")])
    await field(w, "start").setValue("23:30")
    expect(value(w, "end")).toBe("23:55")
    await field(w, "start").setValue("12:00")
    expect(value(w, "end")).toBe("13:30")
  })

  it("rounds an imported length up to the grid, and restores it when Start goes back", async () => {
    const w = await openSheet([block(7, "Call", "10:07", "10:33")])
    await field(w, "start").setValue("11:00")
    expect(value(w, "end")).toBe("11:30")
    await field(w, "start").setValue("10:07")
    expect(value(w, "end")).toBe("10:33")
  })

  it("keeps the sheet open with the server's reason on an overlap", async () => {
    mockUpdateBlock.mockResolvedValue({
      ok: false, status: 400, errors: { time: "This block overlaps with an existing block." },
    })
    const w = await openSheet([block(7, "Gym", "10:00", "11:00")])
    await field(w, "end").setValue("12:00")
    await submit(w)
    expect(w.get('[role="alert"]').text()).toBe("This block overlaps with an existing block.")
    expect(value(w, "end")).toBe("12:00")
    expect(pushUndo).not.toHaveBeenCalled()
  })

  it.each([
    ["start", "", "Set both start and end times."],
    ["end", "09:00", "End time must be after start time."],
    ["end", "11:03", "Times must be in 5-minute steps."],
    ["end", "22:30", "Your day runs 05:00–22:00. Choose times inside it."],
    ["start", "04:30", "Your day runs 05:00–22:00. Choose times inside it."],
  ])("explains a bad time before any write: %s = %s", async (name, time, message) => {
    const w = await openSheet([block(7, "Gym", "10:00", "11:00")])
    await field(w, name).setValue(time)
    await submit(w)
    expect(w.get('[role="alert"]').text()).toBe(message)
    expect(mockUpdateBlock).not.toHaveBeenCalled()
  })

  it("does not write back times that changed under the open sheet", async () => {
    mockUpdateBlock.mockResolvedValue(acceptedMutation([], DATE, 2))
    const w = await openSheet([block(7, "Gym", "10:00", "11:00")])
    await w.setProps({ blocks: [block(7, "Gym", "12:00", "13:00")] })
    await field(w, "category").setValue("personal")
    await submit(w)
    expect(mockUpdateBlock).toHaveBeenCalledWith(7, { category: "personal" })
  })

  it("checks a resent edge against the block that moved under the open sheet", async () => {
    const w = await openSheet([block(7, "Gym", "21:00", "22:30")])
    await w.setProps({ blocks: [block(7, "Gym", "20:00", "21:00")] })
    await field(w, "start").setValue("21:15")
    await field(w, "end").setValue("22:30")
    await submit(w)
    expect(w.get('[role="alert"]').text()).toBe("Your day runs 05:00–22:00. Choose times inside it.")
    expect(mockUpdateBlock).not.toHaveBeenCalled()
  })

  it("resends an imported edge outside the window when the block did not move", async () => {
    mockUpdateBlock.mockResolvedValue(acceptedMutation([], DATE, 2))
    const w = await openSheet([block(7, "Call", "21:00", "22:13")])
    await field(w, "start").setValue("21:15")
    await field(w, "end").setValue("22:13")
    await submit(w)
    expect(mockUpdateBlock).toHaveBeenCalledWith(7, { start_time: "21:15", end_time: "22:13" })
  })

  it("renames an imported off-grid block outside the window", async () => {
    mockUpdateBlock.mockResolvedValue(acceptedMutation([], DATE, 2))
    const w = await openSheet([block(7, "Call", "21:47", "22:13")])
    expect((field(w, "form").element as HTMLFormElement).noValidate).toBe(true)
    await field(w, "title").setValue("Late call")
    await submit(w)
    expect(mockUpdateBlock).toHaveBeenCalledWith(7, { title: "Late call" })
  })

  it("does not drop other edits when the title is blank", async () => {
    const w = await openSheet([block(7, "Gym", "10:00", "11:00")])
    await field(w, "title").setValue(" ")
    await field(w, "category").setValue("personal")
    await submit(w)
    expect(w.get('[role="alert"]').text()).toBe("Title cannot be empty.")
    expect(mockUpdateBlock).not.toHaveBeenCalled()
  })
})
