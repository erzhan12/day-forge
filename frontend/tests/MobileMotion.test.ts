import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { describe, expect, it } from "vitest"

const motionCss = readFileSync(resolve(__dirname, "../src/styles/mobile-motion.css"), "utf-8")
const blockRowCss = readFileSync(resolve(__dirname, "../src/components/MobileBlockRow.vue"), "utf-8")

describe("mobile motion tokens (feature 0118)", () => {
  it("defines easing and duration tokens scoped to Dark 4a at 640px", () => {
    expect(motionCss).toContain("--ease-drawer:")
    expect(motionCss).toContain("--duration-toast: 400ms")
    expect(motionCss).toContain("--duration-drawer: 500ms")
    expect(motionCss).toContain("@media (max-width: 640px)")
    expect(motionCss).toContain('html[data-theme="dark_4a"]')
  })

  it("uses scaleX for current-block progress, not width percent fill", () => {
    expect(blockRowCss).toContain("transform-origin: left center")
    expect(blockRowCss).not.toContain("--now-elapsed")
    expect(blockRowCss).toContain('data-testid="mobile-now-fill"')
  })

  it("forbids transition: all on mobile toast transition hooks", () => {
    expect(motionCss).not.toContain("transition: all")
  })
})