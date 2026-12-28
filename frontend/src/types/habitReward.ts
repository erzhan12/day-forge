/** The result of habit-reward's draw for one completion (feature 0139). */
export interface RewardResult {
  won: boolean
  name: string | null
  pieces_earned: number | null
  pieces_required: number | null
}

/** A completion of the viewed day with a known result. */
export interface HabitRewardOfDay {
  habit_name: string | null
  reward: RewardResult
}

export interface HabitRewardDelivery {
  date: string
  state: "waiting" | "done" | "cancelled"
  problem: string | null
  habit_name: string | null
  streak: number | null
  /** Null while the result is not known. */
  reward: RewardResult | null
}

export interface HabitRewardLink {
  id: number
  task_id: string
  task_type: "habit" | "daily"
  habit_id: number
  pause_reason: string | null
  last: HabitRewardDelivery | null
}

/** The WHOOP step goal paired with a habit (feature 0145). Steps themselves never get here. */
export interface HabitRewardSteps {
  id: number
  goal: number
  habit_id: number
  pause_reason: string | null
  problem: string | null
  last: HabitRewardDelivery | null
}

export interface HabitRewardStatus {
  enabled: boolean
  connected: boolean
  paused: boolean
  problem: string | null
  habitica_zone_differs: boolean
  /** Set only when it differs from the user's saved zone. */
  reward_time_zone: string | null
  last_checked_at: string | null
  links: HabitRewardLink[]
  /** Null when the server has no WHOOP. */
  whoop: "connected" | "disconnected" | null
  steps: HabitRewardSteps | null
}

/** A Habitica Habit or Daily that can be paired. */
export interface HabitRewardItem {
  id: string
  title: string
  type: "habit" | "daily"
}
