import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"
import { nextTick } from "vue"
import UndoToast from "../src/components/UndoToast.vue"
import BottomSheet from "../src/components/BottomSheet.vue"
import {
  MOBILE_LIST_DRAG_LONG_PRESS_MS,
  MOBILE_SWIPE_CLOSE_RATIO,
  shouldDismissSwipe,
} from "../src/utils/mobileSwipeDismiss"
import "../src/styles/mobile-motion.css"

function ptr(
  type: string,
  target: Element,
  extra: Partial<PointerEventInit> & { timeStamp?: number } = {},
): Event {
  return new PointerEvent(type, {
    bubbles: true,
    pointerId: 1,
    pointerType: "touch",
    clientY: 0,
    ...extra,
  })
}

function mockHeight(el: HTMLElement, height: number): void {
  vi.spyOn(el, "offsetHeight", "get").mockReturnValue(height)
}

beforeEach(() => {
  if (!HTMLElement.prototype.setPointerCapture) {
    HTMLElement.prototype.setPointerCapture = () => {}
    HTMLElement.prototype.releasePointerCapture = () => {}
  }
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe("mobile swipe dismiss thresholds (feature 0119)", () => {
  it("closes when travel exceeds 40% of height", () => {
    expect(shouldDismissSwipe(41, 100, 0)).toBe(true)
    expect(shouldDismissSwipe(39, 100, 0)).toBe(false)
  })

  it("closes when release velocity exceeds 0.11 px/ms", () => {
    expect(shouldDismissSwipe(10, 100, 0.12)).toBe(true)
    expect(shouldDismissSwipe(10, 100, 0.1)).toBe(false)
  })
})

describe("UndoToast swipe dismiss (feature 0119)", () => {
  beforeEach(() => {
    document.documentElement.setAttribute("data-theme", "dark_4a")
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: (query: string) => ({
        matches: query.includes("max-width: 640px"),
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      }),
    })
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it("dismisses after a downward swipe past the threshold", async () => {
    vi.useFakeTimers()
    const w = mount(UndoToast, {
      props: { mobile: true, message: "Block deleted · Undo", durationMs: 5000 },
      attachTo: document.body,
    })
    await nextTick()
    const el = w.get('[data-testid="undo-toast"]').element as HTMLElement
    mockHeight(el, 100)
    el.dispatchEvent(ptr("pointerdown", el, { clientY: 10, timeStamp: 0 }))
    el.dispatchEvent(ptr("pointermove", el, { clientY: 55, timeStamp: 20 }))
    el.dispatchEvent(ptr("pointerup", el, { clientY: 55, timeStamp: 50 }))
    await vi.advanceTimersByTimeAsync(220)
    await flushPromises()
    expect(w.emitted("dismiss")).toHaveLength(1)
  })

  it("snaps back when the swipe is below the threshold", async () => {
    vi.useFakeTimers()
    const w = mount(UndoToast, {
      props: { mobile: true, message: "Block deleted · Undo", durationMs: 5000 },
      attachTo: document.body,
    })
    await nextTick()
    const el = w.get('[data-testid="undo-toast"]').element as HTMLElement
    mockHeight(el, 100)
    expect(el.offsetHeight).toBe(100)
    el.dispatchEvent(ptr("pointerdown", el, { clientY: 0, timeStamp: 0 }))
    el.dispatchEvent(ptr("pointermove", el, { clientY: 8, timeStamp: 200 }))
    el.dispatchEvent(ptr("pointerup", el, { clientY: 8, timeStamp: 250 }))
    await vi.advanceTimersByTimeAsync(220)
    expect(w.emitted("dismiss")).toBeUndefined()
    expect(el.style.transform).toBe("")
    expect(el.style.transition).toBe("")
  })

  it("does not attach swipe on desktop toast", async () => {
    const w = mount(UndoToast, {
      props: { mobile: false, message: "Deleted" },
      attachTo: document.body,
    })
    const el = w.get('[data-testid="undo-toast"]').element
    el.dispatchEvent(ptr("pointerdown", el, { clientY: 0 }))
    el.dispatchEvent(ptr("pointermove", el, { clientY: 80 }))
    el.dispatchEvent(ptr("pointerup", el, { clientY: 80 }))
    await flushPromises()
    expect(w.emitted("dismiss")).toBeUndefined()
  })
})

describe("BottomSheet swipe close (feature 0119)", () => {
  beforeEach(() => {
    document.documentElement.setAttribute("data-theme", "dark_4a")
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: (query: string) => ({
        matches: query.includes("max-width: 640px"),
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      }),
    })
  })

  it("dims only the scrim during a swipe, not the sheet panel", async () => {
    const w = mount(BottomSheet, {
      props: { title: "Edit", cssTransitions: true },
      attachTo: document.body,
      global: { stubs: { Transition: false } },
    })
    await nextTick()
    const sheet = document.querySelector('[data-testid="bottom-sheet"]') as HTMLElement
    const scrim = document.querySelector('[data-testid="sheet-backdrop-scrim"]') as HTMLElement
    const backdrop = document.querySelector('[data-testid="sheet-backdrop"]') as HTMLElement
    const head = sheet.querySelector(".sheet-head") as HTMLElement
    mockHeight(sheet, 200)
    head.dispatchEvent(ptr("pointerdown", head, { clientY: 50, timeStamp: 0 }))
    head.dispatchEvent(ptr("pointermove", head, { clientY: 90, timeStamp: 16 }))
    expect(backdrop.style.opacity).toBe("")
    expect(sheet.style.opacity).toBe("")
    expect(scrim.style.backgroundColor).toMatch(/rgba/)
    w.unmount()
  })

  it("clears inline scrim and sheet transform after a cancelled sheet swipe", async () => {
    vi.useFakeTimers()
    const w = mount(BottomSheet, {
      props: { title: "Edit", cssTransitions: true },
      attachTo: document.body,
      global: { stubs: { Transition: false } },
    })
    await nextTick()
    const sheet = document.querySelector('[data-testid="bottom-sheet"]') as HTMLElement
    const scrim = document.querySelector('[data-testid="sheet-backdrop-scrim"]') as HTMLElement
    const head = sheet.querySelector(".sheet-head") as HTMLElement
    mockHeight(sheet, 200)
    head.dispatchEvent(ptr("pointerdown", head, { clientY: 50, timeStamp: 0 }))
    head.dispatchEvent(ptr("pointermove", head, { clientY: 70, timeStamp: 50 }))
    head.dispatchEvent(ptr("pointerup", head, { clientY: 70, timeStamp: 80 }))
    await vi.advanceTimersByTimeAsync(220)
    expect(sheet.style.transform).toBe("")
    expect(sheet.style.transition).toBe("")
    expect(scrim.style.backgroundColor).toBe("")
    w.unmount()
    vi.useRealTimers()
  })

  it("emits close after a sheet swipe past threshold", async () => {
    vi.useFakeTimers()
    const w = mount(BottomSheet, {
      props: { title: "Edit", cssTransitions: true },
      attachTo: document.body,
      global: { stubs: { Transition: false } },
    })
    await nextTick()
    const sheet = document.querySelector('[data-testid="bottom-sheet"]') as HTMLElement
    const head = sheet.querySelector(".sheet-head") as HTMLElement
    mockHeight(sheet, 200)
    head.dispatchEvent(ptr("pointerdown", head, { clientY: 50 }))
    head.dispatchEvent(ptr("pointermove", head, { clientY: 140 }))
    head.dispatchEvent(ptr("pointerup", head, { clientY: 140, timeStamp: 40 }))
    await vi.advanceTimersByTimeAsync(220)
    await vi.advanceTimersByTimeAsync(600)
    await flushPromises()
    expect(w.emitted("close")?.length ?? 0).toBeGreaterThan(0)
    vi.useRealTimers()
  })
})

describe("UndoToast reduced motion (feature 0119)", () => {
  beforeEach(() => {
    document.documentElement.setAttribute("data-theme", "dark_4a")
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: (query: string) => ({
        matches:
          query.includes("max-width: 640px") ||
          query.includes("prefers-reduced-motion: reduce"),
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      }),
    })
  })

  it("still dismisses with 1:1 tracking and no snap transition duration", async () => {
    vi.useFakeTimers()
    const w = mount(UndoToast, {
      props: { mobile: true, message: "Moved", durationMs: 5000 },
      attachTo: document.body,
    })
    await nextTick()
    const el = w.get('[data-testid="undo-toast"]').element as HTMLElement
    mockHeight(el, 100)
    el.dispatchEvent(ptr("pointerdown", el, { clientY: 0, timeStamp: 0 }))
    el.dispatchEvent(ptr("pointermove", el, { clientY: 55, timeStamp: 10 }))
    el.dispatchEvent(ptr("pointerup", el, { clientY: 55, timeStamp: 20 }))
    await vi.advanceTimersByTimeAsync(5)
    expect(w.emitted("dismiss")).toHaveLength(1)
    vi.useRealTimers()
  })
})

describe("mobile drag long-press constant (feature 0119)", () => {
  it("uses a 400ms handle threshold per SPEC 11.5", () => {
    expect(MOBILE_LIST_DRAG_LONG_PRESS_MS).toBe(400)
    expect(MOBILE_SWIPE_CLOSE_RATIO).toBe(0.4)
  })
})