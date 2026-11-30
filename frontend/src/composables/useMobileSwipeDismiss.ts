import { onBeforeUnmount, watch, type Ref } from "vue"
import {
  MOBILE_SWIPE_SNAP_BACK_MS,
  rubberBandOffset,
  shouldDismissSwipe,
  swipeOverlayOpacity,
} from "../utils/mobileSwipeDismiss"
import {
  pushMotionSample,
  swipeReleaseVelocityPxMs,
  type PointerMotionSample,
} from "../utils/swipeVelocity"

export type MobileSwipeDismissOptions = {
  enabled: () => boolean
  getHeight: () => number
  reducedMotion: () => boolean
  /** Allow upward rubber-band (sheets). */
  rubberBandUp?: boolean
  onDismiss: () => void
  applyTransform: (translateY: number, animate: boolean) => void
  applyOverlayOpacity?: (opacity: number) => void
  isInteractiveTarget?: (target: EventTarget | null) => boolean
}

/** Vertical 1:1 swipe dismiss (toast and bottom sheets, feature 0119). */
export function useMobileSwipeDismiss(
  root: Ref<HTMLElement | null>,
  options: MobileSwipeDismissOptions,
): void {
  let pointerId: number | null = null
  let startY = 0
  let startTs = 0
  let dragging = false
  let downPx = 0
  let motionSamples: PointerMotionSample[] = []

  function snapBack(): void {
    options.applyTransform(0, !options.reducedMotion())
    options.applyOverlayOpacity?.(0.55)
  }

  function finishDismiss(): void {
    const height = Math.max(1, options.getHeight())
    const animate = !options.reducedMotion()
    options.applyTransform(height, animate)
    options.applyOverlayOpacity?.(0)
    window.setTimeout(() => options.onDismiss(), animate ? MOBILE_SWIPE_SNAP_BACK_MS : 0)
  }

  function displayY(rawDown: number, rawUp: number): number {
    if (rawDown > 0) return rawDown
    if (options.rubberBandUp && rawUp > 0) return -rubberBandOffset(rawUp)
    return 0
  }

  function onPointerDown(event: PointerEvent): void {
    if (!options.enabled() || event.button !== 0) return
    if (options.isInteractiveTarget?.(event.target)) return
    pointerId = event.pointerId
    startY = event.clientY
    startTs = event.timeStamp
    downPx = 0
    motionSamples = [{ clientY: startY, timeStamp: startTs }]
    dragging = true
    try {
      root.value?.setPointerCapture(event.pointerId)
    } catch {
      /* jsdom */
    }
    options.applyTransform(0, false)
  }

  function onPointerMove(event: PointerEvent): void {
    if (!dragging || pointerId !== event.pointerId) return
    const delta = event.clientY - startY
    downPx = Math.max(0, delta)
    const upPx = Math.max(0, -delta)
    const y = displayY(downPx, upPx)
    options.applyTransform(y, false)
    options.applyOverlayOpacity?.(swipeOverlayOpacity(downPx, options.getHeight()))
    motionSamples = pushMotionSample(motionSamples, {
      clientY: event.clientY,
      timeStamp: event.timeStamp,
    })
  }

  function onPointerEnd(event: PointerEvent): void {
    if (!dragging || pointerId !== event.pointerId) return
    try {
      root.value?.releasePointerCapture(event.pointerId)
    } catch {
      /* jsdom */
    }
    const velocity = swipeReleaseVelocityPxMs(motionSamples, {
      clientY: event.clientY,
      timeStamp: event.timeStamp,
    })
    if (shouldDismissSwipe(downPx, options.getHeight(), velocity)) {
      finishDismiss()
    } else {
      snapBack()
    }
    pointerId = null
    dragging = false
    downPx = 0
    motionSamples = []
  }

  function bind(el: HTMLElement | null): void {
    if (!el) return
    el.addEventListener("pointerdown", onPointerDown)
    el.addEventListener("pointermove", onPointerMove)
    el.addEventListener("pointerup", onPointerEnd)
    el.addEventListener("pointercancel", onPointerEnd)
  }

  function unbind(el: HTMLElement | null): void {
    if (!el) return
    el.removeEventListener("pointerdown", onPointerDown)
    el.removeEventListener("pointermove", onPointerMove)
    el.removeEventListener("pointerup", onPointerEnd)
    el.removeEventListener("pointercancel", onPointerEnd)
  }

  watch(
    root,
    (el, prev) => {
      unbind(prev ?? null)
      bind(el)
    },
    { immediate: true },
  )

  onBeforeUnmount(() => unbind(root.value))
}