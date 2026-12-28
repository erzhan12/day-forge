import { afterEach, beforeEach, expect, it, vi } from "vitest"
import { createApp, h } from "vue"
import { createInertiaApp, router } from "@inertiajs/vue3"
import axios from "axios"

import Analytics from "../src/pages/Analytics.vue"
import { makeCategories } from "./helpers/schedule"

// The real Inertia history over a small server: a mocked router cannot show what
// Back restores.
const DAY = "/analytics/2026-12-20/"
const server = { notes: "", fails: false, savesPending: [] as (() => void)[], holdSaves: false }

function pageProps() {
  return {
    errors: {}, auth_user_id: 1, date: "2026-12-20", blocks: [], categories: makeCategories(),
    schedule: { id: 1, date: "2026-12-20", status: "active", revision: 1 },
    review: {
      notes: server.notes, schedule_id: 1, snapshot_kind: "current", planned_count: 0, completed_count: 0,
      planned_minutes_by_category: {}, completed_minutes_by_category: {},
    },
    streak: { current: 0, threshold: 0.8, window_days: 30 },
  }
}

const reviewed = vi.fn()
const originalAdapter = axios.defaults.adapter
let unmount = () => {}

beforeEach(async () => {
  Object.assign(server, { notes: "", fails: false, savesPending: [], holdSaves: false })
  reviewed.mockClear()
  axios.defaults.adapter = async (config) => {
    if (server.fails) throw new Error("offline")
    return {
      status: 200, statusText: "OK", config, headers: { "x-inertia": "true" },
      data: { component: "Analytics", url: window.location.pathname + window.location.search, version: "1", props: pageProps() },
    }
  }
  vi.stubGlobal("scrollTo", () => {})
  vi.stubGlobal("fetch", vi.fn(async (url: string, options: RequestInit) => {
    if (options.method === "PATCH") {
      if (server.holdSaves) await new Promise<void>((resolve) => server.savesPending.push(resolve))
      server.notes = JSON.parse(String(options.body)).notes
    }
    if (url.includes("mark-reviewed")) reviewed(JSON.parse(String(options.body)))
    return { ok: true, status: 200, redirected: false, text: async () => "{}" }
  }))
  window.history.pushState(null, "", DAY)
  document.body.innerHTML = '<div id="app"></div>'
  await createInertiaApp({
    page: { component: "Analytics", url: DAY, version: "1", rememberedState: {}, props: pageProps() } as never,
    resolve: () => Analytics as never,
    setup({ el, App, props, plugin }) {
      const app = createApp({ render: () => h(App, props) }).use(plugin)
      app.mount(el!)
      unmount = () => app.unmount()
    },
  })
  await vi.waitFor(() => expect(field()).not.toBeNull())
})
afterEach(() => { unmount(); vi.unstubAllGlobals(); axios.defaults.adapter = originalAdapter })

const field = () => document.querySelector<HTMLTextAreaElement>(".notes-input")
const button = (text: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((item) => item.textContent?.trim() === text)!
function type(text: string) {
  field()!.value = text
  field()!.dispatchEvent(new Event("input"))
}
async function save(text: string) {
  type(text)
  await vi.waitFor(() => expect(server.notes).toBe(text), { timeout: 2000 })
}
async function show(view: "Day" | "Period") {
  button(view).click()
  await vi.waitFor(() => expect(button(view).getAttribute("aria-pressed")).toBe("true"))
}
async function step(go: () => void, view: "Day" | "Period") {
  go()
  await vi.waitFor(() => expect(button(view).getAttribute("aria-pressed")).toBe("true"))
}
const back = (view: "Day" | "Period") => step(() => window.history.back(), view)
const editable = () => vi.waitFor(() => expect(field()!.readOnly).toBe(false))

it("shows a saved note after Back from the period view", async () => {
  await save("new text")
  await show("Period")
  await back("Day")
  await editable()
  expect(field()!.value).toBe("new text")
})

it("waits for a note that is still being saved when the user goes back", async () => {
  server.holdSaves = true
  type("fresh")
  await show("Period")
  await back("Day")
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(field()!.readOnly).toBe(true)
  server.savesPending.forEach((finish) => finish())
  await editable()
  expect(field()!.value).toBe("fresh")
})

it("shows the latest note in every entry of the same day", async () => {
  await save("first")
  await show("Period")
  await show("Day")
  await save("second")
  await back("Period")
  await show("Day")
  await editable()
  expect(field()!.value).toBe("second")
  await back("Period")
  await back("Day")
  await editable()
  expect(field()!.value).toBe("second")
  button("Mark reviewed").click()
  await vi.waitFor(() => expect(reviewed).toHaveBeenCalled())
  expect(reviewed.mock.calls[0][0]).not.toHaveProperty("notes")
})

it("keeps the field closed until the latest note is loaded", async () => {
  await save("new text")
  await show("Period")
  server.fails = true
  // Inertia rethrows a network error unless a listener takes it.
  const stop = router.on("exception", (event) => event.preventDefault())
  await back("Day")
  await vi.waitFor(() => expect(button("Retry")).toBeDefined())
  expect(field()!.readOnly).toBe(true)
  server.fails = false
  stop()
  document.querySelector<HTMLButtonElement>(".notes-stale button")!.click()
  await editable()
  expect(field()!.value).toBe("new text")
})
