import { beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount } from "@vue/test-utils"

const mocks = vi.hoisted(() => ({ reload: vi.fn(), requestJson: vi.fn() }))
vi.mock("@inertiajs/vue3", () => ({ router: { reload: mocks.reload } }))
vi.mock("../src/composables/useHttp", () => ({ requestJson: mocks.requestJson }))

import PlanningRulesEditor from "../src/components/settings/PlanningRulesEditor.vue"

function mountEditor() {
  const wrapper = mount(PlanningRulesEditor, {
    props: { planning: { lead_minutes: 120, morning_time: "09:00" } },
  })
  const lead = wrapper.get<HTMLInputElement>('input[type="number"]')
  const morning = wrapper.get<HTMLInputElement>('input[type="time"]')
  const save = async () => {
    await wrapper.get("button").trigger("click")
    await flushPromises()
  }
  return { wrapper, lead, morning, save }
}

beforeEach(() => {
  mocks.reload.mockReset()
  mocks.requestJson.mockReset()
})

describe("PlanningRulesEditor", () => {
  it("saves both values and reloads only its own prop", async () => {
    mocks.requestJson.mockResolvedValueOnce({ ok: true })
    const { wrapper, lead, morning, save } = mountEditor()
    expect([lead.element.value, morning.element.value]).toEqual(["120", "09:00"])
    await lead.setValue("45")
    await morning.setValue("08:30")
    await save()
    expect(mocks.requestJson).toHaveBeenCalledWith("/api/user/schedule-settings/", "PATCH", {
      planning_lead_minutes: 45,
      planning_morning_time: "08:30",
    })
    expect(mocks.reload).toHaveBeenCalledWith({ only: ["planning_settings"] })
    expect(wrapper.get('[role="status"]').text()).toBe("Planning rules saved.")
  })

  it.each(["", "-1", "1441", "1.5"])("rejects %j minutes without a request", async (value) => {
    const { wrapper, lead, save } = mountEditor()
    await lead.setValue(value)
    await save()
    expect(mocks.requestJson).not.toHaveBeenCalled()
    expect(wrapper.get('[role="alert"]').text()).toContain("from 0 to 1440")
  })

  it("rejects an empty morning time without a request", async () => {
    const { wrapper, morning, save } = mountEditor()
    await morning.setValue("")
    await save()
    expect(mocks.requestJson).not.toHaveBeenCalled()
    expect(wrapper.get('[role="alert"]').text()).toBe("Use HH:MM format.")
  })

  it("shows a server error and returns to the saved values", async () => {
    mocks.requestJson.mockResolvedValueOnce({ ok: false, errors: { detail: "Try again." } })
    const { wrapper, lead, save } = mountEditor()
    await lead.setValue("45")
    await save()
    expect(wrapper.get('[role="alert"]').text()).toBe("Try again.")
    expect(lead.element.value).toBe("120")
    expect(mocks.reload).not.toHaveBeenCalled()
  })

  it("follows a changed prop", async () => {
    const { wrapper, lead, morning } = mountEditor()
    await wrapper.setProps({ planning: { lead_minutes: 30, morning_time: "07:15" } })
    expect([lead.element.value, morning.element.value]).toEqual(["30", "07:15"])
  })
})
