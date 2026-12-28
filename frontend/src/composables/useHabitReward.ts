import { reactive } from "vue"
import type { HabitRewardItem, HabitRewardStatus } from "../types/habitReward"
import { extractErrorMessage } from "../utils/errorMessage"
import { requestJson } from "./useHttp"
import { useIntegrationAccount } from "./useIntegrationAccount"

const BASE = "/api/habit-reward"

interface HabitRewardState {
  status: HabitRewardStatus | null
  loading: boolean
  error: string | null
  /** Null until Habitica has answered. Titles are never stored by the server. */
  items: HabitRewardItem[] | null
  itemsError: string | null
}

/** The habit-reward section of Settings (feature 0131). Every write returns the whole status. */
export function useHabitReward() {
  const state = reactive<HabitRewardState>({
    status: null, loading: false, error: null, items: null, itemsError: null,
  })
  const controller = useIntegrationAccount({
    state,
    readUrl: `${BASE}/account/`,
    accept: (data) => {
      if (Array.isArray(data?.links)) state.status = data as unknown as HabitRewardStatus
    },
    lockMessage: "Another change is still being saved.",
  })

  let itemsSeq = 0

  function clearItems(): void {
    itemsSeq += 1
    state.items = null
    state.itemsError = null
  }

  async function fetchItems(): Promise<void> {
    clearItems()
    const seq = itemsSeq
    const result = await requestJson(`${BASE}/items/`, "GET")
    if (seq !== itemsSeq) return
    if (result.ok && Array.isArray(result.data?.items)) {
      state.items = result.data.items as HabitRewardItem[]
    } else {
      state.itemsError = extractErrorMessage(result.errors, "Could not read your Habitica items.")
    }
  }

  const write = (path: string, method: "POST" | "DELETE", body?: Record<string, unknown>) =>
    controller.write(method === "POST" ? "connect" : "disconnect", `${BASE}${path}`, method, body)

  return {
    state,
    fetchStatus: controller.read,
    fetchItems,
    clearItems,
    connect: (apiKey: string) => write("/account/", "POST", { api_key: apiKey }),
    disconnect: () => write("/account/", "DELETE"),
    addLink: (taskId: string, habitId: number) =>
      write("/links/", "POST", { task_id: taskId, habit_id: habitId }),
    saveSteps: (goal: number, habitId: number) =>
      write("/steps/", "POST", { goal, habit_id: habitId }),
    resumeLink: (id: number) => write(`/links/${id}/resume/`, "POST"),
    removeLink: (id: number) => write(`/links/${id}/`, "DELETE"),
  }
}
