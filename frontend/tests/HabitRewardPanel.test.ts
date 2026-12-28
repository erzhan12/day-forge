import { flushPromises, mount } from "@vue/test-utils"
import { beforeEach, describe, expect, it, vi } from "vitest"

const requestJson = vi.fn()
vi.mock("../src/composables/useHttp", () => ({
  requestJson: (...args: unknown[]) => requestJson(...args),
}))

import HabitRewardPanel from "../src/components/settings/HabitRewardPanel.vue"
import type { HabitRewardLink, HabitRewardStatus, HabitRewardSteps } from "../src/types/habitReward"

const BASE = "/api/habit-reward"
const ITEMS = [
  { id: "d1", title: "Read", type: "daily" },
  { id: "h1", title: "Water", type: "habit" },
]

function link(overrides: Partial<HabitRewardLink> = {}): HabitRewardLink {
  return { id: 5, task_id: "d1", task_type: "daily", habit_id: 7, pause_reason: null, last: null, ...overrides }
}

function status(overrides: Partial<HabitRewardStatus> = {}): HabitRewardStatus {
  return {
    enabled: true, connected: true, paused: false, problem: null, habitica_zone_differs: false,
    reward_time_zone: null, last_checked_at: null, links: [], whoop: null, steps: null, ...overrides,
  }
}

function stepGoal(overrides: Partial<HabitRewardSteps> = {}): HabitRewardSteps {
  return { id: 9, goal: 3000, habit_id: 22, pause_reason: null, problem: null, last: null, ...overrides }
}

const ok = (data: unknown) => ({ ok: true, status: 200, data })
const calls = () => requestJson.mock.calls.map(([url, method, body]) => [url, method, body])
const at = (name: string) => `[data-testid="habit-reward-${name}"]`

/** Answers reads from `current`; the first write gets `answer`. */
async function render(current: HabitRewardStatus, answer?: unknown, habiticaUserId: string | null = "u1") {
  requestJson.mockImplementation(async (url: string, method: string) => {
    if (method !== "GET") return answer
    return url.endsWith("/items/") ? ok({ items: ITEMS }) : ok(current)
  })
  const wrapper = mount(HabitRewardPanel, { props: { timeZone: "Asia/Almaty", habiticaUserId } })
  await flushPromises()
  return wrapper
}

beforeEach(() => requestJson.mockReset())

describe("HabitRewardPanel", () => {
  it("is hidden while the server has the feature off", async () => {
    const wrapper = await render(status({ enabled: false }))
    expect(wrapper.find("section").exists()).toBe(false)
    expect(calls()).toHaveLength(1)
  })

  it("connects with a key, clears the field and then reads the items", async () => {
    const wrapper = await render(status({ connected: false }), ok(status()))
    expect(calls()).toHaveLength(1)
    await wrapper.get(at("key")).setValue(" reward credential ")
    await wrapper.get("form").trigger("submit")
    await flushPromises()
    expect(calls()).toContainEqual([`${BASE}/account/`, "POST", { api_key: "reward credential" }])
    expect(calls().at(-1)?.[0]).toBe(`${BASE}/items/`)
    expect(wrapper.find(at("key")).exists()).toBe(false)
  })

  it("creates a pair only after its confirmation", async () => {
    const wrapper = await render(status(), ok(status({ links: [link()] })))
    await wrapper.get(at("item")).setValue("d1")
    await wrapper.get(at("habit-id")).setValue("7")
    await wrapper.get("form").trigger("submit")
    expect(calls().every(([, method]) => method === "GET")).toBe(true)
    expect(wrapper.get(at("confirm")).text()).toContain("Read")
    expect(wrapper.get(at("confirm")).text()).toContain("cannot undo a completion")
    await wrapper.get(at("confirm-pair")).trigger("click")
    await flushPromises()
    expect(calls().at(-1)).toEqual([`${BASE}/links/`, "POST", { task_id: "d1", habit_id: 7 }])
    expect(wrapper.get(at("link")).text()).toContain("Read")
    expect(wrapper.findAll("option").map((option) => option.text())).not.toContain("Read")
  })

  it.each(["", "0", "-1", "1.5", "seven"])("does not accept %j as a habit ID", async (value) => {
    const wrapper = await render(status())
    await wrapper.get(at("item")).setValue("d1")
    await wrapper.get(at("habit-id")).setValue(value)
    expect(wrapper.get(at("add")).attributes("disabled")).toBeDefined()
  })

  it("keeps the typed pair and shows the server's reason when it is refused", async () => {
    const wrapper = await render(status(), { ok: false, status: 409, errors: { detail: "This habit ID already has a pair." } })
    await wrapper.get(at("item")).setValue("h1")
    await wrapper.get(at("habit-id")).setValue("7")
    await wrapper.get("form").trigger("submit")
    await wrapper.get(at("confirm-pair")).trigger("click")
    await flushPromises()
    expect(wrapper.get(at("error")).text()).toContain("already has a pair")
    expect((wrapper.get(at("habit-id")).element as HTMLInputElement).value).toBe("7")
  })

  it("shows the last result, warnings and a paused pair with Resume", async () => {
    const last = { date: "2026-12-21", state: "done" as const, problem: null, habit_name: "Reading", streak: 3, reward: null }
    const wrapper = await render(
      status({
        problem: "unavailable", habitica_zone_differs: true, reward_time_zone: "UTC",
        last_checked_at: "2026-12-21T20:00:00+00:00", links: [link({ last, pause_reason: "not_found" })],
      }),
      ok(status({ links: [link({ last })] })),
    )
    expect(wrapper.get(at("link")).text()).toContain("2026-12-21: done as “Reading”, streak 3.")
    expect(wrapper.get(at("status")).text()).toContain("2026-12-22 01:00")
    for (const name of ["problem", "habitica-zone", "zone"]) expect(wrapper.find(at(name)).exists()).toBe(true)
    await wrapper.get(at("resume")).trigger("click")
    await flushPromises()
    expect(calls().at(-1)?.slice(0, 2)).toEqual([`${BASE}/links/5/resume/`, "POST"])
    expect(wrapper.find(at("resume")).exists()).toBe(false)
  })

  it.each([
    [{ won: true, name: "Coffee", pieces_earned: 2, pieces_required: 5 }, "streak 3, won “Coffee” (2 of 5)."],
    [{ won: true, name: "Coffee", pieces_earned: 1, pieces_required: 1 }, "streak 3, won “Coffee”."],
    [{ won: true, name: null, pieces_earned: null, pieces_required: null }, "streak 3, won a reward."],
    [{ won: false, name: null, pieces_earned: null, pieces_required: null }, "streak 3, no reward."],
  ])("adds the reward result to the last result: %o", async (reward, text) => {
    const last = { date: "2026-12-21", state: "done" as const, problem: null, habit_name: "Reading", streak: 3, reward }
    const wrapper = await render(status({ links: [link({ last })] }))
    expect(wrapper.get(at("link")).text()).toContain(text)
  })

  it("asks for a new key when the old one was refused", async () => {
    const wrapper = await render(status({ paused: true, problem: "credentials" }))
    expect(wrapper.get(at("problem")).text()).toContain("refused the API key")
    expect(wrapper.get(at("connect")).text()).toBe("Save new key")
  })

  it("reads the items once Habitica is connected and drops them afterwards", async () => {
    const wrapper = await render(status(), undefined, null)
    expect(calls()).toHaveLength(1)
    expect(wrapper.text()).toContain("Connect Habitica to add pairs.")
    await wrapper.setProps({ habiticaUserId: "u1" })
    await flushPromises()
    expect(wrapper.findAll("option").map((option) => option.text())).toContain("Water")
    await wrapper.setProps({ habiticaUserId: null })
    expect(wrapper.find("select").exists()).toBe(false)
  })
})

describe("HabitRewardPanel WHOOP steps", () => {
  it("is hidden while the server has no WHOOP", async () => {
    expect((await render(status())).find(at("steps")).exists()).toBe(false)
  })

  it("adds a goal only after its confirmation, also without Habitica", async () => {
    const wrapper = await render(status({ whoop: "connected" }), ok(status({ whoop: "connected", steps: stepGoal() })), null)
    expect((wrapper.get(at("steps-goal")).element as HTMLInputElement).value).toBe("3000")
    expect(wrapper.get(at("steps-save")).attributes("disabled")).toBeDefined()
    await wrapper.get(at("steps-habit-id")).setValue("22")
    await wrapper.get(`${at("steps")} form`).trigger("submit")
    expect(calls().every(([, method]) => method === "GET")).toBe(true)
    expect(wrapper.get(at("steps-confirm")).text()).toContain("cannot undo a completion")
    await wrapper.get(at("steps-confirm-save")).trigger("click")
    await flushPromises()
    expect(calls().at(-1)).toEqual([`${BASE}/steps/`, "POST", { goal: 3000, habit_id: 22 }])
    expect(wrapper.get(at("steps")).text()).toContain("habit ID 22. Nothing sent yet.")
  })

  it.each(["", "0", "2.5", "100001"])("does not accept %j as a goal", async (value) => {
    const wrapper = await render(status({ whoop: "connected" }))
    await wrapper.get(at("steps-habit-id")).setValue("22")
    await wrapper.get(at("steps-goal")).setValue(value)
    expect(wrapper.get(at("steps-save")).attributes("disabled")).toBeDefined()
  })

  it("changes the goal of a saved pair without its habit ID", async () => {
    const wrapper = await render(
      status({ whoop: "connected", steps: stepGoal({ goal: 4000 }) }),
      ok(status({ whoop: "connected", steps: stepGoal({ goal: 5000 }) })),
    )
    expect((wrapper.get(at("steps-goal")).element as HTMLInputElement).value).toBe("4000")
    expect(wrapper.find(at("steps-habit-id")).exists()).toBe(false)
    await wrapper.get(at("steps-goal")).setValue("5000")
    await wrapper.get(`${at("steps")} form`).trigger("submit")
    await flushPromises()
    expect(calls().at(-1)).toEqual([`${BASE}/steps/`, "POST", { goal: 5000, habit_id: 22 }])
    expect(wrapper.get(at("steps")).text()).toContain("5000 steps")
  })

  it("shows a pause with Resume and the way to connect WHOOP again", async () => {
    const last = { date: "2026-12-28", state: "done" as const, problem: null, habit_name: "Walk", streak: 2, reward: null }
    const wrapper = await render(
      status({ whoop: "connected", steps: stepGoal({ pause_reason: "whoop_auth", last }) }),
      ok(status({ whoop: "connected", steps: stepGoal({ last }) })),
    )
    expect(wrapper.get(at("steps")).text()).toContain("2026-12-28: done as “Walk”, streak 2.")
    expect(wrapper.get(at("whoop-connect")).attributes("href")).toBe("/api/whoop/connect/")
    await wrapper.get(at("steps-resume")).trigger("click")
    await flushPromises()
    expect(calls().at(-1)?.slice(0, 2)).toEqual([`${BASE}/links/9/resume/`, "POST"])
    expect(wrapper.find(at("whoop-connect")).exists()).toBe(false)
  })

  it("shows a failed read and removes the goal", async () => {
    const wrapper = await render(
      status({ whoop: "connected", steps: stepGoal({ problem: "unavailable" }) }), ok(status({ whoop: "connected" })),
    )
    expect(wrapper.get(at("steps-problem")).text()).toContain("next check tries again")
    await wrapper.get(at("steps-remove")).trigger("click")
    await flushPromises()
    expect(calls().at(-1)?.slice(0, 2)).toEqual([`${BASE}/links/9/`, "DELETE"])
    expect(wrapper.find(at("steps-remove")).exists()).toBe(false)
  })

  it("says why a day was dropped", async () => {
    const last = { date: "2026-12-27", state: "cancelled" as const, problem: null, habit_name: null, streak: null, reward: null }
    const wrapper = await render(status({ whoop: "connected", steps: stepGoal({ last }) }))
    expect(wrapper.get(at("steps")).text()).toContain("2026-12-27: not sent, the goal was paused or disconnected.")
  })

  it("asks to connect WHOOP before a goal can be added", async () => {
    const wrapper = await render(status({ whoop: "disconnected" }))
    expect(wrapper.get(at("whoop-connect")).text()).toBe("Connect WHOOP")
    expect(wrapper.find(at("steps-goal")).exists()).toBe(false)
  })
})
