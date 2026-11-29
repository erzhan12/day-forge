import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { defineComponent, nextTick } from "vue"
import { mount } from "@vue/test-utils"
import { SOUND_NOTIFICATIONS_KEY } from "../src/utils/soundNotificationStorage"
import { useSoundNotificationPrefs } from "../src/stores/soundNotificationPrefs"

describe("soundNotificationPrefs", () => {
  let store: Record<string, string>

  beforeEach(() => {
    store = {}
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => (k in store ? store[k] : null),
      setItem: (k: string, v: string) => {
        store[k] = v
      },
      removeItem: (k: string) => {
        delete store[k]
      },
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it("resyncs enabled from a storage event in another tab", async () => {
    const Harness = defineComponent({
      setup() {
        const { enabled } = useSoundNotificationPrefs()
        return { enabled }
      },
      template: "<div />",
    })

    const wrapper = mount(Harness)
    expect(wrapper.vm.enabled).toBe(false)

    store[SOUND_NOTIFICATIONS_KEY] = JSON.stringify(true)
    window.dispatchEvent(
      new StorageEvent("storage", {
        key: SOUND_NOTIFICATIONS_KEY,
        newValue: JSON.stringify(true),
      }),
    )
    await nextTick()
    expect(wrapper.vm.enabled).toBe(true)
    wrapper.unmount()
  })
})