// Cross-tab schedule freshness smoke (issue #345).
//
// Opens the schedule with no blocks, adds a block via the Django seeder
// (simulating another device), then simulates the tab becoming visible again
// so the page should partial-reload and show the new block without navigation.
//
// Optional poll path: PLAYWRIGHT_SCHEDULE_POLL_WAIT_MS sets how long to wait
// for a visible-tab poll (production interval is 45 s; default wait 48 s).
// Not part of `make e2e` — run manually when the dev stack is up.
//
// Run from frontend/:
//   node scripts/playwright/schedule-cross-device-freshness.mjs
//   node scripts/playwright/schedule-cross-device-freshness.mjs --cleanup

import { chromium } from "@playwright/test"
import {
  BASE,
  ELEMENT_TIMEOUT_MS,
  WAIT_FOR_INERTIA_SETTLE_MS,
  cleanupSchedules,
  djangoToday,
  login,
  preflight,
  preflightUser,
  seed,
} from "./test-utils.mjs"

const BLOCK_TITLE = "[DayForge E2E] cross-device freshness"
const POLL_WAIT_MS = Number(process.env.PLAYWRIGHT_SCHEDULE_POLL_WAIT_MS ?? "0") || 0

await preflight()
preflightUser()
// Server-local date of the playwright user, so the script never goes stale.
const SCHEDULE_DATE = djangoToday()

let browser
try {
  seed("seed_schedule", {
    SEED_MODE: "schedules",
    SEED_USERNAME: "playwright",
    SEED_SCHEDULES_JSON: JSON.stringify([
      { date: SCHEDULE_DATE, status: "active", blocks: [] },
    ]),
    SEED_MARKER: "seeded schedule",
  })

  browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
  })
  const page = await context.newPage()

  const reloadUrls = []
  page.on("request", (req) => {
    const url = req.url()
    if (req.method() === "GET" && url.includes(`/schedule/${SCHEDULE_DATE}`)) {
      reloadUrls.push(url)
    }
  })

  await login(page)
  await page.goto(`${BASE}/schedule/${SCHEDULE_DATE}/`, {
    waitUntil: "networkidle",
  })
  await page.waitForSelector(".schedule-page, .timeline, .mobile-list", {
    timeout: ELEMENT_TIMEOUT_MS,
  })

  const beforeCount = await page.locator(".title", { hasText: BLOCK_TITLE }).count()
  if (beforeCount !== 0) {
    throw new Error(`Expected no seeded title before cross-device add, got ${beforeCount}`)
  }

  seed("seed_schedule", {
    SEED_MODE: "schedules",
    SEED_USERNAME: "playwright",
    SEED_SCHEDULES_JSON: JSON.stringify([
      {
        date: SCHEDULE_DATE,
        status: "active",
        blocks: [
          {
            title: BLOCK_TITLE,
            start_time: "10:00",
            end_time: "11:00",
            category: "work",
          },
        ],
      },
    ]),
    SEED_MARKER: "seeded schedule",
  })

  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      get: () => true,
    })
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "hidden",
    })
    document.dispatchEvent(new Event("visibilitychange"))
    Object.defineProperty(document, "hidden", {
      configurable: true,
      get: () => false,
    })
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "visible",
    })
    document.dispatchEvent(new Event("visibilitychange"))
  })

  await page.waitForSelector(`.title >> text="${BLOCK_TITLE}"`, {
    timeout: ELEMENT_TIMEOUT_MS + WAIT_FOR_INERTIA_SETTLE_MS,
  })

  if (reloadUrls.length < 1) {
    throw new Error("Expected at least one schedule GET after visibility resume")
  }

  if (POLL_WAIT_MS > 0) {
    seed("seed_schedule", {
      SEED_MODE: "schedules",
      SEED_USERNAME: "playwright",
      SEED_SCHEDULES_JSON: JSON.stringify([
        {
          date: SCHEDULE_DATE,
          status: "active",
          blocks: [
            {
              title: BLOCK_TITLE,
              start_time: "10:00",
              end_time: "11:00",
              category: "work",
            },
            {
              title: `${BLOCK_TITLE} poll`,
              start_time: "11:00",
              end_time: "12:00",
              category: "work",
            },
          ],
        },
      ]),
      SEED_MARKER: "seeded schedule",
    })
    const pollTitle = `${BLOCK_TITLE} poll`
    await page.waitForTimeout(POLL_WAIT_MS)
    await page.waitForSelector(`.title >> text="${pollTitle}"`, {
      timeout: ELEMENT_TIMEOUT_MS + WAIT_FOR_INERTIA_SETTLE_MS,
    })
  }

  console.log("✅ schedule-cross-device-freshness passed")
} finally {
  cleanupSchedules([SCHEDULE_DATE])
  if (browser) await browser.close()
}