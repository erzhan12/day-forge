export interface HabitRewardDelivery {
  date: string
  state: "waiting" | "done" | "cancelled"
  problem: string | null
  habit_name: string | null
  streak: number | null
}

export interface HabitRewardLink {
  id: number
  task_id: string
  task_type: "habit" | "daily"
  habit_id: number
  pause_reason: string | null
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
}

/** A Habitica Habit or Daily that can be paired. */
export interface HabitRewardItem {
  id: string
  title: string
  type: "habit" | "daily"
}
