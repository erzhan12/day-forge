import { describe, it, expect, vi, beforeEach, afterEach } from "vitest"
import { ref } from "vue"
import type { TimeBlock, UndoAction } from "../src/types"

// Mock useSchedule
const mockRestoreBlocks = vi.fn()
vi.mock("../src/composables/useSchedule", () => ({
  useSchedule: () => ({
    restoreBlocks: async (date: string, blocks: TimeBlock[], expectedRevision: number) => {
      const result = await mockRestoreBlocks(date, blocks, expectedRevision)
      return result.ok && !result.mutation ? { ...result, mutation: { expectedRevision: expectedRevision + 1 } } : result
    },
  }),
}))

// Mock @inertiajs/vue3
vi.mock("@inertiajs/vue3", () => ({
  router: { reload: vi.fn() },
}))

// We need to test composable lifecycle hooks in a component context
import { mount, config } from "@vue/test-utils"
import { defineComponent, nextTick } from "vue"
import { useUndo } from "../src/composables/useUndo"

function makeBlock(overrides: Partial<TimeBlock> = {}): TimeBlock {
  return {
    id: 1,
    title: "Test",
    start_time: "09:00",
    end_time: "10:00",
    category: "work",
    is_completed: false,
    sort_order: 0,
    ...overrides,
  }
}

let actionRevision = 0
function makeAction(overrides: Partial<UndoAction> = {}): UndoAction {
  const previous_revision = actionRevision++
  return {
    expected_revision: previous_revision + 1,
    previous_revision,
    description: "Test action",
    type: "edit",
    previousBlocks: [makeBlock()],
    scheduleDate: "2026-04-10",
    ...overrides,
  }
}

// Track all mounted wrappers so afterEach can unmount them, removing
// document keydown listeners between tests to prevent cross-test interference.
const mountedWrappers: ReturnType<typeof mount>[] = []

// Helper to mount a component that uses the composable
function mountUndo(
  blocks: TimeBlock[] = [makeBlock()],
  isDisabled?: () => boolean,
  getCurrentDate: () => string = () => "2026-04-10",
  getToastDurationMs?: () => number,
) {
  let result: ReturnType<typeof useUndo> | undefined

  const Wrapper = defineComponent({
    setup() {
      result = useUndo(getCurrentDate, () => blocks, isDisabled, undefined, getToastDurationMs)
      return {}
    },
    render() {
      return null
    },
  })

  const wrapper = mount(Wrapper)
  mountedWrappers.push(wrapper)
  return { wrapper, undo: result! }
}

describe("useUndo", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    actionRevision = 0
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
    mountedWrappers.splice(0).forEach((w) => w.unmount())
  })

  it("pushUndo adds to stack", () => {
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "action 1" }))
    undo.pushUndo(makeAction({ description: "action 2" }))
    undo.pushUndo(makeAction({ description: "action 3" }))
    expect(undo.undoStack.value).toHaveLength(3)
    expect(undo.canUndo.value).toBe(true)
  })

  it("enforces max 20 stack size", () => {
    const { undo } = mountUndo()
    for (let i = 0; i < 25; i++) {
      undo.pushUndo(makeAction({ description: `action ${i}` }))
    }
    expect(undo.undoStack.value).toHaveLength(20)
    // Oldest (0-4) should be removed, 5 should be first
    expect(undo.undoStack.value[0].description).toBe("action 5")
  })

  it("performUndo is a no-op while schedule mutations are disabled", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const { undo } = mountUndo([makeBlock()], () => true)
    undo.pushUndo(makeAction({ description: "blocked" }))

    await undo.performUndo()

    expect(mockRestoreBlocks).not.toHaveBeenCalled()
    expect(undo.undoStack.value).toHaveLength(1)
  })

  it("keyboard shortcut Ctrl+Z is blocked while schedule mutations are disabled", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const { wrapper, undo } = mountUndo([makeBlock()], () => true)
    undo.pushUndo(makeAction({ description: "blocked" }))

    const event = new KeyboardEvent("keydown", { key: "z", ctrlKey: true, bubbles: true })
    document.body.dispatchEvent(event)
    await nextTick()

    expect(mockRestoreBlocks).not.toHaveBeenCalled()
    expect(undo.undoStack.value).toHaveLength(1)
  })

  it("performUndo ignores concurrent calls while restore is in flight", async () => {
    let resolveRestore: (value: { ok: boolean }) => void = () => {}
    mockRestoreBlocks.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveRestore = resolve
        }),
    )
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "first" }))
    undo.pushUndo(makeAction({ description: "second" }))

    const first = undo.performUndo()
    const second = undo.performUndo()

    resolveRestore({ ok: true })
    await first
    await second

    expect(mockRestoreBlocks).toHaveBeenCalledOnce()
    expect(undo.undoStack.value).toHaveLength(1)
    expect(undo.undoStack.value[0].description).toBe("first")
  })

  it("performUndo calls restoreBlocks and pops on success", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "first" }))
    undo.pushUndo(makeAction({ description: "second" }))

    await undo.performUndo()

    expect(mockRestoreBlocks).toHaveBeenCalledOnce()
    expect(undo.undoStack.value).toHaveLength(1)
    expect(undo.undoStack.value[0].description).toBe("first")
  })

  it("performUndo keeps action on failure", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: false, status: 400, errors: { detail: "fail" } })
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "action" }))

    await undo.performUndo()

    expect(undo.undoStack.value).toHaveLength(1)
    expect(undo.currentToast.value?.description).toMatch(/failed/i)
  })

  it("keeps authenticated provenance with each historical block through consecutive Undo", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const blocks = [makeBlock({ id: 41, title: "Calendar appointment", restore_proof: "first-signed-proof" })]
    const { undo } = mountUndo(blocks)
    const firstSnapshot = undo.snapshotBlocks()
    undo.pushUndo(makeAction({ previousBlocks: firstSnapshot }))

    blocks[0] = makeBlock({ id: 52, title: "Calendar appointment", restore_proof: "second-signed-proof" })
    const secondSnapshot = undo.snapshotBlocks()
    undo.pushUndo(makeAction({ previousBlocks: secondSnapshot }))
    secondSnapshot[0].restore_proof = "changed-after-registration"

    await undo.performUndo()
    await undo.performUndo()

    expect(mockRestoreBlocks).toHaveBeenNthCalledWith(1, "2026-04-10", [
      expect.objectContaining({ id: 52, restore_proof: "second-signed-proof", title: "Calendar appointment" }),
    ], 2)
    expect(mockRestoreBlocks).toHaveBeenNthCalledWith(2, "2026-04-10", [
      expect.objectContaining({ id: 41, restore_proof: "first-signed-proof", title: "Calendar appointment" }),
    ], 3)
    expect(undo.undoStack.value).toHaveLength(0)
  })

  it("performUndo on empty stack shows 'Nothing to undo' toast", async () => {
    const { undo } = mountUndo()
    await undo.performUndo()
    expect(mockRestoreBlocks).not.toHaveBeenCalled()
    expect(undo.currentToast.value?.description).toBe("Nothing to undo.")
    expect(undo.currentToast.value?.actionable).toBe(false)
  })

  it("snapshotBlocks deep clones", () => {
    const blocks = [makeBlock({ title: "Original" })]
    const { undo } = mountUndo(blocks)
    const snapshot = undo.snapshotBlocks()

    // Mutate original
    blocks[0].title = "Changed"

    expect(snapshot[0].title).toBe("Original")
  })

  it("toast auto-dismisses after 8 seconds", () => {
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "test" }))
    expect(undo.currentToast.value).not.toBeNull()

    vi.advanceTimersByTime(7999)
    expect(undo.currentToast.value).not.toBeNull()

    vi.advanceTimersByTime(1)
    expect(undo.currentToast.value).toBeNull()
  })

  it("honours a 5 second toast duration (feature 0113)", () => {
    const { undo } = mountUndo(undefined, undefined, undefined, () => 5_000)
    undo.pushUndo(makeAction({ description: "Block deleted" }))
    vi.advanceTimersByTime(4999)
    expect(undo.currentToast.value).not.toBeNull()
    vi.advanceTimersByTime(1)
    expect(undo.currentToast.value).toBeNull()
  })

  it("a new push restarts the 5 second timer (feature 0113)", () => {
    const { undo } = mountUndo(undefined, undefined, undefined, () => 5_000)
    undo.pushUndo(makeAction({ description: "Block deleted" }))
    vi.advanceTimersByTime(3000)
    undo.pushUndo(makeAction({ description: "Block added" }))
    expect(undo.currentToast.value?.description).toBe("Block added")
    vi.advanceTimersByTime(4999)
    expect(undo.currentToast.value).not.toBeNull()
    vi.advanceTimersByTime(1)
    expect(undo.currentToast.value).toBeNull()
  })

  it("a consecutive push with the same description restarts the toast id (feature 0118)", () => {
    const text = "Block deleted · Undo"
    const { undo } = mountUndo(undefined, undefined, undefined, () => 5_000)
    undo.pushUndo(makeAction({ description: text }))
    const firstId = undo.currentToast.value!.id
    vi.advanceTimersByTime(3_000)
    undo.pushUndo(makeAction({ description: text }))
    expect(undo.currentToast.value?.description).toBe(text)
    expect(undo.currentToast.value!.id).toBeGreaterThan(firstId)
    vi.advanceTimersByTime(4_999)
    expect(undo.currentToast.value).not.toBeNull()
    vi.advanceTimersByTime(1)
    expect(undo.currentToast.value).toBeNull()
  })

  it("silent action is pushed to stack but shows no toast (issue #54)", () => {
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "Added block", silent: true }))
    // No toast, but the action is still undoable.
    expect(undo.currentToast.value).toBeNull()
    expect(undo.undoStack.value).toHaveLength(1)
    expect(undo.canUndo.value).toBe(true)
  })

  it("non-silent action still shows a toast (regression)", () => {
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "AI applied", silent: false }))
    expect(undo.currentToast.value?.description).toBe("AI applied")
    expect(undo.currentToast.value?.actionable).toBe(true)
  })

  it("performUndo still toasts after a silent push (issue #54)", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "Added block", silent: true }))
    expect(undo.currentToast.value).toBeNull()

    await undo.performUndo()
    // performUndo's own toast is independent of the action's silent flag.
    expect(undo.currentToast.value?.description).toBe("Undone: Added block")
    expect(undo.currentToast.value?.actionable).toBe(false)
  })

  it("new push clears previous toast timer", () => {
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "first" }))
    vi.advanceTimersByTime(5000)

    undo.pushUndo(makeAction({ description: "second" }))
    expect(undo.currentToast.value?.description).toBe("second")

    // After 5 more seconds (10s from first push, 5s from second) first timer
    // would have fired but was cleared
    vi.advanceTimersByTime(5000)
    expect(undo.currentToast.value).not.toBeNull()

    // Full 8s from second push
    vi.advanceTimersByTime(3000)
    expect(undo.currentToast.value).toBeNull()
  })

  it("dismissToast clears toast immediately", () => {
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({ description: "test" }))
    expect(undo.currentToast.value).not.toBeNull()

    undo.dismissToast()
    expect(undo.currentToast.value).toBeNull()
  })

  it("canUndo is false when stack is empty", () => {
    const { undo } = mountUndo()
    expect(undo.canUndo.value).toBe(false)
  })

  it("sends correct payload to restoreBlocks", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const block = makeBlock({ id: 5, title: "Meeting", category: "personal" })
    const { undo } = mountUndo()
    undo.pushUndo(makeAction({
      previousBlocks: [block],
      scheduleDate: "2026-04-10",
    }))

    await undo.performUndo()

    expect(mockRestoreBlocks).toHaveBeenCalledWith("2026-04-10", [
      {
        id: 5,
        title: "Meeting",
        start_time: "09:00",
        end_time: "10:00",
        category: "personal",
        is_completed: false,
        sort_order: 0,
        restore_proof: undefined,
      },
    ], expect.any(Number))
  })

  it("performUndo is a no-op when top action targets a different date", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const { undo } = mountUndo([makeBlock()], undefined, () => "2026-04-11")
    undo.pushUndo(makeAction({
      description: "draft on A",
      scheduleDate: "2026-04-10",
      previousBlocks: [],
    }))

    // canUndo is date-scoped: a stack holding only other-date entries reads
    // false even though it is non-empty.
    expect(undo.canUndo.value).toBe(false)

    await undo.performUndo()

    expect(mockRestoreBlocks).not.toHaveBeenCalled()
    expect(undo.undoStack.value).toHaveLength(1)
  })

  it("performUndo restores when navigating back to the action's date", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const currentDate = ref("2026-04-11")
    const { undo } = mountUndo(
      [makeBlock()],
      undefined,
      () => currentDate.value,
    )
    undo.pushUndo(makeAction({
      description: "draft on A",
      scheduleDate: "2026-04-10",
      previousBlocks: [],
    }))

    await undo.performUndo()
    expect(mockRestoreBlocks).not.toHaveBeenCalled()

    currentDate.value = "2026-04-10"
    await undo.performUndo()
    expect(mockRestoreBlocks).toHaveBeenCalledWith("2026-04-10", [], expect.any(Number))
    expect(undo.undoStack.value).toHaveLength(0)
  })

  it("undoes the current date's entry even when a later date sits on top", async () => {
    mockRestoreBlocks.mockResolvedValue({ ok: true })
    const { undo } = mountUndo([makeBlock()], undefined, () => "2026-04-10")
    undo.pushUndo(makeAction({
      description: "edit on A",
      scheduleDate: "2026-04-10",
      previousBlocks: [makeBlock({ title: "A block" })],
    }))
    undo.pushUndo(makeAction({
      description: "edit on B",
      scheduleDate: "2026-04-11",
      previousBlocks: [makeBlock({ title: "B block" })],
    }))

    await undo.performUndo()

    // Restores A's entry (not the top-of-stack B entry) and removes only
    // that entry, leaving B's entry intact for when the user returns to B.
    expect(mockRestoreBlocks).toHaveBeenCalledWith("2026-04-10", [
      expect.objectContaining({ title: "A block" }),
    ], expect.any(Number))
    expect(undo.undoStack.value).toHaveLength(1)
    expect(undo.undoStack.value[0].scheduleDate).toBe("2026-04-11")
  })

  it("removes the intended entry when a new action shifts a full stack mid-flight", async () => {
    let resolveRestore!: (v: { ok: boolean }) => void
    mockRestoreBlocks.mockReturnValue(
      new Promise((r) => {
        resolveRestore = r
      }),
    )
    const { undo } = mountUndo([makeBlock()], undefined, () => "2026-04-10")
    for (let i = 0; i < 20; i++) {
      undo.pushUndo(makeAction({ description: `a${i}`, previousBlocks: [] }))
    }
    const top = undo.undoStack.value[undo.undoStack.value.length - 1]

    const pending = undo.performUndo()
    // A new edit arrives during the async restore gap: the stack is at
    // MAX_UNDO_STACK, so pushUndo's shift() drops index 0 and slides every
    // entry down one — staling the index captured before the await.
    undo.pushUndo(makeAction({ description: "late", previousBlocks: [] }))
    resolveRestore({ ok: true })
    await pending

    // Object-identity lookup removes exactly the intended entry (length 19,
    // not 18) and never touches the wrong one.
    expect(undo.undoStack.value).toHaveLength(0)
    expect(undo.undoStack.value).not.toContain(top)
  })

  it("removes the entry but shows no toast when navigating away mid-restore", async () => {
    let resolveRestore!: (v: { ok: boolean }) => void
    mockRestoreBlocks.mockReturnValue(
      new Promise((r) => {
        resolveRestore = r
      }),
    )
    const currentDate = ref("2026-04-10")
    const { undo } = mountUndo(
      [makeBlock()],
      undefined,
      () => currentDate.value,
    )
    undo.pushUndo(makeAction({
      description: "edit on A",
      scheduleDate: "2026-04-10",
      previousBlocks: [],
    }))

    const pending = undo.performUndo()
    // User navigates to another day before the restore resolves. Mirror
    // Schedule.vue's date watcher, which dismisses the toast on navigation.
    currentDate.value = "2026-04-11"
    undo.dismissToast()
    resolveRestore({ ok: true })
    await pending

    // Restore succeeded, so the entry is spent and removed (no phantom
    // re-undo on return to A), but no "Undone" toast flashes on day B.
    expect(undo.undoStack.value).toHaveLength(0)
    expect(undo.currentToast.value).toBeNull()
  })
})
