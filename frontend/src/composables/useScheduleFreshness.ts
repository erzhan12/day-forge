// Partial schedule reload while the page is visible or on resume, so long-lived
// tabs and PWAs pick up changes from other devices without a full restart.

import { onBeforeUnmount, watch, type Ref } from "vue"

export const SCHEDULE_FRESHNESS_POLL_INTERVAL_MS = 45_000
export const SCHEDULE_FRESHNESS_RESUME_THROTTLE_MS = 10_000

export interface ScheduleFreshnessOptions {
  busy: Ref<boolean>
  refresh: () => Promise<boolean>
  resumeThrottleMs?: number
  pollIntervalMs?: number
  enabled?: Ref<boolean>
  /** Repeats a failed reconcile. It keeps `busy` set, so no other refresh can run. */
  resync?: () => Promise<boolean>
}

type RefreshSource = "resume" | "poll"

export function useScheduleFreshness(options: ScheduleFreshnessOptions): void {
  const resumeThrottleMs = options.resumeThrottleMs ?? SCHEDULE_FRESHNESS_RESUME_THROTTLE_MS
  const pollIntervalMs = options.pollIntervalMs ?? SCHEDULE_FRESHNESS_POLL_INTERVAL_MS
  const enabled = options.enabled

  let pollTimer: ReturnType<typeof setInterval> | null = null
  let lastResumeAt = 0
  let pendingAfterBusy = false
  let reloadInFlight: Promise<boolean> | null = null

  function isEnabled(): boolean {
    return enabled === undefined || enabled.value
  }

  function online(): boolean {
    return typeof navigator === "undefined" || navigator.onLine
  }

  async function runRefresh(): Promise<void> {
    if (reloadInFlight) {
      await reloadInFlight
      return
    }
    reloadInFlight = options.refresh().finally(() => {
      reloadInFlight = null
    })
    await reloadInFlight
  }

  async function maybeRefresh(source: RefreshSource, bypassResumeThrottle = false): Promise<void> {
    if (typeof document === "undefined" || !isEnabled()) return
    if (source === "poll" && document.hidden) return
    if (!online()) return
    if (options.busy.value) {
      pendingAfterBusy = true
      return
    }
    if (source === "resume") {
      const now = Date.now()
      if (!bypassResumeThrottle && now - lastResumeAt < resumeThrottleMs) return
      lastResumeAt = now
    }
    await runRefresh()
  }

  function pollOnce(): void {
    void maybeRefresh("poll")
  }

  function clearPollTimer(): void {
    if (pollTimer !== null) {
      clearInterval(pollTimer)
      pollTimer = null
    }
  }

  function restartPollTimer(): void {
    clearPollTimer()
    if (!isEnabled() || pollIntervalMs <= 0) return
    pollTimer = setInterval(pollOnce, pollIntervalMs)
  }

  restartPollTimer()
  if (enabled) {
    watch(enabled, () => {
      restartPollTimer()
    })
  }

  watch(options.busy, (isBusy) => {
    if (!isBusy && pendingAfterBusy) {
      pendingAfterBusy = false
      void maybeRefresh("resume", true)
    }
  })

  function onVisibilityChange(): void {
    if (document.visibilityState === "visible") void maybeRefresh("resume")
  }

  function onPageShow(): void {
    void maybeRefresh("resume")
  }

  function onOnline(): void {
    void options.resync?.()
    void maybeRefresh("resume")
  }

  function onFocus(): void {
    void maybeRefresh("resume")
  }

  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", onVisibilityChange)
  }
  if (typeof window !== "undefined") {
    window.addEventListener("pageshow", onPageShow)
    window.addEventListener("online", onOnline)
    window.addEventListener("focus", onFocus)
  }

  onBeforeUnmount(() => {
    clearPollTimer()
    if (typeof document !== "undefined") {
      document.removeEventListener("visibilitychange", onVisibilityChange)
    }
    if (typeof window !== "undefined") {
      window.removeEventListener("pageshow", onPageShow)
      window.removeEventListener("online", onOnline)
      window.removeEventListener("focus", onFocus)
    }
  })
}