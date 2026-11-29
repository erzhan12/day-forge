import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { defineComponent, nextTick, ref } from "vue"
import { mount } from "@vue/test-utils"
import type { TimeBlock } from "../src/types"
import { useBlockBoundaryAlarm } from "../src/composables/useBlockBoundaryAlarm"

function block(id: number, start: string, end: string): TimeBlock {
  return {
    id,
    title: `b${id}`,
    start_time: start,
    end_time: end,
    category: "work",
    is_completed: false,
    sort_order: id,
  }
}

describe("useBlockBoundaryAlarm", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date("2026-06-15T09:29:00.000Z"))
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it("fires onAlarm when the precise timeout elapses", async () => {
    const onAlarm = vi.fn()
    const nowMinutes = ref(569)
    const nowDate = ref("2026-06-15")
    const timeZone = ref("UTC")
    const blocks = ref([block(1, "09:30", "10:00")])

    const Harness = defineComponent({
      setup() {
        useBlockBoundaryAlarm({
          timeZone,
          nowMinutes,
          nowDate,
          getBlocks: () => blocks.value,
          onAlarm,
        })
        return {}
      },
      template: "<div />",
    })

    const wrapper = mount(Harness)
    await nextTick()
    await vi.advanceTimersByTimeAsync(120_000)
    expect(onAlarm).toHaveBeenCalled()
    wrapper.unmount()
  })
})