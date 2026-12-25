import { computed, onUnmounted, provide, ref, watch } from "vue"
import { router } from "@inertiajs/vue3"
import type { Schedule, TaskLink, TaskProvider, TimeBlock } from "../types"
import { useSchedule } from "./useSchedule"
import { provideScheduleRevision, refreshSchedule } from "./useScheduleRevision"
import { useScheduleFreshness, SCHEDULE_FRESHNESS_POLL_INTERVAL_MS } from "./useScheduleFreshness"
import { useUndo } from "./useUndo"
import { useChat } from "./useChat"
import { useDraft } from "./useDraft"
import { provideAddToDay } from "./useAddToDay"
import { provideTaskSync } from "./useTaskSync"
import { ScheduleDisabledKey, ScheduleUndoKey } from "./scheduleContext"

export interface SchedulePageControllerOptions {
  getDate: () => string
  getSchedule: () => Schedule
  getBlocks: () => TimeBlock[]
  getTaskLinks?: () => TaskLink[] | undefined
  getUserId: () => number | null | undefined
  getTimeZone: () => string
  getAutoDraftPending: () => boolean | undefined
  getMutationsDisabled?: () => boolean
  /** Toast lifetime; the phone layout uses 5 s (feature 0113). */
  getToastDurationMs?: () => number
  /** A linked item was brought to the state of its block. */
  onTaskSynced?: (provider: TaskProvider) => void
}

/** Owns the page's canonical writer, undo history, and AI request lifecycle. */
export function useSchedulePageController(options: SchedulePageControllerOptions) {
  const {
    getDate, getSchedule, getBlocks: getInitialBlocks, getTaskLinks, getUserId,
    getTimeZone, getAutoDraftPending, getMutationsDisabled, getToastDurationMs, onTaskSynced,
  } = options
  const scheduleRevision = provideScheduleRevision(getDate, getSchedule, {
    getContextKey: getTimeZone,
    getBlocks: getInitialBlocks,
    getTaskLinks,
    getUserId,
  })
  useScheduleFreshness({
    busy: scheduleRevision.busy,
    refresh: () => refreshSchedule(),
    resync: scheduleRevision.resync,
    pollIntervalMs: SCHEDULE_FRESHNESS_POLL_INTERVAL_MS,
  })
  const canonicalBlocks = computed(() => scheduleRevision.blocks.value)
  const canonicalSchedule = computed(() => scheduleRevision.schedule.value)
  const getBlocks = () => canonicalBlocks.value
  const { reorderBlocks } = useSchedule(getDate, scheduleRevision)
  const { isGeneratingDraft, lastDraftError, generateDraft, abandonInFlight } = useDraft(scheduleRevision)
  const {
    setActiveDate: setChatActiveDate, queue: chatQueue, queueReady, sendNextQueued,
    clearQueue, setQueueFrozen,
  } = useChat(scheduleRevision)
  const scheduleDisabled = computed(() => scheduleRevision.busy.value || Boolean(getMutationsDisabled?.()))
  provide(ScheduleDisabledKey, scheduleDisabled)

  const {
    canUndo, currentToast, pushUndo, performUndo, snapshotBlocks, dismissToast,
  } = useUndo(getDate, getBlocks, () => scheduleDisabled.value, scheduleRevision, getToastDurationMs)
  provide(ScheduleUndoKey, { pushUndo })

  provideAddToDay(scheduleRevision, pushUndo)
  const { isItemDone } = provideTaskSync(scheduleRevision, { pushUndo, isDisabled: scheduleDisabled, onTaskSynced })

  // The queue is sent from here, not from CommandBar: a collapsed sidebar
  // unmounts CommandBar. Never make this watcher `flush: "sync"`: a turn ends
  // `isProcessing` before it records a question or an error.
  watch(() => [queueReady.value && !scheduleDisabled.value, chatQueue.value.length] as const, ([ready]) => {
    if (ready) sendNextQueued(pushUndo)
  })

  // Leaving drops the queue, so ask first. The queue is held while the dialog
  // is open and emptied before the visit repeats: nothing is sent to the old
  // day, and the repeated visit passes this guard.
  // A second attempt while the dialog is open replaces the first, as in normal
  // browser navigation. The dialog is modal, so only a visit started by code can
  // do that; it would also replace a pending Logout. No code starts one today.
  const pendingLeave = ref<(() => void) | null>(null)
  const queuedCount = computed(() => chatQueue.value.length)
  /** Run `leave` now, or after the user agrees to discard queued messages. */
  function guardLeave(leave: () => void): boolean {
    if (queuedCount.value === 0) return true
    setQueueFrozen(true)
    pendingLeave.value = leave
    return false
  }
  function confirmLeave() {
    const leave = pendingLeave.value
    pendingLeave.value = null
    clearQueue()
    leave?.()
  }
  function cancelLeave() {
    pendingLeave.value = null
    setQueueFrozen(false)
  }
  // A session or time zone reset can empty the queue while the dialog is open.
  watch(queuedCount, (count) => { if (count === 0) pendingLeave.value = null })
  const removeVisitGuard = router.on("before", (event) => {
    const visit = event.detail.visit
    // Never cancel a partial reload: the writer waits for it to finish.
    if (visit.only.length > 0 || visit.except.length > 0 || visit.reset.length > 0 || visit.prefetch) return
    if (visit.preserveState === true && visit.url.href === window.location.href) return
    if (!guardLeave(() => router.visit(visit.url, visit))) return false
  })
  function onBeforeUnload(event: BeforeUnloadEvent) {
    event.preventDefault()
    // Older browsers ask only when returnValue is set too.
    event.returnValue = true
  }
  watch(() => queuedCount.value > 0, (waiting) => {
    if (waiting) window.addEventListener("beforeunload", onBeforeUnload)
    else window.removeEventListener("beforeunload", onBeforeUnload)
  })
  onUnmounted(() => {
    removeVisitGuard()
    window.removeEventListener("beforeunload", onBeforeUnload)
  })

  const attemptedAutoDraftDates = new Set<string>()
  let lastUserId = getUserId()
  watch([getDate, getTimeZone, getUserId], ([date, , userId]) => {
    if (userId !== lastUserId) {
      attemptedAutoDraftDates.clear()
      lastUserId = userId
    }
    setChatActiveDate(date)
    abandonInFlight()
    dismissToast()
  }, { immediate: true })

  async function runDraft() {
    return generateDraft(getDate(), pushUndo)
  }
  function handleRegenerateClick() {
    void runDraft()
  }
  function maybeGenerateDraft() {
    const date = getDate()
    if (!getAutoDraftPending() || canonicalBlocks.value.length !== 0 || attemptedAutoDraftDates.has(date)) return
    attemptedAutoDraftDates.add(date)
    void runDraft()
  }
  watch(() => [getDate(), getUserId(), getAutoDraftPending(), canonicalBlocks.value.length] as const,
    maybeGenerateDraft, { immediate: true })

  function resetSession() {
    scheduleRevision.reset("session")
  }

  return {
    scheduleRevision, canonicalBlocks, canonicalSchedule, getBlocks,
    reorderBlocks, isGeneratingDraft, lastDraftError, scheduleDisabled,
    canUndo, currentToast, pushUndo, performUndo, snapshotBlocks, dismissToast,
    handleRegenerateClick, resetSession, isItemDone,
    queuedCount, leaveBlocked: computed(() => pendingLeave.value !== null),
    guardLeave, confirmLeave, cancelLeave,
  }
}
