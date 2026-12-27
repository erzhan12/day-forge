import { acceptedMutation } from "./helpers/mutation"
import { afterEach, beforeEach, describe, it, expect, vi } from "vitest"
import { mount } from "@vue/test-utils"
import { ref } from "vue"
import { createTimelinePresentation } from "../src/composables/useTimelinePresentation"
import {
  blocksExternallyMutated,
  hasOverlappingBlocks,
  resolveConflicts,
  roundUpDuration,
  useDrag,
} from "../src/composables/useDrag"
import type { TimeBlock, UndoAction } from "../src/types"
import {
  DAY_END_MINUTES,
  DAY_START_MINUTES,
  PX_PER_MINUTE,
  computeRenderBounds,
  timeToMinutes,
} from "../src/utils/scheduleTime"

function makeBlock(overrides: Partial<TimeBlock> & { id: number }): TimeBlock {
  return {
    title: `Block ${overrides.id}`,
    start_time: "09:00",
    end_time: "10:00",
    category: "work",
    is_completed: false,
    sort_order: 0,
    ...overrides,
  }
}

describe("resolveConflicts", () => {
  it("no shift when no overlap", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "10:00", end_time: "11:00", sort_order: 10 }),
    ]
    // Move block 1 to 09:00-10:00 (no overlap with block 2)
    const result = resolveConflicts(blocks, 1, 540, 600)
    expect(result).not.toBeNull()
    expect(result!.find((b) => b.id === 1)!.start_time).toBe("09:00")
    expect(result!.find((b) => b.id === 2)!.start_time).toBe("10:00")
  })

  it("single block shifts forward on overlap", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "10:00", end_time: "11:00", sort_order: 10 }),
    ]
    // Move block 1 to 09:30-10:30 (overlaps with block 2 at 10:00-11:00)
    const result = resolveConflicts(blocks, 1, 570, 630)
    expect(result).not.toBeNull()
    expect(result!.find((b) => b.id === 1)!.start_time).toBe("09:30")
    expect(result!.find((b) => b.id === 1)!.end_time).toBe("10:30")
    // Block 2 should shift to start after 10:30
    expect(result!.find((b) => b.id === 2)!.start_time).toBe("10:30")
    expect(result!.find((b) => b.id === 2)!.end_time).toBe("11:30")
  })

  it("cascade through multiple blocks", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "10:00", end_time: "10:30", sort_order: 10 }),
      makeBlock({ id: 3, start_time: "10:30", end_time: "11:00", sort_order: 20 }),
      makeBlock({ id: 4, start_time: "11:00", end_time: "11:30", sort_order: 30 }),
    ]
    // Move block 1 to 10:00-11:00 (overlaps blocks 2, 3, and causes cascade to 4)
    const result = resolveConflicts(blocks, 1, 600, 660)
    expect(result).not.toBeNull()
    expect(result!.find((b) => b.id === 1)!.start_time).toBe("10:00")
    expect(result!.find((b) => b.id === 1)!.end_time).toBe("11:00")
    expect(result!.find((b) => b.id === 2)!.start_time).toBe("11:00")
    expect(result!.find((b) => b.id === 2)!.end_time).toBe("11:30")
    expect(result!.find((b) => b.id === 3)!.start_time).toBe("11:30")
    expect(result!.find((b) => b.id === 3)!.end_time).toBe("12:00")
    expect(result!.find((b) => b.id === 4)!.start_time).toBe("12:00")
    expect(result!.find((b) => b.id === 4)!.end_time).toBe("12:30")
  })

  it("returns null when cascade exceeds DAY_END", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "22:00", end_time: "23:00", sort_order: 10 }),
    ]
    // Move block 1 to overlap block 2. Block 2 (1h) would shift to 23:00-24:00 → exceeds DAY_END (23:00)
    const result = resolveConflicts(blocks, 1, 1320, 1380) // 22:00-23:00
    expect(result).toBeNull()
  })

  it("handles dragging block to earlier time", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "10:00", end_time: "11:00", sort_order: 10 }),
    ]
    // Move block 2 to 07:00-08:00 (no overlap)
    const result = resolveConflicts(blocks, 2, 420, 480)
    expect(result).not.toBeNull()
    expect(result!.find((b) => b.id === 2)!.start_time).toBe("07:00")
    expect(result!.find((b) => b.id === 2)!.end_time).toBe("08:00")
    // Block 1 unchanged
    expect(result!.find((b) => b.id === 1)!.start_time).toBe("08:00")
  })

  it("reassigns sort_order after resolution", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 100 }),
      makeBlock({ id: 2, start_time: "10:00", end_time: "11:00", sort_order: 200 }),
    ]
    const result = resolveConflicts(blocks, 1, 480, 540) // no-op move
    expect(result).not.toBeNull()
    expect(result![0].sort_order).toBe(0)
    expect(result![1].sort_order).toBe(10)
  })

  it("no-op move returns blocks with updated sort_order only", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 0 }),
    ]
    // Move to same position
    const result = resolveConflicts(blocks, 1, 480, 540)
    expect(result).not.toBeNull()
    expect(result!).toHaveLength(1)
    expect(result![0].start_time).toBe("08:00")
    expect(result![0].end_time).toBe("09:00")
  })

  it("anchors dragged block when dropped onto an earlier block", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "10:00", end_time: "11:00", sort_order: 10 }),
    ]
    // Drag block 2 upward to 08:30-09:30 (overlaps block 1 at 08:00-09:00)
    const result = resolveConflicts(blocks, 2, 510, 570)
    expect(result).not.toBeNull()
    // Dragged block must stay at the drop position
    expect(result!.find((b) => b.id === 2)!.start_time).toBe("08:30")
    expect(result!.find((b) => b.id === 2)!.end_time).toBe("09:30")
    // The earlier block (1) should shift forward past the dragged block
    expect(result!.find((b) => b.id === 1)!.start_time).toBe("09:30")
    expect(result!.find((b) => b.id === 1)!.end_time).toBe("10:30")
  })

  it("handles adjacent blocks without shifting", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "08:00", end_time: "09:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "09:00", end_time: "10:00", sort_order: 10 }),
    ]
    // Move block 1 to 08:00-09:00 (exactly adjacent, no overlap)
    const result = resolveConflicts(blocks, 1, 480, 540)
    expect(result).not.toBeNull()
    // Block 2 should not shift
    expect(result!.find((b) => b.id === 2)!.start_time).toBe("09:00")
    expect(result!.find((b) => b.id === 2)!.end_time).toBe("10:00")
  })

  it("resolves a 30-block full-day cascade well under the iteration cap", () => {
    // Realistic worst case: 30 back-to-back 10-minute blocks filling
    // 06:00 – 11:00. Dragging the first block forward by 10 minutes
    // forces every subsequent block to shift forward once — a full-tail
    // cascade that exercises the while/re-sort loop the hardest a real
    // schedule can. We can't observe the internal iteration counter
    // without polluting the public API, so we assert the result is
    // non-null (if MAX_ITERATIONS=1000 were hit the function would
    // return null) and that the tail blocks land at the expected
    // positions. Complete, correct output proves the loop converged in
    // at most ~30 shifts — two orders of magnitude below the cap.
    //
    // Also guards performance: a regression that blew up the iteration
    // count would surface here long before hitting MAX_ITERATIONS.
    const blocks: TimeBlock[] = []
    for (let i = 0; i < 30; i++) {
      const startMin = 360 + i * 10 // 06:00 + i*10min
      const hh = Math.floor(startMin / 60)
      const mm = startMin % 60
      const pad = (n: number) => n.toString().padStart(2, "0")
      const endMin = startMin + 10
      const eh = Math.floor(endMin / 60)
      const em = endMin % 60
      blocks.push(
        makeBlock({
          id: i + 1,
          start_time: `${pad(hh)}:${pad(mm)}`,
          end_time: `${pad(eh)}:${pad(em)}`,
          sort_order: i * 10,
        }),
      )
    }

    // Drag block 1 from 06:00-06:10 to 06:10-06:20 — overlaps block 2,
    // which must cascade through blocks 3..30 (each shifts +10 min).
    const start = performance.now()
    const result = resolveConflicts(blocks, 1, 370, 380)
    const elapsedMs = performance.now() - start

    expect(result).not.toBeNull()
    expect(result!).toHaveLength(30)

    // Dragged block anchored at its drop position.
    const b1 = result!.find((b) => b.id === 1)!
    expect(b1.start_time).toBe("06:10")
    expect(b1.end_time).toBe("06:20")

    // Blocks 2..30 each shifted forward by exactly 10 minutes, so block k
    // (1-indexed from 2) now starts at 06:00 + k*10 min. Last block (30)
    // lands at 11:00-11:10.
    const b30 = result!.find((b) => b.id === 30)!
    expect(b30.start_time).toBe("11:00")
    expect(b30.end_time).toBe("11:10")

    // Loose upper bound to catch runaway regressions. A correct
    // cascade finishes in single-digit milliseconds on modern hardware,
    // and MAX_ITERATIONS=1000 would take far longer than 500ms even in
    // slow CI. Keeping this generous so it doesn't flake.
    expect(elapsedMs).toBeLessThan(500)
  })
})

/**
 * Mount-style harness for `useDrag.endDrag()`. Builds enough of a fake
 * pointer event + container element to satisfy `startDrag`'s DOM
 * dependencies (setPointerCapture, getBoundingClientRect, addEventListener),
 * then lets the test populate `previewBlocks` directly to simulate the
 * drag move before calling `endDrag()`.
 */
function makeFakeContainer() {
  // Real DOM element so jsdom APIs like getComputedStyle work; method
  // stubs replace the pointer/listener calls the drag code makes.
  const el = document.createElement("div")
  el.setPointerCapture = vi.fn()
  el.releasePointerCapture = vi.fn()
  el.addEventListener = vi.fn() as unknown as typeof el.addEventListener
  el.removeEventListener = vi.fn() as unknown as typeof el.removeEventListener
  el.getBoundingClientRect = () =>
    ({
      top: 0, left: 0, right: 0, bottom: 0,
      width: 0, height: 0, x: 0, y: 0, toJSON: () => ({}),
    }) as DOMRect
  return el
}

describe("useDrag lifecycle", () => {
  it("cancels an active gesture on component unmount without committing or leaving listeners", () => {
    const original = [makeBlock({ id: 1 })]
    const reorderBlocks = vi.fn(async () => ({ ok: true as const }))
    let drag!: ReturnType<typeof useDrag>
    const wrapper = mount({
      setup() {
        drag = useDrag(
          "2026-04-16", () => original, reorderBlocks, vi.fn(),
          () => original.map((item) => ({ ...item })),
        )
        return () => null
      },
    })
    const container = makeFakeContainer()
    const documentAdd = vi.spyOn(document, "addEventListener")
    const documentRemove = vi.spyOn(document, "removeEventListener")
    const windowAdd = vi.spyOn(window, "addEventListener")
    const windowRemove = vi.spyOn(window, "removeEventListener")
    try {
      drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, original[0], container)
      const keydown = documentAdd.mock.calls.find(([type]) => type === "keydown")?.[1]
      const resize = windowAdd.mock.calls.find(([type]) => type === "resize")?.[1]
      expect(drag.isDragging.value).toBe(true)
      expect(document.body.classList.contains("is-dragging")).toBe(true)

      wrapper.unmount()

      expect(drag.isDragging.value).toBe(false)
      expect(drag.frozenRenderBounds.value).toBeNull()
      expect(container.releasePointerCapture).toHaveBeenCalledWith(1)
      expect(container.removeEventListener).toHaveBeenCalledWith(
        "pointermove", expect.any(Function),
      )
      expect(container.removeEventListener).toHaveBeenCalledWith(
        "pointerup", expect.any(Function),
      )
      expect(documentRemove).toHaveBeenCalledWith("keydown", keydown)
      expect(windowRemove).toHaveBeenCalledWith("resize", resize)
      expect(document.body.classList.contains("is-dragging")).toBe(false)
      expect(reorderBlocks).not.toHaveBeenCalled()
    } finally {
      if (drag.isDragging.value) drag.cancelDrag()
      documentAdd.mockRestore()
      documentRemove.mockRestore()
      windowAdd.mockRestore()
      windowRemove.mockRestore()
    }
  })
})

describe("useDrag.endDrag (undo snapshot)", () => {
  it.each(["no-op", "stale", "failed"])("does not register undo for a %s mutation result", async (kind) => {
    const original = [makeBlock({ id: 1 })]
    const result = kind === "no-op" ? acceptedMutation(original, "2026-04-16", 3, false)
      : kind === "stale" ? { ok: true } : { ok: false, status: 409 }
    const reorderBlocks = vi.fn(async () => result)
    const pushUndo = vi.fn()
    const drag = useDrag("2026-04-16", () => original, reorderBlocks, pushUndo, () => original.map((block) => ({ ...block })))
    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, original[0], makeFakeContainer())
    drag.previewBlocks.value = [{ ...original[0], start_time: "11:00", end_time: "12:00" }]
    await drag.endDrag()
    expect(reorderBlocks).toHaveBeenCalledOnce()
    expect(pushUndo).not.toHaveBeenCalled()
  })

  it("cancels drop if the schedule became disabled while the gesture was held", async () => {
    const original = [makeBlock({ id: 1 })]
    const reorderBlocks = vi.fn(async () => acceptedMutation(original))
    const pushUndo = vi.fn()
    let disabled = false
    const drag = useDrag("2026-04-16", () => original, reorderBlocks, pushUndo,
      () => original.map((block) => ({ ...block })), () => disabled)
    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, original[0], makeFakeContainer())
    drag.previewBlocks.value = [{ ...original[0], start_time: "11:00", end_time: "12:00" }]
    disabled = true
    await drag.endDrag()
    expect(reorderBlocks).not.toHaveBeenCalled()
    expect(pushUndo).not.toHaveBeenCalled()
  })

  it("cancels drop after Undo moved the dragged block under its own ID", async () => {
    const original = [
      makeBlock({ id: 1 }),
      makeBlock({ id: 2, start_time: "10:00", end_time: "11:00", sort_order: 10 }),
    ]
    let live = original
    const reorderBlocks = vi.fn(async () => acceptedMutation(live))
    const pushUndo = vi.fn()
    const drag = useDrag("2026-04-16", () => live, reorderBlocks, pushUndo,
      () => live.map((block) => ({ ...block })))
    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, original[0], makeFakeContainer())
    drag.previewBlocks.value = [
      { ...original[1] },
      { ...original[0], start_time: "11:00", end_time: "12:00" },
    ]
    // Undo keeps block IDs, so only the dragged block's time differs.
    live = [{ ...original[0], start_time: "08:00", end_time: "08:30" }, original[1]]
    await drag.endDrag()
    expect(drag.isDragging.value).toBe(false)
    expect(reorderBlocks).not.toHaveBeenCalled()
    expect(pushUndo).not.toHaveBeenCalled()
  })

  it("pushes pre-drag blocks (not [], not the post-reset snapshot) into the undo action", async () => {
    // Regression test for the snapshot-after-resetState bug:
    //   - resetState() clears the module-scoped `snapshot` to []
    //   - endDrag() then awaits reorderBlocks before calling pushUndo
    //   - reading `snapshot` after the await captured [] (or, on a fast
    //     second drag, that drag's snapshot), so undoing a drag would
    //     restore the schedule to an empty day.
    // The fix captures the snapshot into a local const before resetState.
    const original: TimeBlock[] = [
      { id: 1, title: "A", start_time: "09:00", end_time: "10:00",
        category: "work", is_completed: false, sort_order: 0 },
      { id: 2, title: "B", start_time: "10:00", end_time: "11:00",
        category: "work", is_completed: false, sort_order: 10 },
    ]
    // snapshotBlocks must return a fresh deep copy each call (mirrors the
    // structuredClone behaviour in useUndo.snapshotBlocks).
    const snapshotBlocks = vi.fn(() =>
      original.map((b) => ({ ...b })),
    )
    const getCurrentBlocks = vi.fn(() => original)
    const reorderBlocks = vi.fn(async () => acceptedMutation(original.map((block) => ({ ...block, title: "Confirmed title" })), "2026-04-16"))
    const pushUndo = vi.fn<(a: UndoAction) => void>()

    const drag = useDrag(
      "2026-04-16",
      getCurrentBlocks,
      reorderBlocks,
      pushUndo,
      snapshotBlocks,
    )

    const container = makeFakeContainer()
    const event = { pointerId: 1, clientY: 0 } as PointerEvent
    drag.startDrag(event, original[0], container)

    // Simulate the pointer-move outcome: block 1 lands at 11:00-12:00,
    // block 2 stays put. previewBlocks differs from snapshot, so the
    // updates array is non-empty and reorderBlocks will be called.
    drag.previewBlocks.value = [
      { ...original[1] },
      { ...original[0], start_time: "11:00", end_time: "12:00" },
    ]
    drag.previewStartTime.value = "11:00"

    await drag.endDrag()

    expect(reorderBlocks).toHaveBeenCalledOnce()
    expect(pushUndo).toHaveBeenCalledOnce()
    const action = pushUndo.mock.calls[0][0]
    expect(action.type).toBe("drag")
    expect(action.silent).toBe(true)
    expect(action.description).toMatch(/^Moved /)
    expect(action.scheduleDate).toBe("2026-04-16")
    expect(action.expected_revision).toBe(4)
    expect(action.previous_revision).toBe(3)
    expect(action.previousBlocks[0].title).toBe("Confirmed title")
    // Critical: previousBlocks must hold the pre-drag state, not [] and
    // not the post-resetState snapshot.
    expect(action.previousBlocks).toHaveLength(2)
    expect(action.previousBlocks.map((b) => b.id).sort()).toEqual([1, 2])
    const a = action.previousBlocks.find((b) => b.id === 1)!
    expect(a.start_time).toBe("09:00")
    expect(a.end_time).toBe("10:00")
  })


  it("on mobile registers a non-silent Block moved toast (feature 0113)", async () => {
    const original: TimeBlock[] = [
      { id: 1, title: "A", start_time: "09:00", end_time: "10:00",
        category: "work", is_completed: false, sort_order: 0 },
      { id: 2, title: "B", start_time: "10:00", end_time: "11:00",
        category: "work", is_completed: false, sort_order: 1 },
    ]
    const reorderBlocks = vi.fn(async () => acceptedMutation(original, "2026-04-16"))
    const pushUndo = vi.fn<(a: UndoAction) => void>()
    const drag = useDrag(
      "2026-04-16",
      () => original,
      reorderBlocks,
      pushUndo,
      () => original.map((b) => ({ ...b })),
      undefined, undefined, undefined, undefined, undefined, undefined, undefined, undefined,
      () => true,
    )
    const container = makeFakeContainer()
    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, original[0], container)
    drag.previewBlocks.value = [
      { ...original[1] },
      { ...original[0], start_time: "11:00", end_time: "12:00" },
    ]
    drag.previewStartTime.value = "11:00"
    await drag.endDrag()
    expect(pushUndo).toHaveBeenCalledWith(expect.objectContaining({
      type: "drag", silent: false, description: "Block moved",
    }))
  })

  it("uses the latest date source when pushing drag undo", async () => {
    const original: TimeBlock[] = [
      { id: 1, title: "A", start_time: "09:00", end_time: "10:00",
        category: "work", is_completed: false, sort_order: 0 },
    ]
    const snapshotBlocks = vi.fn(() => original.map((b) => ({ ...b })))
    const getCurrentBlocks = vi.fn(() => original)
    const reorderBlocks = vi.fn(async () => acceptedMutation(original, "2026-04-17"))
    const pushUndo = vi.fn<(a: UndoAction) => void>()
    let currentDate = "2026-04-16"

    const drag = useDrag(
      () => currentDate,
      getCurrentBlocks,
      reorderBlocks,
      pushUndo,
      snapshotBlocks,
    )
    currentDate = "2026-04-17"

    drag.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      original[0],
      makeFakeContainer(),
    )
    drag.previewBlocks.value = [
      { ...original[0], start_time: "11:00", end_time: "12:00" },
    ]
    drag.previewStartTime.value = "11:00"

    await drag.endDrag()

    expect(pushUndo).toHaveBeenCalledOnce()
    expect(pushUndo.mock.calls[0][0].scheduleDate).toBe("2026-04-17")
  })

  it("cancels drop when the active date changed during the gesture", async () => {
    // Regression: pointer capture blocks date nav during the drag itself,
    // but cleanup() releases the pointer before `await reorderBlocks`.
    // During that await the user can navigate dates — and the undo must
    // still target the day the drag actually mutated, not the day the
    // user happens to be looking at when pushUndo fires.
    const original: TimeBlock[] = [
      { id: 1, title: "A", start_time: "09:00", end_time: "10:00",
        category: "work", is_completed: false, sort_order: 0 },
    ]
    const snapshotBlocks = vi.fn(() => original.map((b) => ({ ...b })))
    const getCurrentBlocks = vi.fn(() => original)
    const reorderBlocks = vi.fn(async () => acceptedMutation(original, "2026-04-16"))
    const pushUndo = vi.fn<(a: UndoAction) => void>()
    let currentDate = "2026-04-16"

    const drag = useDrag(
      () => currentDate,
      getCurrentBlocks,
      reorderBlocks,
      pushUndo,
      snapshotBlocks,
    )

    drag.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      original[0],
      makeFakeContainer(),
    )
    // Simulate the user navigating to a different day between drag start
    // and pushUndo (the window opened by `await reorderBlocks`).
    currentDate = "2026-04-17"
    drag.previewBlocks.value = [
      { ...original[0], start_time: "11:00", end_time: "12:00" },
    ]
    drag.previewStartTime.value = "11:00"

    await drag.endDrag()

    expect(reorderBlocks).not.toHaveBeenCalled()
    expect(pushUndo).not.toHaveBeenCalled()
  })

  it("first drag's undo keeps its own snapshot when a second drag starts mid-await", async () => {
    // Race version of the same bug. While drag 1's reorderBlocks promise
    // is in-flight, the user starts drag 2 — startDrag would overwrite
    // the module-scoped `snapshot`. Without the local capture, drag 1's
    // pushUndo would then reference drag 2's snapshot.
    const day1: TimeBlock[] = [
      { id: 1, title: "A", start_time: "09:00", end_time: "10:00",
        category: "work", is_completed: false, sort_order: 0 },
      { id: 2, title: "B", start_time: "10:00", end_time: "11:00",
        category: "work", is_completed: false, sort_order: 10 },
    ]
    // After drag 1 commits, the day looks different — startDrag for
    // drag 2 will snapshot this newer state.
    const day2: TimeBlock[] = [
      { id: 1, title: "A", start_time: "11:00", end_time: "12:00",
        category: "work", is_completed: false, sort_order: 10 },
      { id: 2, title: "B", start_time: "10:00", end_time: "11:00",
        category: "work", is_completed: false, sort_order: 0 },
    ]
    let phase: "drag1" | "drag2" = "drag1"
    const snapshotBlocks = vi.fn(() =>
      (phase === "drag1" ? day1 : day2).map((b) => ({ ...b })),
    )
    const getCurrentBlocks = vi.fn(() =>
      phase === "drag1" ? day1 : day2,
    )

    // Hold drag 1's reorder promise open so we can start drag 2 in the
    // gap. Resolve it manually after drag 2's startDrag fires.
    let resolveReorder1!: (v: { ok: true }) => void
    const reorder1 = new Promise<{ ok: true }>((r) => {
      resolveReorder1 = r
    })
    const reorderBlocks = vi
      .fn<(...args: unknown[]) => Promise<{ ok: true }>>()
      .mockImplementationOnce(() => reorder1)
      .mockResolvedValue({ ok: true })

    const pushUndo = vi.fn<(a: UndoAction) => void>()

    const drag = useDrag(
      "2026-04-16",
      getCurrentBlocks,
      reorderBlocks,
      pushUndo,
      snapshotBlocks,
    )
    const container = makeFakeContainer()

    // Drag 1: A moves from 09:00-10:00 → 11:00-12:00.
    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, day1[0], container)
    drag.previewBlocks.value = [
      { ...day1[1] },
      { ...day1[0], start_time: "11:00", end_time: "12:00" },
    ]
    drag.previewStartTime.value = "11:00"
    const end1 = drag.endDrag() // do not await — leaves reorder1 pending

    // Drag 2 starts before drag 1's API call resolves. This is the
    // exact window in which a stray module-scoped `snapshot` write would
    // clobber drag 1's pending undo.
    phase = "drag2"
    drag.startDrag({ pointerId: 2, clientY: 0 } as PointerEvent, day2[1], container)
    drag.previewBlocks.value = [
      { ...day2[1], start_time: "12:00", end_time: "13:00" },
    ]
    drag.previewStartTime.value = "12:00"

    // Now let drag 1 finish.
    resolveReorder1(acceptedMutation(day1, "2026-04-16"))
    await end1

    expect(pushUndo).toHaveBeenCalledOnce()
    const action = pushUndo.mock.calls[0][0]
    // Drag 1's undo must restore day1 (block A at 09:00-10:00), NOT day2.
    const a = action.previousBlocks.find((b) => b.id === 1)!
    expect(a.start_time).toBe("09:00")
    expect(a.end_time).toBe("10:00")
  })

  it("aborts drop when a non-dragged block changed during the drag", async () => {
    const snapshot: TimeBlock[] = [
      { id: 1, title: "A", start_time: "09:00", end_time: "10:00",
        category: "work", is_completed: false, sort_order: 0 },
      { id: 2, title: "B", start_time: "10:00", end_time: "11:00",
        category: "work", is_completed: false, sort_order: 10 },
    ]
    const liveAfterAi: TimeBlock[] = [
      { ...snapshot[0] },
      { ...snapshot[1], start_time: "14:00", end_time: "15:00" },
    ]
    const snapshotBlocks = vi.fn(() => snapshot.map((b) => ({ ...b })))
    const getCurrentBlocks = vi.fn(() => liveAfterAi)
    const reorderBlocks = vi.fn(async () => ({ ok: true as const }))
    const pushUndo = vi.fn<(a: UndoAction) => void>()

    const drag = useDrag(
      "2026-04-16",
      getCurrentBlocks,
      reorderBlocks,
      pushUndo,
      snapshotBlocks,
    )

    drag.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      snapshot[0],
      makeFakeContainer(),
    )
    drag.previewBlocks.value = [
      { ...snapshot[0], start_time: "11:00", end_time: "12:00" },
      liveAfterAi[1],
    ]
    drag.previewStartTime.value = "11:00"

    await drag.endDrag()

    expect(reorderBlocks).not.toHaveBeenCalled()
    expect(pushUndo).not.toHaveBeenCalled()
  })
})

describe("useDrag frozen render bounds", () => {
  const blocks = [
    makeBlock({ id: 1, start_time: "09:00", end_time: "23:00", sort_order: 0 }),
  ]

  function makeDrag(
    getRenderBounds?: () => { renderStart: number; renderEnd: number },
    getNow?: () => number | null,
  ) {
    return useDrag(
      "2026-04-16",
      () => blocks,
      vi.fn(async () => ({ ok: true as const })),
      vi.fn(),
      () => blocks.map((b) => ({ ...b })),
      undefined,
      // Default bounds getter threads getNow through, mirroring the
      // Schedule.vue wiring, so the frozen snapshot pair is always coherent.
      getRenderBounds ?? (() => computeRenderBounds(blocks, getNow?.() ?? null)),
      getNow,
    )
  }

  it("sets frozenRenderBounds on startDrag and clears on endDrag", async () => {
    const drag = makeDrag()
    expect(drag.frozenRenderBounds.value).toBeNull()

    drag.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      blocks[0],
      makeFakeContainer(),
    )
    expect(drag.frozenRenderBounds.value).toEqual({
      renderStart: 9 * 60 - 30,
      renderEnd: DAY_END_MINUTES,
    })

    drag.previewBlocks.value = [
      { ...blocks[0], start_time: "10:00", end_time: "11:00" },
    ]
    drag.previewStartTime.value = "10:00"
    await drag.endDrag()

    expect(drag.frozenRenderBounds.value).toBeNull()
  })

  it("clears frozenRenderBounds on cancelDrag", () => {
    const drag = makeDrag()
    drag.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      blocks[0],
      makeFakeContainer(),
    )
    expect(drag.frozenRenderBounds.value).not.toBeNull()

    drag.cancelDrag()
    expect(drag.frozenRenderBounds.value).toBeNull()
  })

  // Feature 0023: frozenNowMinutes mirrors the frozenRenderBounds lifecycle.
  it("sets frozenNowMinutes from getNow on startDrag and clears on endDrag", async () => {
    const drag = makeDrag(undefined, () => 960)
    expect(drag.frozenNowMinutes.value).toBeNull()

    drag.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      blocks[0],
      makeFakeContainer(),
    )
    expect(drag.frozenNowMinutes.value).toBe(960)

    drag.previewBlocks.value = [
      { ...blocks[0], start_time: "10:00", end_time: "11:00" },
    ]
    drag.previewStartTime.value = "10:00"
    await drag.endDrag()

    expect(drag.frozenNowMinutes.value).toBeNull()
  })

  it("clears frozenNowMinutes on cancelDrag", () => {
    const drag = makeDrag(undefined, () => 960)
    drag.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      blocks[0],
      makeFakeContainer(),
    )
    expect(drag.frozenNowMinutes.value).toBe(960)

    drag.cancelDrag()
    expect(drag.frozenNowMinutes.value).toBeNull()
  })

  it("leaves frozenNowMinutes null when getNow is omitted or returns null", () => {
    const withoutGetter = makeDrag()
    withoutGetter.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      blocks[0],
      makeFakeContainer(),
    )
    expect(withoutGetter.frozenNowMinutes.value).toBeNull()
    withoutGetter.cancelDrag()

    const offToday = makeDrag(undefined, () => null)
    offToday.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      blocks[0],
      makeFakeContainer(),
    )
    expect(offToday.frozenNowMinutes.value).toBeNull()
    offToday.cancelDrag()
  })

  it("uses frozen renderStart for ghostTop at grab time", () => {
    const drag = makeDrag()
    const container = makeFakeContainer()
    Object.defineProperty(container, "scrollTop", { value: 0, writable: true })

    drag.startDrag(
      { pointerId: 1, clientY: 0 } as PointerEvent,
      blocks[0],
      container,
    )

    const renderStart = 9 * 60 - 30
    const expectedTop = (9 * 60 - renderStart) * PX_PER_MINUTE
    expect(drag.ghostTop.value).toBe(expectedTop)
  })

  it("clamps preview start at frozen renderStart via pointer move", async () => {
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      cb(0)
      return 0
    })

    const drag = makeDrag()
    const container = makeFakeContainer()
    Object.defineProperty(container, "scrollTop", { value: 0, writable: true })

    drag.startDrag(
      { pointerId: 1, clientY: 200 } as PointerEvent,
      blocks[0],
      container,
    )

    const renderStart = drag.frozenRenderBounds.value!.renderStart
    expect(renderStart).toBeGreaterThan(DAY_START_MINUTES)

    const moveHandler = (
      container.addEventListener as ReturnType<typeof vi.fn>
    ).mock.calls.find((call) => call[0] === "pointermove")?.[1] as (
      e: PointerEvent,
    ) => void

    moveHandler({ clientY: 0 } as PointerEvent)

    const previewStart =
      parseInt(drag.previewStartTime.value.split(":")[0], 10) * 60 +
      parseInt(drag.previewStartTime.value.split(":")[1], 10)
    expect(previewStart).toBeGreaterThanOrEqual(renderStart)
    expect(previewStart + 60 * 14).toBeLessThanOrEqual(DAY_END_MINUTES)

    vi.unstubAllGlobals()
  })
})

describe("blocksExternallyMutated", () => {
  const snapshot: TimeBlock[] = [
    { id: 1, title: "A", start_time: "09:00", end_time: "10:00",
      category: "work", is_completed: false, sort_order: 0 },
    { id: 2, title: "B", start_time: "10:00", end_time: "11:00",
      category: "work", is_completed: false, sort_order: 10 },
  ]

  it("returns false when nothing changed", () => {
    expect(blocksExternallyMutated(snapshot, snapshot)).toBe(false)
  })

  it("returns true when a neighbour's times changed", () => {
    const live = [
      snapshot[0],
      { ...snapshot[1], start_time: "14:00", end_time: "15:00" },
    ]
    expect(blocksExternallyMutated(snapshot, live)).toBe(true)
  })

  it("returns true when a neighbour's sort_order changed", () => {
    const live = [
      snapshot[0],
      { ...snapshot[1], sort_order: 99 },
    ]
    expect(blocksExternallyMutated(snapshot, live)).toBe(true)
  })

  it("returns true when the dragged block itself changed", () => {
    const live = [
      { ...snapshot[0], start_time: "11:00", end_time: "12:00" },
      snapshot[1],
    ]
    expect(blocksExternallyMutated(snapshot, live)).toBe(true)
  })

  it("returns true when a block was added during drag", () => {
    const live = [
      ...snapshot,
      { id: 3, title: "C", start_time: "11:00", end_time: "12:00",
        category: "work", is_completed: false, sort_order: 20 },
    ]
    expect(blocksExternallyMutated(snapshot, live)).toBe(true)
  })

  it("returns true when block ids differ (substitution, same count)", () => {
    const live = [
      snapshot[0],
      { ...snapshot[1], id: 99 },
    ]
    expect(blocksExternallyMutated(snapshot, live)).toBe(true)
  })

  it("returns true when block ids differ (deletion)", () => {
    expect(blocksExternallyMutated(snapshot, [snapshot[0]])).toBe(true)
  })

  it("returns true when dragged block was deleted during drag", () => {
    expect(blocksExternallyMutated(snapshot, [snapshot[1]])).toBe(true)
  })

  it("returns false for two empty block lists", () => {
    expect(blocksExternallyMutated([], [])).toBe(false)
  })

  it("returns true when snapshot is empty but current has blocks", () => {
    expect(blocksExternallyMutated([], [snapshot[0]])).toBe(true)
  })
})

// ---------------------------------------------------------------------------
// Feature 0026 — off-grid from-event blocks must produce on-grid payloads
// through the drag pipeline (normalize-on-move semantics).
// ---------------------------------------------------------------------------

describe("roundUpDuration", () => {
  it("rounds an off-grid duration up to the next snap multiple", () => {
    expect(roundUpDuration(26)).toBe(30)
    expect(roundUpDuration(31)).toBe(35)
  })

  it("keeps on-grid durations unchanged", () => {
    expect(roundUpDuration(30)).toBe(30)
    expect(roundUpDuration(5)).toBe(5)
  })

  it("floors at one snap step", () => {
    expect(roundUpDuration(0)).toBe(5)
    expect(roundUpDuration(3)).toBe(5)
  })
})

describe("resolveConflicts off-grid neighbours (feature 0026)", () => {
  it("rounds a displaced off-grid neighbour's duration up to the grid", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "09:00", end_time: "10:00", sort_order: 0 }),
      // Off-grid from-event block: 26 minutes at 10:07.
      makeBlock({ id: 2, start_time: "10:07", end_time: "10:33", sort_order: 10 }),
    ]
    // Drag block 1 onto 10:00–11:00 — overlaps the off-grid neighbour.
    const result = resolveConflicts(blocks, 1, 600, 660)
    expect(result).not.toBeNull()
    const shifted = result!.find((b) => b.id === 2)!
    // Starts at the dragged block's on-grid end, duration 26 → 30.
    expect(shifted.start_time).toBe("11:00")
    expect(shifted.end_time).toBe("11:30")
  })

  it("keeps a cascade all-on-grid when it passes through an off-grid block", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "09:00", end_time: "10:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "10:07", end_time: "10:33", sort_order: 10 }),
      makeBlock({ id: 3, start_time: "10:40", end_time: "11:10", sort_order: 20 }),
    ]
    const result = resolveConflicts(blocks, 1, 600, 660)
    expect(result).not.toBeNull()
    for (const b of result!) {
      const [sh, sm] = b.start_time.split(":").map(Number)
      const [eh, em] = b.end_time.split(":").map(Number)
      expect((sh * 60 + sm) % 5, `${b.id} start ${b.start_time}`).toBe(0)
      expect((eh * 60 + em) % 5, `${b.id} end ${b.end_time}`).toBe(0)
    }
  })
})

describe("useDrag off-grid geometry and payload (feature 0026)", () => {
  function toMinutes(t: string): number {
    const [h, m] = t.split(":").map(Number)
    return h * 60 + m
  }

  function makeOffGridDrag(blocks: TimeBlock[]) {
    return useDrag(
      "2026-04-16",
      () => blocks,
      vi.fn(async () => ({ ok: true as const })),
      vi.fn(),
      () => blocks.map((b) => ({ ...b })),
      undefined,
      () => computeRenderBounds(blocks, null),
    )
  }

  function fireMove(container: HTMLElement, clientY: number) {
    const moveHandler = (
      container.addEventListener as ReturnType<typeof vi.fn>
    ).mock.calls.find((call) => call[0] === "pointermove")?.[1] as (
      e: PointerEvent,
    ) => void
    moveHandler({ clientY } as PointerEvent)
  }

  it("dragging an off-grid-duration block yields an on-grid preview (26 → 30 min)", () => {
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      cb(0)
      return 0
    })
    const blocks = [
      makeBlock({ id: 1, start_time: "14:07", end_time: "14:33", sort_order: 0 }),
    ]
    const drag = makeOffGridDrag(blocks)
    const container = makeFakeContainer()
    Object.defineProperty(container, "scrollTop", { value: 0, writable: true })

    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[0], container)
    fireMove(container, 100)

    const start = toMinutes(drag.previewStartTime.value)
    const end = toMinutes(drag.previewEndTime.value)
    expect(start % 5).toBe(0)
    expect(end % 5).toBe(0)
    expect(end - start).toBe(30) // 26 rounded up
    vi.unstubAllGlobals()
  })

  it("day-end clamp stays on-grid with a rounded duration", () => {
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      cb(0)
      return 0
    })
    const blocks = [
      makeBlock({ id: 1, start_time: "14:07", end_time: "14:33", sort_order: 0 }),
    ]
    const drag = makeOffGridDrag(blocks)
    const container = makeFakeContainer()
    Object.defineProperty(container, "scrollTop", { value: 0, writable: true })

    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[0], container)
    // Move far past the bottom — the clamp computes DAY_END − duration,
    // which must be on-grid (22:30) because the duration was rounded.
    fireMove(container, 100000)

    expect(drag.previewStartTime.value).toBe("22:30")
    expect(drag.previewEndTime.value).toBe("23:00")
    vi.unstubAllGlobals()
  })

  it("uses the true span for a partially-visible legacy block", () => {
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      cb(0)
      return 0
    })
    // Legacy from-event block remains true-geometry: raw 00:00–06:30.
    const blocks = [
      makeBlock({ id: 1, start_time: "00:00", end_time: "06:30", sort_order: 0 }),
    ]
    const drag = makeOffGridDrag(blocks)
    const container = makeFakeContainer()
    Object.defineProperty(container, "scrollTop", { value: 0, writable: true })

    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[0], container)
    // Grab geometry anchors to the raw block start, matching the true canvas.
    expect(drag.ghostTop.value).toBe(0)
    expect(drag.previewStartTime.value).toBe("00:00")
    expect(drag.previewEndTime.value).toBe("06:30")

    fireMove(container, 60)
    const start = toMinutes(drag.previewStartTime.value)
    const end = toMinutes(drag.previewEndTime.value)
    expect(end - start).toBe(390)
    expect(start % 5).toBe(0)
    expect(end).toBeLessThanOrEqual(DAY_END_MINUTES)
    vi.unstubAllGlobals()
  })

  it("clamps the drop preview to the window start under a narrowed window (feature 0053)", () => {
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      cb(0)
      return 0
    })
    const W = {
      start: "08:00",
      end: "20:00",
      startMinutes: 8 * 60,
      endMinutes: 20 * 60,
    }
    // A legacy block sits below the window start, so renderStart is < 08:00 —
    // the drop floor must still be the window start, not renderStart.
    const blocks = [
      makeBlock({ id: 1, start_time: "06:00", end_time: "07:00", sort_order: 0 }),
    ]
    const drag = useDrag(
      "2026-04-16",
      () => blocks,
      vi.fn(async () => ({ ok: true as const })),
      vi.fn(),
      () => blocks.map((b) => ({ ...b })),
      undefined,
      () => computeRenderBounds(blocks, null, W),
      undefined,
      () => W,
    )
    const container = makeFakeContainer()
    Object.defineProperty(container, "scrollTop", { value: 0, writable: true })

    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[0], container)
    // Drag toward the very top of the canvas.
    fireMove(container, 0)
    const start = toMinutes(drag.previewStartTime.value)
    // Never previews before the window start (08:00 = 480), even though a
    // legacy 06:00 block pulls renderStart lower.
    expect(start).toBeGreaterThanOrEqual(480)
    vi.unstubAllGlobals()
  })

  it("keeps the drop preview at/after the window start for a block longer than the window (feature 0053)", () => {
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
      cb(0)
      return 0
    })
    // Window 08:00–12:00 (240 min) with a 390-min legacy block: the day-end
    // clamp (dayEnd − duration = 05:30) must NOT push the preview before the
    // window start; the window floor is re-applied last.
    const W = {
      start: "08:00",
      end: "12:00",
      startMinutes: 8 * 60,
      endMinutes: 12 * 60,
    }
    const blocks = [
      makeBlock({ id: 1, start_time: "00:00", end_time: "06:30", sort_order: 0 }),
    ]
    const drag = useDrag(
      "2026-04-16",
      () => blocks,
      vi.fn(async () => ({ ok: true as const })),
      vi.fn(),
      () => blocks.map((b) => ({ ...b })),
      undefined,
      () => computeRenderBounds(blocks, null, W),
      undefined,
      () => W,
    )
    const container = makeFakeContainer()
    Object.defineProperty(container, "scrollTop", { value: 0, writable: true })

    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[0], container)
    fireMove(container, 0)
    expect(toMinutes(drag.previewStartTime.value)).toBeGreaterThanOrEqual(480)
    vi.unstubAllGlobals()
  })
})

describe("useDrag on the stack axis map (0106)", () => {
  const WINDOW = { start: "05:00", end: "22:00", startMinutes: 300, endMinutes: 1320 }
  function fixture(): TimeBlock[] {
    return [
      makeBlock({ id: 1, start_time: "09:40", end_time: "10:05", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "11:15", end_time: "11:40", sort_order: 1 }),
      makeBlock({ id: 3, start_time: "11:40", end_time: "11:45", sort_order: 2 }),
      makeBlock({ id: 4, start_time: "11:45", end_time: "12:10", sort_order: 3 }),
      makeBlock({ id: 5, start_time: "15:00", end_time: "16:00", sort_order: 4 }),
    ]
  }
  function mapFor(blocks: TimeBlock[]) {
    return createTimelinePresentation({
      blocks, date: "2026-11-22", window: WINDOW, nowMinutes: null, nowDate: null,
      pxPerMinute: 2, layoutMode: "stack",
    }).axisMap!
  }
  function realContainer(paddingTop = 0) {
    const el = document.createElement("div")
    el.style.paddingTop = `${paddingTop}px`
    el.setPointerCapture = vi.fn()
    el.releasePointerCapture = vi.fn()
    el.getBoundingClientRect = () => ({
      top: 0, left: 0, right: 600, bottom: 800, width: 600, height: 800, x: 0, y: 0, toJSON: () => ({}),
    }) as DOMRect
    return el
  }
  function move(el: HTMLElement, clientY: number) {
    const event = new Event("pointermove")
    Object.defineProperty(event, "clientY", { value: clientY })
    el.dispatchEvent(event)
  }
  function makeStackDrag(blocks: TimeBlock[], reorder = vi.fn(async () => ({ ok: true as const })), mapOverride?: () => ReturnType<typeof mapFor> | null) {
    const map = mapFor(blocks)
    const context = ref("dark_4a")
    const drag = useDrag(
      "2026-11-22", () => blocks, reorder, vi.fn(), () => blocks.map((b) => ({ ...b })),
      undefined, () => computeRenderBounds(blocks, null, WINDOW), () => null, () => WINDOW,
      () => 2, () => null, () => context.value, mapOverride ?? (() => map),
    )
    return { drag, map, reorder, context }
  }

  beforeEach(() => {
    vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => { cb(0); return 0 })
  })
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it("converts pointer pixels through the frozen axis map", () => {
    const blocks = fixture()
    const { drag, map } = makeStackDrag(blocks)
    const el = realContainer()
    const startPx = map.timeToPx(timeToMinutes("15:00"))
    drag.startDrag({ pointerId: 1, clientY: startPx } as PointerEvent, blocks[4], el)
    expect(drag.frozenAxisMap.value).toBe(map)
    // 85 minutes into the 12:10–15:00 mid-day gap, which keeps the true scale.
    const gapTop = map.timeToPx(timeToMinutes("12:10"))
    move(el, gapTop + 85 * 2)
    expect(drag.previewStartTime.value).toBe("13:35")
    drag.cancelDrag()
  })

  it("falls back to the linear formula without a map", () => {
    const blocks = fixture()
    const { drag } = makeStackDrag(blocks, undefined, () => null)
    const el = realContainer()
    const origin = computeRenderBounds(blocks, null, WINDOW).renderStart
    drag.startDrag({ pointerId: 1, clientY: (timeToMinutes("15:00") - origin) * 2 } as PointerEvent, blocks[4], el)
    move(el, (timeToMinutes("16:00") - origin) * 2)
    expect(drag.previewStartTime.value).toBe("16:00")
    expect(drag.frozenAxisMap.value).toBeNull()
    drag.cancelDrag()
  })

  it("reaches the window start through the leading stub", () => {
    const blocks = fixture()
    const { drag, map } = makeStackDrag(blocks)
    const el = realContainer()
    drag.startDrag({ pointerId: 1, clientY: map.timeToPx(timeToMinutes("09:40")) } as PointerEvent, blocks[0], el)
    move(el, 0)
    expect(drag.previewStartTime.value).toBe("05:00")
    drag.cancelDrag()
  })

  it("keeps the grabbed block in place on the first move below a long mid-day gap", () => {
    const blocks = fixture()
    const { drag, map } = makeStackDrag(blocks)
    const el = realContainer()
    const y = map.timeToPx(timeToMinutes("15:00")) + 10
    drag.startDrag({ pointerId: 1, clientY: y } as PointerEvent, blocks[4], el)
    move(el, y)
    expect(drag.previewStartTime.value).toBe("15:00")
    expect(drag.ghostTop.value).toBe(map.timeToPx(timeToMinutes("15:00")))
    drag.cancelDrag()
  })

  it("aligns the ghost with the container padding", () => {
    const blocks = fixture()
    const { drag, map } = makeStackDrag(blocks)
    const el = realContainer(16)
    const top = map.timeToPx(timeToMinutes("15:00"))
    drag.startDrag({ pointerId: 1, clientY: 16 + top } as PointerEvent, blocks[4], el)
    expect(drag.ghostTop.value).toBe(16 + top)
    move(el, 16 + top)
    expect(drag.ghostTop.value).toBe(16 + top)
    drag.cancelDrag()
  })

  it("commits the ghost label time for a drop near the end of a long mid-day gap", async () => {
    const blocks = fixture()
    const { drag, map, reorder } = makeStackDrag(blocks)
    const el = realContainer()
    drag.startDrag({ pointerId: 1, clientY: map.timeToPx(timeToMinutes("09:40")) } as PointerEvent, blocks[0], el)
    move(el, map.timeToPx(timeToMinutes("14:20")))
    const shown = drag.previewStartTime.value
    expect(shown).toBe("14:20")
    await drag.endDrag()
    const payload = (reorder.mock.calls[0] as unknown as [Array<{ id: number; start_time: string }>])[0]
    expect(payload.find((u) => u.id === 1)?.start_time).toBe(shown)
  })

  it("is disabled on a day with overlapping blocks", () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "10:00", end_time: "14:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "11:00", end_time: "12:00", sort_order: 1 }),
    ]
    const { drag } = makeStackDrag(blocks)
    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[0], realContainer())
    expect(drag.isDragging.value).toBe(false)
    expect(hasOverlappingBlocks(blocks)).toBe(true)
    expect(hasOverlappingBlocks(fixture())).toBe(false)
  })

  it("clears the frozen map on drop, cancel and context change", async () => {
    const blocks = fixture()
    const { drag, context } = makeStackDrag(blocks)
    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[4], realContainer())
    expect(drag.frozenAxisMap.value).not.toBeNull()
    await drag.endDrag()
    expect(drag.frozenAxisMap.value).toBeNull()

    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[4], realContainer())
    drag.cancelDrag()
    expect(drag.frozenAxisMap.value).toBeNull()

    drag.startDrag({ pointerId: 1, clientY: 0 } as PointerEvent, blocks[4], realContainer())
    context.value = "classic"
    expect(drag.isDragging.value).toBe(false)
    expect(drag.frozenAxisMap.value).toBeNull()
  })

  it("marks an overflowing cascade invalid and sends no reorder on release", async () => {
    const blocks = [
      makeBlock({ id: 1, start_time: "20:00", end_time: "21:00", sort_order: 0 }),
      makeBlock({ id: 2, start_time: "21:00", end_time: "22:00", sort_order: 1 }),
    ]
    const { drag, map, reorder } = makeStackDrag(blocks)
    const el = realContainer()
    drag.startDrag({ pointerId: 1, clientY: map.timeToPx(timeToMinutes("20:00")) } as PointerEvent, blocks[0], el)
    move(el, map.timeToPx(timeToMinutes("21:00")))
    expect(drag.dropInvalid.value).toBe(true)
    await drag.endDrag()
    expect(reorder).not.toHaveBeenCalled()
    expect(drag.dropInvalid.value).toBe(false)
  })
})
