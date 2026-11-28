// Feature 0114 — autoscroll to now and the Now ↑/↓ button on the phone list
// (SPEC 11.4) at 390 x 844 and 375 x 667 (Dark 4a, touch, isMobile).
//
// Pins the playwright user to Dark 4a, seeds a long Fri 27 Nov 2026 (16 blocks
// 07:00–22:45, hourly, with 15 minute gaps, so the page scrolls) and fixes
// the browser clock at 15:20 (inside the 15:00–15:45 block):
//   - opening today scrolls the current row into the upper third of the strip
//     between the header and the chat dock, smoothly; no Now button then;
//   - at 15:50 (free row 15:45–16:00) the free row is scrolled the same way;
//   - scrolled to the top the button reads `Now ↓`, scrolled to the bottom
//     `Now ↑`; it is centred, a 32 px face 16 px above the dock with a 44 px
//     tap target; tapping it returns the row to the upper third and removes it;
//   - focusing the chat field hides it; the minute tick never scrolls;
//   - `prefers-reduced-motion: reduce` scrolls with behavior "instant";
//   - another day neither scrolls nor shows the button.
// Screenshots go to SCREENSHOT_DIR (default /workspace/now-stage3-screens).
//
// Run from frontend/:
//   node scripts/playwright/mobile-now-scroll.mjs [--cleanup]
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
const SCREENSHOT_DIR = process.env.SCREENSHOT_DIR || "/workspace/now-stage3-screens"
const VIEWPORTS = [
  { name: "390x844", width: 390, height: 844 },
  { name: "375x667", width: 375, height: 667 },
]
const CATEGORIES = ["work", "health", "personal", "other"]
const BLOCKS = Array.from({ length: 16 }, (_, i) => {
  const hour = String(7 + i).padStart(2, "0")
  return {
    title: `Block ${hour}`,
    start_time: `${hour}:00`,
    end_time: `${hour}:45`,
    category: CATEGORIES[i % CATEGORIES.length],
    is_completed: i < 8,
    sort_order: i * 10,
  }
})

const { failures, fail } = makeFailAggregator()
const check = (condition, message) => { if (!condition) fail(message) }

await preflight()
mkdirSync(SCREENSHOT_DIR, { recursive: true })

// Records every window.scrollTo call (options and the page's scrollY after).
const RECORD_SCROLLS = () => {
  window.__scrolls = []
  const original = window.scrollTo.bind(window)
  window.scrollTo = (...args) => { window.__scrolls.push(args[0]?.behavior ?? "auto"); original(...args) }
}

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
    const where = (message) => `${vp.name}: ${message}`
    const newContext = (extra = {}) => browser.newContext({
      viewport: { width: vp.width, height: vp.height },
      hasTouch: true,
      isMobile: true,
      deviceScaleFactor: 2,
      ...extra,
    })
    const context = await newContext()
    const loginPage = await context.newPage()
    await login(loginPage)
    await loginPage.close()

    async function openAt(ctx, time, day = DAY) {
      const page = await ctx.newPage()
      await page.addInitScript(RECORD_SCROLLS)
      await page.clock.install({ time: new Date(`${DAY}T${time}:00Z`) })
      await page.goto(`${BASE}/schedule/${day}/`, { waitUntil: "networkidle" })
      await page.waitForSelector('[data-testid="mobile-header"]', { timeout: ELEMENT_TIMEOUT_MS })
      if (day === DAY) await page.waitForSelector('[data-testid="timeline-mobile"]', { timeout: ELEMENT_TIMEOUT_MS })
      return page
    }
    // Smooth scrolling needs time: wait until scrollY holds still.
    const settled = (page) => page.evaluate(() => new Promise((resolve) => {
      let last = -1
      let still = 0
      const tick = () => {
        still = window.scrollY === last ? still + 1 : 0
        last = window.scrollY
        if (still >= 8) resolve(window.scrollY)
        else requestAnimationFrame(tick)
      }
      requestAnimationFrame(tick)
    }))
    const geometry = (page) => page.evaluate(() => {
      const rect = (el) => el?.getBoundingClientRect()
      const header = rect(document.querySelector('[data-testid="mobile-header"]'))
      const dock = rect(document.querySelector('[data-testid="command-bar"]'))
      const current = rect(document.querySelector("[data-now-current]"))
      const button = document.querySelector('[data-testid="mobile-now-button"]')
      const face = button?.querySelector(".now-button-face")
      const areaTop = header.bottom
      const areaBottom = dock.top
      return {
        areaTop, areaBottom, dockTop: dock.top,
        marked: document.querySelectorAll("[data-now-current]").length,
        current: current ? { top: current.top, bottom: current.bottom } : null,
        thirdBottom: areaTop + (areaBottom - areaTop) / 3,
        scrollY: window.scrollY,
        maxScroll: document.documentElement.scrollHeight - window.innerHeight,
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        scrolls: window.__scrolls,
        button: button ? {
          text: face.textContent.trim(),
          label: button.getAttribute("aria-label"),
          display: getComputedStyle(button).display,
          box: rect(button), face: rect(face), viewport: window.innerWidth,
        } : null,
      }
    })
    const inUpperThird = (g) => g.current && g.current.top >= g.areaTop - 1 && g.current.bottom <= g.thirdBottom + 1

    // 1. Open today at 15:20: the current block lands in the upper third, smoothly.
    let page = await openAt(context, "15:20")
    await page.waitForFunction(() => window.__scrolls.length > 0, null, { timeout: ELEMENT_TIMEOUT_MS })
      .catch(() => fail(where("no autoscroll on open")))
    await settled(page)
    let g = await geometry(page)
    await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-1-autoscroll-block-1520.png` })
    check(g.marked === 1, where(`${g.marked} elements marked current, want 1`))
    check(g.scrollY > 0, where("page did not scroll on open"))
    check(inUpperThird(g), where(`block at ${JSON.stringify(g.current)}, upper third ends ${g.thirdBottom}`))
    check(g.scrolls.length === 1 && g.scrolls[0] === "smooth", where(`scrollTo calls ${JSON.stringify(g.scrolls)}, want one smooth`))
    check(g.button === null, where("Now button shows with the row in view"))
    check(g.overflow <= 0, where("page scrolls sideways"))

    // The minute tick never scrolls.
    const before = g.scrollY
    await page.clock.fastForward(60_000)
    await page.waitForTimeout(300)
    g = await geometry(page)
    check(g.scrolls.length === 1 && g.scrollY === before, where(`minute tick scrolled: ${JSON.stringify(g.scrolls)} ${before}→${g.scrollY}`))

    // 2. Scrolled to the top: Now ↓, then a tap returns.
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }))
    await page.waitForSelector('[data-testid="mobile-now-button"]', { timeout: ELEMENT_TIMEOUT_MS })
      .catch(() => fail(where("no Now button at the top")))
    g = await geometry(page)
    await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-2-now-down-top.png` })
    const b = g.button
    check(b?.text === "Now ↓" && b?.label === "Scroll to now, below", where(`button "${b?.text}" / "${b?.label}"`))
    if (b) {
      check(Math.abs(b.box.left + b.box.width / 2 - b.viewport / 2) <= 1, where("button not centred"))
      check(b.box.height >= 44 && b.box.width >= 44, where(`tap target ${b.box.width}x${b.box.height}, want ≥44`))
      check(b.face.height === 32, where(`face ${b.face.height}px, want 32`))
      check(Math.abs(g.dockTop - b.face.bottom - 16) <= 1, where(`face ${g.dockTop - b.face.bottom}px above the dock, want 16`))
    }
    await page.tap('[data-testid="mobile-now-button"]')
    await settled(page)
    g = await geometry(page)
    await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-3-after-tap.png` })
    check(inUpperThird(g), where(`after tap block at ${JSON.stringify(g.current)}, upper third ends ${g.thirdBottom}`))
    check(g.button === null, where("Now button stays after the row is back"))

    // 3. Scrolled to the bottom: Now ↑.
    await page.evaluate(() => window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" }))
    await page.waitForSelector('[data-testid="mobile-now-button"]', { timeout: ELEMENT_TIMEOUT_MS })
      .catch(() => fail(where("no Now button at the bottom")))
    g = await geometry(page)
    await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-4-now-up-bottom.png` })
    check(g.button?.text === "Now ↑" && g.button?.label === "Scroll to now, above", where(`button "${g.button?.text}" / "${g.button?.label}"`))

    // 4. The chat field hides the button.
    await page.tap(".command-input")
    await page.waitForTimeout(300)
    g = await geometry(page)
    await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-5-chat-focused-hidden.png` })
    check(g.button === null || g.button.display === "none", where(`button visible with the chat focused (${g.button?.display})`))
    await page.close()

    // 5. A free row is scrolled to like a block (15:50).
    page = await openAt(context, "15:50")
    await page.waitForFunction(() => window.__scrolls.length > 0, null, { timeout: ELEMENT_TIMEOUT_MS })
      .catch(() => fail(where("no autoscroll at 15:50")))
    await settled(page)
    g = await geometry(page)
    const freeRow = await page.evaluate(() => document.querySelector("[data-now-current]").classList.contains("mobile-gap-row") ||
      !!document.querySelector("[data-now-current] .mobile-gap-row--now"))
    await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-6-autoscroll-free-row-1550.png` })
    check(freeRow, where("current element at 15:50 is not the free row"))
    check(inUpperThird(g), where(`free row at ${JSON.stringify(g.current)}, upper third ends ${g.thirdBottom}`))
    await page.close()

    // 6. Another day: no scroll and no button.
    page = await openAt(context, "15:20", OTHER_DAY)
    await page.waitForTimeout(500)
    g = await geometry(page).catch(() => null)
    check(g && g.marked === 0 && g.scrollY === 0 && g.button === null && (g.scrolls ?? []).length === 0,
      where(`other day: ${JSON.stringify(g && { marked: g.marked, y: g.scrollY, button: g.button, scrolls: g.scrolls })}`))
    await page.close()
    await context.close()

    // 7. Reduced motion: the scroll is instant.
    const calm = await newContext({ reducedMotion: "reduce" })
    const calmLogin = await calm.newPage()
    await login(calmLogin)
    await calmLogin.close()
    page = await openAt(calm, "15:20")
    await page.waitForFunction(() => window.__scrolls.length > 0, null, { timeout: ELEMENT_TIMEOUT_MS })
      .catch(() => fail(where("no autoscroll under reduced motion")))
    await settled(page)
    g = await geometry(page)
    check(g.scrolls.length === 1 && g.scrolls[0] === "instant", where(`reduced motion scrollTo ${JSON.stringify(g.scrolls)}, want one instant`))
    check(inUpperThird(g), where("reduced motion: block not in the upper third"))
    await page.close()
    await calm.close()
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
console.log("\n✅ mobile-now-scroll: autoscroll and Now button OK at 390x844 and 375x667")
