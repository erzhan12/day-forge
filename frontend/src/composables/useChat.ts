// Shared chat state belongs to the current schedule owner. Replacing the
// owner or ending its session clears the transcript, input, and request tokens.
// UI cancellation drops a reply; the mutation owner still settles its write.

import { computed, effectScope, ref, watch, type EffectScope, type Ref } from "vue"
import type { SourceTask, TimeBlock, UndoAction } from "../types"
import {
  isScheduleChangedConflict,
  SCHEDULE_CHANGED_RETRY_MESSAGE,
} from "../utils/aiScheduleConflict"
import { type ApiResult, requestJson } from "./useHttp"
import { registerMutationUndo } from "./useMutationUndo"
import { clearChatRequests, readChatRequest, removeChatRequest, storeChatRequest, type PendingChatRequest } from "../utils/chatRequestRecovery"
import { extractErrorMessage } from "../utils/errorMessage"
import { isAiFailureCode } from "../utils/aiFailure"
import { useScheduleRevision, runScheduleMutation, type ScheduleRevisionState } from "./useScheduleRevision"

export interface ChatMessage {
  role: "user" | "assistant"
  content: string
  ask: string | null
  explanation: string | null
  ts: number
  appliedResult?: AppliedBlockResult[]
  // IDs added by this assistant turn. Sent back with the transcript so the
  // server can tell a partial apply from a preexisting same-title block.
  appliedAddBlockIds?: number[]
  // Feature 0083 (issue #219): set only on the two synthetic failure
  // bubbles below. Sent to the server as `is_error` so the replay guard
  // can exclude a never-applied failed turn from its evidence — see
  // `.claude/rules/ai-safety.md` (chat replay guard).
  isError?: boolean
}

export interface AppliedBlockResult {
  title: string
  start_time: string
  end_time: string
  category: TimeBlock["category"]
  change: "added" | "changed" | "removed"
}

/** Waiting messages only; the in-flight and the failed one do not count. */
export const MAX_QUEUED_TURNS = 5

export interface QueuedTurn {
  id: number
  text: string
  sourceTask?: SourceTask
}

/** A turn with a definite failure. The queue waits until the user resolves it. */
export interface FailedTurn {
  text: string
  intentAction: "continue" | "cancel"
  /** `limit`: the transcript is full, so only a new thread can help. */
  kind: "error" | "limit"
  sourceTask?: SourceTask
}

/** A task item without its title. */
type TaskRef = Pick<SourceTask, "provider" | "id">

const RECOVER_FIRST_MESSAGE = "Recover the previous AI request, or discard it, before sending another turn."

export type SubmitOutcome = "sent" | "queued" | "full" | "blocked"

interface ChatState {
  activeDate: Ref<string | null>
  messages: Ref<ChatMessage[]>
  isProcessing: Ref<boolean>
  lastError: Ref<string | null>
  pendingAsk: Ref<string | null>
  apiHealthy: Ref<boolean>
  draftInput: Ref<string>
  /** The task item the in-flight turn adds. */
  activeSource: Ref<TaskRef | null>
  latestRequestId: number
  pendingRequest: Ref<PendingChatRequest | null>
  pendingIntent: Ref<{ id: string; version: number; expires_at: string; ask: string; sourceTask: TaskRef | null } | null>
  queue: Ref<QueuedTurn[]>
  nextQueueId: number
  failedTurn: Ref<FailedTurn | null>
  /** The draft was started before the open question, so it is not its answer. */
  draftPredatesAsk: Ref<boolean>
  /** Held while a dialog asks whether to discard the queue. */
  queueFrozen: Ref<boolean>
  userId?: number
  scope: EffectScope
  unsubscribe?: () => void
}

function createChatState(): ChatState {
  const draftInput = ref("")
  const draftPredatesAsk = ref(false)
  // Detached: the state outlives whichever component first asked for it,
  // and stops when the schedule owner disposes.
  const scope = effectScope(true)
  scope.run(() => watch(draftInput, (text) => {
    if (!text.trim()) draftPredatesAsk.value = false
  }, { flush: "sync" }))
  return {
    activeDate: ref<string | null>(null), messages: ref<ChatMessage[]>([]),
    isProcessing: ref(false), lastError: ref<string | null>(null),
    pendingAsk: ref<string | null>(null), apiHealthy: ref(true),
    draftInput, activeSource: ref(null), latestRequestId: 0, pendingRequest: ref(null), pendingIntent: ref(null),
    queue: ref([]), nextQueueId: 1, failedTurn: ref(null), draftPredatesAsk, queueFrozen: ref(false),
    scope,
  }
}

let ownerStates = new WeakMap<ScheduleRevisionState, ChatState>()
let standaloneState = createChatState()
let lastAccessedState = standaloneState

function stateFor(owner?: ScheduleRevisionState): ChatState {
  if (!owner) return standaloneState
  let state = ownerStates.get(owner)
  if (!state) {
    state = createChatState()
    ownerStates.set(owner, state)
    state.unsubscribe = owner.subscribeScopeReset((reason) => {
      if (reason === "user" || reason === "session") clearChatRequests(state!.userId)
      if (reason === "date") clearThreadState(state!)
      else clearSessionState(state!)
      state!.pendingRequest.value = null
      if (reason === "dispose") {
        state!.scope.stop()
        state!.unsubscribe?.()
        state!.unsubscribe = undefined
        ownerStates.delete(owner)
        if (lastAccessedState === state) lastAccessedState = standaloneState
      }
    })
  }
  return state
}

function clearThreadState(state: ChatState): void {
  state.latestRequestId += 1
  state.isProcessing.value = false
  state.activeSource.value = null
  state.messages.value = []
  state.pendingAsk.value = null
  state.pendingIntent.value = null
  state.lastError.value = null
  state.queue.value = []
  state.failedTurn.value = null
  state.draftPredatesAsk.value = false
  state.queueFrozen.value = false
}

function clearSessionState(state: ChatState): void {
  clearThreadState(state)
  state.activeDate.value = null
  state.apiHealthy.value = true
  state.draftInput.value = ""
}

interface ChatApiResult extends ApiResult {
  data?: Record<string, unknown> & {
    blocks?: unknown
    explanation?: string | null
    ask?: string | null
    applied?: boolean
    partial?: boolean
    outcomes?: unknown[]
  }
}

function blockKey(block: TimeBlock): string {
  // Chip copy omits `sort_order`: a backend reorder of otherwise identical
  // blocks is not a user-visible mutation in the applied-turn summary.
  return `${block.id}|${block.title}|${block.start_time}|${block.end_time}|${block.category}|${block.is_completed}`
}

// `data.blocks` is the entire post-turn schedule, not a list of mutations.
// Preserve the user-visible diff only, including deletion-only turns.
function appliedResultFromDiff(snapshot: TimeBlock[], blocks: unknown): AppliedBlockResult[] {
  if (!Array.isArray(blocks)) return []
  const after = blocks as TimeBlock[]
  const beforeById = new Map(snapshot.map((block) => [block.id, block]))
  const afterById = new Map(after.map((block) => [block.id, block]))
  const result: AppliedBlockResult[] = []
  for (const block of after) {
    const before = beforeById.get(block.id)
    if (!before || blockKey(before) !== blockKey(block)) {
      result.push({ title: block.title, start_time: block.start_time, end_time: block.end_time, category: block.category, change: before ? "changed" : "added" })
    }
  }
  for (const block of snapshot) {
    if (!afterById.has(block.id)) result.push({ title: block.title, start_time: block.start_time, end_time: block.end_time, category: block.category, change: "removed" })
  }
  return result
}

function addedBlockIdsFromDiff(snapshot: TimeBlock[], blocks: unknown): number[] | undefined {
  if (!Array.isArray(blocks)) return undefined
  const beforeIds = new Set(snapshot.map((block) => block.id))
  return (blocks as TimeBlock[])
    .filter((block) => !beforeIds.has(block.id))
    .map((block) => block.id)
}

function readTaskRef(value: unknown): TaskRef | null {
  if (!value || typeof value !== "object") return null
  const { provider, id } = value as Record<string, unknown>
  return (provider === "todoist" || provider === "habitica") && typeof id === "string" ? { provider, id } : null
}

function uncertain(result: ApiResult): boolean {
  if (result.ok || result.data?.request_completed === true) return false
  return result.code === "request_in_progress" || result.code === "request_unavailable"
    || result.status === undefined || result.status >= 500 || result.status < 300
}

/** Say why the outcome is still unknown, so "wait" reads differently from "broken". */
function unconfirmedMessage(result: ApiResult): string {
  const next = "Recover it before sending another turn, or discard it."
  if (result.code === "request_in_progress") return `The previous AI request is still processing on the server. Try Recover again in a few seconds, or discard it.`
  if (result.status === undefined) return `Network error: the previous AI result could not be confirmed. ${next}`
  return `The server could not confirm the previous AI result. ${next}`
}

/**
 * Drop a trailing user turn that never got an assistant reply. The chat API
 * requires strictly alternating roles, so a new user turn cannot follow it.
 */
function withoutUnansweredUserTurn(thread: ChatMessage[]): ChatMessage[] {
  return thread.at(-1)?.role === "user" ? thread.slice(0, -1) : thread
}

/** The stored request's text if the user typed it. "Add to day" and Cancel generate theirs. */
function typedRequestText(pending: PendingChatRequest | null): string {
  if (!pending || pending.body.source_task || pending.body.intent_action === "cancel") return ""
  return pending.body.messages.at(-1)?.content ?? ""
}

/** Share one owner's thread between the page, dock, and regenerate button. */
export function useChat(explicitRevision?: ScheduleRevisionState) {
  const revision = useScheduleRevision(explicitRevision)
  const state = stateFor(revision)
  lastAccessedState = state
  const { activeDate, messages, isProcessing, lastError, pendingAsk, apiHealthy, draftInput } = state
  const { queue, failedTurn, draftPredatesAsk, queueFrozen } = state

  // `executeTurn` ignores a call while the writer is busy. Check this before
  // removing a message from the queue or the thread, or the message is lost.
  function canStart(): boolean {
    return Boolean(revision && !revision.busy.value) && !isProcessing.value && !state.pendingRequest.value
  }
  function setActiveDate(date: string): void {
    if (activeDate.value === date) return
    clearThread()
    state.pendingRequest.value = null
    activeDate.value = date
    restorePending()
  }

  function clearThread(): void {
    // Logical cancel: bump the token first so any in-flight resolver sees
    // `myId !== latestRequestId` and skips its writes; then clear UI
    // state directly. After this returns there is no in-flight request
    // that owns the spinner, so resetting it here cannot race.
    clearThreadState(state)
  }

  function restorePending(): void {
    if (!activeDate.value || state.pendingRequest.value) return
    const capture = revision?.capture(activeDate.value)
    state.userId = capture?.userId
    state.pendingRequest.value = readChatRequest(state.userId, activeDate.value)
  }

  /** Send one turn now and wait for it. User input goes through `submitInput`. */
  async function submitTurn(
    text: string, pushUndo: (a: UndoAction) => void, intentAction: "continue" | "cancel" = "continue",
    sourceTask?: SourceTask,
  ): Promise<void> {
    restorePending()
    if (state.pendingRequest.value) {
      lastError.value = RECOVER_FIRST_MESSAGE
      return
    }
    await executeTurn(text, pushUndo, false, intentAction, sourceTask)
  }

  function start(text: string, pushUndo: (a: UndoAction) => void, intentAction: "continue" | "cancel" = "continue", sourceTask?: SourceTask): void {
    submitTurn(text, pushUndo, intentAction, sourceTask).catch((err: unknown) => {
      console.error("useChat: turn rejected:", err)
    })
  }

  function enqueue(text: string, sourceTask?: SourceTask): SubmitOutcome {
    if (queue.value.length >= MAX_QUEUED_TURNS) return "full"
    queue.value = [...queue.value, { id: state.nextQueueId++, text, ...(sourceTask ? { sourceTask } : {}) }]
    return "queued"
  }

  /**
   * Single entry point for user input: send now, answer the open question, or
   * queue. `command` marks text that is never an answer (a suggestion chip).
   * `sourceTask` marks a command that adds a task item (feature 0130); it
   * waits in the queue while another write is being saved.
   * The caller keeps its text unless the outcome is `sent` or `queued`.
   */
  function submitInput(text: string, pushUndo: (a: UndoAction) => void, options: { command?: boolean; sourceTask?: SourceTask } = {}): SubmitOutcome {
    const trimmed = text.trim()
    if (!trimmed) return "blocked"
    const { sourceTask } = options
    const command = options.command || sourceTask !== undefined
    if (isProcessing.value) return enqueue(trimmed, sourceTask)
    restorePending()
    if (state.pendingRequest.value) {
      lastError.value = RECOVER_FIRST_MESSAGE
      return "blocked"
    }
    if (failedTurn.value && (failedTurn.value.kind === "limit" || queue.value.length > 0)) return enqueue(trimmed, sourceTask)
    const answers = pendingAsk.value !== null && !command && !draftPredatesAsk.value
    if (!answers && (pendingAsk.value !== null || queue.value.length > 0)) return enqueue(trimmed, sourceTask)
    if (!canStart()) return sourceTask ? enqueue(trimmed, sourceTask) : "blocked"
    start(trimmed, pushUndo, "continue", sourceTask)
    return "sent"
  }

  /** True when nothing in the chat holds the queue; the page also checks its writer. */
  const queueReady = computed(() => queue.value.length > 0 && !queueFrozen.value && !isProcessing.value
    && !state.pendingRequest.value && pendingAsk.value === null && !failedTurn.value)

  /** Send the first waiting message. Taking it and starting the turn is one synchronous step. */
  function sendNextQueued(pushUndo: (a: UndoAction) => void): void {
    if (!queueReady.value || !canStart()) return
    const [next, ...rest] = queue.value
    queue.value = rest
    start(next.text, pushUndo, "continue", next.sourceTask)
  }

  function removeQueued(id: number): void {
    queue.value = queue.value.filter((item) => item.id !== id)
  }

  function clearQueue(): void {
    queue.value = []
    queueFrozen.value = false
  }

  function setQueueFrozen(frozen: boolean): void {
    queueFrozen.value = frozen
  }

  // Every started turn forgets `failedTurn`, so while it is set the failed
  // user message and its error bubble are the last two messages.
  function withoutFailedPair(): ChatMessage[] {
    return messages.value.at(-1)?.isError ? messages.value.slice(0, -2) : messages.value
  }

  function skipFailed(): void {
    if (!failedTurn.value) return
    // The server validates the whole transcript, so a rejected message left
    // in the thread could make every later turn fail as well.
    messages.value = withoutFailedPair()
    failedTurn.value = null
    lastError.value = null
  }

  function retryFailed(pushUndo: (a: UndoAction) => void): void {
    const failed = failedTurn.value
    if (!failed || !canStart()) return
    skipFailed()
    // Nothing is left to cancel once the server has dropped the question.
    if (failed.intentAction === "cancel" && !state.pendingIntent.value) return
    start(failed.text, pushUndo, failed.intentAction, failed.sourceTask)
  }

  /**
   * Leave a full transcript: empty the thread, keep the queue, and send the
   * failed message first. A saved question stays bound, because the server
   * holds its context and the message may be its answer.
   */
  function startNewChat(pushUndo: (a: UndoAction) => void): void {
    const failed = failedTurn.value
    if (!failed || !canStart()) return
    messages.value = []
    failedTurn.value = null
    lastError.value = null
    if (!state.pendingIntent.value) {
      pendingAsk.value = null
      if (failed.intentAction === "cancel") return
    }
    start(failed.text, pushUndo, failed.intentAction, failed.sourceTask)
  }

  async function recoverPending(pushUndo: (a: UndoAction) => void): Promise<void> {
    restorePending()
    if (!state.pendingRequest.value) return
    await executeTurn("", pushUndo, true)
  }

  /**
   * Explicit escape from an unconfirmed request. The original request may
   * already have been applied, so this only forgets the local record: it
   * never rewinds the schedule or adds an Undo entry, and the next turn
   * gets a fresh request_id.
   */
  function discardPending(): void {
    const pending = state.pendingRequest.value
    if (!pending) return
    // A late response from the abandoned request must not write to the thread.
    state.latestRequestId += 1
    removeChatRequest(pending)
    state.pendingRequest.value = null
    // The abandoned request has no assistant reply in this thread. Keeping its
    // user turn would send two user turns in a row on the next request, which
    // the server rejects (roles must alternate).
    messages.value = withoutUnansweredUserTurn(messages.value)
    // The abandoned request's finally block skips its writes (stale id), so release the spinner here.
    isProcessing.value = false
    state.activeSource.value = null
    lastError.value = null
    apiHealthy.value = true
  }

  async function cancelPendingIntent(pushUndo: (a: UndoAction) => void): Promise<void> {
    restorePending()
    if (!state.pendingIntent.value || state.pendingRequest.value) return
    await executeTurn("Cancel pending request.", pushUndo, false, "cancel")
  }

  async function executeTurn(
    text: string,
    pushUndo: (a: UndoAction) => void,
    recovering: boolean,
    intentAction: "continue" | "cancel" = "continue",
    sourceTask?: SourceTask,
  ): Promise<void> {
    if (activeDate.value === null) {
      // Surface a user-visible message before throwing — if the
      // Schedule.vue watcher ever regresses, the user sees something
      // actionable in the dock instead of a silent no-op. The throw
      // remains so unit tests catch the regression deterministically.
      lastError.value = "Chat not initialised — please reload the page."
      throw new Error(
        "useChat.submitTurn called before setActiveDate — caller must " +
          "register the active date first.",
      )
    }
    const trimmed = text.trim()
    if (!trimmed && !recovering) return

    // The UI token controls transcript updates; the owner controls writes.
    const requestDate = activeDate.value

    // The mutation owner captures canonical blocks and revision together.
    // A second request must not replace the first request's UI token.
    if (!revision || revision.busy.value) {
      return
    }
    const myId = ++state.latestRequestId
    isProcessing.value = true
    lastError.value = null
    failedTurn.value = null

    if (!recovering) messages.value = [
      ...withoutUnansweredUserTurn(messages.value),
      {
        role: "user",
        content: trimmed,
        ask: null,
        explanation: null,
        ts: Date.now(),
      },
    ]

    let pending = recovering ? state.pendingRequest.value : null
    if (recovering && pending && messages.value.length === 0) {
      messages.value = pending.body.messages.map(m => ({
        role: m.role as "user" | "assistant", content: m.content,
        ask: m.is_ask ? m.content : null, explanation: null, ts: Date.now(),
        isError: m.is_error, appliedAddBlockIds: m.applied_add_block_ids,
      }))
    }
    const source = recovering ? pending?.body.source_task : sourceTask
    state.activeSource.value = source ?? null
    let result: ChatApiResult
    try {
      result = await runScheduleMutation(revision, requestDate, async (capture) => {
        if (!pending) {
          pending = {
            date: requestDate, userId: capture.userId,
            body: {
              request_id: crypto.randomUUID(), expected_revision: capture.revision,
              // Adding an item is a new command, never an answer.
              ...(source ? { source_task: { ...source } } : state.pendingIntent.value ? {
                pending_intent_id: state.pendingIntent.value.id,
                pending_intent_version: state.pendingIntent.value.version,
                intent_action: intentAction,
              } : {}),
              messages: messages.value.map(({ role, content, ask, isError, appliedAddBlockIds }) => ({
                role, content,
                ...(role === "assistant" && ask !== null ? { is_ask: true } : {}),
                ...(role === "assistant" && isError ? { is_error: true } : {}),
                ...(role === "assistant" && appliedAddBlockIds !== undefined ? { applied_add_block_ids: [...appliedAddBlockIds] } : {}),
              })),
            },
          }
          state.userId = capture.userId
          if (!storeChatRequest(pending)) {
            return { ok: false, status: 400, errors: { detail: "Cannot save AI recovery state. Enable session storage before sending." } }
          }
          state.pendingRequest.value = pending
        }
        // Exactly one immediate transport retry. Never manufacture a new
        // transcript/revision/UUID, and never retry across a session boundary.
        let response: ApiResult
        for (let attempt = 0; ; attempt++) {
          response = await requestJson(`/api/ai/schedules/${requestDate}/chat/`, "POST", pending.body, { expectedUserId: pending.userId })
          // A proxy can deliver an empty 200 without triggering fetch's body
          // error. Only a receipt for this UUID establishes a terminal result.
          if ((response.ok || response.data?.request_completed === true)
            && (response.data?.request_completed !== true || response.data.request_id !== pending.body.request_id)) {
            response = { ok: false, status: 503, code: "request_unavailable", errors: { detail: "AI response could not be verified. Recover the original request." } }
          }
          if (!uncertain(response) || response.code === "request_in_progress" || attempt === 1
            || myId !== state.latestRequestId || !revision.isCurrent(capture)) break
        }
        return response
      }) as ChatApiResult
    } finally {
      // Only the most-recent owner of the latest-request slot may clear
      // the spinner. If `clearThread` (manual or via date change) or a
      // newer `submitTurn` ran while we were awaiting, leave the spinner
      // alone — those callers either cleared it directly or own it now.
      if (myId === state.latestRequestId) {
        isProcessing.value = false
        state.activeSource.value = null
      }
    }

    if (pending && !uncertain(result)) {
      removeChatRequest(pending)
      if (state.pendingRequest.value?.body.request_id === pending.body.request_id) state.pendingRequest.value = null
    }
    // A cancelled turn can still commit, but cannot update a newer thread.
    if (myId !== state.latestRequestId) return

    if (result.ok) {
      apiHealthy.value = true
      const data = result.data ?? {}
      const intent = data.pending_intent as Record<string, unknown> | null | undefined
      state.pendingIntent.value = intent && typeof intent.id === "string"
        && Number.isSafeInteger(intent.version) && Number(intent.version) >= 1
        && typeof intent.expires_at === "string" && typeof intent.ask === "string"
        ? { id: intent.id, version: Number(intent.version), expires_at: intent.expires_at, ask: intent.ask, sourceTask: readTaskRef(intent.source_task) }
        : null
      const ask = typeof data.ask === "string" ? data.ask : null
      const explanation =
        typeof data.explanation === "string" ? data.explanation : null
      const applied = data.applied === true
      const partial = data.partial === true
      const snapshot = result.mutation?.previousBlocks ?? []
      const appliedResult = applied && !partial && result.mutation
        ? appliedResultFromDiff(snapshot, data.blocks)
        : undefined
      const appliedAddBlockIds = ask === null
        ? undefined
        : applied && result.mutation
          ? addedBlockIdsFromDiff(snapshot, data.blocks)
          : applied ? undefined : []

      // Prefer ask over explanation in the assistant message's `content`
      // so the next turn's transcript carries the actual question the
      // user is answering. Both fields are stored separately so callers
      // that want to render them distinctly can.
      messages.value = [
        ...messages.value,
        {
          role: "assistant",
          content: ask ?? explanation ?? "",
          ask,
          explanation,
          ts: Date.now(),
          appliedResult,
          appliedAddBlockIds,
        },
      ]
      pendingAsk.value = ask
      // Set here, not from a watcher: the server may repeat the same question.
      draftPredatesAsk.value = ask !== null && draftInput.value.trim() !== ""

      if (applied) registerMutationUndo(result, pushUndo, {
        description: explanation || "AI chat",
        type: "ai",
        silent: true,
      })
      if (result.code === "schedule_sync_failed") lastError.value = "Changes were saved, but the display could not refresh. Reload the page."
      return
    }

    if (uncertain(result) && state.pendingRequest.value) {
      apiHealthy.value = false
      lastError.value = unconfirmedMessage(result)
      // No synthetic is_error bubble: the original write may have committed.
      return
    }

    failedTurn.value = {
      text: pending?.body.messages.at(-1)?.content ?? trimmed,
      intentAction: pending?.body.intent_action === "cancel" ? "cancel" : "continue",
      kind: result.code === "chat_transcript_limit" ? "limit" : "error",
      ...(source ? { sourceTask: source } : {}),
    }
    // Failure path — keep the optimistically-appended user message and
    // append a synthetic assistant bubble carrying the error so the
    // user has a record they can edit and retry against.
    if (result.code === "pending_intent_stale") {
      state.pendingIntent.value = null
      pendingAsk.value = null
    }
    if (isScheduleChangedConflict(result)) {
      // The question is gone with its intent; the queue must not wait for it.
      state.pendingIntent.value = null
      pendingAsk.value = null
      apiHealthy.value = true
      lastError.value = SCHEDULE_CHANGED_RETRY_MESSAGE
      messages.value = [
        ...messages.value,
        {
          role: "assistant",
          content: SCHEDULE_CHANGED_RETRY_MESSAGE,
          ask: null,
          explanation: null,
          ts: Date.now(),
          isError: true,
        },
      ]
      return
    }
    if (
      result.status === undefined ||
      result.status === 502 ||
      result.status === 503 ||
      result.status === 504
    ) {
      apiHealthy.value = false
    }
    const errMessage =
      result.status === 503 && !isAiFailureCode(result.code)
        ? "AI is unavailable — manual editing still works."
        : extractErrorMessage(result.errors, "AI chat failed")
    lastError.value = errMessage
    messages.value = [
      ...messages.value,
      {
        role: "assistant",
        content: errMessage,
        ask: null,
        explanation: null,
        ts: Date.now(),
        isError: true,
      },
    ]
  }

  return {
    activeDate,
    messages,
    isProcessing,
    lastError,
    pendingAsk,
    apiHealthy,
    draftInput,
    setActiveDate,
    clearThread,
    submitTurn,
    recoverPending,
    discardPending,
    cancelPendingIntent,
    queue,
    failedTurn,
    draftPredatesAsk,
    queueReady,
    submitInput,
    sendNextQueued,
    removeQueued,
    clearQueue,
    setQueueFrozen,
    retryFailed,
    skipFailed,
    startNewChat,
    activeSource: state.activeSource,
    pendingSource: computed(() => pendingAsk.value === null ? null : state.pendingIntent.value?.sourceTask ?? null),
    hasPendingIntent: computed(() => state.pendingIntent.value !== null),
    hasPendingRequest: computed(() => state.pendingRequest.value !== null),
    pendingRequestText: computed(() => state.pendingRequest.value?.body.messages.at(-1)?.content ?? ""),
    copyableRequestText: computed(() => typedRequestText(state.pendingRequest.value)),
  }
}

// Test-only reset for direct composable tests that construct many owners.
export function _resetChatStateForTests(): void {
  clearSessionState(lastAccessedState)
  lastAccessedState.scope.stop()
  lastAccessedState.unsubscribe?.()
  if (standaloneState !== lastAccessedState) standaloneState.scope.stop()
  ownerStates = new WeakMap()
  standaloneState = createChatState()
  lastAccessedState = standaloneState
}

export function _peekLatestRequestId(): number {
  return lastAccessedState.latestRequestId
}

/** Clear the current applied-turn chip after a successful AI undo. */
export function clearAppliedResultForUndo(owner?: ScheduleRevisionState): void {
  const state = owner ? stateFor(owner) : lastAccessedState
  const next = [...state.messages.value]
  for (let i = next.length - 1; i >= 0; i--) {
    if (next[i].appliedResult) {
      next[i] = { ...next[i], appliedResult: undefined }
      break
    }
  }
  state.messages.value = next
}
