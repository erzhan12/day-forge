import { computed, onBeforeUnmount, ref, watch, type Ref } from "vue"
import type { TimeBlock, UndoAction } from "../types"
import type { ScheduleWindowBounds } from "../utils/scheduleTime"
import { minutesToTime, timeToMinutes } from "../utils/scheduleTime"
import { MOBILE_LIST_DRAG_CANCEL_PX, MOBILE_LIST_DRAG_LONG_PRESS_MS } from "../utils/mobileSwipeDismiss"
import { buildMobileRows } from "../utils/mobileRows"
import { resolveConflicts } from "./useDrag"
import type { ApiResult } from "./useSchedule"
import { registerMutationUndo } from "./useMutationUndo"
import { undoNotice } from "../utils/mobileUndo"
import { mobileDropStartMinutes } from "../utils/mobileListDragDrop"
import {
  closestMobileRowIndex,
  mobileListDropOffsetTop,
  mobileListSlotPitch,
  type MobileRowLayoutSample,
} from "../utils/mobileListDragHitTest"
import { mobileBlocksMatchDragSnapshot } from "../utils/mobileListDragSnapshot"

export type MobileListDragState = {
  dragging: Ref<boolean>
  dragBlockId: Ref<number | null>
  liftActive: Ref<boolean>
  fingerOffsetY: Ref<number>
  neighborOffsetById: Ref<Record<number, number>>
  onHandlePointerDown: (event: PointerEvent, block: TimeBlock, rowEl: HTMLElement) => void
}

const DROP_SETTLE_MS = 200

export function useMobileListDrag(
  listRoot: Ref<HTMLElement | null>,
  blocks: () => TimeBlock[],
  getWindow: () => ScheduleWindowBounds,
  disabled: () => boolean,
  reducedMotion: () => boolean,
  reorderBlocks: (
    updates: Array<{ id: number; start_time: string; end_time: string; sort_order: number }>,
  ) => Promise<ApiResult>,
  pushUndo: (action: UndoAction) => void,
  snapshotBlocks: () => TimeBlock[],
): MobileListDragState {
  const dragging = ref(false)
  const liftActive = ref(false)
  const dragBlockId = ref<number | null>(null)
  const fingerOffsetY = ref(0)
  const neighborOffsetById = ref<Record<number, number>>({})

  let longPressTimer: ReturnType<typeof setTimeout> | null = null
  let prePointerId: number | null = null
  let pointerId: number | null = null
  let downX = 0
  let downY = 0
  let grabOffset = 0
  let startIndex = -1
  let targetIndex = -1
  let snapshot: TimeBlock[] = []
  let dragged: TimeBlock | null = null
  let rowTop = 0
  let rowLayoutAtStart: MobileRowLayoutSample[] = []
  let dropGeneration = 0
  let mounted = true

  const blockIds = computed(() =>
    buildMobileRows(blocks(), getWindow())
      .filter((row) => row.kind === "block")
      .map((row) => row.block.id),
  )

  function clearLongPress(): void {
    if (longPressTimer !== null) {
      clearTimeout(longPressTimer)
      longPressTimer = null
    }
    prePointerId = null
  }

  function resetVisual(): void {
    fingerOffsetY.value = 0
    neighborOffsetById.value = {}
    liftActive.value = false
    dragging.value = false
    dragBlockId.value = null
    dragged = null
    pointerId = null
    startIndex = -1
    targetIndex = -1
    rowLayoutAtStart = []
  }

  function blockRowElements(): HTMLElement[] {
    const root = listRoot.value
    if (!root) return []
    return [...root.querySelectorAll<HTMLElement>('[data-testid="mobile-block-row"]')]
  }

  function captureRowLayout(): void {
    const nodes = blockRowElements()
    const ids = blockIds.value
    rowLayoutAtStart = nodes.map((node, idx) => {
      const rect = node.getBoundingClientRect()
      const id = ids[idx]
      return {
        id: id ?? -1,
        top: rect.top,
        bottom: rect.bottom,
        mid: rect.top + rect.height / 2,
        offsetTop: node.offsetTop,
        height: rect.height,
      }
    })
  }

  function indexFromClientY(clientY: number): number {
    return closestMobileRowIndex(clientY, rowLayoutAtStart, startIndex, targetIndex)
  }

  function updateNeighbors(from: number, to: number): void {
    const offsets: Record<number, number> = {}
    const dir = to > from ? 1 : -1
    const low = Math.min(from, to)
    const high = Math.max(from, to)
    const ids = blockIds.value
    const pitch = mobileListSlotPitch(rowLayoutAtStart, from)
    for (let i = low; i <= high; i++) {
      const id = ids[i]
      if (id === undefined || i === from) continue
      offsets[id] = -dir * pitch
    }
    neighborOffsetById.value = offsets
  }

  function beginDrag(event: PointerEvent, block: TimeBlock, rowEl: HTMLElement): void {
    if (disabled()) return
    const root = listRoot.value
    if (!root) return
    snapshot = snapshotBlocks()
    dragged = block
    pointerId = event.pointerId
    startIndex = blockIds.value.indexOf(block.id)
    targetIndex = startIndex
    captureRowLayout()
    rowTop = rowEl.offsetTop
    grabOffset = event.clientY - rowEl.getBoundingClientRect().top
    dragging.value = true
    dragBlockId.value = block.id
    liftActive.value = !reducedMotion()
    root.setPointerCapture(event.pointerId)
    root.addEventListener("pointermove", onPointerMove)
    root.addEventListener("pointerup", onPointerUp)
    root.addEventListener("pointercancel", onPointerCancel)
    document.body.classList.add("is-dragging")
  }

  function onPointerMove(event: PointerEvent): void {
    if (!dragging.value || pointerId !== event.pointerId) return
    const root = listRoot.value
    if (!root) return
    const listTop = root.getBoundingClientRect().top + globalThis.scrollY
    fingerOffsetY.value = event.pageY - listTop - rowTop - grabOffset
    const next = indexFromClientY(event.clientY)
    if (next !== targetIndex) {
      targetIndex = next
      updateNeighbors(startIndex, targetIndex)
    }
  }

  function abortDrop(): void {
    resetVisual()
    document.body.classList.remove("is-dragging")
  }

  async function onPointerUp(event: PointerEvent): Promise<void> {
    if (pointerId !== event.pointerId) return
    const generation = dropGeneration
    cleanupListeners()
    const animate = !reducedMotion()
    if (animate && startIndex !== targetIndex) {
      fingerOffsetY.value = mobileListDropOffsetTop(rowLayoutAtStart, startIndex, targetIndex)
      await new Promise((r) => setTimeout(r, DROP_SETTLE_MS))
    }
    if (
      generation !== dropGeneration ||
      !mounted ||
      !listRoot.value ||
      !dragging.value ||
      startIndex === targetIndex
    ) {
      abortDrop()
      return
    }
    if (!mobileBlocksMatchDragSnapshot(blocks(), snapshot)) {
      abortDrop()
      return
    }
    await commitDrop()
    resetVisual()
    document.body.classList.remove("is-dragging")
  }

  function onPointerCancel(event: PointerEvent): void {
    if (pointerId !== event.pointerId) return
    dropGeneration++
    cleanupListeners()
    resetVisual()
    document.body.classList.remove("is-dragging")
  }

  function cleanupListeners(): void {
    const root = listRoot.value
    if (!root) return
    if (pointerId !== null) {
      try {
        root.releasePointerCapture(pointerId)
      } catch {
        /* already released */
      }
    }
    root.removeEventListener("pointermove", onPointerMove)
    root.removeEventListener("pointerup", onPointerUp)
    root.removeEventListener("pointercancel", onPointerCancel)
  }

  async function commitDrop(): Promise<void> {
    if (!dragged || startIndex < 0 || targetIndex < 0 || startIndex === targetIndex) return
    if (!mobileBlocksMatchDragSnapshot(blocks(), snapshot)) return
    const ids = blockIds.value
    const targetId = ids[targetIndex]
    if (targetId === undefined) return
    const targetBlock = blocks().find((b) => b.id === targetId)
    if (!targetBlock) return
    const startMinutes = mobileDropStartMinutes(targetBlock, startIndex, targetIndex)
    const duration = timeToMinutes(dragged.end_time) - timeToMinutes(dragged.start_time)
    const resolved = resolveConflicts(
      snapshot,
      dragged.id,
      startMinutes,
      startMinutes + duration,
      getWindow().endMinutes,
    )
    if (!resolved) return
    const originalMap = new Map(snapshot.map((b) => [b.id, b]))
    const updates: Array<{ id: number; start_time: string; end_time: string; sort_order: number }> = []
    for (const b of resolved) {
      const orig = originalMap.get(b.id)
      if (
        !orig ||
        b.start_time !== orig.start_time ||
        b.end_time !== orig.end_time ||
        b.sort_order !== orig.sort_order
      ) {
        updates.push({
          id: b.id,
          start_time: b.start_time,
          end_time: b.end_time,
          sort_order: b.sort_order,
        })
      }
    }
    if (updates.length === 0) return
    const title = dragged.title
    const result = await reorderBlocks(updates)
    if (result.ok) {
      registerMutationUndo(
        result,
        pushUndo,
        undoNotice(true, "drag", `Moved "${title}" to ${minutesToTime(startMinutes)}`),
      )
    }
  }

  function onPreMove(event: PointerEvent): void {
    if (prePointerId !== event.pointerId) return
    if (Math.hypot(event.clientX - downX, event.clientY - downY) > MOBILE_LIST_DRAG_CANCEL_PX) {
      clearLongPress()
      detachPre()
    }
  }

  function onPreUp(event: PointerEvent): void {
    if (prePointerId === event.pointerId) clearLongPress()
    detachPre()
  }

  function detachPre(): void {
    const root = listRoot.value
    if (!root) return
    root.removeEventListener("pointermove", onPreMove)
    root.removeEventListener("pointerup", onPreUp)
    root.removeEventListener("pointercancel", onPreUp)
  }

  function onHandlePointerDown(event: PointerEvent, block: TimeBlock, rowEl: HTMLElement): void {
    if (disabled() || dragging.value) return
    event.stopPropagation()
    event.preventDefault()
    downX = event.clientX
    downY = event.clientY
    prePointerId = event.pointerId
    clearLongPress()
    const root = listRoot.value
    if (!root) return
    root.addEventListener("pointermove", onPreMove)
    root.addEventListener("pointerup", onPreUp)
    root.addEventListener("pointercancel", onPreUp)
    const ev = event
    longPressTimer = setTimeout(() => {
      longPressTimer = null
      detachPre()
      beginDrag(ev, block, rowEl)
    }, MOBILE_LIST_DRAG_LONG_PRESS_MS)
  }

  watch(blockIds, () => {
    if (dragging.value) {
      dropGeneration++
      cleanupListeners()
      resetVisual()
      document.body.classList.remove("is-dragging")
    }
  })

  onBeforeUnmount(() => {
    mounted = false
    dropGeneration++
    clearLongPress()
    detachPre()
    cleanupListeners()
    document.body.classList.remove("is-dragging")
  })

  return {
    dragging,
    dragBlockId,
    liftActive,
    fingerOffsetY,
    neighborOffsetById,
    onHandlePointerDown,
  }
}