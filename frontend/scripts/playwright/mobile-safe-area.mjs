// Feature 0114 close-out — safe-area insets on the phone (SPEC 11.7) at
// 390 x 844 and 375 x 667 (Dark 4a, touch, isMobile).
//
// Headless Chromium has no notch, so the insets are simulated by overriding
// the --safe-* custom properties that app.css reads from env(): top 47 px and
// bottom 34 px (iPhone 14 portrait). Seeds Fri 27 Nov 2026 with a long list and
// checks each inset is applied once:
//   - the header paints the top inset (56 px + 47 px tall, starts at y = 0);
//   - the chat dock rests at 52 px + 34 px and touches the bottom edge;
//   - scrolled to the end, the last row is the same distance above the dock
//     with the inset as without it (no second 34 px of blank space);
//   - the FAB sits 16 px above the dock either way; no horizontal scroll.
// Screenshots go to SCREENSHOT_DIR (default /workspace/now-stage4-screens).
//
// Run from frontend/:
//   node scripts/playwright/mobile-safe-area.mjs [--cleanup]
//
// Pre-reqs: Django :8006, Vite :5173, playwright user. No LLM key. LOCAL
// DEVELOPMENT ONLY: the seed step truncates the target schedule.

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
const SCREENSHOT_DIR = process.env.SCREENSHOT_DIR || "/workspace/now-stage4-screens"
const VIEWPORTS = [
  { name: "390x844", width: 390, height: 844 },
  { name: "375x667", width: 375, height: 667 },
]
const INSETS = { top: 47, bottom: 34 }
const CATEGORIES = ["work", "health", "personal", "other"]
const BLOCKS = Array.from({ length: 12 }, (_, i) => {
  const hour = String(7 + i).padStart(2, "0")
  return {
    title: `Block ${hour}`, start_time: `${hour}:00`, end_time: `${hour}:45`,
    category: CATEGORIES[i % CATEGORIES.length], is_completed: false, sort_order: i * 10,
  }
})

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
    seed("seed_schedule", {
      SEED_MODE: "schedules",
      SEED_USERNAME: USERNAME,
      SEED_SCHEDULES_JSON: JSON.stringify([{ date: DAY, status: "active", blocks: BLOCKS }]),
      SEED_MARKER: "seeded {count}",
    })
    const context = await browser.newContext({
      viewport: { width: vp.width, height: vp.height }, hasTouch: true, isMobile: true, deviceScaleFactor: 2,
    })
    const loginPage = await context.newPage()
    await login(loginPage)
    await loginPage.close()

    // Opens the day (clock fixed on another day so no autoscroll), optionally
    // with simulated insets, scrolled to the very end.
    async function measure(insets, shotName) {
      const page = await context.newPage()
      await page.clock.install({ time: new Date("2026-11-20T10:00:00Z") })
      if (insets) {
        await page.addInitScript(({ top, bottom }) => {
          document.addEventListener("DOMContentLoaded", () => {
            const style = document.createElement("style")
            style.textContent = `:root{--safe-top:${top}px;--safe-bottom:${bottom}px}`
            document.head.append(style)
          })
        }, insets)
      }
      await page.goto(`${BASE}/schedule/${DAY}/`, { waitUntil: "networkidle" })
      await page.waitForSelector('[data-testid="timeline-mobile"]', { timeout: ELEMENT_TIMEOUT_MS })
      await page.evaluate(() => window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "instant" }))
      await page.waitForTimeout(300)
      const facts = await page.evaluate(() => {
        const rect = (el) => el.getBoundingClientRect()
        const header = rect(document.querySelector('[data-testid="mobile-header"]'))
        const dock = rect(document.querySelector('[data-testid="command-bar"]'))
        const fab = rect(document.querySelector(".mobile-fab"))
        const items = [...document.querySelectorAll('[data-testid="timeline-mobile"] > li')]
        const last = rect(items[items.length - 1])
        return {
          headerTop: header.top, headerHeight: header.height,
          dockHeight: dock.height, dockBottomGap: window.innerHeight - dock.bottom,
          lastToDock: dock.top - last.bottom,
          fabAboveDock: dock.top - fab.bottom,
          overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        }
      })
      await page.screenshot({ path: `${SCREENSHOT_DIR}/${vp.name}-${shotName}.png` })
      await page.close()
      return facts
    }

    const where = (message) => `${vp.name}: ${message}`
    const plain = await measure(null, "1-no-inset-end")
    const notch = await measure(INSETS, "2-notch-inset-end")
    console.log(`  ${vp.name} plain ${JSON.stringify(plain)}\n  ${vp.name} notch ${JSON.stringify(notch)}`)
    check(plain.headerHeight === 56 && notch.headerHeight === 56 + INSETS.top, where(`header ${plain.headerHeight}/${notch.headerHeight}px, want 56/${56 + INSETS.top}`))
    check(notch.headerTop === 0, where(`header starts ${notch.headerTop}px from the top, want 0`))
    check(plain.dockHeight === 52 && notch.dockHeight === 52 + INSETS.bottom, where(`dock ${plain.dockHeight}/${notch.dockHeight}px, want 52/${52 + INSETS.bottom}`))
    check(notch.dockBottomGap === 0, where(`dock ${notch.dockBottomGap}px above the bottom edge, want 0`))
    check(Math.abs(notch.lastToDock - plain.lastToDock) <= 1, where(`last row ${notch.lastToDock}px above the dock with the inset, ${plain.lastToDock}px without: the bottom inset is counted twice`))
    check(plain.fabAboveDock === 16 && notch.fabAboveDock === 16, where(`FAB ${plain.fabAboveDock}/${notch.fabAboveDock}px above the dock, want 16`))
    check(plain.overflow <= 0 && notch.overflow <= 0, where("page scrolls sideways"))
    await context.close()
  }
} finally {
  restoreTheme(previousTheme)
  cleanupSchedules([DAY])
  await browser?.close()
}

if (failures.length > 0) {
  console.error(`\n❌ ${failures.length} failure(s):`)
  for (const message of failures) console.error(`  - ${message}`)
  process.exit(1)
}
console.log("\n✅ mobile-safe-area: insets applied once at 390x844 and 375x667")
