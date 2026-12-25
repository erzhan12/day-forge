/**
 * PiP status window rendering (feature 0079 restyle).
 *
 * The 0066 privacy invariant is deliberately reversed here: the active state
 * now shows the block title and its category colour, so that "in a block" vs
 * "in a pause" is readable without reading the text. Clock times and the date
 * remain private, and `document.title` stays generic (see useFocusIndicator).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { mount } from "@vue/test-utils"
import { nextTick } from "vue"
import FocusIndicatorView from "../src/components/FocusIndicatorView.vue"

// Sentinels that must still NEVER appear in the PiP view. The block title is
// no longer among them; wall-clock times, the date and the raw category slug
// are.
const PRIVATE = ["2026-08-12", "09:00", "10:00"]

// A sentinel, NOT what the app resolves: `getCategoryColor("work")` returns the
// hex `#3B82F6`. This oklch value only ever existed in the 5a mock, so asserting
// on it proves the prop is threaded through without pinning a live palette.
const SENTINEL_CATEGORY_COLOR = "oklch(0.72 0.12 250)"

function mountView(props: Record<string, unknown> = {}) {
  return mount(FocusIndicatorView, {
    props: {
      active: true,
      progressPercent: 42,
      errorState: false,
      ...props,
    },
  })
}

describe("FocusIndicatorView — frame", () => {
  it.each([
    { name: "active", props: { active: true, remainingMinutes: 18 } },
    {
      name: "pause",
      props: { active: false, nextBlockTitle: "vibe", nextBlockRemainingMinutes: 75 },
    },
    { name: "day finished", props: { active: false, dayFinished: true } },
    { name: "neutral", props: { active: false } },
  ])("renders one head row and one track in the $name state", ({ props }) => {
    const w = mountView(props)
    expect(w.findAll(".fi-row")).toHaveLength(1)
    expect(w.findAll(".fi-track")).toHaveLength(1)
  })

  it("conveys state via a non-color data attribute (not color alone)", () => {
    expect(mountView({ active: true }).find(".focus-indicator").attributes("data-state")).toBe(
      "active",
    )
    expect(
      mountView({ active: false }).find(".focus-indicator").attributes("data-state"),
    ).toBe("neutral")
    expect(
      mountView({ active: true, errorState: true }).find(".focus-indicator").attributes(
        "data-state",
      ),
    ).toBe("error")
  })

  it.each([
    { active: true, errorState: false },
    { active: false, errorState: false },
    { active: true, errorState: true },
  ])("renders no control of its own — the PiP chrome owns dismissal", (props) => {
    const w = mountView(props)
    expect(w.find("button").exists()).toBe(false)
    expect(w.find('[aria-label="Close focus indicator"]').exists()).toBe(false)
  })

  it("does not render a Complete control", () => {
    expect(mountView({ active: true }).find(".fi-complete").exists()).toBe(false)
    expect(mountView({ active: false }).find(".fi-complete").exists()).toBe(false)
  })
})

describe("FocusIndicatorView — active state", () => {
  it("renders an accessible progressbar carrying the elapsed percent", async () => {
    const w = mountView({ active: true, progressPercent: 42 })
    const bar = w.find('[role="progressbar"]')
    expect(bar.exists()).toBe(true)
    expect(bar.attributes("aria-valuemin")).toBe("0")
    expect(bar.attributes("aria-valuemax")).toBe("100")
    expect(bar.attributes("aria-valuenow")).toBe("42")
    await nextTick()
    expect(w.find(".fi-fill").attributes("style")).toContain("scaleX(0.42)")
    expect(w.find(".fi-fill").attributes("style") ?? "").not.toMatch(/width:\s*42%/)
  })

  it("shows the block title and the timeline's remaining-minutes copy", () => {
    const w = mountView({ active: true, blockTitle: "LeverX [2]", remainingMinutes: 18 })
    expect(w.find(".fi-title").text()).toBe("LeverX [2]")
    expect(w.find(".fi-remaining").text()).toBe("18m left")
    for (const s of PRIVATE) expect(w.html()).not.toContain(s)
  })

  it("formats hour-plus remaining the same as the timeline badge", () => {
    expect(mountView({ active: true, remainingMinutes: 90 }).find(".fi-remaining").text()).toBe("1h 30m left")
  })

  it.each([
    [30, "30m left"],
    [60, "1h left"],
    [65, "1h 5m left"],
  ])("formats remaining minutes %s as %s", (minutes, expected) => {
    expect(
      mountView({ active: true, remainingMinutes: minutes }).find(".fi-remaining").text(),
    ).toBe(expected)
  })

  it("keeps remaining copy when the title is long", () => {
    const w = mountView({
      active: true,
      blockTitle: "Weekly planning with the team",
      remainingMinutes: 30,
    })
    expect(w.find(".fi-title").text()).toBe("Weekly planning with the team")
    expect(w.find(".fi-remaining").text()).toBe("30m left")
  })

  it("paints the rail and the fill in the category colour", () => {
    const w = mountView({ active: true, categoryColor: SENTINEL_CATEGORY_COLOR })
    expect(w.find(".fi-rail").attributes("style")).toContain(SENTINEL_CATEGORY_COLOR)
    expect(w.find(".fi-fill").attributes("style")).toContain(SENTINEL_CATEGORY_COLOR)
    expect(w.find(".fi-rail").attributes("style") ?? "").not.toMatch(/box-shadow/i)
    // The raw category slug is a colour here, never a label.
    expect(w.text()).not.toContain("work")
  })

  it("falls back to the neutral grey when no category colour is supplied", () => {
    const w = mountView({ active: true, categoryColor: null })
    expect(w.find(".fi-rail").attributes("style")).toContain("#9CA3AF")
    expect(w.find(".fi-fill").attributes("style")).toContain("#9CA3AF")
  })

  it.each(["", "   "])("renders Untitled for an empty block title", (blockTitle) => {
    expect(mountView({ active: true, blockTitle }).find(".fi-title").text()).toBe("Untitled")
  })

  it.each([null, undefined, Number.NaN, 0, -1])(
    "hides the countdown when remaining minutes are invalid (%s)",
    (remainingMinutes) => {
      const w = mountView({ active: true, remainingMinutes })
      expect(w.find(".fi-remaining").exists()).toBe(false)
      // The bar itself still renders — progress is independent of the label.
      expect(w.find('[role="progressbar"]').exists()).toBe(true)
    },
  )

  it("ignores pause props while active", () => {
    const w = mountView({
      active: true,
      remainingMinutes: 18,
      nextBlockTitle: "vibe",
      nextBlockRemainingMinutes: 75,
      pausePercent: 80,
    })
    expect(w.find(".fi-next-title").exists()).toBe(false)
    expect(w.find(".fi-pause-glyph").exists()).toBe(false)
    expect(w.find(".fi-track--dashed").exists()).toBe(false)
    expect(w.find(".fi-remaining").text()).toBe("18m left")
  })

  it("in error state keeps the bar and shows a generic retry affordance", () => {
    const w = mountView({ active: true, errorState: true })
    expect(w.find('[role="progressbar"]').exists()).toBe(true)
    const retry = w.find(".fi-retry")
    expect(retry.exists()).toBe(true)
    expect(retry.text()).toBe("Retry")
    expect(retry.attributes("role")).toBe("alert")
    for (const s of PRIVATE) expect(w.html()).not.toContain(s)
  })
})

describe("FocusIndicatorView — pause state", () => {
  function mountPause(props: Record<string, unknown> = {}) {
    return mountView({
      active: false,
      nextBlockTitle: "vibe",
      nextBlockRemainingMinutes: 75,
      pausePercent: 30,
      ...props,
    })
  }

  it("labels the pause and names the next block with an arrow", () => {
    const w = mountPause()
    expect(w.findAll(".fi-pause-glyph span")).toHaveLength(2)
    expect(w.find(".fi-sr-only").text()).toBe("Pause")
    expect(w.find(".fi-arrow").text()).toBe("→")
    expect(w.find(".fi-next-title").text()).toBe("vibe")
    expect(w.find(".fi-next-remaining").text()).toBe("1h 15m left")
  })

  it("renders a dashed track whose fill tracks the elapsed pause", async () => {
    const w = mountPause({ pausePercent: 30 })
    const track = w.find(".fi-track")
    expect(track.classes()).toContain("fi-track--dashed")
    expect(track.attributes("role")).toBe("progressbar")
    expect(track.attributes("aria-valuenow")).toBe("30")
    const fill = w.find(".fi-fill")
    expect(fill.classes()).toContain("fi-fill--pause")
    await nextTick()
    expect(fill.attributes("style")).toContain("scaleX(0.3)")
  })

  it("keeps the dashed track decorative when the pause has no measurable origin", () => {
    // Before the day's first block there is nothing to measure elapsed pause
    // against, so the track carries no progressbar role and no fill.
    const w = mountPause({ pausePercent: null })
    expect(w.find(".fi-next-title").text()).toBe("vibe")
    const track = w.find(".fi-track")
    expect(track.classes()).toContain("fi-track--dashed")
    expect(track.attributes("role")).toBeUndefined()
    expect(w.find(".fi-fill").exists()).toBe(false)
  })

  it("uses no category colour anywhere — the whole window reads grey", () => {
    const w = mountPause({ categoryColor: SENTINEL_CATEGORY_COLOR })
    expect(w.html()).not.toContain(SENTINEL_CATEGORY_COLOR)
    expect(w.find(".fi-rail").exists()).toBe(false)
    // #E5E7EB is the in-block foreground and must not leak into a pause.
    expect(w.html()).not.toContain("#E5E7EB")
  })

  it.each(["", "   "])("renders Untitled for an empty next title", (nextBlockTitle) => {
    const w = mountPause({ nextBlockTitle })
    expect(w.find(".fi-next-title").text()).toBe("Untitled")
    expect(w.find(".fi-next-remaining").text()).toBe("1h 15m left")
    expect(w.find(".fi-neutral").exists()).toBe(false)
  })

  it.each([null, undefined, Number.NaN, 0, -1])(
    "fails closed to neutral when the next countdown is invalid (%s)",
    (nextBlockRemainingMinutes) => {
      const w = mountPause({ nextBlockRemainingMinutes })
      expect(w.find(".fi-next-title").exists()).toBe(false)
      expect(w.find(".fi-neutral").text()).toBe("—")
      expect(w.find(".fi-sr-only").text()).toBe("No active block")
    },
  )

  it("treats a null title as no next block even with a positive countdown", () => {
    const w = mountPause({ nextBlockTitle: null })
    expect(w.find(".fi-next-title").exists()).toBe(false)
    expect(w.find(".fi-next-remaining").exists()).toBe(false)
    expect(w.find(".fi-neutral").text()).toBe("—")
  })

  it("shows the day-finished label with an empty, non-measuring track", () => {
    const w = mountView({ active: false, dayFinished: true })
    expect(w.findAll(".fi-pause-glyph span")).toHaveLength(2)
    expect(w.find(".fi-sr-only").text()).toBe("Pause")
    expect(w.find(".fi-pause-done").text()).toBe("· day finished")
    expect(w.find(".fi-next-title").exists()).toBe(false)
    const track = w.find(".fi-track")
    expect(track.classes()).toContain("fi-track--dashed")
    expect(track.attributes("role")).toBeUndefined()
    expect(w.find(".fi-fill").exists()).toBe(false)
  })

  it("suppresses a next block entirely once the day is finished", () => {
    // dayFinished wins over a supplied next block: a finished day has no "up
    // next", so neither the title nor its countdown may leak through.
    const w = mountView({
      active: false,
      dayFinished: true,
      nextBlockTitle: "Deep work",
      nextBlockRemainingMinutes: 90,
    })
    expect(w.find(".fi-pause-done").text()).toBe("· day finished")
    expect(w.find(".fi-next-title").exists()).toBe(false)
    expect(w.find(".fi-next-remaining").exists()).toBe(false)
    expect(w.text()).not.toContain("Deep work")
  })

  it("keeps the neutral off-today state decorative, not a progressbar", () => {
    const w = mountView({ active: false })
    expect(w.find(".fi-neutral").text()).toBe("—")
    expect(w.find(".fi-sr-only").text()).toBe("No active block")
    expect(w.find(".fi-pause-done").exists()).toBe(false)
    expect(w.find('[role="progressbar"]').exists()).toBe(false)
    expect(w.find(".fi-track").classes()).toContain("fi-track--dashed")
    expect(w.find(".fi-fill").exists()).toBe(false)
  })
})

describe("FocusIndicatorView — real-time fill", () => {
  // jsdom has neither Element.animate nor getAnimations nor matchMedia.
  type Running = {
    el: HTMLElement
    keyframes: Keyframe[]
    options: KeyframeAnimationOptions
    cancel: ReturnType<typeof vi.fn>
  }
  const proto = HTMLElement.prototype as unknown as Record<string, unknown>
  let started: Running[]
  let running: Running[]

  function stubReducedMotion(reduce: boolean) {
    vi.stubGlobal(
      "matchMedia",
      vi.fn((query: string) => ({
        matches: reduce && query === "(prefers-reduced-motion: reduce)",
      })),
    )
  }

  beforeEach(() => {
    started = []
    running = []
    proto.animate = function (
      this: HTMLElement,
      keyframes: Keyframe[],
      options: KeyframeAnimationOptions,
    ) {
      const animation: Running = {
        el: this,
        keyframes,
        options,
        cancel: vi.fn(() => {
          running = running.filter((item) => item !== animation)
        }),
      }
      started.push(animation)
      running.push(animation)
      return animation
    }
    proto.getAnimations = function (this: HTMLElement) {
      return running.filter((item) => item.el === this)
    }
    stubReducedMotion(false)
  })

  afterEach(() => {
    delete proto.animate
    delete proto.getAnimations
    vi.unstubAllGlobals()
  })

  it("runs linearly from the elapsed fraction to the end of the block", async () => {
    const w = mountView({ progressPercent: 42, remainingMinutes: 18 })
    await nextTick()
    expect(running).toHaveLength(1)
    expect(running[0].el).toBe(w.get(".fi-fill").element)
    expect(running[0].keyframes).toEqual([
      { transform: "scaleX(0.42)" },
      { transform: "scaleX(1)" },
    ])
    expect(running[0].options).toEqual({
      duration: 18 * 60_000,
      easing: "linear",
      fill: "forwards",
    })
  })

  it("cancels the previous run when the minute changes", async () => {
    const w = mountView({ progressPercent: 40, remainingMinutes: 18 })
    await nextTick()
    const [first] = running
    await w.setProps({ progressPercent: 45, remainingMinutes: 17 })
    expect(first.cancel).toHaveBeenCalled()
    expect(running).toHaveLength(1)
    expect(running[0]).not.toBe(first)
    expect(running[0].keyframes[0]).toEqual({ transform: "scaleX(0.45)" })
    expect(running[0].options.duration).toBe(17 * 60_000)
  })

  it("snaps to each new fraction without animating under reduced motion", async () => {
    stubReducedMotion(true)
    const w = mountView({ progressPercent: 40, remainingMinutes: 18 })
    await nextTick()
    const fill = w.get(".fi-fill").element as HTMLElement
    expect(fill.style.transform).toBe("scaleX(0.4)")
    await w.setProps({ progressPercent: 45, remainingMinutes: 17 })
    expect(fill.style.transform).toBe("scaleX(0.45)")
    expect(started).toHaveLength(0)
  })

  it.each([null, Number.NaN, 0, -1])(
    "keeps a static fill when remaining minutes are %s",
    async (remainingMinutes) => {
      const w = mountView({ progressPercent: 42, remainingMinutes })
      await nextTick()
      expect((w.get(".fi-fill").element as HTMLElement).style.transform).toBe("scaleX(0.42)")
      expect(started).toHaveLength(0)
    },
  )

  it("runs the pause fill until the next block starts", async () => {
    const w = mountView({
      active: false,
      nextBlockTitle: "vibe",
      nextBlockRemainingMinutes: 75,
      pausePercent: 30,
    })
    await nextTick()
    expect(running).toHaveLength(1)
    expect(running[0].el).toBe(w.get(".fi-fill--pause").element)
    expect(running[0].keyframes).toEqual([
      { transform: "scaleX(0.3)" },
      { transform: "scaleX(1)" },
    ])
    expect(running[0].options).toMatchObject({ duration: 75 * 60_000, easing: "linear" })
  })
})
