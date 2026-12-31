// Feature 0126 — AI command bar message queue in a real browser.
//
// No LLM calls: /chat/ is answered through page.route(). Replies never change
// the schedule, so they keep the captured revision and need no database write.
//
//   1. Messages typed during a turn queue up; the field keeps focus.
//   2. A question pauses the queue. Text started before it is queued, and the
//      next text is the answer. The queue then continues in order.
//   3. An error pauses the queue; Retry resends without a second user bubble.
//   4. A date change and Clear ask before they discard the queue.
//   5. The phone panel shows a count at rest and the list while focused.
//
// Run from frontend/: node scripts/playwright/ai-chat-queue.mjs
// Pre-reqs: Django :8006, Vite :5173, playwright user.
// ⚠️  LOCAL DEVELOPMENT ONLY. The seed step truncates the target schedules.
// SCREENSHOT_DIR=<path> saves screenshots of the main states.

import { chromium, expect } from "@playwright/test"
import {
  BASE, USERNAME, WAIT_FOR_LATE_RESPONSE_SETTLE_MS, cleanupSchedules, login,
  pinTheme, preflight, restoreTheme, seed,
} from "./test-utils.mjs"

const DAY = "2026-10-12"
const NEXT_DAY = "2026-10-13"
const CHAT = /\/api\/ai\/schedules\/[^/]+\/chat\/$/
const shots = process.env.SCREENSHOT_DIR

await preflight()
seed("seed_schedule", {
  SEED_MODE: "schedules",
  SEED_USERNAME: USERNAME,
  SEED_SCHEDULES_JSON: JSON.stringify([DAY, NEXT_DAY].map((date) => ({ date, status: "draft", blocks: [] }))),
  SEED_MARKER: "seeded empty schedule {id}",
})

let browser
let previousTheme
const requests = []

async function stubChat(page) {
  await page.route(CHAT, (route) => {
    const body = route.request().postDataJSON()
    const date = route.request().url().split("/").at(-3)
    requests.push({
      date, body, text: body.messages.at(-1).content,
      reply: (data, status = 200) => route.fulfill({
        status, contentType: "application/json",
        body: JSON.stringify({ request_id: body.request_id, request_completed: true, ...data }),
      }),
      ok(explanation, ask = null) {
        return this.reply({
          revision: body.expected_revision,
          schedule: { id: 1, date, status: "draft", revision: body.expected_revision },
          blocks: null, applied: false, explanation, ask,
          pending_intent: ask ? { id: "ba598a1c-bddc-461f-a057-e5bf2b6bf81c", version: 1, expires_at: "2099-01-01T00:00:00Z", ask } : null,
        })
      },
    })
  })
}
async function nextRequest(count) {
  await expect.poll(() => requests.length).toBe(count)
  return requests[count - 1]
}
async function shot(page, name) {
  if (shots) await page.screenshot({ path: `${shots}/${name}.png` })
}

try {
  browser = await chromium.launch({ headless: true })
  previousTheme = pinTheme("classic")
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 })
  const page = await context.newPage()
  await stubChat(page)
  await login(page)
  await page.goto(`${BASE}/schedule/${DAY}/`, { waitUntil: "networkidle" })

  const input = page.getByTestId("chat-input")
  const queued = page.locator(".queue-text")
  const enter = async (text) => { await input.fill(text); await input.press("Enter") }

  console.log("→ 1. Queue during a turn")
  await enter("move gym")
  await enter("standup at 10:00")
  await enter("call mom")
  await expect(queued).toHaveText(["standup at 10:00", "call mom"])
  await expect(input).toBeFocused()
  await shot(page, "1-queued")

  console.log("→ 2. Question")
  await input.pressSequentially("buy milk")
  await requests[0].ok("", "What time?")
  await expect(page.getByTestId("chat-queue-hint")).toContainText("will be queued")
  await shot(page, "2-question")
  await input.press("Enter")
  await expect(queued).toHaveText(["standup at 10:00", "call mom", "buy milk"])
  expect(requests).toHaveLength(1)
  await enter("18:00")
  const answer = await nextRequest(2)
  expect(answer.text).toBe("18:00")
  expect(answer.body.intent_action).toBe("continue")
  await answer.ok("Moved.")
  await expect(input).toBeFocused()

  console.log("→ 3. Error and Retry")
  const failing = await nextRequest(3)
  expect(failing.text).toBe("standup at 10:00")
  await failing.reply({ code: "ai_invalid_reply", errors: { detail: "The AI reply could not be read." } }, 503)
  await expect(page.getByTestId("chat-skip")).toBeVisible()
  await shot(page, "3-error")
  await page.getByTestId("chat-retry").click()
  const retried = await nextRequest(4)
  expect(retried.text).toBe("standup at 10:00")
  expect(retried.body.request_id).not.toBe(failing.body.request_id)
  await expect(page.locator(".bubble-user", { hasText: "standup" })).toHaveCount(1)

  console.log("→ 4. Date change and Clear")
  await page.locator(".date-navigator .nav-btn").last().click()
  const dialog = page.locator("dialog[open]")
  await expect(dialog).toContainText("2 queued messages will be discarded.")
  await shot(page, "4-leave")
  await dialog.getByRole("button", { name: "Cancel" }).click()
  expect(page.url()).toContain(DAY)
  await page.getByTestId("chat-clear").click()
  await dialog.getByRole("button", { name: "Cancel" }).click()
  await expect(queued).toHaveCount(2)
  await page.locator(".date-navigator .nav-btn").last().click()
  await dialog.getByRole("button", { name: "Discard and leave" }).click()
  await page.waitForURL(`**/schedule/${NEXT_DAY}/`)
  await retried.ok("Added.")
  await page.waitForTimeout(WAIT_FOR_LATE_RESPONSE_SETTLE_MS)
  expect(requests).toHaveLength(4)
  await expect(queued).toHaveCount(0)
  await context.close()

  console.log("→ 5. Phone")
  pinTheme("dark_4a")
  requests.length = 0
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true })
  const mobile = await phone.newPage()
  await stubChat(mobile)
  await login(mobile)
  await mobile.goto(`${BASE}/schedule/${DAY}/`, { waitUntil: "networkidle" })
  const field = mobile.getByTestId("chat-input")
  await field.tap()
  for (const text of ["plan lunch", "walk the dog after work and then pick up the parcel from the post office", "read"]) {
    await field.fill(text)
    await mobile.getByTestId("chat-send").tap()
  }
  await expect(mobile.locator(".queue-text")).toHaveCount(2)
  await mobile.waitForTimeout(400)
  await shot(mobile, "5-phone-focused")
  await mobile.locator(".queue-remove").first().tap()
  await expect(mobile.locator(".queue-text")).toHaveText(["read"])
  await expect(field).toBeFocused()
  await field.blur()
  await expect(mobile.getByTestId("chat-queue-count")).toHaveText("+1 queued")
  const overflow = await mobile.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(0)
  await shot(mobile, "6-phone-rest")

  console.log("✅ PASS — chat message queue")
} catch (err) {
  console.error("❌ FAIL —", err)
  process.exitCode = 1
} finally {
  await browser?.close()
  if (previousTheme !== undefined) restoreTheme(previousTheme)
  cleanupSchedules([DAY, NEXT_DAY])
}
