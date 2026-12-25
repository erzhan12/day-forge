// CommandBar tests after the feature-0007 rewrite. The component is now
// the bottom-dock chat surface backed by `useChat`; the previous
// the single-shot command consumer has been retired.

import { ScheduleDisabledKey } from "../src/composables/scheduleContext"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { flushPromises, mount, VueWrapper } from "@vue/test-utils"
import { nextTick, reactive, ref } from "vue"
import { clearLocalStorage } from "./helpers/storage"

const setActiveDate = vi.fn()
const clearThread = vi.fn()
const submitInput = vi.fn<(text: string, pushUndo: unknown, options?: { command?: boolean }) => string>(() => "sent")
const queue = ref<{ id: number; text: string }[]>([])
const failedTurn = ref<{ text: string; intentAction: string; kind: string } | null>(null)
const draftPredatesAsk = ref(false)
const removeQueued = vi.fn()
const setQueueFrozen = vi.fn()
const retryFailed = vi.fn()
const skipFailed = vi.fn()
const startNewChat = vi.fn()
const recoverPending = vi.fn()
const discardPending = vi.fn()
const cancelPendingIntent = vi.fn()
const hasPendingIntent = ref(false)
const hasPendingRequest = ref(false)
const pendingRequestText = ref("Add Smoke")
const copyableRequestText = ref("")
const isProcessing = ref(false)
const lastError = ref<string | null>(null)
const pendingAsk = ref<string | null>(null)
const apiHealthy = ref(true)
const draftInput = ref("")
const messages = ref<
  {
    role: "user" | "assistant"
    content: string
    ask: string | null
    explanation: string | null
    ts: number
  }[]
>([])
const page = reactive<{
  props: {
    ui_preferences: {
      theme: string
      chat_suggestions?: string[]
    }
  }
}>({
  props: {
    ui_preferences: {
      theme: "classic",
    },
  },
})

vi.mock("../src/composables/useChat", () => ({
  useChat: () => ({
    messages,
    isProcessing,
    lastError,
    pendingAsk,
    apiHealthy,
    draftInput,
    setActiveDate,
    clearThread,
    submitInput,
    queue,
    failedTurn,
    draftPredatesAsk,
    removeQueued,
    setQueueFrozen,
    retryFailed,
    skipFailed,
    startNewChat,
    recoverPending,
    discardPending,
    cancelPendingIntent,
    hasPendingIntent,
    hasPendingRequest,
    pendingRequestText,
    copyableRequestText,
  }),
}))

vi.mock("@inertiajs/vue3", () => ({
  usePage: () => page,
  router: { reload: vi.fn() },
}))

import CommandBar from "../src/components/CommandBar.vue"
import ChatResultChip from "../src/components/ChatResultChip.vue"
import { DEFAULT_CHAT_SUGGESTIONS } from "../src/utils/chatSuggestions"

let wrapper: VueWrapper | null = null

function mountBar(overrides: Record<string, unknown> = {}) {
  wrapper = mount(CommandBar, {
    props: {
      date: "2026-04-18",
      pushUndo: vi.fn(),
      variant: "dock" as const,
      ...overrides,
    },
    attachTo: document.body,
  })
  return wrapper
}

describe("CommandBar (chat dock)", () => {
  it("exposes cancellation for a saved intent and disables it during transport", async () => {
    hasPendingIntent.value = true
    const bar = mountBar()
    // It cancels a clarification, not an in-flight network request.
    expect(bar.get('[data-testid="chat-cancel-intent"]').text()).toBe("Cancel clarification")
    await bar.get('[data-testid="chat-cancel-intent"]').trigger("click")
    expect(cancelPendingIntent).toHaveBeenCalledWith(bar.props("pushUndo"))
    hasPendingRequest.value = true
    await nextTick()
    expect(bar.get('[data-testid="chat-cancel-intent"]').attributes("disabled")).toBeDefined()
  })

  beforeEach(() => {
    vi.clearAllMocks()
    isProcessing.value = false
    hasPendingRequest.value = false
    hasPendingIntent.value = false
    lastError.value = null
    pendingAsk.value = null
    apiHealthy.value = true
    draftInput.value = ""
    messages.value = []
    queue.value = []
    failedTurn.value = null
    draftPredatesAsk.value = false
    submitInput.mockReturnValue("sent")
    page.props.ui_preferences = {
      theme: "classic",
    }
  })

  it("shows the unresolved request and recovery control while preventing a new turn or clear", async () => {
    hasPendingRequest.value = true
    const bar = mountBar()
    expect(bar.text()).toContain("Previous request: Add Smoke")
    expect((bar.get('[data-testid="chat-input"]').element as HTMLTextAreaElement).disabled).toBe(true)
    await bar.get('[data-testid="chat-recover"]').trigger("click")
    expect(recoverPending).toHaveBeenCalledWith(bar.props("pushUndo"))
    expect(submitInput).not.toHaveBeenCalled()
  })

  it("discards an unconfirmed request only after an explicit confirmation", async () => {
    hasPendingRequest.value = true
    const bar = mountBar()
    expect(bar.find('[data-testid="chat-discard-confirm"]').exists()).toBe(false)
    await bar.get('[data-testid="chat-discard"]').trigger("click")
    expect(discardPending).not.toHaveBeenCalled()
    expect(bar.get('[data-testid="chat-discard-warning"]').text()).toMatch(/already (have )?been applied/i)
    await bar.get('[data-testid="chat-discard-confirm"]').trigger("click")
    expect(discardPending).toHaveBeenCalledTimes(1)
    hasPendingRequest.value = false
    await nextTick()
    expect(bar.find('[data-testid="chat-discard"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-discard-confirm"]').exists()).toBe(false)
  })

  it("keeps the request when the discard confirmation is cancelled", async () => {
    hasPendingRequest.value = true
    const bar = mountBar()
    await bar.get('[data-testid="chat-discard"]').trigger("click")
    await bar.get('[data-testid="chat-discard-cancel"]').trigger("click")
    expect(discardPending).not.toHaveBeenCalled()
    expect(bar.find('[data-testid="chat-discard-confirm"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-discard"]').exists()).toBe(true)
    expect(document.activeElement).toBe(bar.get('[data-testid="chat-discard"]').element)
  })

  it("moves focus into the confirmation and hides discard while the request is in flight", async () => {
    hasPendingRequest.value = true
    const bar = mountBar()
    await bar.get('[data-testid="chat-discard"]').trigger("click")
    await nextTick()
    expect(document.activeElement).toBe(bar.get('[data-testid="chat-discard-cancel"]').element)
    isProcessing.value = true
    await nextTick()
    expect(bar.find('[data-testid="chat-discard"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-discard-confirm"]').exists()).toBe(false)
  })

  describe("copying an unconfirmed request", () => {
    const TEXT = "Add Smoke\nat 14:00"
    const copyBtn = (bar: VueWrapper) => bar.find('[data-testid="chat-copy-request"]')
    const feedback = (bar: VueWrapper) => bar.find('[data-testid="chat-copy-status"]')

    function stubClipboard(writeText: (text: string) => Promise<void>) {
      vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } })
    }
    function storeRequest(text: string) {
      hasPendingRequest.value = text !== ""
      pendingRequestText.value = text
      copyableRequestText.value = text
    }

    beforeEach(() => storeRequest(TEXT))
    afterEach(() => {
      vi.useRealTimers()
      storeRequest("")
      pendingRequestText.value = "Add Smoke"
    })

    it("copies the exact text and keeps the request and the input", async () => {
      vi.useFakeTimers()
      const writeText = vi.fn().mockResolvedValue(undefined)
      stubClipboard(writeText)
      const bar = mountBar()
      expect(feedback(bar).text()).toBe("")
      await copyBtn(bar).trigger("click")
      await flushPromises()
      expect(writeText).toHaveBeenCalledExactlyOnceWith(TEXT)
      expect(feedback(bar).text()).toBe("Copied")
      expect(discardPending).not.toHaveBeenCalled()
      expect(draftInput.value).toBe("")
      vi.advanceTimersByTime(2000)
      await nextTick()
      expect(feedback(bar).text()).toBe("")
    })

    it("stays available while the discard confirmation is open and the schedule is busy", async () => {
      wrapper = mount(CommandBar, {
        props: { date: "2026-04-18", pushUndo: vi.fn(), variant: "dock" as const },
        global: { provide: { [ScheduleDisabledKey as symbol]: ref(true) } },
        attachTo: document.body,
      })
      await wrapper.get('[data-testid="chat-discard"]').trigger("click")
      expect(copyBtn(wrapper).exists()).toBe(true)
      expect(copyBtn(wrapper).attributes("disabled")).toBeUndefined()
      expect(copyBtn(wrapper).element.closest('[role="alertdialog"]')).toBeNull()
    })

    it("is hidden in flight, without a stored request, and for a generated request", async () => {
      const bar = mountBar()
      expect(copyBtn(bar).exists()).toBe(true)
      isProcessing.value = true
      await nextTick()
      expect(copyBtn(bar).exists()).toBe(false)
      isProcessing.value = false
      copyableRequestText.value = ""
      await nextTick()
      expect(copyBtn(bar).exists()).toBe(false)
      expect(bar.find('[data-testid="chat-discard"]').exists()).toBe(true)
      storeRequest("")
      await nextTick()
      expect(copyBtn(bar).exists()).toBe(false)
    })

    it.each(["missing", "rejected"])("selects only the request text when the clipboard is %s", async (mode) => {
      vi.useFakeTimers()
      if (mode === "rejected") stubClipboard(vi.fn().mockRejectedValue(new Error("denied")))
      const bar = mountBar()
      await copyBtn(bar).trigger("click")
      await flushPromises()
      expect(window.getSelection()?.toString()).toBe(TEXT)
      expect(feedback(bar).text()).toBe("Copy the selected text manually")
      vi.advanceTimersByTime(10_000)
      await nextTick()
      expect(feedback(bar).text()).toBe("Copy the selected text manually")
      storeRequest("Another request")
      await nextTick()
      expect(feedback(bar).text()).toBe("")
    })

    it("ignores a late clipboard answer after the request changes", async () => {
      const settle: { resolve: () => void; reject: (e: Error) => void }[] = []
      stubClipboard(() => new Promise<void>((resolve, reject) => { settle.push({ resolve, reject }) }))
      window.getSelection()?.removeAllRanges()
      const bar = mountBar()

      // Discarded, then another request is stored.
      await copyBtn(bar).trigger("click")
      storeRequest("")
      await nextTick()
      storeRequest("Another request")
      await nextTick()
      settle[0].resolve()
      await flushPromises()
      expect(feedback(bar).text()).toBe("")

      // A date change swaps in a request with the same text.
      await copyBtn(bar).trigger("click")
      await bar.setProps({ date: "2026-04-19" })
      settle[1].reject(new Error("denied"))
      await flushPromises()
      expect(feedback(bar).text()).toBe("")
      expect(window.getSelection()?.toString()).toBe("")
    })

    it("follows only the latest click and stops on unmount", async () => {
      const settle: { resolve: () => void; reject: (e: Error) => void }[] = []
      stubClipboard(() => new Promise<void>((resolve, reject) => { settle.push({ resolve, reject }) }))
      window.getSelection()?.removeAllRanges()
      const bar = mountBar()
      await copyBtn(bar).trigger("click")
      await copyBtn(bar).trigger("click")
      settle[1].resolve()
      settle[0].reject(new Error("denied"))
      await flushPromises()
      expect(feedback(bar).text()).toBe("Copied")

      await copyBtn(bar).trigger("click")
      const setTimeoutSpy = vi.spyOn(globalThis, "setTimeout")
      bar.unmount()
      wrapper = null
      settle[2].resolve()
      await Promise.resolve()
      await Promise.resolve()
      expect(setTimeoutSpy).not.toHaveBeenCalled()
      setTimeoutSpy.mockRestore()
    })
  })

  it("hides the recovery control while the request is still in flight", async () => {
    hasPendingRequest.value = true
    isProcessing.value = true
    const bar = mountBar()
    expect(bar.find('[data-testid="chat-recover"]').exists()).toBe(false)
    isProcessing.value = false
    await nextTick()
    expect(bar.find('[data-testid="chat-recover"]').exists()).toBe(true)
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    clearLocalStorage()
    vi.unstubAllGlobals()
    vi.clearAllMocks()
  })

  it("registers the active date on mount", () => {
    mountBar()
    expect(setActiveDate).toHaveBeenCalledWith("2026-04-18")
  })

  it("reports dock resizing and disconnects its observer on unmount", () => {
    let resized = () => {}
    const observe = vi.fn()
    const disconnect = vi.fn()
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: () => void) { resized = callback }
      observe = observe
      disconnect = disconnect
    })
    const bar = mountBar()
    expect(observe).toHaveBeenCalledWith(bar.element)
    expect(bar.emitted("height-change")).toEqual([[0]])

    const bounds = vi.spyOn(bar.element, "getBoundingClientRect")
    bounds.mockReturnValue({ height: 240 } as DOMRect)
    resized()
    bounds.mockReturnValue({ height: 360 } as DOMRect)
    resized()
    expect(bar.emitted("height-change")).toEqual([[0], [240], [360]])

    bar.unmount()
    wrapper = null
    expect(disconnect).toHaveBeenCalledOnce()
  })

  describe.each(["dock", "sidebar"] as const)(
    "configurable suggestions (%s)",
    (variant) => {
      const customSuggestions = [
        "Move lunch later",
        "Protect focus time",
        "Review tomorrow",
      ]

      function mount4a(
        suggestions?: string[],
        overrides: Record<string, unknown> = {},
      ) {
        page.props.ui_preferences = {
          theme: "dark_4a",
          ...(suggestions === undefined ? {} : { chat_suggestions: suggestions }),
        }
        return mountBar({ variant, ...overrides })
      }

      it("renders saved custom suggestions in persisted order", () => {
        const w = mount4a(customSuggestions)
        expect(
          w.findAll(".suggestions button").map((button) => button.text()),
        ).toEqual(customSuggestions)
      })

      it("renders no suggestion chip wrapper for a saved empty list", () => {
        const w = mount4a([])
        expect(w.find(".suggestions").exists()).toBe(false)
        expect(w.find('[data-testid="chat-result-chip"]').exists()).toBe(false)
      })

      it("falls back to defaults when suggestions are missing", () => {
        const w = mount4a()
        expect(
          w.findAll(".suggestions button").map((button) => button.text()),
        ).toEqual([...DEFAULT_CHAT_SUGGESTIONS])
      })

      it("submits a selected suggestion immediately", async () => {
        const pushUndo = vi.fn()
        const w = mount4a(customSuggestions, { pushUndo })

        await w.findAll(".suggestions button")[1].trigger("click")
        await nextTick()

        expect(submitInput).toHaveBeenCalledTimes(1)
        expect(submitInput).toHaveBeenCalledWith(
          "Protect focus time",
          pushUndo,
          { command: true },
        )
        expect(
          (w.find("textarea.command-input").element as HTMLTextAreaElement).value,
        ).toBe("")
        expect(w.findAll(".suggestions button")).toHaveLength(
          customSuggestions.length,
        )
      })

      it("keeps an unsent draft when a suggestion is selected", async () => {
        const w = mount4a(customSuggestions)
        await w.find("textarea.command-input").setValue("Keep this draft")

        await w.findAll(".suggestions button")[0].trigger("click")
        await nextTick()

        expect(submitInput).toHaveBeenCalledTimes(1)
        expect(submitInput).toHaveBeenCalledWith(
          "Move lunch later",
          expect.any(Function),
          { command: true },
        )
        expect(draftInput.value).toBe("Keep this draft")
      })

      it("keeps suggestions available while processing, because they can queue", async () => {
        const w = mount4a(customSuggestions)
        await w.find("textarea.command-input").setValue("Keep this draft")
        isProcessing.value = true
        await nextTick()

        const buttons = w.findAll(".suggestions button")
        expect(buttons).toHaveLength(customSuggestions.length)
        buttons.forEach((button) => {
          expect(button.attributes("disabled")).toBeUndefined()
        })
      })

      it("disables suggestions while the schedule is disabled", () => {
        page.props.ui_preferences = {
          theme: "dark_4a",
          chat_suggestions: customSuggestions,
        }
        const w = mount(CommandBar, {
          props: {
            date: "2026-04-18",
            pushUndo: vi.fn(),
            variant,
          },
          global: { provide: { [ScheduleDisabledKey]: ref(true) } },
          attachTo: document.body,
        })
        wrapper = w

        const buttons = w.findAll(".suggestions button")
        expect(buttons).toHaveLength(customSuggestions.length)
        buttons.forEach((button) => {
          expect(button.attributes("disabled")).toBeDefined()
        })
      })

      it("does not replace a draft when a disabled suggestion is emitted", () => {
        page.props.ui_preferences = {
          theme: "dark_4a",
          chat_suggestions: customSuggestions,
        }
        draftInput.value = "Keep this draft"
        const w = mount(CommandBar, {
          props: {
            date: "2026-04-18",
            pushUndo: vi.fn(),
            variant,
          },
          global: { provide: { [ScheduleDisabledKey]: ref(true) } },
          attachTo: document.body,
        })
        wrapper = w

        const buttons = w.findAll(".suggestions button")
        expect(buttons).toHaveLength(customSuggestions.length)
        const suggestionChip = w
          .findAllComponents(ChatResultChip)
          .find((chip) => chip.props("showSuggestions") === true)
        expect(suggestionChip).toBeDefined()

        suggestionChip!.vm.$emit("suggestion", customSuggestions[0])

        expect(submitInput).not.toHaveBeenCalled()
        expect(draftInput.value).toBe("Keep this draft")
      })

      it("restores minimum textarea height after submitting a long suggestion", async () => {
        const longSuggestion =
          "Protect a long uninterrupted focus block and move every flexible task around it"
        const w = mount4a([longSuggestion])
        const textarea = w.find("textarea.command-input")
          .element as HTMLTextAreaElement
        Object.defineProperty(textarea, "scrollHeight", {
          configurable: true,
          get: () => 20,
        })

        await w.find(".suggestions button").trigger("click")
        await nextTick()

        expect(textarea.value).toBe("")
        expect(textarea.style.height).toBe(variant === "dock" ? "20px" : "120px")
      })

      it("keeps custom suggestions when the date changes", async () => {
        const w = mount4a(customSuggestions)
        await w.setProps({ date: "2026-04-19" })

        expect(setActiveDate).toHaveBeenLastCalledWith("2026-04-19")
        expect(
          w.findAll(".suggestions button").map((button) => button.text()),
        ).toEqual(customSuggestions)
      })

      it("keeps custom suggestions when the thread is cleared", async () => {
        messages.value = [
          {
            role: "user",
            content: "hello",
            ask: null,
            explanation: null,
            ts: 1,
          },
        ]
        const w = mount4a(customSuggestions)
        await w.find('[data-testid="chat-clear"]').trigger("click")

        expect(clearThread).toHaveBeenCalledOnce()
        expect(
          w.findAll(".suggestions button").map((button) => button.text()),
        ).toEqual(customSuggestions)
      })

      it("restores the same custom suggestions after a reactive theme change", async () => {
        const w = mount4a(customSuggestions)
        page.props.ui_preferences.theme = "classic"
        await nextTick()
        expect(w.find(".suggestions").exists()).toBe(false)

        page.props.ui_preferences.theme = "dark_4a"
        await nextTick()
        expect(
          w.findAll(".suggestions button").map((button) => button.text()),
        ).toEqual(customSuggestions)
      })

      it("hides suggestions outside dark_4a", () => {
        page.props.ui_preferences = {
          theme: "strategic",
          chat_suggestions: customSuggestions,
        }
        const w = mountBar({ variant })
        expect(w.find(".suggestions").exists()).toBe(false)
      })
    },
  )

  describe("placeholder rotation", () => {
    // TODO: import from CommandBar.vue once the SFC exports it (tasks/todo.md)
    const PLACEHOLDER_ROTATION_MS = 6_000
    // Duplicated from CommandBar.vue PLACEHOLDERS array; keep in sync
    const PLACEHOLDER_0 = "tell me about your day…"
    const PLACEHOLDER_1 = "опиши свой день — я задам уточняющие вопросы"
    const PLACEHOLDER_2 = "add standup at 10:00 for 15 min"

    function textareaPlaceholder(w: VueWrapper): string {
      const ph = (w.find("textarea.command-input").element as HTMLTextAreaElement)
        .placeholder
      return ph.split(" (press / to focus")[0]
    }

    beforeEach(() => {
      vi.useFakeTimers()
      vi.spyOn(document, "hasFocus").mockReturnValue(true)
      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: "visible",
      })
    })

    afterEach(() => {
      vi.useRealTimers()
    })

    it("rotates placeholder while the tab is focused", async () => {
      const w = mountBar()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_0)
      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_1)
    })

    it("pauses rotation when the tab is hidden and resumes when visible", async () => {
      const w = mountBar()
      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_1)

      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: "hidden",
      })
      document.dispatchEvent(new Event("visibilitychange"))
      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_1)

      Object.defineProperty(document, "visibilityState", {
        configurable: true,
        value: "visible",
      })
      document.dispatchEvent(new Event("visibilitychange"))
      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_2)
    })

    it("pauses rotation when the window blurs and resumes on focus", async () => {
      const w = mountBar()
      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_1)

      vi.mocked(document.hasFocus).mockReturnValue(false)
      window.dispatchEvent(new Event("blur"))
      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_1)

      vi.mocked(document.hasFocus).mockReturnValue(true)
      window.dispatchEvent(new Event("focus"))
      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_2)
    })

    it("stops rotation and removes all listeners after unmount", async () => {
      const w = mountBar()
      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(w)).toBe(PLACEHOLDER_1)

      w.unmount()
      wrapper = null

      expect(vi.getTimerCount()).toBe(0)
      expect(() => {
        document.dispatchEvent(new Event("visibilitychange"))
        window.dispatchEvent(new Event("focus"))
        window.dispatchEvent(new Event("blur"))
      }).not.toThrow()
    })

    it("only one timer runs when focus/blur events fire rapidly", async () => {
      mountBar()
      // fire events rapidly without advancing time; set hasFocus BEFORE each
      // event so the synchronous handler sees the correct state (mirrors browser)
      vi.mocked(document.hasFocus).mockReturnValue(false)
      window.dispatchEvent(new Event("blur"))
      vi.mocked(document.hasFocus).mockReturnValue(true)
      window.dispatchEvent(new Event("focus"))
      window.dispatchEvent(new Event("focus"))
      document.dispatchEvent(new Event("visibilitychange"))

      expect(vi.getTimerCount()).toBe(1)

      vi.advanceTimersByTime(PLACEHOLDER_ROTATION_MS)
      await nextTick()
      expect(textareaPlaceholder(wrapper!)).toBe(PLACEHOLDER_1)
    })
  })

  it("submits the turn on Enter without Shift", async () => {
    submitInput.mockResolvedValue(undefined)
    const pushUndo = vi.fn()
    const w = mountBar({ pushUndo })

    const ta = w.find("textarea.command-input")
    await ta.setValue("add gym")
    await ta.trigger("keydown", { key: "Enter" })
    await nextTick()

    expect(submitInput).toHaveBeenCalledTimes(1)
    expect(submitInput).toHaveBeenCalledWith("add gym", pushUndo)
  })

  it("inserts a newline on Shift+Enter without submitting", async () => {
    const w = mountBar()
    const ta = w.find("textarea.command-input")
    await ta.setValue("hello")
    // Shift+Enter must NOT trigger submit. We simulate the keydown and
    // verify submitInput was never called; the textarea's textContent
    // newline is the browser's job, not ours.
    await ta.trigger("keydown", { key: "Enter", shiftKey: true })
    expect(submitInput).not.toHaveBeenCalled()
  })

  it("accepts submit while isProcessing and clears the field once queued", async () => {
    submitInput.mockReturnValue("queued")
    isProcessing.value = true
    const w = mountBar()
    const ta = w.find("textarea.command-input")
    expect((ta.element as HTMLTextAreaElement).disabled).toBe(false)
    await ta.setValue("hi")
    await ta.trigger("keydown", { key: "Enter" })
    expect(submitInput).toHaveBeenCalledWith("hi", w.props("pushUndo"))
    expect(draftInput.value).toBe("")
  })

  it("ignores empty / whitespace-only input", async () => {
    const w = mountBar()
    const ta = w.find("textarea.command-input")
    await ta.setValue("   ")
    await ta.trigger("keydown", { key: "Enter" })
    expect(submitInput).not.toHaveBeenCalled()
  })

  it("focuses the textarea on '/' when focus is outside form fields", async () => {
    const w = mountBar()
    const ta = w.find("textarea.command-input")
      .element as HTMLTextAreaElement
    const focusSpy = vi.spyOn(ta, "focus")

    const evt = new KeyboardEvent("keydown", { key: "/", cancelable: true })
    document.dispatchEvent(evt)
    await nextTick()

    expect(focusSpy).toHaveBeenCalled()
    expect(evt.defaultPrevented).toBe(true)
  })

  it("ignores '/' while typing in another input/textarea", async () => {
    const w = mountBar()
    const ta = w.find("textarea.command-input")
      .element as HTMLTextAreaElement
    const focusSpy = vi.spyOn(ta, "focus")

    const other = document.createElement("textarea")
    document.body.appendChild(other)
    other.focus()
    const evt = new KeyboardEvent("keydown", {
      key: "/",
      cancelable: true,
      bubbles: true,
    })
    other.dispatchEvent(evt)
    await nextTick()

    expect(focusSpy).not.toHaveBeenCalled()
    document.body.removeChild(other)
  })

  it("renders an unhealthy status dot when apiHealthy is false", () => {
    apiHealthy.value = false
    const w = mountBar()
    expect(w.find(".status-dot.unhealthy").exists()).toBe(true)
    expect(w.find(".status-dot.healthy").exists()).toBe(false)
  })

  it("renders the latest few messages above the input", () => {
    messages.value = [
      {
        role: "user",
        content: "hi",
        ask: null,
        explanation: null,
        ts: 1,
      },
      {
        role: "assistant",
        content: "when?",
        ask: "when?",
        explanation: null,
        ts: 2,
      },
    ]
    pendingAsk.value = "when?"
    const w = mountBar()
    const bubbles = w.findAll(".bubble")
    expect(bubbles.length).toBe(2)
    expect(bubbles[0].text()).toBe("hi")
    expect(bubbles[1].text()).toBe("when?")
    // The assistant bubble that matches `pendingAsk` gets the highlight class.
    expect(bubbles[1].classes()).toContain("bubble-ask")
  })

  it("Clear button calls clearThread when the thread has messages", async () => {
    messages.value = [
      {
        role: "user",
        content: "hi",
        ask: null,
        explanation: null,
        ts: 1,
      },
    ]
    const w = mountBar()
    await w.find('[data-testid="chat-clear"]').trigger("click")
    expect(clearThread).toHaveBeenCalledOnce()
  })

  it("Clear button is hidden when the thread is empty", () => {
    const w = mountBar()
    expect(w.find('[data-testid="chat-clear"]').exists()).toBe(false)
  })

  it("disables the textarea when scheduleDisabled is provided as true", () => {
    const w = mount(CommandBar, {
      props: {
        date: "2026-04-18",
        pushUndo: vi.fn(),
        variant: "dock" as const,
      },
      global: {
        provide: {
          [ScheduleDisabledKey]: ref(true),
        },
      },
      attachTo: document.body,
    })
    wrapper = w
    const ta = w.find("textarea.command-input")
      .element as HTMLTextAreaElement
    expect(ta.disabled).toBe(true)
  })

  it("clears input and blurs on Escape", async () => {
    const w = mountBar()
    const ta = w.find("textarea.command-input")
    const taEl = ta.element as HTMLTextAreaElement
    await ta.setValue("some text")
    taEl.focus()
    await ta.trigger("keydown", { key: "Escape" })
    expect((taEl as HTMLTextAreaElement).value).toBe("")
  })

  it("preserves an unsent draft across CommandBar remounts", async () => {
    const w = mountBar({ variant: "sidebar" as const })
    await w.find("textarea.command-input").setValue("schedule review prep")

    w.unmount()
    wrapper = null
    const remounted = mountBar({ variant: "sidebar" as const })
    const ta = remounted.find("textarea.command-input")
      .element as HTMLTextAreaElement

    expect(ta.value).toBe("schedule review prep")
  })

  // --- feature 0008: variant-aware behavior --------------------------

  it("variant=dock — root and textarea carry variant-dock class", () => {
    const w = mountBar({ variant: "dock" as const })
    expect(w.find('[data-testid="command-bar"]').classes()).toContain(
      "variant-dock",
    )
    expect(w.find("textarea.command-input").classes()).toContain("variant-dock")
  })

  it("variant=sidebar — root and textarea carry variant-sidebar class", () => {
    const w = mountBar({ variant: "sidebar" as const })
    expect(w.find('[data-testid="command-bar"]').classes()).toContain(
      "variant-sidebar",
    )
    expect(w.find("textarea.command-input").classes()).toContain(
      "variant-sidebar",
    )
  })

  it("variant=dock — textarea starts with rows=1 attribute", () => {
    const w = mountBar({ variant: "dock" as const })
    const ta = w.find("textarea.command-input")
      .element as HTMLTextAreaElement
    expect(ta.rows).toBe(1)
  })

  it("variant=sidebar — textarea starts with rows=6 attribute (Phase 2.2 first-paint contract)", () => {
    const w = mountBar({ variant: "sidebar" as const })
    const ta = w.find("textarea.command-input")
      .element as HTMLTextAreaElement
    expect(ta.rows).toBe(6)
  })

  it("variant=dock caps visible messages at 4 (latest only)", () => {
    messages.value = Array.from({ length: 6 }, (_, i) => ({
      role: "user" as const,
      content: `m${i + 1}`,
      ask: null,
      explanation: null,
      ts: i + 1,
    }))
    const w = mountBar({ variant: "dock" as const })
    const bubbles = w.findAll(".bubble")
    expect(bubbles.length).toBe(4)
    expect(bubbles[0].text()).toBe("m3")
    expect(bubbles[3].text()).toBe("m6")
  })

  it("variant=sidebar shows all messages (no cap)", () => {
    messages.value = Array.from({ length: 6 }, (_, i) => ({
      role: "user" as const,
      content: `m${i + 1}`,
      ask: null,
      explanation: null,
      ts: i + 1,
    }))
    const w = mountBar({ variant: "sidebar" as const })
    const bubbles = w.findAll(".bubble")
    expect(bubbles.length).toBe(6)
    expect(bubbles[0].text()).toBe("m1")
    expect(bubbles[5].text()).toBe("m6")
  })

  // --- permanent clear-btn regression cases --------------------------
  // Empirically captured during 0008 design review (see plan Phase
  // 5.1) — protection against future "simplifications" that would
  // re-break either the in-flight cancel UX (`ref(false)` should NOT
  // disable) or the draft-generation lockout (`ref(true)` should).

  it("clear button is enabled when scheduleDisabled is ref(false)", () => {
    messages.value = [
      {
        role: "user" as const,
        content: "hi",
        ask: null,
        explanation: null,
        ts: 1,
      },
    ]
    const w = mount(CommandBar, {
      props: {
        date: "2026-04-18",
        pushUndo: vi.fn(),
        variant: "dock" as const,
      },
      global: { provide: { [ScheduleDisabledKey]: ref(false) } },
      attachTo: document.body,
    })
    wrapper = w
    const btn = w.find('[data-testid="chat-clear"]')
      .element as HTMLButtonElement
    expect(btn.disabled).toBe(false)
  })

  it("clear button stays enabled while a request is in flight (schedule is busy and a pending request is saved)", () => {
    messages.value = [{ role: "user" as const, content: "hi", ask: null, explanation: null, ts: 1 }]
    isProcessing.value = true
    hasPendingRequest.value = true
    const w = mount(CommandBar, {
      props: { date: "2026-04-18", pushUndo: vi.fn(), variant: "dock" as const },
      global: { provide: { [ScheduleDisabledKey]: ref(true) } },
      attachTo: document.body,
    })
    wrapper = w
    expect((w.get('[data-testid="chat-clear"]').element as HTMLButtonElement).disabled).toBe(false)
  })

  it("clear button is disabled for an unresolved request that is no longer in flight", () => {
    messages.value = [{ role: "user" as const, content: "hi", ask: null, explanation: null, ts: 1 }]
    hasPendingRequest.value = true
    const w = mount(CommandBar, {
      props: { date: "2026-04-18", pushUndo: vi.fn(), variant: "dock" as const },
      global: { provide: { [ScheduleDisabledKey]: ref(false) } },
      attachTo: document.body,
    })
    wrapper = w
    expect((w.get('[data-testid="chat-clear"]').element as HTMLButtonElement).disabled).toBe(true)
  })

  it("clear button is disabled when scheduleDisabled is ref(true)", () => {
    messages.value = [
      {
        role: "user" as const,
        content: "hi",
        ask: null,
        explanation: null,
        ts: 1,
      },
    ]
    const w = mount(CommandBar, {
      props: {
        date: "2026-04-18",
        pushUndo: vi.fn(),
        variant: "dock" as const,
      },
      global: { provide: { [ScheduleDisabledKey]: ref(true) } },
      attachTo: document.body,
    })
    wrapper = w
    const btn = w.find('[data-testid="chat-clear"]')
      .element as HTMLButtonElement
    expect(btn.disabled).toBe(true)
  })
})

describe("CommandBar on the phone (feature 0113)", () => {
  const FULL = "Messages and schedule context may be sent to the AI provider. Clear before discussing sensitive data."

  beforeEach(() => {
    vi.clearAllMocks()
    isProcessing.value = false
    hasPendingRequest.value = false
    hasPendingIntent.value = false
    lastError.value = null
    pendingAsk.value = null
    draftInput.value = ""
    messages.value = []
    page.props.ui_preferences = { theme: "dark_4a", chat_suggestions: ["Plan my day", "Move gym to 18:00"] }
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    document.body.innerHTML = ""
  })

  const input = (bar: VueWrapper) => bar.get('[data-testid="chat-input"]')

  it("rests as one row: no hint, chips or thread; ⓘ, field and a muted send", () => {
    messages.value = [{ role: "assistant", content: "hello", ask: null, explanation: null, ts: 1 }]
    const bar = mountBar({ mobile: true })
    expect(bar.find('[data-testid="chat-privacy-hint"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-result-chip"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-thread"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-clear"]').exists()).toBe(false)
    expect(bar.find(".status-dot").exists()).toBe(false)
    expect(bar.find(".prompt-marker").exists()).toBe(false)
    expect(bar.get('[data-testid="chat-privacy-info"]').attributes("aria-label")).toBe("About AI privacy")
    expect(input(bar).attributes("placeholder")).toBe("Add standup at 10:00 for 15 min")
    expect(bar.get('[data-testid="chat-send"]').attributes("aria-disabled")).toBe("true")
  })

  it("shows the chips while the field is focused and keeps ⓘ as the only privacy control", async () => {
    const bar = mountBar({ mobile: true })
    await input(bar).trigger("focus")
    expect(bar.text()).not.toContain("may be sent to the AI provider")
    expect(bar.find('[data-testid="chat-privacy-hint-short"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-privacy-info"]').exists()).toBe(true)
    const chips = bar.findAll(".suggestions button")
    expect(chips.map((chip) => chip.text())).toEqual(["Plan my day", "Move gym to 18:00"])
    expect(bar.get('[data-testid="chat-result-chip"]').classes()).toContain("chat-result-chip--mobile")
    await input(bar).trigger("blur")
    expect(bar.find('[data-testid="chat-result-chip"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-privacy-info"]').exists()).toBe(true)
  })

  it("keeps the row while focus moves to a chip, and sends the chip text", async () => {
    const bar = mountBar({ mobile: true })
    await input(bar).trigger("focus")
    const chip = bar.get(".suggestions button")
    await input(bar).trigger("blur", { relatedTarget: chip.element })
    expect(bar.find('[data-testid="chat-result-chip"]').exists()).toBe(true)
    const down = new Event("pointerdown", { bubbles: true, cancelable: true })
    chip.element.dispatchEvent(down)
    expect(down.defaultPrevented).toBe(true)
    await chip.trigger("click")
    expect(submitInput).toHaveBeenCalledWith("Plan my day", bar.props("pushUndo"), { command: true })
  })

  it("opens the full privacy text in a sheet behind ⓘ and closes it", async () => {
    const bar = mountBar({ mobile: true })
    expect(document.body.querySelector('[data-testid="chat-privacy-full"]')).toBeNull()
    await bar.get('[data-testid="chat-privacy-info"]').trigger("click")
    const sheet = document.body.querySelector('[data-testid="bottom-sheet"]') as HTMLElement
    expect(sheet.getAttribute("aria-modal")).toBe("true")
    expect(document.body.querySelector('[data-testid="chat-privacy-full"]')?.textContent).toBe(FULL)
    document.body.querySelector<HTMLButtonElement>('[data-testid="sheet-close"]')!.click()
    await nextTick()
    expect(document.body.querySelector('[data-testid="chat-privacy-full"]')).toBeNull()
  })

  it("enables send only with text and submits through the same path", async () => {
    submitInput.mockResolvedValue(undefined)
    const bar = mountBar({ mobile: true })
    const send = bar.get('[data-testid="chat-send"]')
    await send.trigger("submit")
    await bar.get("form").trigger("submit")
    expect(submitInput).not.toHaveBeenCalled()
    await input(bar).setValue("Add standup")
    expect(send.attributes("aria-disabled")).toBe("false")
    expect(send.classes()).toContain("send-btn--ready")
    await bar.get("form").trigger("submit")
    expect(submitInput).toHaveBeenCalledWith("Add standup", bar.props("pushUndo"))
  })

  it("returns focus to ⓘ when the privacy sheet closes", async () => {
    const bar = mountBar({ mobile: true })
    const info = bar.get('[data-testid="chat-privacy-info"]')
    await info.trigger("click")
    document.body.querySelector<HTMLButtonElement>('[data-testid="sheet-close"]')!.click()
    await nextTick()
    expect(document.activeElement).toBe(info.element)
  })

  it("submits from a real tap on send: pointerdown is cancelled but click still fires", async () => {
    submitInput.mockResolvedValue(undefined)
    const bar = mountBar({ mobile: true })
    await input(bar).setValue("Add standup")
    const send = bar.get('[data-testid="chat-send"]')
    const down = new Event("pointerdown", { bubbles: true, cancelable: true })
    send.element.dispatchEvent(down)
    expect(down.defaultPrevented).toBe(true)
    await send.trigger("click")
    expect(submitInput).toHaveBeenCalledTimes(1)
    expect(submitInput).toHaveBeenCalledWith("Add standup", bar.props("pushUndo"))
  })

  it("keeps an open AI question visible at rest, and Clear while focused", async () => {
    messages.value = [{ role: "assistant", content: "Which day?", ask: "Which day?", explanation: null, ts: 1 }]
    pendingAsk.value = "Which day?"
    const bar = mountBar({ mobile: true })
    expect(bar.get('[data-testid="chat-thread"]').text()).toContain("Which day?")
    await input(bar).trigger("focus")
    expect(bar.find('[data-testid="chat-clear"]').exists()).toBe(true)
  })

  it("leaves the desktop dock unchanged without the mobile prop", () => {
    const bar = mountBar()
    expect(bar.get('[data-testid="chat-privacy-hint"]').text()).toBe(FULL)
    expect(bar.find('[data-testid="chat-privacy-info"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-send"]').exists()).toBe(false)
    expect(bar.find(".prompt-marker").exists()).toBe(true)
    expect(bar.find(".command-bar--mobile").exists()).toBe(false)
  })
})


describe("CommandBar message queue (feature 0126)", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    HTMLDialogElement.prototype.showModal = function () { this.open = true }
    HTMLDialogElement.prototype.close = function () { this.open = false }
    isProcessing.value = false
    hasPendingRequest.value = false
    pendingAsk.value = null
    lastError.value = null
    draftInput.value = ""
    messages.value = [{ role: "user", content: "gym", ask: null, explanation: null, ts: 1 }]
    queue.value = [{ id: 1, text: "standup 10:00" }, { id: 2, text: "call mom" }]
    failedTurn.value = null
    draftPredatesAsk.value = false
    submitInput.mockReturnValue("sent")
    page.props.ui_preferences = { theme: "classic" }
  })
  afterEach(() => {
    wrapper?.unmount()
    wrapper = null
    document.body.innerHTML = ""
    Reflect.deleteProperty(HTMLDialogElement.prototype, "showModal")
    Reflect.deleteProperty(HTMLDialogElement.prototype, "close")
  })

  it("lists queued messages in order and removes the chosen one", async () => {
    const bar = mountBar()
    expect(bar.findAll(".queue-text").map((el) => el.text())).toEqual(["standup 10:00", "call mom"])
    const remove = bar.findAll(".queue-remove")[1]
    expect(remove.attributes("aria-label")).toBe("Remove queued message: call mom")
    await remove.trigger("click")
    expect(removeQueued).toHaveBeenCalledWith(2)
  })

  it("keeps the text and explains a full queue", async () => {
    submitInput.mockReturnValue("full")
    const bar = mountBar()
    const field = bar.get('[data-testid="chat-input"]')
    await field.setValue("sixth thought")
    await field.trigger("keydown", { key: "Enter" })
    expect(draftInput.value).toBe("sixth thought")
    expect(bar.get('[data-testid="chat-queue-hint"]').text()).toContain("wait for the current item")
    failedTurn.value = { text: "gym", intentAction: "continue", kind: "error" }
    await nextTick()
    expect(bar.get('[data-testid="chat-queue-hint"]').text()).toContain("Resolve the failed message")
  })

  it("says that text started before the question will be queued", async () => {
    pendingAsk.value = "When?"
    draftPredatesAsk.value = true
    const bar = mountBar()
    expect(bar.get('[data-testid="chat-queue-hint"]').text()).toContain("will be queued")
    draftPredatesAsk.value = false
    await nextTick()
    expect(bar.find('[data-testid="chat-queue-hint"]').exists()).toBe(false)
  })

  it("offers Retry and Skip after an error, and only Retry when nothing waits", async () => {
    failedTurn.value = { text: "gym", intentAction: "continue", kind: "error" }
    const bar = mountBar()
    await bar.get('[data-testid="chat-retry"]').trigger("click")
    expect(retryFailed).toHaveBeenCalledWith(bar.props("pushUndo"))
    await bar.get('[data-testid="chat-skip"]').trigger("click")
    expect(skipFailed).toHaveBeenCalled()
    queue.value = []
    await nextTick()
    expect(bar.find('[data-testid="chat-skip"]').exists()).toBe(false)
    expect(bar.find('[data-testid="chat-retry"]').exists()).toBe(true)
  })

  it("offers only New chat when the transcript is full", async () => {
    failedTurn.value = { text: "gym", intentAction: "continue", kind: "limit" }
    const bar = mountBar()
    expect(bar.find('[data-testid="chat-retry"]').exists()).toBe(false)
    await bar.get('[data-testid="chat-new-thread"]').trigger("click")
    expect(startNewChat).toHaveBeenCalledWith(bar.props("pushUndo"))
  })

  it("asks before Clear discards the queue and holds the queue meanwhile", async () => {
    const bar = mountBar()
    await bar.get('[data-testid="chat-clear"]').trigger("click")
    expect(clearThread).not.toHaveBeenCalled()
    expect(setQueueFrozen).toHaveBeenLastCalledWith(true)
    const dialog = () => document.body.querySelector("dialog")
    expect(dialog()?.textContent).toContain("2 queued messages will be discarded.")
    ;(dialog()?.querySelector(".cancel-delete") as HTMLButtonElement).click()
    await nextTick()
    expect(setQueueFrozen).toHaveBeenLastCalledWith(false)
    expect(dialog()).toBeNull()
    await bar.get('[data-testid="chat-clear"]').trigger("click")
    ;(dialog()?.querySelector(".confirm-delete") as HTMLButtonElement).click()
    expect(clearThread).toHaveBeenCalledTimes(1)
  })

  it("shows only a count on the phone at rest and the list while focused", async () => {
    page.props.ui_preferences = { theme: "dark_4a" }
    const bar = mountBar({ mobile: true })
    expect(bar.get('[data-testid="chat-queue-count"]').text()).toBe("+2 queued")
    expect(bar.find('[data-testid="chat-queue"]').exists()).toBe(false)
    await bar.get('[data-testid="chat-input"]').trigger("focus")
    expect(bar.find('[data-testid="chat-queue-count"]').exists()).toBe(false)
    const remove = bar.get(".queue-remove")
    const down = new Event("pointerdown", { bubbles: true, cancelable: true })
    remove.element.dispatchEvent(down)
    expect(down.defaultPrevented).toBe(true)
  })
})
