import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { defineComponent, nextTick, ref, type Ref } from "vue"
import { mount, type VueWrapper } from "@vue/test-utils"
import type { TimeBlock } from "../src/types"
import { useMobileLinearScaleX } from "../src/composables/useMobileLinearScaleX"

vi.mock("../src/composables/usePrefersReducedMotion", () => ({
  usePrefersReducedMotion: () => ref(false),
}))

function block(start: string, end: string): TimeBlock {
  return {
    id: 1,
    title: "Focus",
    start_time: start,
    end_time: end,
    category: "work",
    is_completed: false,
    sort_order: 0,
  }
}

let blockRef: Ref<TimeBlock | null>
let nowRef: Ref<number | null>
let targetsRef: Ref<(HTMLElement | null)[]>
let fillEl: HTMLElement

function mountHarness(initial: TimeBlock, nowMinutes: number): VueWrapper {
  fillEl = document.createElement("div")
  fillEl.style.transform = "scaleX(0.9)"
  blockRef = ref(initial)
  nowRef = ref(nowMinutes)
  targetsRef = ref([fillEl])

  const Harness = defineComponent({
    setup() {
      useMobileLinearScaleX(blockRef, nowRef, targetsRef)
      return () => null
    },
  })
  return mount(Harness)
}

describe("useMobileLinearScaleX (feature 0118)", () => {
  const wrappers: VueWrapper[] = []

  beforeEach(() => {
    vi.stubGlobal("getComputedStyle", (el: HTMLElement) => {
      const transform = el.style.transform || "none"
      return { transform } as CSSStyleDeclaration
    })
  })

  afterEach(() => {
    wrappers.splice(0).forEach((w) => w.unmount())
    vi.unstubAllGlobals()
  })

  it("re-snaps to a lower frac when timing edits leave the painted scale ahead", async () => {
    const w = mountHarness(block("10:00", "11:00"), 10 * 60 + 45)
    wrappers.push(w)
    fillEl.style.transform = "scaleX(0.9)"
    blockRef.value = block("10:00", "12:00")
    await nextTick()
    expect(fillEl.style.transform).toContain("scaleX(0.375)")
  })
})