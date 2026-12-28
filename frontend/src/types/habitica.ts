export interface HabiticaTask {
  id: string
  title: string
  type: "todo" | "daily"
  due_date: string | null
  completed: boolean
  /** Dailies only; also missing in a list cached before feature 0146. */
  value?: number | null
  streak?: number | null
}

export interface HabiticaAccountStatus {
  connected: boolean
  last_verified_at: string | null
  api_user_id: string | null
}
