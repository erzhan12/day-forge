// Message queue of the AI command bar (feature 0126), driven through the real
// page controller, chat state and schedule writer. Only HTTP is faked.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils"
import { defineComponent, h, nextTick, ref } from "vue"
import type { Schedule, TimeBlock } from "../src/types"

const { requestJsonMock, routerMock, listeners } = vi.hoisted(() => {
  const listeners: Array<(event: unknown) => unknown> = []
  return {
    listeners,
    requestJsonMock: vi.fn(),
    routerMock: {
      reload: vi.fn(), visit: vi.fn(),
      on: vi.fn((_type: string, fn: (event: unknown) => unknown) => {
        listeners.push(fn)
        return () => { listeners.splice(listeners.indexOf(fn), 1) }
      }),
    },
  }
})
vi.mock("../src/composables/useHttp", () => ({ requestJson: requestJsonMock }))
vi.mock("@inertiajs/vue3", () => ({ router: routerMock }))

import { useSchedulePageController } from "../src/composables/useSchedulePageController"
import { MAX_QUEUED_TURNS, useChat } from "../src/composables/useChat"

const DAY = "2027-01-15"
const INTENT = { id: "ba598a1c-bddc-461f-a057-e5bf2b6bf81c", version: 1, expires_at: "2027-01-15T15:00:00Z", ask: "When?" }

interface Call {
  body: { request_id: string; expected_revision: number; intent_action?: string; pending_intent_id?: string; messages: { role: string; content: string }[] }
  url: string
  text: string
  apply: (title?: string) => Promise<void>
  ask: (question?: string) => Promise<void>
  fail: (status?: number, extra?: Record<string, unknown>) => Promise<void>
  drop: () => Promise<void>
}
let calls: Call[] = []
let wrapper: VueWrapper | null = null

function mountPage() {
  const date = ref(DAY)
  const schedule = ref<Schedule>({ id: 1, date: DAY, status: "active", revision: 0 })
  const blocks = ref<TimeBlock[]>([])
  let controller!: ReturnType<typeof useSchedulePageController>
  wrapper = mount(defineComponent({
    setup() {
      controller = useSchedulePageController({
        getDate: () => date.value, getSchedule: () => schedule.value, getBlocks: () => blocks.value,
        getUserId: () => 7, getTimeZone: () => "UTC", getAutoDraftPending: () => false,
      })
      return () => h("div")
    },
  }))
  const chat = useChat(controller.scheduleRevision)
  const send = (text: string) => chat.submitInput(text, controller.pushUndo)
  return { date, schedule, blocks, controller, chat, send }
}
const texts = () => calls.map((call) => call.text)

beforeEach(() => {
  calls = []
  sessionStorage.clear()
  let nextBlockId = 1
  let blocks: TimeBlock[] = []
  requestJsonMock.mockReset().mockImplementation((url: string, _method: string, body: Call["body"]) => new Promise((resolve) => {
    const day = url.split("/")[4]
    const finish = async (result: unknown) => { resolve(result); await flushPromises() }
    const done = (revision: number, data: Record<string, unknown>) => finish({ ok: true, status: 200, data: {
      request_completed: true, request_id: body.request_id, revision,
      schedule: { id: 1, date: day, status: "active", revision }, blocks, ...data,
    } })
    calls.push({
      body, url, text: body.messages.at(-1)!.content,
      apply: (title = "Block") => {
        const id = nextBlockId++
        blocks = [...blocks, { id, title, category: "work", start_time: "09:00", end_time: "09:30", sort_order: id, is_completed: false }]
        return done(body.expected_revision + 1, { applied: true, explanation: `Added ${title}.`, ask: null })
      },
      ask: (question = "When?") => done(body.expected_revision, { applied: false, ask: question, pending_intent: { ...INTENT, ask: question } }),
      fail: (status = 502, extra = {}) => finish({ ok: false, status, errors: { detail: "Bad reply" }, data: { request_completed: true, request_id: body.request_id }, ...extra }),
      drop: () => finish({ ok: false, errors: { detail: "Network error." } }),
    })
  }))
  routerMock.visit.mockReset()
  routerMock.reload.mockReset().mockImplementation((options) => { options.onSuccess?.(); options.onFinish?.() })
})
afterEach(() => { wrapper?.unmount(); wrapper = null; sessionStorage.clear() })

describe("chat message queue", () => {
  it("queues input during a turn and sends it in order, one at a time, with the full transcript", async () => {
    const { chat, send, controller } = mountPage()
    expect(send("one")).toBe("sent")
    expect(send("two")).toBe("queued")
    expect(send("three")).toBe("queued")
    await flushPromises()
    expect(texts()).toEqual(["one"])
    await calls[0].apply()
    expect(texts()).toEqual(["one", "two"])
    expect(calls[1].body.messages.map((m) => m.content)).toEqual(["one", "Added Block.", "two"])
    expect(calls[1].body.expected_revision).toBe(1)
    await calls[1].apply()
    await calls[2].apply()
    expect(texts()).toEqual(["one", "two", "three"])
    expect(new Set(calls.map((call) => call.body.request_id)).size).toBe(3)
    expect(chat.queue.value).toEqual([])
    expect(controller.canonicalBlocks.value).toHaveLength(3)
  })

  it("registers one Undo entry per message, in a continuous revision chain", async () => {
    const { controller, send } = mountPage()
    send("one"); send("two")
    await calls[0].apply("A")
    await calls[1].apply("B")
    const restored: number[][] = []
    requestJsonMock.mockImplementation(async (_url: string, _method: string, body: { expected_revision: number; blocks: TimeBlock[] }) => {
      restored.push([body.expected_revision, body.blocks.length])
      const revision = body.expected_revision + 1
      return { ok: true, status: 200, data: { blocks: body.blocks, revision, schedule: { id: 1, date: DAY, status: "active", revision } } }
    })
    await controller.performUndo()
    await controller.performUndo()
    expect(restored).toEqual([[2, 1], [3, 0]])
  })

  it("holds at most five waiting messages", async () => {
    const { chat, send } = mountPage()
    send("in flight")
    for (let i = 0; i < MAX_QUEUED_TURNS; i++) expect(send(`q${i}`)).toBe("queued")
    expect(send("too many")).toBe("full")
    chat.removeQueued(chat.queue.value[1].id)
    expect(chat.queue.value.map((item) => item.text)).toEqual(["q0", "q2", "q3", "q4"])
  })

  it("waits for a manual save without losing the message", async () => {
    const { chat, controller, send } = mountPage()
    send("one"); send("two")
    chat.setQueueFrozen(true)
    await calls[0].apply()
    const capture = controller.scheduleRevision.begin(DAY)!
    chat.setQueueFrozen(false)
    await flushPromises()
    expect(texts()).toEqual(["one"])
    expect(chat.queue.value).toHaveLength(1)
    await controller.scheduleRevision.settle(capture, { ok: false, status: 400 })
    await flushPromises()
    expect(texts()).toEqual(["one", "two"])
  })
})

describe("queue pause on a question", () => {
  it("sends the answer ahead of the queue and resumes after it", async () => {
    const { chat, send } = mountPage()
    send("move gym"); send("call mom")
    await calls[0].ask()
    expect(texts()).toEqual(["move gym"])
    expect(send("10:00")).toBe("sent")
    expect(calls[1].body).toMatchObject({ pending_intent_id: INTENT.id, intent_action: "continue" })
    await calls[1].ask("Which day?")
    expect(texts()).toEqual(["move gym", "10:00"])
    send("today")
    await calls[2].apply()
    expect(texts()).toEqual(["move gym", "10:00", "today", "call mom"])
    expect(chat.queue.value).toEqual([])
  })

  it("queues text started before the question, and a chip, instead of answering", async () => {
    const { chat, controller, send } = mountPage()
    send("move gym")
    chat.draftInput.value = "call mo"
    await calls[0].ask()
    expect(chat.draftPredatesAsk.value).toBe(true)
    expect(send("call mom")).toBe("queued")
    chat.draftInput.value = ""
    expect(chat.draftPredatesAsk.value).toBe(false)
    expect(chat.submitInput("Plan my day", controller.pushUndo, { command: true })).toBe("queued")
    chat.draftInput.value = "10:00"
    expect(send("10:00")).toBe("sent")
    expect(texts()).toEqual(["move gym", "10:00"])
  })

  it("marks the draft again when the server repeats the same question", async () => {
    const { chat, send } = mountPage()
    send("move gym")
    await calls[0].ask()
    send("what do you mean")
    chat.draftInput.value = "new thought"
    await calls[1].ask()
    expect(chat.draftPredatesAsk.value).toBe(true)
  })

  it("resumes after Cancel clarification", async () => {
    const { chat, controller, send } = mountPage()
    send("move gym"); send("call mom")
    await calls[0].ask()
    void chat.cancelPendingIntent(controller.pushUndo)
    await calls[1].apply()
    expect(calls[1].body.intent_action).toBe("cancel")
    expect(texts().at(-1)).toBe("call mom")
  })
})

describe("queue pause on a failure", () => {
  it("retries with one user message and then continues", async () => {
    const { chat, controller, send } = mountPage()
    send("one"); send("two")
    await calls[0].fail(429)
    expect(texts()).toEqual(["one"])
    expect(send("three")).toBe("queued")
    chat.retryFailed(controller.pushUndo)
    expect(chat.messages.value.map((m) => m.content)).toEqual(["one"])
    expect(calls[1].body.request_id).not.toBe(calls[0].body.request_id)
    await calls[1].apply()
    await calls[2].apply()
    expect(texts()).toEqual(["one", "one", "two", "three"])
  })

  it("skips a rejected message and drops it from the transcript", async () => {
    const { chat, send } = mountPage()
    send("far too long"); send("two")
    await calls[0].fail(400)
    chat.skipFailed()
    await flushPromises()
    expect(calls[1].body.messages.map((m) => m.content)).toEqual(["two"])
  })

  it("does not lose the message when Retry is pressed during a manual save", async () => {
    const { chat, controller, send } = mountPage()
    send("one")
    await calls[0].fail()
    controller.scheduleRevision.begin(DAY)
    chat.retryFailed(controller.pushUndo)
    expect(chat.failedTurn.value?.text).toBe("one")
    expect(chat.messages.value).toHaveLength(2)
  })

  it("sends new text at once when nothing is queued, and forgets the failure", async () => {
    const { chat, send } = mountPage()
    send("one")
    await calls[0].fail()
    expect(send("two")).toBe("sent")
    expect(chat.failedTurn.value).toBeNull()
  })

  it("retries a failed cancellation as a cancellation", async () => {
    const { chat, controller, send } = mountPage()
    send("move gym")
    await calls[0].ask()
    void chat.cancelPendingIntent(controller.pushUndo)
    await calls[1].fail(500)
    chat.retryFailed(controller.pushUndo)
    expect(calls[2].body.intent_action).toBe("cancel")
  })

  it("drops the question with its intent after a schedule conflict", async () => {
    const { chat, send } = mountPage()
    send("move gym")
    await calls[0].ask()
    send("10:00")
    await calls[1].fail(409, { code: "schedule_changed" })
    expect(chat.pendingAsk.value).toBeNull()
  })
})

describe("unconfirmed result", () => {
  // Both transport attempts must fail before the result is unconfirmed.
  async function loseFirstTurn() {
    const page = mountPage()
    page.send("one"); page.send("two")
    await calls[0].drop()
    await calls[1].drop()
    expect(page.chat.hasPendingRequest.value).toBe(true)
    expect(page.chat.failedTurn.value).toBeNull()
    expect(page.send("three")).toBe("blocked")
    expect(calls).toHaveLength(2)
    return page
  }

  it("resumes after Recover", async () => {
    const { chat, controller } = await loseFirstTurn()
    void chat.recoverPending(controller.pushUndo)
    expect(calls[2].body.request_id).toBe(calls[0].body.request_id)
    await calls[2].apply()
    expect(texts().at(-1)).toBe("two")
  })

  it("retries the original text after Recover returns a stored failure", async () => {
    const { chat, controller } = await loseFirstTurn()
    void chat.recoverPending(controller.pushUndo)
    await calls[2].fail()
    expect(chat.failedTurn.value?.text).toBe("one")
    chat.retryFailed(controller.pushUndo)
    expect(calls[3].text).toBe("one")
    expect(calls[3].body.request_id).not.toBe(calls[0].body.request_id)
  })

  it("resumes after Discard", async () => {
    const { chat } = await loseFirstTurn()
    chat.discardPending()
    await flushPromises()
    expect(calls[2].body.messages.map((m) => m.content)).toEqual(["two"])
  })

  it("unlocks the schedule through resync after the reload failed as well", async () => {
    routerMock.reload.mockImplementation((options) => { options.onFinish?.() })
    const { chat, controller } = await loseFirstTurn()
    expect(controller.scheduleRevision.stalled.value).toBe(true)
    chat.discardPending()
    await flushPromises()
    expect(calls).toHaveLength(2)
    expect(await controller.scheduleRevision.resync()).toBe(false)
    expect(controller.scheduleRevision.busy.value).toBe(true)

    routerMock.reload.mockImplementation((options) => { options.onSuccess?.(); options.onFinish?.() })
    window.dispatchEvent(new Event("online"))
    await flushPromises()
    expect(controller.scheduleRevision.stalled.value).toBe(false)
    expect(calls[2].text).toBe("two")
  })
})

describe("transcript limit", () => {
  const LIMIT = { code: "chat_transcript_limit" }

  it("New chat clears the history, resends the message, and keeps the queue", async () => {
    const { chat, controller, send } = mountPage()
    send("one")
    await calls[0].apply()
    send("two")
    await calls[1].fail(400, LIMIT)
    expect(chat.failedTurn.value?.kind).toBe("limit")
    expect(send("three")).toBe("queued")
    chat.startNewChat(controller.pushUndo)
    expect(calls[2].body.messages.map((m) => m.content)).toEqual(["two"])
    await calls[2].apply()
    expect(texts().at(-1)).toBe("three")
  })

  it("keeps the saved question when the message was its answer", async () => {
    const { chat, controller, send } = mountPage()
    send("move gym")
    await calls[0].ask()
    send("10:00")
    await calls[1].fail(400, LIMIT)
    chat.startNewChat(controller.pushUndo)
    expect(calls[2].body).toMatchObject({ pending_intent_id: INTENT.id, messages: [{ content: "10:00" }] })
  })
})

describe("discarding the queue", () => {
  it("sends nothing after Clear, even when the old reply arrives late", async () => {
    const { chat, send } = mountPage()
    send("one"); send("two")
    chat.clearThread()
    await calls[0].apply()
    expect(calls).toHaveLength(1)
    expect(chat.messages.value).toEqual([])
  })

  it("sends nothing to either day after a date change", async () => {
    const { chat, date, schedule, send } = mountPage()
    send("one"); send("two")
    schedule.value = { id: 2, date: "2027-01-16", status: "active", revision: 0 }
    date.value = "2027-01-16"
    await nextTick()
    await calls[0].apply()
    expect(calls).toHaveLength(1)
    expect(chat.queue.value).toEqual([])
  })

  const visit = (overrides: Record<string, unknown> = {}) => ({
    url: new URL("/schedule/2027-01-16/", window.location.href), only: [], except: [], reset: [],
    prefetch: false, preserveState: false, ...overrides,
  })
  const fire = (detail: ReturnType<typeof visit>) => listeners[0]({ detail: { visit: detail } })

  it("stops a visit, holds the queue, and repeats the visit after confirmation", async () => {
    const { chat, controller, send } = mountPage()
    expect(fire(visit())).toBeUndefined()
    send("one"); send("two")
    const target = visit()
    expect(fire(target)).toBe(false)
    expect(controller.leaveBlocked.value).toBe(true)
    await calls[0].apply()
    expect(calls).toHaveLength(1)
    controller.confirmLeave()
    await flushPromises()
    expect(routerMock.visit).toHaveBeenCalledWith(target.url, target)
    expect(fire(target)).toBeUndefined()
    expect(chat.queue.value).toEqual([])
    expect(calls).toHaveLength(1)
  })

  it("continues the queue when the user stays", async () => {
    const { controller, send } = mountPage()
    send("one"); send("two")
    fire(visit())
    await calls[0].apply()
    controller.cancelLeave()
    await flushPromises()
    expect(texts()).toEqual(["one", "two"])
    expect(routerMock.visit).not.toHaveBeenCalled()
  })

  it("repeats only the latest visit when a second one arrives while asking", async () => {
    const { controller, send } = mountPage()
    send("one"); send("two")
    const first = visit()
    const second = visit({ url: new URL("/settings/", window.location.href) })
    expect(fire(first)).toBe(false)
    expect(fire(second)).toBe(false)
    controller.confirmLeave()
    await flushPromises()
    expect(routerMock.visit).toHaveBeenCalledTimes(1)
    expect(routerMock.visit).toHaveBeenCalledWith(second.url, second)
  })

  it("drops both visits and continues the queue when the user stays after a second one", async () => {
    const { controller, send } = mountPage()
    send("one"); send("two")
    fire(visit())
    fire(visit({ url: new URL("/settings/", window.location.href) }))
    controller.cancelLeave()
    await calls[0].apply()
    await flushPromises()
    expect(controller.leaveBlocked.value).toBe(false)
    expect(routerMock.visit).not.toHaveBeenCalled()
    expect(texts()).toEqual(["one", "two"])
  })

  it("never stops a partial reload or a prefetch", () => {
    const { controller, send } = mountPage()
    send("one"); send("two")
    expect(fire(visit({ only: ["blocks"] }))).toBeUndefined()
    expect(fire(visit({ prefetch: true }))).toBeUndefined()
    expect(controller.leaveBlocked.value).toBe(false)
  })

  it("asks the browser to confirm a reload only while messages wait", async () => {
    const { chat, send } = mountPage()
    const unload = () => {
      const event = new Event("beforeunload", { cancelable: true })
      // jsdom has no BeforeUnloadEvent.returnValue, which older browsers need.
      Object.defineProperty(event, "returnValue", { value: "", writable: true })
      window.dispatchEvent(event)
      expect(event.returnValue).toBe(event.defaultPrevented ? true : "")
      return event.defaultPrevented
    }
    expect(unload()).toBe(false)
    send("one"); send("two")
    await nextTick()
    expect(unload()).toBe(true)
    chat.clearQueue()
    await nextTick()
    expect(unload()).toBe(false)
  })

  it("stops the detached draft watcher when the schedule owner disposes", () => {
    const { chat } = mountPage()
    chat.draftInput.value = "draft"
    chat.draftPredatesAsk.value = true
    chat.draftInput.value = ""
    expect(chat.draftPredatesAsk.value).toBe(false)

    wrapper!.unmount()
    wrapper = null

    chat.draftInput.value = "draft"
    chat.draftPredatesAsk.value = true
    chat.draftInput.value = ""
    expect(chat.draftPredatesAsk.value).toBe(true)
  })
})
