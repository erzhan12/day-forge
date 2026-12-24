import { computed, inject, nextTick, onUnmounted, provide, ref, type InjectionKey, type Ref } from "vue"
import type { SourceTask, TaskProvider, UndoAction } from "../types"
import { MAX_QUEUED_TURNS, useChat } from "./useChat"
import type { ScheduleRevisionState } from "./useScheduleRevision"

export type AddToDayState = "idle" | "queued" | "adding" | "in-day" | "disabled"

/** The server's limit for a block title and for `source_task.title`. */
const MAX_TITLE_CHARS = 255
export const BLOCK_FLASH_MS = 1200

export interface AddToDayContext {
  stateOf: (provider: TaskProvider, id: string) => AddToDayState
  /** Send the item to the AI chat at once, or show its block when it has one. */
  activate: (provider: TaskProvider, id: string, title: string) => void
  /** Block ID to provider, for the link badge. */
  linkedProviders: Readonly<Ref<ReadonlyMap<number, TaskProvider>>>
  flashingBlockId: Readonly<Ref<number | null>>
}

export const AddToDayKey: InjectionKey<AddToDayContext> = Symbol("addToDay")

/** The title as one line of chat text, cut by characters, not UTF-16 units. */
export function chatTitle(title: string): string {
  const line = title.replace(/\s+/g, " ").trim()
  return Array.from(line).slice(0, MAX_TITLE_CHARS).join("").trim()
}

export function addToDayMessage(title: string): string {
  return /[а-яё]/i.test(title) ? `Добавь в день «${title}»` : `Add "${title}" to the day`
}

function scrollToBlock(blockId: number): void {
  const block = document.querySelector(`[data-schedule-block="${blockId}"]`)
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches
  block?.scrollIntoView?.({ block: "center", behavior: reduced ? "auto" : "smooth" })
}

/** Provide the "Add to day" button and the link badge with the page's state. */
export function provideAddToDay(revision: ScheduleRevisionState, pushUndo: (action: UndoAction) => void): void {
  const { queue, isProcessing, activeSource, pendingSource, hasPendingRequest, submitInput } = useChat(revision)
  const flashingBlockId = ref<number | null>(null)
  let flashTimer: ReturnType<typeof setTimeout> | undefined

  const linkedProviders = computed(() =>
    new Map(revision.taskLinks.value.map((link) => [link.block_id, link.provider])))

  function linkedBlockId(provider: TaskProvider, id: string): number | undefined {
    return revision.taskLinks.value.find((link) => link.provider === provider && link.external_id === id)?.block_id
  }

  function stateOf(provider: TaskProvider, id: string): AddToDayState {
    const same = (item: Pick<SourceTask, "provider" | "id"> | null | undefined) =>
      item?.provider === provider && item.id === id
    if (linkedBlockId(provider, id) !== undefined) return "in-day"
    if (same(activeSource.value)) return "adding"
    if (queue.value.some((turn) => same(turn.sourceTask)) || same(pendingSource.value)) return "queued"
    // An unconfirmed request must be recovered in the chat first.
    if (hasPendingRequest.value && !isProcessing.value) return "disabled"
    return queue.value.length >= MAX_QUEUED_TURNS ? "disabled" : "idle"
  }

  async function flash(blockId: number): Promise<void> {
    clearTimeout(flashTimer)
    // Drop the class first, so a second click plays the animation again.
    flashingBlockId.value = null
    await nextTick()
    flashingBlockId.value = blockId
    flashTimer = setTimeout(() => { flashingBlockId.value = null }, BLOCK_FLASH_MS)
  }

  function activate(provider: TaskProvider, id: string, title: string): void {
    const state = stateOf(provider, id)
    if (state === "in-day") {
      const blockId = linkedBlockId(provider, id)!
      scrollToBlock(blockId)
      void flash(blockId)
      return
    }
    const cut = chatTitle(title)
    if (state !== "idle" || !cut) return
    submitInput(addToDayMessage(cut), pushUndo, { sourceTask: { provider, id, title: cut } })
  }

  onUnmounted(() => clearTimeout(flashTimer))
  provide(AddToDayKey, { stateOf, activate, linkedProviders, flashingBlockId })
}

export function useAddToDay(): AddToDayContext | undefined {
  return inject(AddToDayKey, undefined)
}
