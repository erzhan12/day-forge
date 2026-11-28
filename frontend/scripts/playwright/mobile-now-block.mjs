// Feature 0114 — current block on the phone list (SPEC 11.4 mode A) at
// 390 x 844 and 375 x 667 (Dark 4a, touch, isMobile).
//
// Pins the playwright user to Dark 4a, seeds Fri 27 Nov 2026 (the agreed
// sketch day), fixes the browser clock at 16:35 and checks the Lunch Walk row
// (16:05–17:05, Health) against `mobile-now.png`:
//   - only that row is current: border #34363B, 50% category fill at 18% over
//     #232428, a 2 px bar on a #34363B track filled 50% in #059669, and
//     `30m left` at 13px/600 #E5E7EB, right-aligned between the title and ×;
//   - time and duration read #D1D5DB; other rows keep #9CA3AF;
//   - one minute later the label reads `29m left`; at 17:05 English takes over;
//   - after ticking the completed block keeps its tick and strikethrough;
//   - rows keep SPEC 11.3's 16 px side margins and sit 12 px under the header;
//   - the view of another day shows no progress; no horizontal scroll.
// Screenshots go to SCREENSHOT_DIR (default /workspace/now-stage1-screens).
//
// Run from frontend/:
//   node scripts/playwright/mobile-now-block.mjs [--cleanup]
//
// Pre-reqs: Django :8006, Vite :5173, playwright user (UTC time zone). No LLM
// key. LOCAL DEVELOPMENT ONLY: the seed step truncates the target schedule.

import { mkdirSync } from "node:fs"
import { chromium } from "@playwright/test"
import {
  ELEMENT_TIMEOUT_MS,
  USERNAME,
  BASE,
  cleanupSchedules,
  login,
  makeFailAggregator,
  pinTheme,
  preflight,
  restoreTheme,
  seed,
} from "./test-utils.mjs"

const DAY = "2026-11-27"
const OTHER_DAY = "2026-11-28"
const SCREENSHOT_DIR = process.env.SCREENSHOT_DIR || "/workspace/now-stage1-screens"
const VIEWPORTS = [
  { name: "390x844", width: 390, height: 844 },
  { name: "375x667", width: 375, height: 667 },
]
const BLOCKS = [
  ["Lunch", "13:25", "13:50", "other", true],
  ["Kick-off", "13:55", "14:20", "personal", true],
  ["Lunch Walk", "16:05", "17:05", "health", false],
  ["English", "17:05", "17:50", "work", false],
  ["My VC Course", "18:00", "19:00", "work", false],
].map(([title, start_time, end_time, category, is_completed], index) => ({
  title, start_time, end_time, category, is_completed, sort_order: index * 10,
}))

const { failures, fail } = makeFailAggregator()
const check = (condition, message) => { if (!condition) fail(message) }

await preflight()
mkdirSync(SCREENSHOT_DIR, { recursive: true })

let browser
let previousTheme
try {
  previousTheme = pinTheme("dark_4a")
  console.log(`→ Pinned Dark 4a (was ${previousTheme})`)
  browser = await chromium.launch({ headless: true })

  for (const vp of VIEWPORTS) {
    console.log(`→ ${vp.name}: seeding ${DAY}`)
    seed("seed_schedule", {
      SEED_MODE: "schedules",
      SEED_USERNAME: USERNAME,
      SEED_SCHEDULES_JSON: JSON.stringify([{ date: DAY, status: "active", blocks: BLOCKS }]),
      SEED_MARKER: "seeded {count}",
    })
    const context = await browser.newContext({
      viewport: { width: vp.width, height: vp.height },
      hasTouch: true,
      isMobile: true,
      deviceScaleFactor: 2,
    })
    const page = await context.newPage()
    const where = (message) => `${vp.name}: ${message}`
    const shot = (state) => page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-${state}.png` })
    const row = (title) => page.locator('[data-testid="mobile-block-row"]', { hasText: title })

    await login(page)
    await page.clock.install({ time: new Date(`${DAY}T16:35:00Z`) })
    await page.goto(`${BASE}/schedule/${DAY}/`, { waitUntil: "networkidle" })
    await page.waitForSelector('[data-testid="timeline-mobile"]', { timeout: ELEMENT_TIMEOUT_MS })
    await page.waitForSelector('[data-testid="mobile-now-left"]', { timeout: ELEMENT_TIMEOUT_MS })
    // Stage 3 autoscrolls the current row on open; let that finish, then go back
    // to the top so the first-row and margin checks below see the list start.
    await page.waitForTimeout(1000)
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }))
    await shot("1-now-1635")

    const facts = await page.evaluate(() => {
      const rows = [...document.querySelectorAll('[data-testid="mobile-block-row"]')]
      const walk = rows.find((r) => r.textContent.includes("Lunch Walk"))
      const style = (el) => getComputedStyle(el)
      const rect = (el) => el.getBoundingClientRect()
      const block = walk.querySelector(".time-block")
      const label = walk.querySelector('[data-testid="mobile-now-left"]')
      const bar = walk.querySelector('[data-testid="mobile-now-progress"]')
      const fill = bar.querySelector("i")
      const title = walk.querySelector(".title")
      const del = walk.querySelector(".delete-btn")
      const probe = document.createElement("div")
      probe.style.backgroundImage = "linear-gradient(90deg, color-mix(in srgb, #059669 18%, #232428) 50%, transparent 50%)"
      document.body.append(probe)
      const expectedGradient = style(probe).backgroundImage
      probe.remove()
      const english = rows.find((r) => r.textContent.includes("English"))
      return {
        currentRows: document.querySelectorAll(".mobile-block-row--now").length,
        labels: document.querySelectorAll('[data-testid="mobile-now-left"]').length,
        nowLines: document.querySelectorAll('[data-testid="mobile-now-line"], [data-testid="now-line-4a"]').length,
        rowHeight: rect(walk).height,
        borderColor: style(block).borderTopColor,
        gradient: style(block).backgroundImage,
        expectedGradient,
        barHeight: rect(bar).height,
        barBg: style(bar).backgroundColor,
        barWidth: rect(bar).width,
        fillWidth: rect(fill).width,
        fillBg: style(fill).backgroundColor,
        labelText: label.textContent,
        labelSize: style(label).fontSize,
        labelWeight: style(label).fontWeight,
        labelColor: style(label).color,
        labelRight: rect(label).right,
        labelLeft: rect(label).left,
        titleRight: rect(title).right,
        delLeft: rect(del).left,
        timeColor: style(walk.querySelector(".time-badge")).color,
        durColor: style(walk.querySelector(".duration")).color,
        otherTimeColor: style(english.querySelector(".time-badge")).color,
        doneTimeColor: style(rows[1].querySelector(".time-badge")).color,
        doneTitleDecoration: style(rows[1].querySelector(".title")).textDecorationLine,
        doneChecked: rows[1].querySelector("input.df-checkbox").checked,
        rowLeft: rect(walk).left,
        rowRight: window.innerWidth - rect(walk).right,
        firstRowTop: rect(document.querySelector('[data-testid="timeline-mobile"] li')).top
          - rect(document.querySelector('header')).bottom,
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      }
    })
    check(facts.currentRows === 1 && facts.labels === 1, where(`current rows ${facts.currentRows}, labels ${facts.labels}, want 1`))
    check(facts.nowLines === 0, where("a Now line is drawn in mode A"))
    check(facts.rowHeight === 52, where(`current row ${facts.rowHeight}px, want 52`))
    check(facts.borderColor === "rgb(52, 54, 59)", where(`border ${facts.borderColor}, want #34363B`))
    check(facts.gradient === facts.expectedGradient, where(`fill ${facts.gradient}, want 18% category over #232428 to 50%`))
    check(facts.barHeight === 2, where(`bar ${facts.barHeight}px, want 2`))
    check(facts.barBg === "rgb(52, 54, 59)", where(`bar track ${facts.barBg}, want #34363B`))
    check(Math.abs(facts.fillWidth / facts.barWidth - 0.5) < 0.01, where(`bar fill ${facts.fillWidth}/${facts.barWidth}, want 50%`))
    check(facts.fillBg === "rgb(5, 150, 105)", where(`bar fill colour ${facts.fillBg}, want #059669`))
    check(facts.labelText === "30m left", where(`label "${facts.labelText}", want 30m left`))
    check(facts.labelSize === "13px" && facts.labelWeight === "600", where(`label ${facts.labelSize}/${facts.labelWeight}, want 13px/600`))
    check(facts.labelColor === "rgb(229, 231, 235)", where(`label colour ${facts.labelColor}, want #E5E7EB`))
    check(facts.labelLeft >= facts.titleRight - 0.5, where("label overlaps the title"))
    check(facts.delLeft - facts.labelRight >= 7 && facts.delLeft - facts.labelRight <= 9,
      where(`label to × gap ${facts.delLeft - facts.labelRight}px, want 8`))
    check(facts.timeColor === "rgb(209, 213, 219)" && facts.durColor === "rgb(209, 213, 219)",
      where(`current time/duration ${facts.timeColor}/${facts.durColor}, want #D1D5DB`))
    check(facts.otherTimeColor === "rgb(156, 163, 175)", where(`other rows ${facts.otherTimeColor}, want #9CA3AF`))
    check(facts.doneChecked && facts.doneTitleDecoration.includes("line-through") && facts.doneTimeColor === "rgb(156, 163, 175)",
      where("completed row lost its tick, strikethrough or #9CA3AF"))
    check(facts.overflow <= 0, where("page scrolls sideways"))
    // SPEC 11.3: 16 px side margins and 12 px above the first row.
    check(Math.abs(facts.rowLeft - 16) <= 1 && Math.abs(facts.rowRight - 16) <= 1,
      where(`row margins ${facts.rowLeft}/${facts.rowRight}px, want 16/16`))
    check(Math.abs(facts.firstRowTop - 12) <= 1, where(`first row ${facts.firstRowTop}px under the header, want 12`))

    // One minute on, then the exact end of the block.
    await page.clock.fastForward(60_000)
    await page.waitForFunction(() => document.querySelector('[data-testid="mobile-now-left"]')?.textContent === "29m left",
      null, { timeout: ELEMENT_TIMEOUT_MS }).catch(() => fail(where("label did not tick to 29m left")))
    await page.clock.fastForward(29 * 60_000)
    await page.waitForFunction(() => document.querySelector(".mobile-block-row--now")?.textContent.includes("English"),
      null, { timeout: ELEMENT_TIMEOUT_MS }).catch(() => fail(where("English did not take over at 17:05")))
    check(((await row("English").locator('[data-testid="mobile-now-left"]').textContent()) || "") === "45m left",
      where("English at 17:05 should say 45m left"))
    await shot("2-handover-1705")

    // Another day: no progress at all.
    await page.goto(`${BASE}/schedule/${OTHER_DAY}/`, { waitUntil: "networkidle" })
    await page.waitForSelector('[data-testid="timeline-mobile"], [data-testid="empty-day"]', { timeout: ELEMENT_TIMEOUT_MS }).catch(() => {})
    check(await page.locator('[data-testid="mobile-now-left"], .mobile-block-row--now').count() === 0,
      where("progress shown on another day"))
    await context.close()
  }
} finally {
  restoreTheme(previousTheme)
  cleanupSchedules([DAY, OTHER_DAY])
  await browser?.close()
}

if (failures.length > 0) {
  console.error(`\n❌ ${failures.length} failure(s):`)
  for (const message of failures) console.error(`  - ${message}`)
  process.exit(1)
}
console.log("\n✅ mobile-now-block: current block progress OK at 390x844 and 375x667")
