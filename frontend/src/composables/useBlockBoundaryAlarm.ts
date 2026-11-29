import { onUnmounted, watch, type Ref } from "vue"
import type { TimeBlock } from "../types"
import { msUntilMinutesBoundary, nextBoundaryMinute } from "../utils/boundaryTiming"

const MAX_ALARM_DELAY_MS = 24 * 60 * 60_000

export function useBlockBoundaryAlarm(options: {
  timeZone: Ref<string>
  nowMinutes: Ref<number | null>
  nowDate: Ref<string | null>
  getBlocks: () => TimeBlock[]
  onAlarm: () => void
}): { reschedule: () => void } {
  let timer: ReturnType<typeof setTimeout> | null = null

  function clearTimer(): void {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
  }

  function reschedule(): void {
    clearTimer()
    const now = options.nowMinutes.value
    const date = options.nowDate.value
    if (now === null || date === null) return

    const next = nextBoundaryMinute(options.getBlocks(), now)
    if (next === null) return

    const delay = Math.min(
      msUntilMinutesBoundary(new Date(), options.timeZone.value, next),
      MAX_ALARM_DELAY_MS,
    )
    timer = setTimeout(() => {
      options.onAlarm()
      reschedule()
    }, delay)
  }

  watch(
    () => [options.nowMinutes.value, options.nowDate.value, options.timeZone.value],
    () => reschedule(),
    { flush: "post" },
  )
  watch(
    () => options.getBlocks().map((b) => `${b.id}:${b.start_time}:${b.end_time}`).join("|"),
    () => reschedule(),
    { flush: "post" },
  )

  onUnmounted(clearTimer)

  reschedule()

  return { reschedule }
}