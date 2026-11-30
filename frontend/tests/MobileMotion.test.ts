import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { afterEach, beforeEach, describe, expect, it } from "vitest"
import { enableAutoUnmount, flushPromises, mount } from "@vue/test-utils"
import { nextTick } from "vue"
import BottomSheet from "../src/components/BottomSheet.vue"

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

describe("mobile sheet leave transition (feature 0118)", () => {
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