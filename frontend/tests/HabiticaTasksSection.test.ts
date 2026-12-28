import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { mount, type VueWrapper } from "@vue/test-utils"
import { nextTick } from "vue"

import HabiticaTasksSection from "../src/components/HabiticaTasksSection.vue"
import { AddToDayKey } from "../src/composables/useAddToDay"
import type { HabiticaTask } from "../src/types/habitica"

const DAILY: HabiticaTask = {
  id: "d1",
  title: "Floss",
  type: "daily",
  due_date: null,
  completed: false,
}

const TODO: HabiticaTask = {
  id: "t1",
  title: "Buy milk",
  type: "todo",
  due_date: "2026-08-23",
  completed: false,
}

describe("HabiticaTasksSection", () => {
  it("renders titles without Daily/Todo type badges", () => {
    const wrapper = mount(HabiticaTasksSection, {
      props: { tasks: [DAILY, TODO], loading: false, error: null },
    })
    expect(wrapper.findAll('[data-testid="habitica-task"]')).toHaveLength(2)
    expect(wrapper.text()).toContain("Floss")
    expect(wrapper.text()).toContain("Buy milk")
    expect(wrapper.find(".habitica-type").exists()).toBe(false)
    expect(wrapper.text()).not.toContain("Daily")
    expect(wrapper.text()).not.toContain("Todo")
  })

  it("asks to open Habitica only while its new day is due", async () => {
    const wrapper = mount(HabiticaTasksSection, {
      props: { tasks: [], loading: false, error: null, newDayDue: true },
    })
    expect(wrapper.get('[data-testid="habitica-new-day"]').text()).toContain("Open Habitica")
    await wrapper.setProps({ newDayDue: false })
    expect(wrapper.find('[data-testid="habitica-new-day"]').exists()).toBe(false)
  })

  it("lists the habit-reward results of the day", () => {
    const won = { won: true, name: "Coffee", pieces_earned: 2, pieces_required: 5 }
    const wrapper = mount(HabiticaTasksSection, {
      props: {
        tasks: [], loading: false, error: null,
        habitRewards: [
          { habit_name: "Read", reward: won },
          { habit_name: "Run", reward: { ...won, pieces_earned: 1, pieces_required: 1 } },
          { habit_name: null, reward: { ...won, name: null, pieces_earned: null, pieces_required: null } },
          { habit_name: "Water", reward: { won: false, name: null, pieces_earned: null, pieces_required: null } },
        ],
      },
    })
    expect(wrapper.findAll('[data-testid="habitica-reward"]').map((row) => row.text())).toEqual([
      "🎁 Read: Coffee, 2 of 5",
      "🎁 Run: Coffee",
      "🎁 Habit: reward won",
      "Water: no reward",
    ])
  })

  it("shows no reward list without results", () => {
    const wrapper = mount(HabiticaTasksSection, { props: { tasks: [DAILY], loading: false, error: null } })
    expect(wrapper.find('[data-testid="habitica-rewards"]').exists()).toBe(false)
  })

  it("keeps loaded tasks visible and actionable beside a refresh error", async () => {
    const wrapper = mount(HabiticaTasksSection, {
      props: { tasks: [DAILY], loading: false, error: "Habitica service unavailable." },
    })
    expect(wrapper.find(".habitica-error").text()).toContain("unavailable")
    expect(wrapper.findAll('[data-testid="habitica-task"]')).toHaveLength(1)
    expect(wrapper.find(".habitica-empty").exists()).toBe(false)
    await wrapper.find(".habitica-retry").trigger("click")
    await wrapper.find('[data-testid="habitica-complete"]').trigger("change")
    expect(wrapper.emitted("retry")).toHaveLength(1)
    expect(wrapper.emitted("complete")).toEqual([["d1"]])
  })

  it("shows only the error when a new date has no loaded tasks", () => {
    const wrapper = mount(HabiticaTasksSection, {
      props: { tasks: [], loading: false, error: "Habitica service unavailable." },
    })
    expect(wrapper.find(".habitica-error").exists()).toBe(true)
    expect(wrapper.find(".habitica-empty").exists()).toBe(false)
    expect(wrapper.find(".habitica-skeleton").exists()).toBe(false)
  })

  it("keeps loaded tasks visible during a background refresh", () => {
    const wrapper = mount(HabiticaTasksSection, {
      props: { tasks: [TODO], loading: true, error: null },
    })
    expect(wrapper.findAll('[data-testid="habitica-task"]')).toHaveLength(1)
    expect(wrapper.find(".habitica-skeleton").exists()).toBe(false)
  })

  it("does not paint the empty copy on the skeleton during the first load", () => {
    const wrapper = mount(HabiticaTasksSection, { props: { tasks: [], loading: true, error: null } })
    expect(wrapper.find(".habitica-skeleton").exists()).toBe(true)
    expect(wrapper.find(".habitica-empty").exists()).toBe(false)
  })

  it("keeps the last completed row mounted, locked, while it leaves", async () => {
    const wrapper = mount(HabiticaTasksSection, {
      props: { tasks: [DAILY], loading: false, error: null },
      global: { stubs: { transition: false, "transition-group": false } },
    })
    const box = wrapper.get<HTMLInputElement>('[data-testid="habitica-complete"]')
    expect(box.classes()).toContain("df-checkbox")
    box.element.checked = true
    await box.trigger("change")
    await wrapper.setProps({ tasks: [] })
    const leaving = wrapper.findAll('[data-testid="habitica-task"]')
    expect(leaving).toHaveLength(1)
    // The "df-task" TransitionGroup name is what the app.css leave rules key on.
    expect(leaving[0].classes()).toContain("df-task-leave-active")
    expect(leaving[0].get<HTMLInputElement>("input").element.checked).toBe(true)
    expect(leaving[0].get<HTMLInputElement>("input").element.disabled).toBe(true)
    expect(wrapper.emitted("complete")).toEqual([["d1"]])
  })

  it("restores a row after a failed completion as a fresh unchecked control", async () => {
    const wrapper = mount(HabiticaTasksSection, {
      props: { tasks: [DAILY, TODO], loading: false, error: null },
      global: { stubs: { transition: false, "transition-group": false } },
    })
    const box = wrapper.get<HTMLInputElement>('[data-testid="habitica-complete"]')
    box.element.checked = true
    await box.trigger("change")
    await wrapper.setProps({ tasks: [TODO] })
    await wrapper.setProps({ tasks: [DAILY, TODO], error: "Could not complete the task." })
    const live = wrapper.findAll('[data-testid="habitica-complete"]').filter((c) => !(c.element as HTMLInputElement).disabled)
    expect(live).toHaveLength(2)
    const restored = live.find((c) => c.attributes("aria-label") === "Complete Habitica task: Floss")!
    expect((restored.element as HTMLInputElement).checked).toBe(false)
    await restored.trigger("change")
    expect(wrapper.emitted("complete")).toEqual([["d1"], ["d1"]])
  })
})

describe("HabiticaTasksSection Daily health", () => {
  let wrapper: VueWrapper | null = null
  const row = (index = 0) => wrapper!.findAll('[data-testid="habitica-task"]')[index]
  const tip = () => document.querySelector(".hint-tip")?.textContent ?? null

  async function open(tasks: HabiticaTask[], provide = {}) {
    wrapper = mount(HabiticaTasksSection, {
      props: { tasks, loading: false, error: null },
      global: { provide, stubs: { transition: true } },
      attachTo: document.body,
    })
    // The tooltip attaches to the row once it is mounted.
    await nextTick()
  }

  beforeEach(() => { vi.useFakeTimers() })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    vi.useRealTimers()
  })

  it("marks only dailies with a value", async () => {
    await open([
      { ...DAILY, value: -14.1, streak: 6 },
      { ...DAILY, id: "d2", value: null, streak: 6 },
      { ...DAILY, id: "d3" },
      { ...TODO, value: -14.1, streak: 6 },
    ])
    expect(row(0).attributes("data-tier")).toBe("red")
    for (const index of [1, 2, 3]) {
      expect(row(index).attributes("data-tier")).toBeUndefined()
      expect(row(index).find('[data-testid="habitica-streak"]').exists()).toBe(false)
      expect(row(index).find(".sr-only").exists()).toBe(false)
      expect(row(index).get("input").attributes("aria-describedby")).toBeUndefined()
    }
  })

  it("shows the streak from two days on", async () => {
    await open([null, 0, 1, 2, 41].map((streak, index) => ({ ...DAILY, id: `d${index}`, value: 3.4, streak })))
    const shown = [0, 1, 2, 3, 4].map((index) => {
      const streak = row(index).find('[data-testid="habitica-streak"]')
      return streak.exists() ? streak.text() : null
    })
    expect(shown).toEqual([null, null, null, "2d", "41d"])
    expect(row(2).get(".sr-only").text()).toBe("Steady, value 3.4")
    expect(row(3).get(".sr-only").text()).toBe("Steady, value 3.4, streak 2")
  })

  it("names the tier for assistive technology", async () => {
    await open([{ ...DAILY, value: -14.08, streak: 6 }])
    const label = row().get(".sr-only")
    expect(label.text()).toBe("Struggling, value -14.1, streak 6")
    expect(row().get("input").attributes("aria-describedby")).toBe(label.attributes("id"))
    expect(row().get('[data-testid="habitica-streak"]').attributes("aria-hidden")).toBe("true")
  })

  it("shows a tooltip for the row and for keyboard focus", async () => {
    await open([{ ...DAILY, value: 3.4, streak: 6 }, { ...DAILY, id: "d2", value: -14.1, streak: 1 }])
    await row(0).trigger("mouseenter")
    await vi.advanceTimersByTimeAsync(300)
    expect(tip()).toBe("Steady · value 3.4 · streak 6")
    await row(0).trigger("mouseleave")
    expect(tip()).toBeNull()

    const checkbox = row(1).get("input")
    const matches = vi.spyOn(checkbox.element, "matches").mockReturnValue(true)
    await checkbox.trigger("focus")
    await vi.advanceTimersByTimeAsync(0)
    expect(tip()).toBe("Struggling · value -14.1")
    await checkbox.trigger("blur")
    expect(tip()).toBeNull()

    // A mouse click focuses the checkbox without :focus-visible.
    matches.mockReturnValue(false)
    await checkbox.trigger("focus")
    await vi.advanceTimersByTimeAsync(300)
    expect(tip()).toBeNull()
  })

  it("gives way to the tooltip of the Add to day button", async () => {
    await open([{ ...DAILY, value: 3.4, streak: 6 }], {
      [AddToDayKey as symbol]: { stateOf: () => "idle", activate: vi.fn() },
    })
    const button = row().get('[data-testid="add-to-day"]')
    await row().trigger("mouseenter")
    await vi.advanceTimersByTimeAsync(300)
    await button.trigger("mouseover")
    await button.trigger("mouseenter")
    await vi.advanceTimersByTimeAsync(300)
    expect([...document.querySelectorAll(".hint-tip")].map((el) => el.textContent)).toEqual(["Add to day"])

    await button.trigger("mouseout")
    await button.trigger("mouseleave")
    await vi.advanceTimersByTimeAsync(300)
    expect(tip()).toBe("Steady · value 3.4 · streak 6")
  })

  it("stays closed when the pointer enters the row on the Add to day button", async () => {
    await open([{ ...DAILY, value: 3.4, streak: 6 }], {
      [AddToDayKey as symbol]: { stateOf: () => "idle", activate: vi.fn() },
    })
    // Browsers send the bubbling "mouseover" before the row's "mouseenter".
    const button = row().get('[data-testid="add-to-day"]')
    await button.trigger("mouseover")
    await row().trigger("mouseenter")
    await button.trigger("mouseenter")
    await vi.advanceTimersByTimeAsync(300)
    expect([...document.querySelectorAll(".hint-tip")].map((el) => el.textContent)).toEqual(["Add to day"])
  })

  it("gives each tier its own colour and keeps neutral quiet", () => {
    const source = readFileSync(resolve(__dirname, "../src/components/HabiticaTasksSection.vue"), "utf-8")
    const colours = [...source.matchAll(/data-tier="(\w+)"\] \{ --habitica-tier: var\(--hh-([\w-]+)\)/g)]
    expect(Object.fromEntries(colours.map(([, tier, token]) => [tier, token]))).toEqual({
      darkred: "darkred", red: "red", orange: "orange", yellow: "neutral-quiet",
      green: "green", lightblue: "lightblue", brightblue: "brightblue",
    })
  })
})
