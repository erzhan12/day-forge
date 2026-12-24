import { inject, onUnmounted, provide, reactive, watch, type InjectionKey, type Ref } from "vue"
import type { TaskLink, TaskProvider, UndoAction } from "../types"
import { requestJson } from "./useHttp"
import { registerMutationUndo } from "./useMutationUndo"
import { useSchedule } from "./useSchedule"
import type { ScheduleRevisionState } from "./useScheduleRevision"

/** Another tab is syncing: ask again after this time. */
export const SYNC_POLL_MS = 3000

export interface BlockSync {
  state: "linked" | "syncing" | "failed"
  provider: TaskProvider
  /** Text of the badge or the error, for the tooltip and assistive technology. */
  label: string
}

export interface TaskSyncContext {
  syncOf: (blockId: number) => BlockSync | null
  retry: (blockId: number) => void
  isLinked: (provider: TaskProvider, id: string) => boolean
  isDisabled: Readonly<Ref<boolean>>
  /** Complete the item's block; false when the write was refused. */
  completeItem: (provider: TaskProvider, id: string) => Promise<boolean>
}

export const TaskSyncKey: InjectionKey<TaskSyncContext> = Symbol("taskSync")

const NAMES: Record<TaskProvider, string> = { todoist: "Todoist", habitica: "Habitica" }

const FAILURE_HINTS: Record<string, string> = {
  credentials: "Reconnect it in Settings.",
  disconnected: "Connect it in Settings.",
  not_found: "The task was not found there.",
  rate_limited: "Too many requests, try again in a minute.",
}
const SKIP_HINTS: Record<string, string> = {
  daily_other_day: "Habitica counts a daily only on the current day",
  recurring_moved: "Todoist has already moved this repeating task to its next date",
}

/** Keep each linked item in step with its block's checkbox (feature 0130).
 *
 *  The server decides what is out of step: any accepted snapshot whose link is
 *  `pending` starts one request, whoever changed the checkbox (a click, Undo,
 *  the AI chat). A failure is repeated only by Retry: without `retry` the
 *  server answers with the stored failure, so an old snapshot is harmless. */
export function provideTaskSync(
  revision: ScheduleRevisionState,
  options: {
    pushUndo: (action: UndoAction) => void
    isDisabled: Readonly<Ref<boolean>>
    onTaskSynced?: (provider: TaskProvider) => void
  },
) {
  const { updateBlock } = useSchedule(() => revision.schedule.value?.date ?? "", revision)
  const inFlight = reactive(new Set<number>())
  // Requests that got no usable answer, with the checkbox state they were for.
  const unanswered = reactive(new Map<number, boolean>())
  const timers = new Map<number, ReturnType<typeof setTimeout>>()
  let disposed = false

  const linkOf = (blockId: number) => revision.taskLinks.value.find((link) => link.block_id === blockId)
  const itemLink = (provider: TaskProvider, id: string) =>
    revision.taskLinks.value.find((link) => link.provider === provider && link.external_id === id)
  const blockOf = (blockId: number) => revision.blocks.value.find((block) => block.id === blockId)

  async function sync(link: TaskLink, byUser = false): Promise<void> {
    const blockId = link.block_id
    const completed = blockOf(blockId)?.is_completed
    if (completed === undefined || inFlight.has(blockId)) return
    clearTimeout(timers.get(blockId))
    timers.delete(blockId)
    unanswered.delete(blockId)
    inFlight.add(blockId)
    const result = await requestJson(`/api/blocks/${blockId}/sync-task/`, "POST", byUser ? { retry: true } : undefined)
    inFlight.delete(blockId)
    if (disposed) return
    const next = result.data?.task_link as TaskLink | undefined
    if (result.ok && next) {
      // The checkbox changed while the answer was on its way: the answer is
      // about the old state, so ask once more.
      const changed = blockOf(blockId)?.is_completed !== completed
      revision.updateTaskLink(changed ? { ...next, sync: "pending" } : next)
      if (next.sync === "synced") options.onTaskSynced?.(next.provider)
    } else {
      unanswered.set(blockId, completed)
    }
    run()
  }

  function run(): void {
    const live = new Set(revision.taskLinks.value.map((link) => link.block_id))
    for (const [blockId, timer] of timers) {
      if (live.has(blockId)) continue
      clearTimeout(timer)
      timers.delete(blockId)
    }
    for (const link of revision.taskLinks.value) {
      const blockId = link.block_id
      if (inFlight.has(blockId) || unanswered.get(blockId) === blockOf(blockId)?.is_completed) continue
      if (link.sync === "pending") void sync(link)
      else if (link.sync === "syncing" && !timers.has(blockId)) {
        timers.set(blockId, setTimeout(() => {
          timers.delete(blockId)
          const current = linkOf(blockId)
          if (current) void sync(current)
        }, SYNC_POLL_MS))
      }
    }
  }
  watch(() => revision.taskLinks.value, run, { immediate: true })

  function syncOf(blockId: number): BlockSync | null {
    const link = linkOf(blockId)
    if (!link) return null
    const { provider } = link
    const name = NAMES[provider]
    if (inFlight.has(blockId)) return { state: "syncing", provider, label: "Syncing…" }
    const noAnswer = unanswered.has(blockId) && unanswered.get(blockId) === blockOf(blockId)?.is_completed
      && link.sync !== "synced"
    if (noAnswer || link.sync === "failed") {
      const hint = noAnswer ? undefined : FAILURE_HINTS[link.sync_reason ?? ""]
      return { state: "failed", provider, label: `Not synced with ${name}${hint ? `. ${hint}` : ""}` }
    }
    if (link.sync === "syncing") return { state: "syncing", provider, label: "Syncing…" }
    const skip = link.sync === "skipped" ? SKIP_HINTS[link.sync_reason ?? ""] : undefined
    return { state: "linked", provider, label: `Linked to ${name}${skip ? `. ${skip}.` : ""}` }
  }

  function retry(blockId: number): void {
    const link = linkOf(blockId)
    if (link) void sync(link, true)
  }

  function isItemDone(provider: TaskProvider, id: string): boolean {
    const link = itemLink(provider, id)
    return Boolean(link && blockOf(link.block_id)?.is_completed)
  }

  async function completeItem(provider: TaskProvider, id: string): Promise<boolean> {
    const block = blockOf(itemLink(provider, id)?.block_id ?? -1)
    if (!block || options.isDisabled.value) return false
    const result = await updateBlock(block.id, { is_completed: true })
    registerMutationUndo(result, options.pushUndo, {
      description: `Checked "${block.title}"`,
      type: "toggle",
      silent: true,
    })
    return result.ok
  }

  onUnmounted(() => {
    disposed = true
    for (const timer of timers.values()) clearTimeout(timer)
  })
  provide(TaskSyncKey, {
    syncOf, retry, completeItem,
    isLinked: (provider, id) => itemLink(provider, id) !== undefined,
    isDisabled: options.isDisabled,
  })
  return { isItemDone }
}

export function useTaskSync(): TaskSyncContext | undefined {
  return inject(TaskSyncKey, undefined)
}
