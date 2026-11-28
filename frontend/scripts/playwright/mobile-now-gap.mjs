// Feature 0114 — free row and Now line on the phone list (SPEC 11.4 modes B
// and C) at 390 x 844 and 375 x 667 (Dark 4a, touch, isMobile).
//
// Pins the playwright user to Dark 4a, seeds Fri 27 Nov 2026 (the sketch day)
// and fixes the browser clock:
//   - 15:10 (mode B, `mobile-now-gap.png`): exactly one free row reads
//     `Free now · 55m left` with 14:20–16:05, a dashed #FD7562 border, 48 px
//     height and a #9CA3AF +; other free rows keep the #6A6E75 dash; no block
//     is marked and no Now line is drawn; a minute later it reads 54m left and
//     at 16:05 Lunch Walk takes over;
//   - 05:30 (mode C): one 20 px Now line sits first with a `05:30` capsule
//     (12px/600 #17181A on #FD7562) and a 2 px #FD7562 line, 8 px from its
//     neighbours; nothing else is marked; the same at 23:30 at the end;
//   - another day shows none of it; no horizontal scroll.
// Screenshots go to SCREENSHOT_DIR (default /workspace/now-stage2-screens).
//
// Run from frontend/:
//   node scripts/playwright/mobile-now-gap.mjs [--cleanup]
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
const SCREENSHOT_DIR = process.env.SCREENSHOT_DIR || "/workspace/now-stage2-screens"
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
    const where = (message) => `${vp.name}: ${message}`
    const loginPage = await context.newPage()
    await login(loginPage)
    await loginPage.close()

    // Opens the sketch day with the browser clock at `time` (UTC).
    async function openAt(time, day = DAY) {
      const page = await context.newPage()
      await page.clock.install({ time: new Date(`${DAY}T${time}:00Z`) })
      await page.goto(`${BASE}/schedule/${day}/`, { waitUntil: "networkidle" })
      await page.waitForSelector('[data-testid="mobile-header"]', { timeout: ELEMENT_TIMEOUT_MS })
      if (day === DAY) await page.waitForSelector('[data-testid="timeline-mobile"]', { timeout: ELEMENT_TIMEOUT_MS })
      return page
    }
    const marks = (page) => page.evaluate(() => ({
      lines: document.querySelectorAll('[data-testid="mobile-now-line"]').length,
      gapsNow: document.querySelectorAll(".mobile-gap-row--now").length,
      blocksNow: document.querySelectorAll(".mobile-block-row--now").length,
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }))

    // Mode B at 15:10.
    let page = await openAt("15:10")
    await page.waitForSelector(".mobile-gap-row--now", { timeout: ELEMENT_TIMEOUT_MS })
    await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-1-free-now-1510.png` })
    const b = await page.evaluate(() => {
      const style = (el, pseudo) => getComputedStyle(el, pseudo)
      const now = document.querySelector(".mobile-gap-row--now")
      const other = [...document.querySelectorAll('[data-testid="mobile-gap-row"]')].find((g) => g !== now)
      const rect = (el) => el.getBoundingClientRect()
      return {
        text: now.querySelector(".gap-label").textContent,
        range: now.querySelector(".gap-range").textContent,
        height: rect(now).height,
        border: `${style(now).borderTopWidth} ${style(now).borderTopStyle} ${style(now).borderTopColor}`,
        otherBorder: `${style(other).borderTopWidth} ${style(other).borderTopStyle} ${style(other).borderTopColor}`,
        plus: style(now.querySelector(".gap-plus")).color,
        labelColor: style(now.querySelector(".gap-label")).color,
        plusHit: [rect(now.querySelector(".gap-plus")).width, rect(now.querySelector(".gap-plus")).height],
      }
    })
    const mb = await marks(page)
    check(b.text === "Free now · 55m left", where(`label "${b.text}", want Free now · 55m left`))
    check(b.range === "14:20–16:05", where(`range ${b.range}`))
    check(b.height === 48, where(`current free row ${b.height}px, want 48`))
    check(b.border === "1px dashed rgb(253, 117, 98)", where(`border ${b.border}, want 1px dashed #FD7562`))
    check(b.otherBorder === "1px dashed rgb(106, 110, 117)", where(`other free rows ${b.otherBorder}, want #6A6E75`))
    check(b.plus === "rgb(156, 163, 175)" && b.labelColor === "rgb(229, 231, 235)", where("+ or label colour changed"))
    check(b.plusHit[0] >= 44 && b.plusHit[1] >= 44, where(`+ target ${b.plusHit}, want ≥44`))
    check(mb.gapsNow === 1 && mb.blocksNow === 0 && mb.lines === 0, where(`mode B marks ${JSON.stringify(mb)}`))
    check(mb.overflow <= 0, where("page scrolls sideways in mode B"))
    await page.clock.fastForward(60_000)
    await page.waitForFunction(() => document.querySelector(".mobile-gap-row--now .gap-label")?.textContent === "Free now · 54m left",
      null, { timeout: ELEMENT_TIMEOUT_MS }).catch(() => fail(where("free row did not tick to 54m left")))
    await page.clock.fastForward(54 * 60_000)
    await page.waitForFunction(() => document.querySelector(".mobile-block-row--now")?.textContent.includes("Lunch Walk"),
      null, { timeout: ELEMENT_TIMEOUT_MS }).catch(() => fail(where("Lunch Walk did not take over at 16:05")))
    const handover = await marks(page)
    check(handover.gapsNow === 0 && handover.blocksNow === 1 && handover.lines === 0, where(`handover marks ${JSON.stringify(handover)}`))
    await page.close()

    // Mode C before the day starts (05:30) and after it ends (23:30).
    for (const [time, where_, shotName] of [["05:30", "first", "2-now-line-0530"], ["23:30", "last", "3-now-line-2330"]]) {
      page = await openAt(time)
      await page.waitForSelector('[data-testid="mobile-now-line"]', { timeout: ELEMENT_TIMEOUT_MS })
      if (where_ === "last") await page.evaluate(() => document.querySelector('[data-testid="mobile-now-line"]').scrollIntoView({ block: "center" }))
      await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-${shotName}.png` })
      const c = await page.evaluate(() => {
        const line = document.querySelector('[data-testid="mobile-now-line"]')
        const li = line.closest("li")
        const items = [...document.querySelectorAll('[data-testid="timeline-mobile"] > li')]
        const capsule = line.querySelector('[data-testid="mobile-now-capsule"]')
        const rect = (el) => el.getBoundingClientRect()
        const before = getComputedStyle(line, "::before")
        const index = items.indexOf(li)
        const prev = items[index - 1]
        const next = items[index + 1]
        return {
          index, count: items.length,
          height: rect(line).height,
          lineHeight: before.height, lineColor: before.backgroundColor,
          lineWidth: rect(line).width, listWidth: rect(li.parentElement).width - 32,
          capsule: capsule.textContent, capsuleHeight: rect(capsule).height,
          capsuleSize: getComputedStyle(capsule).fontSize, capsuleWeight: getComputedStyle(capsule).fontWeight,
          capsuleColor: getComputedStyle(capsule).color, capsuleBg: getComputedStyle(capsule).backgroundColor,
          capsuleLeft: rect(capsule).left - rect(line).left,
          gapBefore: prev ? rect(li).top - rect(prev).bottom : null,
          gapAfter: next ? rect(next).top - rect(li).bottom : null,
        }
      })
      const mc = await marks(page)
      check(where_ === "first" ? c.index === 0 : c.index === c.count - 1, where(`${time}: line at ${c.index}/${c.count}, want ${where_}`))
      check(c.capsule === time, where(`${time}: capsule "${c.capsule}"`))
      check(c.height === 20 && c.capsuleHeight === 20, where(`${time}: line row ${c.height}px, capsule ${c.capsuleHeight}px, want 20`))
      check(c.lineHeight === "2px" && c.lineColor === "rgb(253, 117, 98)", where(`${time}: line ${c.lineHeight} ${c.lineColor}`))
      check(Math.abs(c.lineWidth - c.listWidth) <= 1, where(`${time}: line ${c.lineWidth}px, list ${c.listWidth}px`))
      check(c.capsuleSize === "12px" && c.capsuleWeight === "600", where(`${time}: capsule ${c.capsuleSize}/${c.capsuleWeight}`))
      check(c.capsuleColor === "rgb(23, 24, 26)" && c.capsuleBg === "rgb(253, 117, 98)", where(`${time}: capsule colours ${c.capsuleColor} on ${c.capsuleBg}`))
      check(c.capsuleLeft <= 1, where(`${time}: capsule ${c.capsuleLeft}px from the left edge`))
      check([c.gapBefore, c.gapAfter].filter((g) => g !== null).every((g) => Math.abs(g - 8) <= 1), where(`${time}: gaps ${c.gapBefore}/${c.gapAfter}, want 8`))
      check(mc.lines === 1 && mc.gapsNow === 0 && mc.blocksNow === 0, where(`${time}: mode C marks ${JSON.stringify(mc)}`))
      check(mc.overflow <= 0, where(`${time}: page scrolls sideways`))
      await page.close()
    }

    // Another day shows no indicator at all.
    page = await openAt("15:10", OTHER_DAY)
    const off = await marks(page)
    check(off.lines + off.gapsNow + off.blocksNow === 0, where(`indicator on another day ${JSON.stringify(off)}`))
    await page.close()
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
console.log("\n✅ mobile-now-gap: free row and Now line OK at 390x844 and 375x667")
