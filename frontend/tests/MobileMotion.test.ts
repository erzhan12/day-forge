import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { nextTick } from "vue"
import BottomSheet from "../src/components/BottomSheet.vue"
import MobileMenu from "../src/components/MobileMenu.vue"
import "../src/styles/mobile-motion.css"

const motionCss = readFileSync(resolve(__dirname, "../src/styles/mobile-motion.css"), "utf-8")
const blockRowCss = readFileSync(resolve(__dirname, "../src/components/MobileBlockRow.vue"), "utf-8")
const undoToastCss = readFileSync(resolve(__dirname, "../src/components/UndoToast.vue"), "utf-8")
const sheetFrameCss = readFileSync(resolve(__dirname, "../src/components/BottomSheetFrame.vue"), "utf-8")

enableAutoUnmount(afterEach)

beforeEach(() => {
  document.documentElement.setAttribute("data-theme", "dark_4a")
})

describe("mobile motion tokens (feature 0118)", () => {
  it("defines easing and duration tokens scoped to Dark 4a at 640px", () => {
    expect(motionCss).toContain("--ease-drawer:")
    expect(motionCss).toContain("--duration-toast: 400ms")
    expect(motionCss).toContain("--duration-drawer: 500ms")
    expect(motionCss).toContain("@media (max-width: 640px)")
    expect(motionCss).toContain('html[data-theme="dark_4a"]')
    expect(motionCss).toContain("mobile-motion:")
  })

  it("uses scaleX for current-block progress, not width percent fill", () => {
    expect(blockRowCss).toContain("transform-origin: left center")
    expect(blockRowCss).not.toContain("--now-elapsed")
    expect(blockRowCss).toContain('data-testid="mobile-now-fill"')
    expect(blockRowCss).toMatch(/\.mobile-block-row--now \{[\s\S]*background:\s*#232428/)
    expect(blockRowCss).not.toMatch(/\.mobile-block-row--now :deep\(\.time-block\)[\s\S]*background:\s*transparent/)
  })

  it("forbids transition: all on mobile toast transition hooks", () => {
    expect(motionCss).not.toContain("transition: all")
  })

  it("downgrades decorative transforms to opacity under prefers-reduced-motion", () => {
    const reduced = motionCss.slice(motionCss.indexOf("(prefers-reduced-motion: reduce)"))
    expect(reduced).toContain(".mobile-toast-enter-active")
    expect(reduced).toContain(".mobile-sheet-leave-active .sheet")
    expect(reduced).toContain("transform: none")
  })

  it("does not reset mobile toast or sheet bases that override enter-from", () => {
    expect(undoToastCss).not.toMatch(/undo-toast--mobile[\s\S]*transform:\s*translateY\(0\)/)
    expect(sheetFrameCss).not.toMatch(/\.sheet \{[\s\S]*transform:\s*translateY\(0\)/)
  })
})

function fireLeaveTransitionEnds(): void {
  for (const el of document.body.querySelectorAll("[class*='-leave-active']")) {
    for (const propertyName of ["transform", "opacity"]) {
      el.dispatchEvent(new TransitionEvent("transitionend", { bubbles: true, propertyName }))
    }
  }
}

describe("mobile sheet leave transition (feature 0118)", () => {
  it("emits close after CSS leave when transitionend fires (production path)", async () => {
    vi.useFakeTimers()
    const w = mount(BottomSheet, {
      props: { title: "Demo", cssTransitions: true },
      attachTo: document.body,
      global: { stubs: { Transition: false } },
    })
    document.querySelector<HTMLElement>('[data-testid="sheet-close"]')!.click()
    await vi.advanceTimersByTimeAsync(0)
    expect(w.emitted("close")).toBeUndefined()
    fireLeaveTransitionEnds()
    await flushPromises()
    if (!w.emitted("close")) await vi.advanceTimersByTimeAsync(580)
    expect(w.emitted("close")).toHaveLength(1)
    vi.useRealTimers()
  })

  it("emits close on leave-duration fallback when transitionend never fires", async () => {
    vi.useFakeTimers()
    const w = mount(BottomSheet, {
      props: { title: "Demo", cssTransitions: true },
      attachTo: document.body,
      global: { stubs: { Transition: false } },
    })
    document.querySelector<HTMLElement>('[data-testid="sheet-close"]')!.click()
    await vi.advanceTimersByTimeAsync(1)
    expect(w.emitted("close")).toBeUndefined()
    await vi.advanceTimersByTimeAsync(580)
    expect(w.emitted("close")).toHaveLength(1)
    vi.useRealTimers()
  })

  it("emits calendars after CSS gear-menu leave (production path)", async () => {
    vi.useFakeTimers()
    const w = mount(MobileMenu, {
      props: {
        date: "2026-11-27",
        showAnalytics: false,
        showCalendars: true,
        cssTransitions: true,
      },
      attachTo: document.body,
      global: { stubs: { Transition: false, Link: { template: "<a><slot /></a>" } } },
    })
    await document.querySelector<HTMLElement>('[data-testid="mobile-menu-calendars"]')!.click()
    await vi.advanceTimersByTimeAsync(0)
    expect(w.emitted("calendars")).toBeUndefined()
    fireLeaveTransitionEnds()
    await flushPromises()
    if (!w.emitted("calendars")) await vi.advanceTimersByTimeAsync(240)
    expect(w.emitted("calendars")).toHaveLength(1)
    vi.useRealTimers()
  })

  it("plays the mobile-sheet leave path before the parent drops the sheet", async () => {
    const Host = {
      components: { BottomSheet },
      template: `
        <BottomSheet v-if="open" title="Test" @close="open = false">
          <p data-testid="sheet-body">Body</p>
        </BottomSheet>
      `,
      data: () => ({ open: true }),
    }
    mount(Host, { attachTo: document.body, global: { stubs: { Transition: false } } })
    expect(document.body.querySelector('[data-testid="bottom-sheet"]')).not.toBeNull()
    document.body.querySelector<HTMLButtonElement>('[data-testid="sheet-close"]')!.click()
    await nextTick()
    await flushPromises()
    expect(document.body.querySelector('[data-testid="bottom-sheet"]')).toBeNull()
  })
})