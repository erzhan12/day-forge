// "Add to day" on task rows and the link badge on blocks (feature 0130),
// driven through the real page controller, chat queue and schedule writer.
// Only HTTP is faked.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils"
import { defineComponent, h, nextTick, ref } from "vue"
import type { Schedule, TaskLink, TimeBlock as Block } from "../src/types"

const { requestJsonMock, routerMock } = vi.hoisted(() => ({
  requestJsonMock: vi.fn(),
  routerMock: { reload: vi.fn(), visit: vi.fn(), on: vi.fn(() => () => {}) },
}))
vi.mock("../src/composables/useHttp", () => ({ requestJson: requestJsonMock }))
vi.mock("@inertiajs/vue3", () => ({ router: routerMock, usePage: () => ({ props: {} }) }))

import HabiticaTasksSection from "../src/components/HabiticaTasksSection.vue"
import TimeBlock from "../src/components/TimeBlock.vue"
import TodoistTasksPanel from "../src/components/TodoistTasksPanel.vue"
import { addToDayMessage, BLOCK_FLASH_MS, chatTitle } from "../src/composables/useAddToDay"
import { MAX_QUEUED_TURNS, useChat } from "../src/composables/useChat"
import { useSchedulePageController } from "../src/composables/useSchedulePageController"
import { readChatRequest } from "../src/utils/chatRequestRecovery"

const DAY = "2027-01-15"
const HABIT = "0f2a4c1e-1111-4222-8333-444455556666"
const INTENT = { id: "ba598a1c-bddc-461f-a057-e5bf2b6bf81c", version: 1, expires_at: "2027-01-15T15:00:00Z" }

interface Call {
  body: Record<string, any>
  apply: () => Promise<void>
  ask: (source?: object | null) => Promise<void>
  fail: () => Promise<void>
  drop: () => Promise<void>
}
let calls: Call[] = []
let wrapper: VueWrapper | null = null

const block = (id: number, title = "Block"): Block => ({
  id, title, category: "work", start_time: "09:00", end_time: "09:30", sort_order: id, is_completed: false,
})

function mountPage(initial: { blocks?: Block[]; links?: TaskLink[] } = {}) {
  const schedule = ref<Schedule>({ id: 1, date: DAY, status: "active", revision: 0 })
  let controller!: ReturnType<typeof useSchedulePageController>
  wrapper = mount(defineComponent({
    setup() {
      controller = useSchedulePageController({
        getDate: () => DAY, getSchedule: () => schedule.value, getBlocks: () => initial.blocks ?? [],
        getTaskLinks: () => initial.links,
        getUserId: () => 7, getTimeZone: () => "UTC", getAutoDraftPending: () => false,
      })
      return () => h("div", [
        h(TodoistTasksPanel, { loading: false, error: null, tasks: Array.from({ length: 8 }, (_, i) => ({
          id: String(i + 1), title: `Task ${i + 1}`, priority: 1, ui_priority: "P4", due_date: DAY,
        })) }),
        h(HabiticaTasksSection, { loading: false, error: null, tasks: [{ id: HABIT, title: "Отжимания" }] as never }),
        ...controller.canonicalBlocks.value.map((item) => h(TimeBlock, { key: item.id, block: item, date: DAY })),
      ])
    },
  }), { attachTo: document.body })
  const chat = useChat(controller.scheduleRevision)
  const button = (row = 0) => wrapper!.findAll("[data-testid=add-to-day]")[row]
  const label = (row = 0) => button(row).attributes("aria-label")
  return { controller, chat, button, label }
}

beforeEach(() => {
  calls = []
  sessionStorage.clear()
  let blocks: Block[] = []
  let links: TaskLink[] = []
  requestJsonMock.mockReset().mockImplementation((_url: string, _method: string, body: Record<string, any>) => new Promise((resolve) => {
    const finish = async (result: unknown) => { resolve(result); await flushPromises() }
    const done = (revision: number, data: Record<string, unknown>) => finish({ ok: true, status: 200, data: {
      request_completed: true, request_id: body.request_id, revision,
      schedule: { id: 1, date: DAY, status: "active", revision }, blocks, task_links: links, ...data,
    } })
    calls.push({
      body,
      apply: () => {
        const id = 100 + blocks.length
        blocks = [...blocks, block(id, body.source_task?.title)]
        const source = body.source_task ?? { provider: "todoist", id: "1" }
        links = [...links, { block_id: id, provider: source.provider, external_id: source.id, sync: "synced", sync_reason: null }]
        return done(body.expected_revision + 1, { blocks, task_links: links, applied: true, explanation: "Added.", ask: null })
      },
      ask: (source = null) => done(body.expected_revision, {
        blocks: null, task_links: [], applied: false, ask: "When?",
        pending_intent: { ...INTENT, ask: "When?", source_task: source },
      }),
      fail: () => finish({ ok: false, status: 503, code: "ai_invalid_reply", errors: { detail: "Bad reply" }, data: { request_completed: true, request_id: body.request_id } }),
      drop: () => finish({ ok: false, errors: { detail: "Network error." } }),
    })
  }))
  routerMock.reload.mockReset().mockImplementation((options) => { options.onSuccess?.(); options.onFinish?.() })
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.useRealTimers()
  document.body.innerHTML = ""
})

describe("message text", () => {
  it("follows the title's language and stays one line within the server limit", () => {
    expect(addToDayMessage("Buy milk")).toBe('Add "Buy milk" to the day')
    expect(addToDayMessage("Купить milk")).toBe("Добавь в день «Купить milk»")
    expect(chatTitle("  a\n\n b\tc ")).toBe("a b c")
    expect(Array.from(chatTitle("😀".repeat(300)))).toHaveLength(255)
    expect(addToDayMessage(chatTitle("x".repeat(900))).length).toBeLessThan(500)
  })
})

describe("Add to day", () => {
  it("sends the item at once and turns into a link to its block", async () => {
    const { button, label } = mountPage()
    expect(label()).toBe("Add to day")
    await button().trigger("click")
    expect(calls).toHaveLength(1)
    expect(calls[0].body.messages.at(-1).content).toBe('Add "Task 1" to the day')
    expect(calls[0].body.source_task).toEqual({ provider: "todoist", id: "1", title: "Task 1" })
    expect(label()).toBe("Adding to day…")
    expect(button().attributes("aria-busy")).toBe("true")
    expect(button().attributes("disabled")).toBeUndefined()
    await calls[0].apply()
    expect(label()).toBe("In your day")
    expect(wrapper!.get("[data-testid=task-link-badge]").attributes("aria-label")).toBe("Linked to Todoist")
  })

  it("sends a Habitica item with its provider", async () => {
    const { button } = mountPage()
    await button(8).trigger("click")
    expect(calls[0].body.source_task).toEqual({ provider: "habitica", id: HABIT, title: "Отжимания" })
    expect(calls[0].body.messages.at(-1).content).toBe("Добавь в день «Отжимания»")
    await calls[0].apply()
    expect(wrapper!.get("[data-testid=task-link-badge]").attributes("aria-label")).toBe("Linked to Habitica")
  })

  it("queues other items with their source and refuses more when the queue is full", async () => {
    const { button, label, chat } = mountPage()
    for (let row = 0; row <= MAX_QUEUED_TURNS; row++) await button(row).trigger("click")
    expect(label(1)).toBe("Waiting for AI chat")
    expect(label(6)).toBe("Can't add right now")
    await button(1).trigger("click")
    await button(6).trigger("click")
    expect(chat.queue.value).toHaveLength(MAX_QUEUED_TURNS)
    await calls[0].apply()
    expect(calls[1].body.source_task.id).toBe("2")
    expect(label(1)).toBe("Adding to day…")
  })

  it("waits in the queue while another write is being saved", async () => {
    const { button, label, controller } = mountPage()
    const captured = controller.scheduleRevision.begin(DAY)!
    await button().trigger("click")
    expect(calls).toHaveLength(0)
    expect(label()).toBe("Waiting for AI chat")
    await controller.scheduleRevision.settle(captured, { ok: false, status: 400, errors: {} })
    await flushPromises()
    expect(calls[0].body.source_task.id).toBe("1")
  })

  it("stays waiting while its own question is open, and the answer is an ordinary turn", async () => {
    const { button, label, chat, controller } = mountPage()
    await button().trigger("click")
    await calls[0].ask({ provider: "todoist", id: "1" })
    expect(label()).toBe("Waiting for AI chat")
    await button(1).trigger("click")
    expect(calls).toHaveLength(1)
    chat.submitInput("14:00", controller.pushUndo)
    await flushPromises()
    expect(calls[1].body.source_task).toBeUndefined()
    expect(calls[1].body.pending_intent_id).toBe(INTENT.id)
    await calls[1].apply()
    expect(label()).toBe("In your day")
    expect(calls[2].body.source_task.id).toBe("2")
  })

  it("Retry sends the same item again", async () => {
    const { button, label, chat, controller } = mountPage()
    await button().trigger("click")
    await calls[0].fail()
    expect(label()).toBe("Add to day")
    chat.retryFailed(controller.pushUndo)
    await flushPromises()
    expect(calls[1].body.source_task).toEqual(calls[0].body.source_task)
    expect(calls[1].body.request_id).not.toBe(calls[0].body.request_id)
  })

  it("New chat keeps the item of the failed message", async () => {
    const { button, chat, controller } = mountPage()
    await button().trigger("click")
    await calls[0].fail()
    chat.startNewChat(controller.pushUndo)
    await flushPromises()
    expect(calls[1].body.source_task).toEqual(calls[0].body.source_task)
    expect(calls[1].body.messages).toHaveLength(1)
  })

  it("Recover repeats the frozen request with its item", async () => {
    const { button, label, chat, controller } = mountPage()
    await button().trigger("click")
    await calls[0].drop()
    await calls[1].drop()
    expect(label()).toBe("Can't add right now")
    expect(readChatRequest(7, DAY)?.body.source_task?.id).toBe("1")
    void chat.recoverPending(controller.pushUndo)
    await flushPromises()
    expect(calls[2].body).toEqual(calls[0].body)
    await calls[2].apply()
    expect(label()).toBe("In your day")
  })

  it("drops a stored request whose item is malformed", async () => {
    const { button } = mountPage()
    await button().trigger("click")
    const key = Object.keys(sessionStorage)[0]
    const stored = JSON.parse(sessionStorage.getItem(key)!)
    stored.body.source_task = { provider: "notion", id: "1", title: "x" }
    sessionStorage.setItem(key, JSON.stringify(stored))
    expect(readChatRequest(7, DAY)).toBeNull()
  })

  it("shows the linked block once and never adds it again", async () => {
    vi.useFakeTimers()
    const scroll = vi.fn()
    Element.prototype.scrollIntoView = scroll
    const { button, label } = mountPage({
      blocks: [block(5), block(6)], links: [{ block_id: 6, provider: "todoist", external_id: "1", sync: "synced", sync_reason: null }],
    })
    expect(label()).toBe("In your day")
    await button().trigger("click")
    await nextTick()
    expect(calls).toHaveLength(0)
    expect((scroll.mock.contexts[0] as Element).getAttribute("data-schedule-block")).toBe("6")
    const flashing = () => wrapper!.findAll(".link-flash").map((el) => el.attributes("data-schedule-block"))
    expect(flashing()).toEqual(["6"])
    vi.advanceTimersByTime(BLOCK_FLASH_MS)
    await nextTick()
    expect(flashing()).toEqual([])
  })

  it("comes back when the block is gone", async () => {
    const { label, controller } = mountPage({
      blocks: [block(5)], links: [{ block_id: 5, provider: "todoist", external_id: "1", sync: "synced", sync_reason: null }],
    })
    const captured = controller.scheduleRevision.begin(DAY)!
    await controller.scheduleRevision.settle(captured, { ok: true, status: 200, data: {
      revision: 1, schedule: { id: 1, date: DAY, status: "active", revision: 1 }, blocks: [], task_links: [],
    } })
    await nextTick()
    expect(label()).toBe("Add to day")
  })

  it("is not offered without the schedule page", () => {
    wrapper = mount(TodoistTasksPanel, { props: { loading: false, error: null, tasks: [
      { id: "1", title: "A", priority: 1, ui_priority: "P4", due_date: DAY },
    ] } })
    expect(wrapper.find("[data-testid=add-to-day]").exists()).toBe(false)
  })
})
