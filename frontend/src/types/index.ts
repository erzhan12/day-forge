export interface TimeBlock {
  id: number
  title: string
  start_time: string // "HH:MM"
  end_time: string // "HH:MM"
  category: string
  is_completed: boolean
  sort_order: number
  restore_proof?: string
}

export type TaskProvider = "todoist" | "habitica"

/** Links a block to the Todoist or Habitica item it was added from (feature
 *  0130). A flat list beside the blocks, never a field of a block: block
 *  values are compared with `===`. */
export interface TaskLink {
  block_id: number
  provider: TaskProvider
  external_id: string
  /** How the item stands to the block's checkbox, as the server knows it. */
  sync: "synced" | "pending" | "syncing" | "failed" | "skipped"
  sync_reason: string | null
}

/** The task item whose title a chat turn adds to the day. */
export interface SourceTask {
  provider: TaskProvider
  id: string
  title: string
}

export interface Schedule {
  revision: number
  id: number
  date: string // "YYYY-MM-DD"
  status: "draft" | "active" | "reviewed"
}

export interface RenderItem {
  type: "block" | "gap"
  block?: TimeBlock
  start_time: string
  end_time: string
  duration_minutes: number
}

export interface UndoAction {
  description: string
  type: "drag" | "edit" | "toggle" | "add" | "delete" | "ai" | "draft"
  previousBlocks: TimeBlock[]
  scheduleDate: string
  expected_revision: number
  previous_revision: number
  generation?: number
  // When true, the action is pushed onto the undo stack (Cmd+Z still works)
  // but no toast is shown — used for obvious in-UI edits where the result is
  // already visible on the timeline (issue #54). Absence means "show toast".
  silent?: boolean
}

export interface TemplateBlock {
  title: string
  start_time: string // "HH:MM"
  end_time: string // "HH:MM"
  category: string
}

export interface Template {
  id: number
  name: string
  type: "weekday" | "weekend"
  blocks: TemplateBlock[]
}

export interface Rule {
  id: number
  text: string
  is_active: boolean
  priority: number
}

// Travel-time rule for adding external calendar events to the timeline
// (feature 0026). Keyword matches win over calendar-only matches; ascending
// `order` breaks ties within each class. Empty `category` means "no override"
// — the created block uses "other".
export interface TravelRule {
  id: number
  keyword: string
  calendar_name: string
  travel_there_minutes: number
  travel_back_minutes: number
  category: string
  order: number
}

// Keyed off the existing TimeBlock category union so adding/renaming a
// category surfaces a compile error wherever this type is consumed.
export type CategoryMinutes = Record<string, number>

export type CategoryColorId = "blue" | "violet" | "emerald" | "gray" | "amber" | "rose" | "cyan" | "indigo"
export interface UserCategory {
  id: number
  slug: string
  label: string
  color_id: CategoryColorId
  sort_order: number
  is_sink: boolean
  is_new_block_default: boolean
}

// Discriminator for the sound-notification feature (issue #56): which
// boundary of a block was crossed. Shared by the fired-Set key and the
// playSound signature so the two stay aligned.
export type SoundEventType = "start" | "end"

export interface DailyReview {
  id: number | null
  schedule_id: number
  date: string // "YYYY-MM-DD"
  status: Schedule["status"]
  planned_count: number
  completed_count: number
  skipped_count: number
  // null when planned_count === 0 (rest day) — distinguishes from 0% completed.
  completion_rate: number | null
  planned_minutes_by_category: CategoryMinutes
  completed_minutes_by_category: CategoryMinutes
  notes: string
  created_at: string | null
  updated_at: string | null
  snapshot_kind: "current" | "frozen"
  reviewed_revision: number | null
}

export interface StreakInfo {
  current: number
  threshold: number
  window_days: number
}

// SYNC ALERT: when adding/renaming a theme id, also update
// `backend/templates_mgr/models.py:UserPreferences.Theme` and the
// registry in `frontend/src/utils/themes.ts`.
export type ThemeId = "classic" | "strategic" | "light_premium" | "dark_4a"

export interface UiPreferences {
  default_block_gap_minutes?: number
  theme: ThemeId
  // Optional/unknown keeps partial or stale Inertia props safe at the
  // TypeScript boundary; useChatSuggestions performs runtime resolution.
  chat_suggestions?: unknown
}

export interface ScheduleWindow {
  start: string
  end: string
}

/** Route/API settings wire shape; timeline consumers deliberately use ScheduleWindow. */
export interface ScheduleSettingsWire extends ScheduleWindow {
  time_zone: string
}

/** What the planning report counts as planned ahead (feature 0140). */
export interface PlanningSettings {
  lead_minutes: number
  morning_time: string
}

// Augment Inertia's shared PageProps so every `usePage()` call site can
// reach `page.props.ui_preferences` without an inline generic.
//
// The augmentation target is @inertiajs/core (where PageProps is defined),
// not @inertiajs/vue3 — augmenting the latter would miss the actual type
// and leave the property typed as `unknown`.
declare module "@inertiajs/core" {
  interface PageProps {
    ui_preferences?: UiPreferences
    schedule_window?: ScheduleSettingsWire
  }
}
