import { computed, provide, watch } from "vue"
import type { Schedule, TimeBlock } from "../types"
import { useSchedule } from "./useSchedule"
import { provideScheduleRevision, refreshSchedule } from "./useScheduleRevision"
import { useScheduleFreshness, SCHEDULE_FRESHNESS_POLL_INTERVAL_MS } from "./useScheduleFreshness"
import { useUndo } from "./useUndo"
import { useChat } from "./useChat"
import { useDraft } from "./useDraft"
import { ScheduleDisabledKey, ScheduleUndoKey } from "./scheduleContext"

export interface SchedulePageControllerOptions {
  getDate: () => string
  getSchedule: () => Schedule
  getBlocks: () => TimeBlock[]
  getUserId: () => number | null | undefined
  getTimeZone: () => string
  getAutoDraftPending: () => boolean | undefined
  getMutationsDisabled?: () => boolean
  /** Toast lifetime; the phone layout uses 5 s (feature 0113). */
  getToastDurationMs?: () => number
}

/** Owns the page's canonical writer, undo history, and AI request lifecycle. */
export function useSchedulePageController(options: SchedulePageControllerOptions) {
  const {
    getDate, getSchedule, getBlocks: getInitialBlocks, getUserId,
    getTimeZone, getAutoDraftPending, getMutationsDisabled, getToastDurationMs,
  } = options
  const scheduleRevision = provideScheduleRevision(getDate, getSchedule, {
    getContextKey: getTimeZone,
    getBlocks: getInitialBlocks,
    getUserId,
  })
  useScheduleFreshness({
    busy: scheduleRevision.busy,
    refresh: () => refreshSchedule(),
    pollIntervalMs: SCHEDULE_FRESHNESS_POLL_INTERVAL_MS,
  })
  const canonicalBlocks = computed(() => scheduleRevision.blocks.value)
  const canonicalSchedule = computed(() => scheduleRevision.schedule.value)
  const getBlocks = () => canonicalBlocks.value
  const { reorderBlocks } = useSchedule(getDate, scheduleRevision)
  const { isGeneratingDraft, lastDraftError, generateDraft, abandonInFlight } = useDraft(scheduleRevision)
  const { setActiveDate: setChatActiveDate } = useChat(scheduleRevision)
  const scheduleDisabled = computed(() => scheduleRevision.busy.value || Boolean(getMutationsDisabled?.()))
  provide(ScheduleDisabledKey, scheduleDisabled)

  const {
    canUndo, currentToast, pushUndo, performUndo, snapshotBlocks, dismissToast,
  } = useUndo(getDate, getBlocks, () => scheduleDisabled.value, scheduleRevision, getToastDurationMs)
  provide(ScheduleUndoKey, { pushUndo })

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
    handleRegenerateClick, resetSession,
  }
}
