import { onUnmounted, ref, shallowRef, watch, type Ref } from "vue"
import { requestJson } from "./useHttp"
import { isPlanningReport, type PlanningReport } from "../utils/planningReport"

export interface PlanningRequest {
  /** The last day of the period. */
  date: string
  days: number
  userId?: number | null
}
export type PlanningStatus = "loading" | "ready" | "error"

/**
 * Loads the planning report for the current request (feature 0142).
 *
 * A new request aborts the previous one, so an answer for another day, period
 * or account is never shown.
 */
export function usePlanningReport(request: () => PlanningRequest): {
  status: Readonly<Ref<PlanningStatus>>
  report: Readonly<Ref<PlanningReport | null>>
  retry: () => void
} {
  const status = ref<PlanningStatus>("loading")
  const report = shallowRef<PlanningReport | null>(null)
  let controller: AbortController | null = null

  async function load() {
    controller?.abort()
    const current = controller = new AbortController()
    const { date, days, userId } = request()
    status.value = "loading"
    report.value = null
    // An explicit null identity is a lost session: nothing to load.
    if (userId === null) return
    let data: unknown
    try {
      const result = await requestJson(
        `/api/export/planning/${date}/?days=${days}&format=json`, "GET", undefined, { signal: current.signal },
      )
      data = result.ok ? result.data : undefined
    } catch {
      // Only an abort is thrown, and its successor owns the state.
      return
    }
    if (controller !== current) return
    if (isPlanningReport(data, days)) {
      report.value = data
      status.value = "ready"
    } else {
      status.value = "error"
    }
  }

  watch([() => request().date, () => request().days, () => request().userId], load, { immediate: true })
  onUnmounted(() => { controller?.abort(); controller = null })
  return { status, report, retry: () => void load() }
}
