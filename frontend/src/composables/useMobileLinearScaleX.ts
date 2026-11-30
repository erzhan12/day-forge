import { onMounted, onUnmounted, watch, type Ref } from "vue"
import type { TimeBlock } from "../types"
import { timeToMinutes } from "../utils/scheduleTime"
import { usePrefersReducedMotion } from "./usePrefersReducedMotion"

function readScale(el: HTMLElement): number {
  const m = getComputedStyle(el).transform
  if (m === "none") return 0
  const parts = m.match(/matrix\(([^)]+)\)/)
  if (!parts) return 0
  const values = parts[1].split(",").map((v) => Number.parseFloat(v.trim()))
  return Number.isFinite(values[0]) ? values[0] : 0
}

/** Linear `scaleX` progress until the block ends (SPEC 11.5, feature 0118). */
export function useMobileLinearScaleX(
  block: Ref<TimeBlock | null>,
  nowMinutes: Ref<number | null>,
  targets: Ref<(HTMLElement | null)[]>,
) {
  const reduced = usePrefersReducedMotion()
  const animations = new Map<HTMLElement, Animation>()

  function resumeScale(frac: number, measured: number, spanMinutes: number): number {
    const tolerance = 1 / spanMinutes + 1e-6
    if (Math.abs(measured - frac) <= tolerance) return Math.max(frac, measured)
    return frac
  }

  function cancelAll(): void {
    for (const [el, anim] of animations) {
      anim.cancel()
      el.style.transform = ""
    }
    animations.clear()
  }

  function snapInstant(frac: number): void {
    cancelAll()
    for (const el of targets.value) {
      if (!el) continue
      el.style.transform = `scaleX(${frac})`
    }
  }

  function animateToEnd(from: number, remainingMs: number): void {
    cancelAll()
    const duration = Math.max(1, remainingMs)
    for (const el of targets.value) {
      if (!el) continue
      const start = Math.min(1, Math.max(0, from))
      el.style.transform = `scaleX(${start})`
      if (typeof el.animate !== "function") {
        el.style.transform = `scaleX(${start})`
        continue
      }
      const anim = el.animate(
        [{ transform: `scaleX(${start})` }, { transform: "scaleX(1)" }],
        { duration, easing: "linear", fill: "forwards" },
      )
      animations.set(el, anim)
    }
  }

  function sync(instant = false): void {
    const b = block.value
    const now = nowMinutes.value
    if (!b || now === null) {
      cancelAll()
      return
    }

    const start = timeToMinutes(b.start_time)
    const end = timeToMinutes(b.end_time)
    if (now < start || now >= end) {
      cancelAll()
      return
    }

    const span = end - start
    const frac = (now - start) / span
    const remainingMs = (end - now) * 60_000

    if (reduced.value) {
      snapInstant(frac)
      return
    }

    const first = targets.value.find(Boolean)
    const current =
      instant || !first ? frac : resumeScale(frac, readScale(first!), span)

    if (instant) {
      snapInstant(frac)
      return
    }

    animateToEnd(current, remainingMs)
  }

  watch([block, nowMinutes, reduced], () => sync(false), { flush: "post", immediate: true, deep: true })
  watch(
    () => [block.value?.start_time, block.value?.end_time] as const,
    () => sync(true),
    { flush: "post" },
  )
  watch(
    targets,
    () => {
      sync(true)
      sync(false)
    },
    { flush: "post" },
  )

  function onVisibility(): void {
    if (document.visibilityState !== "visible") return
    sync(true)
    sync(false)
  }

  onMounted(() => {
    document.addEventListener("visibilitychange", onVisibility)
  })

  onUnmounted(() => {
    document.removeEventListener("visibilitychange", onVisibility)
    cancelAll()
  })

  return { syncInstant: () => sync(true) }
}