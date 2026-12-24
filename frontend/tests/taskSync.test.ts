// Shared completion of a block and its Todoist or Habitica item (feature
// 0130), driven through the real page controller. Only HTTP is faked.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils"
import { defineComponent, h, ref } from "vue"
import type { Schedule, TaskLink, TimeBlock as Block } from "../src/types"

const { requestJsonMock, routerMock } = vi.hoisted(() => ({
  requestJsonMock: vi.fn(),
  routerMock: { reload: vi.fn(), visit: vi.fn(), on: vi.fn(() => () => {}) },
}))
vi.mock("../src/composables/useHttp", () => ({ requestJson: requestJsonMock }))
vi.mock("@inertiajs/vue3", () => ({ router: routerMock, usePage: () => ({ props: {} }) }))

import HabiticaTasksSection from "../src/components/HabiticaTasksSection.vue"
import TimeBlock from "../src/components/TimeBlock.vue"
import { useSchedulePageController } from "../src/composables/useSchedulePageController"
import { SYNC_POLL_MS } from "../src/composables/useTaskSync"

const DAY = "2027-01-15"
const HABIT = "0f2a4c1e-1111-4222-8333-444455556666"

interface Pending { resolve: (result: unknown) => void }
let syncs: Pending[] = []
let patches: { body: Record<string, unknown>; resolve: (result: unknown) => void }[] = []
let wrapper: VueWrapper | null = null
const onTaskSynced = vi.fn()
const completed = vi.fn()

const link = (sync: TaskLink["sync"], reason: string | null = null): TaskLink =>
  ({ block_id: 5, provider: "habitica", external_id: HABIT, sync, sync_reason: reason })
const block = (done: boolean): Block => ({
  id: 5, title: "Drink water", category: "work", start_time: "09:00", end_time: "09:30", sort_order: 0, is_completed: done,
})

function mountPage(sync: TaskLink["sync"], done = false, reason: string | null = null) {
  const schedule = ref<Schedule>({ id: 1, date: DAY, status: "active", revision: 0 })
  let controller!: ReturnType<typeof useSchedulePageController>
  wrapper = mount(defineComponent({
    setup() {
      controller = useSchedulePageController({
        getDate: () => DAY, getSchedule: () => schedule.value, getBlocks: () => [block(done)],
        getTaskLinks: () => [link(sync, reason)],
        getUserId: () => 7, getTimeZone: () => "UTC", getAutoDraftPending: () => false, onTaskSynced,
      })
      return () => h("div", [
        h(HabiticaTasksSection, {
          loading: false, error: null, onComplete: completed,
          tasks: [{ id: HABIT, title: "Drink water" }, { id: "other", title: "Stretch" }]
            .filter((task) => !controller.isItemDone("habitica", task.id)) as never,
        }),
        ...controller.canonicalBlocks.value.map((item) => h(TimeBlock, { key: item.id, block: item, date: DAY })),
      ])
    },
  }), { attachTo: document.body })
  return controller
}
const status = () => wrapper!.find("[data-testid=task-sync]")
const badge = () => wrapper!.find("[data-testid=task-link-badge]")
const checkbox = () => wrapper!.get<HTMLInputElement>(".time-block input[type=checkbox]")
const rows = () => wrapper!.findAll<HTMLInputElement>("[data-testid=habitica-complete]")
async function answer(sync: TaskLink["sync"], reason: string | null = null) {
  syncs.pop()!.resolve({ ok: true, status: 200, data: { task_link: link(sync, reason) } })
  await flushPromises()
}
let revision = 0
async function saved(done: boolean, sync: TaskLink["sync"] = "pending") {
  revision += 1
  patches.pop()!.resolve({ ok: true, status: 200, data: {
    revision, schedule: { id: 1, date: DAY, status: "active", revision }, blocks: [block(done)], task_links: [link(sync)],
  } })
  await flushPromises()
}

beforeEach(() => {
  syncs = []
  patches = []
  revision = 0
  onTaskSynced.mockReset()
  completed.mockReset()
  requestJsonMock.mockReset().mockImplementation((url: string, _method: string, body: Record<string, unknown>) =>
    new Promise((resolve) => {
      if (url === "/api/blocks/5/sync-task/") syncs.push({ resolve })
      else patches.push({ body, resolve })
    }))
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.useRealTimers()
  document.body.innerHTML = ""
})

describe("Task sync", () => {
  it("syncs the item after the block is checked, and shows it", async () => {
    mountPage("synced")
    expect(syncs).toHaveLength(0)
    await checkbox().trigger("change")
    expect(syncs).toHaveLength(0)
    await saved(true)
    expect(syncs).toHaveLength(1)
    expect(status().text()).toContain("Syncing…")
    expect(badge().exists()).toBe(false)
    await answer("synced")
    expect(status().exists()).toBe(false)
    expect(badge().attributes("aria-label")).toBe("Linked to Habitica")
    expect(onTaskSynced).toHaveBeenCalledExactlyOnceWith("habitica")
    expect(syncs).toHaveLength(0)
  })

  it("keeps the block done on failure and repeats only by Retry", async () => {
    mountPage("pending", true)
    await answer("failed", "rate_limited")
    expect(checkbox().element.checked).toBe(true)
    expect(status().text()).toContain("Not synced with Habitica")
    expect(status().get("[role=img]").attributes("aria-label")).toBe(
      "Not synced with Habitica. Too many requests, try again in a minute.")
    expect(syncs).toHaveLength(0)
    await status().get("button").trigger("click")
    expect(syncs).toHaveLength(1)
    expect(requestJsonMock.mock.calls.map((call) => call[2])).toEqual([undefined, { retry: true }])
    expect(status().attributes("data-state")).toBe("syncing")
    await answer("synced")
    expect(badge().exists()).toBe(true)
  })

  it("does not repeat a failure stored on the server", () => {
    mountPage("failed", true, "credentials")
    expect(syncs).toHaveLength(0)
    expect(status().get("button").attributes("aria-label")).toBe("Retry sync with Habitica")
  })

  it("offers Retry once when the server gives no answer", async () => {
    mountPage("pending", true)
    syncs.pop()!.resolve({ ok: false, errors: { detail: "Network error." } })
    await flushPromises()
    expect(syncs).toHaveLength(0)
    expect(status().attributes("data-state")).toBe("failed")
    await status().get("button").trigger("click")
    expect(syncs).toHaveLength(1)
  })

  it("asks again when the checkbox changed during the request", async () => {
    mountPage("pending", true)
    await checkbox().trigger("change")
    await saved(false)
    expect(syncs).toHaveLength(1)
    await answer("synced")
    expect(syncs).toHaveLength(1)
    expect(status().attributes("data-state")).toBe("syncing")
    await answer("synced")
    expect(badge().exists()).toBe(true)
  })

  it("waits for another tab before it asks", async () => {
    vi.useFakeTimers()
    mountPage("syncing", true)
    expect(status().attributes("data-state")).toBe("syncing")
    expect(syncs).toHaveLength(0)
    await vi.advanceTimersByTimeAsync(SYNC_POLL_MS)
    expect(syncs).toHaveLength(1)
  })

  it("explains an item that cannot follow, without an error", () => {
    mountPage("skipped", true, "daily_other_day")
    expect(badge().attributes("aria-label")).toBe(
      "Linked to Habitica. Habitica counts a daily only on the current day.")
  })
})

describe("Panel checkbox of a linked item", () => {
  it("completes the block, which then syncs the item", async () => {
    const controller = mountPage("synced")
    await rows()[0].setValue(true)
    expect(patches[0].body).toEqual({ is_completed: true, expected_revision: 0 })
    expect(rows()[0].element.disabled).toBe(true)
    expect(rows()[1].element.disabled).toBe(false)
    await saved(true)
    expect(rows()).toHaveLength(1)
    expect(checkbox().element.checked).toBe(true)
    expect(syncs).toHaveLength(1)
    expect(controller.canUndo.value).toBe(true)
    expect(completed).not.toHaveBeenCalled()
  })

  it("resets when the write is refused", async () => {
    mountPage("synced")
    await rows()[0].setValue(true)
    patches.pop()!.resolve({ ok: false, status: 400, errors: { detail: "No" } })
    await flushPromises()
    expect(rows()[0].element.checked).toBe(false)
    expect(syncs).toHaveLength(0)
  })

  it("brings the row back when the block is unchecked", async () => {
    mountPage("synced", true)
    expect(rows()).toHaveLength(1)
    await checkbox().trigger("change")
    await saved(false)
    expect(rows()).toHaveLength(2)
  })

  it("completes an unlinked item as before", async () => {
    mountPage("synced")
    await rows()[1].setValue(true)
    expect(completed).toHaveBeenCalledWith("other")
    expect(patches).toHaveLength(0)
  })
})
