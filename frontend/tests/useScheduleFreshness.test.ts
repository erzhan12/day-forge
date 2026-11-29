import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { mount, type VueWrapper } from "@vue/test-utils"
import { nextTick, ref } from "vue"
import {
  useScheduleFreshness,
  SCHEDULE_FRESHNESS_RESUME_THROTTLE_MS,
  type ScheduleFreshnessOptions,
} from "../src/composables/useScheduleFreshness"

let wrapper: VueWrapper | null = null

function mountFreshness(options: ScheduleFreshnessOptions) {
  wrapper = mount({
    setup() {
      useScheduleFreshness(options)
      return () => null
    },
  })
  return wrapper
}

describe("useScheduleFreshness", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    Object.defineProperty(document, "hidden", {
      configurable: true,
      get: () => false,
    })
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "visible",
    })
    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      get: () => true,
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it("refreshes once when the tab becomes visible again", () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({ busy, refresh, pollIntervalMs: 0 })

    document.dispatchEvent(new Event("visibilitychange"))
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it("refreshes on pageshow including bfcache restore", () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({ busy, refresh, pollIntervalMs: 0 })

    window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }))
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it("refreshes when the browser goes online", () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({ busy, refresh, pollIntervalMs: 0 })

    window.dispatchEvent(new Event("online"))
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it("refreshes on window focus under the resume throttle", () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({ busy, refresh, pollIntervalMs: 0 })

    window.dispatchEvent(new Event("focus"))
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it("collapses a burst of resume events within the throttle window", async () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({
      busy,
      refresh,
      pollIntervalMs: 0,
      resumeThrottleMs: SCHEDULE_FRESHNESS_RESUME_THROTTLE_MS,
    })

    document.dispatchEvent(new Event("visibilitychange"))
    window.dispatchEvent(new Event("focus"))
    window.dispatchEvent(new Event("online"))
    await Promise.resolve()
    expect(refresh).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(SCHEDULE_FRESHNESS_RESUME_THROTTLE_MS + 1)
    window.dispatchEvent(new Event("focus"))
    await Promise.resolve()
    expect(refresh).toHaveBeenCalledTimes(2)
  })

  it("does not refresh while busy and runs a deferred refresh when idle", async () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(true)
    mountFreshness({ busy, refresh, pollIntervalMs: 0 })

    document.dispatchEvent(new Event("visibilitychange"))
    expect(refresh).not.toHaveBeenCalled()

    busy.value = false
    await nextTick()
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it("runs deferred refresh after busy even inside the resume throttle window", async () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({
      busy,
      refresh,
      pollIntervalMs: 0,
      resumeThrottleMs: SCHEDULE_FRESHNESS_RESUME_THROTTLE_MS,
    })

    document.dispatchEvent(new Event("visibilitychange"))
    await Promise.resolve()
    expect(refresh).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(2_000)
    busy.value = true
    await nextTick()
    document.dispatchEvent(new Event("visibilitychange"))
    expect(refresh).toHaveBeenCalledTimes(1)

    busy.value = false
    await nextTick()
    await Promise.resolve()
    expect(refresh).toHaveBeenCalledTimes(2)
  })

  it("polls on the configured interval while visible", async () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({ busy, refresh, pollIntervalMs: 10_000 })

    await vi.advanceTimersByTimeAsync(10_000)
    await Promise.resolve()
    expect(refresh).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(10_000)
    await Promise.resolve()
    expect(refresh).toHaveBeenCalledTimes(2)
  })

  it("skips poll ticks while the document is hidden", () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({ busy, refresh, pollIntervalMs: 10_000 })

    Object.defineProperty(document, "hidden", {
      configurable: true,
      get: () => true,
    })
    vi.advanceTimersByTime(10_000)
    expect(refresh).not.toHaveBeenCalled()
  })

  it("skips refresh while offline", () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    mountFreshness({ busy, refresh, pollIntervalMs: 0 })

    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      get: () => false,
    })
    document.dispatchEvent(new Event("visibilitychange"))
    expect(refresh).not.toHaveBeenCalled()
  })

  it("coalesces overlapping refresh calls", async () => {
    let resolveRefresh!: () => void
    const refresh = vi.fn(
      () =>
        new Promise<boolean>((resolve) => {
          resolveRefresh = () => resolve(true)
        }),
    )
    const busy = ref(false)
    mountFreshness({ busy, refresh, pollIntervalMs: 0 })

    document.dispatchEvent(new Event("visibilitychange"))
    vi.advanceTimersByTime(SCHEDULE_FRESHNESS_RESUME_THROTTLE_MS + 1)
    window.dispatchEvent(new Event("focus"))

    expect(refresh).toHaveBeenCalledTimes(1)
    resolveRefresh()
    await Promise.resolve()
    await Promise.resolve()
  })

  it("stops timers and listeners after unmount", async () => {
    const refresh = vi.fn().mockResolvedValue(true)
    const busy = ref(false)
    const mounted = mountFreshness({ busy, refresh, pollIntervalMs: 10_000 })

    vi.advanceTimersByTime(10_000)
    expect(refresh).toHaveBeenCalledTimes(1)
    mounted.unmount()
    wrapper = null

    document.dispatchEvent(new Event("visibilitychange"))
    vi.advanceTimersByTime(30_000)
    expect(refresh).toHaveBeenCalledTimes(1)
    expect(vi.getTimerCount()).toBe(0)
  })
})