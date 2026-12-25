import { afterEach, describe, expect, it } from "vitest"
import { mount, type VueWrapper } from "@vue/test-utils"
import ShowIndicatorButton from "../src/components/ShowIndicatorButton.vue"

const wrappers: VueWrapper[] = []

function mountBtn(props: Record<string, unknown> = {}) {
  const w = mount(ShowIndicatorButton, {
    props: { supported: true, isOpen: false, shouldRestore: false, error: null, ...props },
    attachTo: document.body,
  })
  wrappers.push(w)
  return w
}

afterEach(() => {
  wrappers.splice(0).forEach((w) => w.unmount())
})

describe("ShowIndicatorButton", () => {
  it("shows 'Show indicator' when closed and emits 'open' on click", async () => {
    const w = mountBtn({ supported: true, isOpen: false })
    const btn = w.find("button")
    expect(btn.attributes("aria-label")).toBe("Show indicator (⌥I)")
    expect(w.get(".show-indicator-control").attributes("data-tooltip")).toBe("Show indicator (⌥I)")
    expect(btn.attributes("aria-pressed")).toBe("false")
    expect(btn.attributes("disabled")).toBeUndefined()
    await btn.trigger("click")
    expect(w.emitted("open")).toHaveLength(1)
  })

  it("shows enabled Hide indicator when open and emits close", async () => {
    const w = mountBtn({ supported: true, isOpen: true })
    const btn = w.find("button")
    expect(btn.attributes("aria-label")).toBe("Hide indicator (⌥I)")
    expect(w.get(".show-indicator-control").attributes("data-tooltip")).toBe("Hide indicator (⌥I)")
    expect(btn.attributes("disabled")).toBeUndefined()
    await btn.trigger("click")
    expect(w.emitted("close")).toHaveLength(1)
  })

  it("has one tooltip: no native title next to the styled one", () => {
    for (const props of [{ isOpen: false }, { isOpen: true }, { error: "Could not open" }]) {
      expect(mountBtn(props).find("[title]").exists()).toBe(false)
    }
  })

  it("renders nothing when unsupported", () => {
    const w = mountBtn({ supported: false, isOpen: false })
    expect(w.find("button").exists()).toBe(false)
    expect(w.text().toLowerCase()).not.toContain("not supported")
    expect(w.html()).not.toContain("Indicator not supported")
  })

  it("label does not depend on active-block state (available with no current block)", () => {
    // No block/active prop exists, so the control is always present regardless
    // of whether a block is current.
    const w = mountBtn({ supported: true, isOpen: false })
    expect(w.find("button").exists()).toBe(true)
    expect(w.find("button").attributes("aria-label")).toBe("Show indicator (⌥I)")
  })

  it("does not auto-emit on mount", () => {
    const w = mountBtn({ supported: true, isOpen: false })
    expect(w.emitted("open")).toBeUndefined()
  })

  it("exposes a distinct accessible restore affordance", () => {
    const normal = mountBtn({ shouldRestore: false }).get("button")
    const restore = mountBtn({ shouldRestore: true }).get("button")
    expect(restore.attributes("aria-description")).toBe("Reopen focus indicator")
    expect(normal.attributes("aria-description")).toBeUndefined()
  })

  it("renders an accessible error while leaving retry available", async () => {
    const w = mountBtn({ error: "Could not open indicator. Please try again." })
    const alert = w.get('[role="alert"]')
    expect(alert.text()).toBe("Could not open indicator. Please try again.")
    expect(w.get("button").attributes("disabled")).toBeUndefined()
    expect(w.get(".show-indicator-control").classes()).toContain("has-error")
    expect(w.get(".show-indicator-control").attributes("data-tooltip")).toBeUndefined()

    await w.get("button").trigger("click")
    expect(w.emitted("open")).toHaveLength(1)
  })

  it("marks the open state with is-on and aria-pressed", () => {
    const open = mountBtn({ isOpen: true }).find("button")
    expect(open.classes()).toContain("is-on")
    expect(open.attributes("aria-pressed")).toBe("true")
    const closed = mountBtn({ isOpen: false }).find("button")
    expect(closed.classes()).not.toContain("is-on")
    expect(closed.attributes("aria-pressed")).toBe("false")
  })

  it("toggles on Alt+I when focus is not in a field", async () => {
    const closed = mountBtn({ isOpen: false })
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "i", code: "KeyI", altKey: true, bubbles: true }),
    )
    expect(closed.emitted("open")).toHaveLength(1)

    const open = mountBtn({ isOpen: true })
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "I", code: "KeyI", altKey: true, bubbles: true }),
    )
    expect(open.emitted("close")).toHaveLength(1)
  })

  it("toggles on macOS Option+I when e.key is Dead", () => {
    const w = mountBtn({ isOpen: false })
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Dead", code: "KeyI", altKey: true, bubbles: true }),
    )
    expect(w.emitted("open")).toHaveLength(1)
  })

  it("ignores repeating Alt+I keydown", () => {
    const w = mountBtn({ isOpen: false })
    document.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "i",
        code: "KeyI",
        altKey: true,
        repeat: true,
        bubbles: true,
      }),
    )
    expect(w.emitted("open")).toBeUndefined()
  })

  it("ignores Alt+I while focus is in a text field", () => {
    const w = mountBtn({ isOpen: false })

    function dispatchFrom(el: HTMLElement) {
      document.body.appendChild(el)
      el.dispatchEvent(
        new KeyboardEvent("keydown", { key: "i", altKey: true, bubbles: true }),
      )
      el.remove()
    }

    for (const tag of ["input", "textarea", "select"] as const) {
      dispatchFrom(document.createElement(tag))
      expect(w.emitted("open"), tag).toBeUndefined()
    }
    const editable = document.createElement("div")
    editable.setAttribute("contenteditable", "true")
    dispatchFrom(editable)
    expect(w.emitted("open"), "contenteditable").toBeUndefined()
  })

  it("does not use Ctrl+Shift+I", () => {
    const w = mountBtn({ isOpen: false })
    document.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "I",
        ctrlKey: true,
        shiftKey: true,
        bubbles: true,
      }),
    )
    expect(w.emitted("open")).toBeUndefined()
  })

  it("does not toggle from Alt+I when unsupported", () => {
    const w = mountBtn({ supported: false, isOpen: false })
    document.dispatchEvent(
      new KeyboardEvent("keydown", { key: "i", altKey: true, bubbles: true }),
    )
    expect(w.emitted("open")).toBeUndefined()
  })
})
