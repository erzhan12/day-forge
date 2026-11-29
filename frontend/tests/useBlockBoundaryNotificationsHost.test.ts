import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { defineComponent, nextTick, reactive, ref } from "vue"
import { mount } from "@vue/test-utils"
import type { TimeBlock } from "../src/types"
import { useBlockBoundaryNotificationsHost } from "../src/composables/useBlockBoundaryNotificationsHost"

const page = reactive<{
  component?: string
  props: { auth_user_id?: number | null; schedule_window?: { time_zone: string } }
}>({
  component: "Settings",
  props: { auth_user_id: 1, schedule_window: { time_zone: "UTC" } },
})

const nowMinutes = ref<number | null>(600)
const nowDate = ref<string | null>("2026-06-15")
const todayDate = ref("2026-06-15")

vi.mock("@inertiajs/vue3", () => ({
  usePage: () => page,
}))

vi.mock("../src/composables/useNowMinutes", () => ({
  useNowMinutes: () => ({
    nowMinutes,
    nowDate,
    todayDate,
    currentHHMM: ref("10:00"),
    tick: vi.fn(),
  }),
}))

const boundaryGetBlocks = vi.fn<() => TimeBlock[]>(() => [])

vi.mock("../src/composables/useSoundNotifications", () => ({
  useSoundNotifications: (
    _nowMinutes: unknown,
    _nowDate: unknown,
    getBlocks: () => TimeBlock[],
  ) => {
    boundaryGetBlocks.mockImplementation(getBlocks)
    return { resample: vi.fn() }
  },
}))

vi.mock("../src/composables/useDesktopNotifications", () => ({
  useDesktopNotifications: () => ({ resample: vi.fn() }),
}))

vi.mock("../src/composables/useBlockBoundaryAlarm", () => ({
  useBlockBoundaryAlarm: () => ({ reschedule: vi.fn() }),
}))

function block(id: number): TimeBlock {
  return {
    id,
    title: "work",
    start_time: "09:00",
    end_time: "10:00",
    category: "work",
    is_completed: false,
    sort_order: id,
  }
}

describe("useBlockBoundaryNotificationsHost", () => {
  beforeEach(() => {
    nowMinutes.value = 600
    nowDate.value = "2026-06-15"
    todayDate.value = "2026-06-15"
    boundaryGetBlocks.mockClear()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it("returns published blocks only while nowDate matches published date", async () => {
    let host!: ReturnType<typeof useBlockBoundaryNotificationsHost>
    const Harness = defineComponent({
      setup() {
        host = useBlockBoundaryNotificationsHost()
        return {}
      },
      template: "<div />",
    })

    const wrapper = mount(Harness)
    host.publishTodaySchedule("2026-06-15", [block(1)], "UTC")
    await nextTick()
    expect(boundaryGetBlocks()).toHaveLength(1)

    todayDate.value = "2026-06-16"
    nowDate.value = "2026-06-16"
    await nextTick()
    expect(boundaryGetBlocks()).toHaveLength(0)

    host.publishTodaySchedule("2026-06-16", [block(2)], "UTC")
    await nextTick()
    expect(boundaryGetBlocks()).toHaveLength(1)
    wrapper.unmount()
  })
})