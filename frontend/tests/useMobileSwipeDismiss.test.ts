import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ref } from "vue"
import { useMobileSwipeDismiss } from "../src/composables/useMobileSwipeDismiss"

function ptr(
  type: string,
  target: Element,
  extra: Partial<PointerEventInit> = {},
): PointerEvent {
  return new PointerEvent(type, {
    bubbles: true,
    pointerId: 1,
    pointerType: "touch",
    ...extra,
  })
}

describe("useMobileSwipeDismiss (feature 0119)", () => {
  beforeEach(() => {
    if (!HTMLElement.prototype.setPointerCapture) {
      HTMLElement.prototype.setPointerCapture = () => {}
      HTMLElement.prototype.releasePointerCapture = () => {}
    }
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it("snapbacks without calling onDismiss when travel and velocity are low", () => {
    vi.useFakeTimers()
    const el = document.createElement("div")
    document.body.appendChild(el)
    vi.spyOn(el, "offsetHeight", "get").mockReturnValue(100)
    const root = ref(el)
    const onDismiss = vi.fn()
    useMobileSwipeDismiss(root, {
      enabled: () => true,
      getHeight: () => el.offsetHeight,
      reducedMotion: () => false,
      onDismiss,
      applyTransform: () => {},
    })
    el.dispatchEvent(ptr("pointerdown", el, { clientY: 0, timeStamp: 0 }))
    el.dispatchEvent(ptr("pointermove", el, { clientY: 8, timeStamp: 200 }))
    el.dispatchEvent(ptr("pointerup", el, { clientY: 8, timeStamp: 250 }))
    vi.advanceTimersByTime(220)
    expect(onDismiss).not.toHaveBeenCalled()
    vi.useRealTimers()
    el.remove()
  })
})