import { formatDuration } from "./duration"

// The planning report of GET /api/export/planning/{date}/?format=json
// (features 0140 and 0142, docs/api.md).

export type PlanGroup = "ahead" | "on_the_go" | "afterwards" | "ai_draft" | "unknown"
export type ChangeKind = "moved" | "postponed" | "corrected" | "resized" | "deleted_before_start" | "deleted_after_start"

export interface GroupCount { blocks: number; completed: number; deleted: number }
export interface ChangeCount { operations: number; blocks: number }

export interface PlanningTotals {
  history_complete: boolean
  planned_share: number | null
  groups: Record<PlanGroup, GroupCount>
  changes: Record<ChangeKind, ChangeCount>
  change_operations: number
}
export interface PlanningDay extends PlanningTotals { date: string }

export interface BlockChange {
  operation: number
  kind: ChangeKind
  /** Local ISO time with its offset. */
  at: string
  source: string
  from: string
  to: string | null
}
export interface PlanningBlock {
  title: string
  start_time: string
  end_time: string
  category: string
  is_completed: boolean
  deleted: boolean
  group: PlanGroup
  source: string | null
  created_at: string | null
  planned_start: string | null
  planned_end: string | null
  lead_minutes: number | null
  changes: BlockChange[]
}
export interface PlanningRules { planning_lead_minutes: number; planning_morning_time: string }
export interface PlanningReport {
  from: string
  to: string
  settings: PlanningRules
  history_start: string | null
  total: PlanningTotals
  days: PlanningDay[]
  /** Present for a report of one day. */
  blocks?: PlanningBlock[]
}

export const PLAN_GROUPS: readonly { key: PlanGroup; label: string; short: string; counted: boolean }[] = [
  { key: "ahead", label: "Planned ahead", short: "Ahead", counted: true },
  { key: "on_the_go", label: "On the go", short: "Go", counted: true },
  { key: "afterwards", label: "Added afterwards", short: "After", counted: true },
  { key: "ai_draft", label: "AI draft", short: "AI", counted: false },
  { key: "unknown", label: "Not recorded", short: "Unrec.", counted: false },
]

export const CHANGE_KINDS: readonly { key: ChangeKind; label: string }[] = [
  { key: "moved", label: "Moved" },
  { key: "postponed", label: "Postponed" },
  { key: "corrected", label: "Time corrected" },
  { key: "resized", label: "Resized" },
  { key: "deleted_before_start", label: "Deleted before start" },
  { key: "deleted_after_start", label: "Deleted after start" },
]

const SOURCES: Record<string, string> = {
  manual: "Manually",
  calendar: "Calendar",
  ai_chat: "AI chat",
  ai_draft: "AI draft",
  undo: "Undo",
}

export const groupLabel = (key: PlanGroup): string => PLAN_GROUPS.find((group) => group.key === key)!.label
export const changeLabel = (key: ChangeKind): string => CHANGE_KINDS.find((kind) => kind.key === key)!.label
export const sourceLabel = (source: string | null): string => source === null ? "Not recorded" : SOURCES[source] ?? source

export function plural(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? "" : "s"}`
}

export function isPlanningReport(value: unknown, days: number): value is PlanningReport {
  const report = value as Partial<PlanningReport> | undefined
  return Boolean(report?.settings && report.total?.groups && report.total.changes)
    && Array.isArray(report?.days) && report.days.length === days
    && (days > 1 || Array.isArray(report.blocks))
}

// --- Totals -------------------------------------------------------------------

/** Rounds halves to even, like Python's `round` that made the daily shares. */
function percent(part: number, whole: number): number {
  const exact = (100 * part) / whole
  const floor = Math.floor(exact)
  if (exact - floor === 0.5) return floor % 2 === 0 ? floor : floor + 1
  return Math.round(exact)
}

export function countedBlocks(totals: Pick<PlanningTotals, "groups">): number {
  return PLAN_GROUPS.reduce((sum, group) => sum + (group.counted ? totals.groups[group.key].blocks : 0), 0)
}

export function totalBlocks(totals: Pick<PlanningTotals, "groups">): number {
  return PLAN_GROUPS.reduce((sum, group) => sum + totals.groups[group.key].blocks, 0)
}

/** Adds up days: a week, or the shown part of a longer report. */
export function addUp(days: readonly PlanningDay[]): PlanningTotals {
  const groups = Object.fromEntries(PLAN_GROUPS.map(({ key }) => [key, {
    blocks: days.reduce((sum, day) => sum + day.groups[key].blocks, 0),
    completed: days.reduce((sum, day) => sum + day.groups[key].completed, 0),
    deleted: days.reduce((sum, day) => sum + day.groups[key].deleted, 0),
  }])) as Record<PlanGroup, GroupCount>
  const changes = Object.fromEntries(CHANGE_KINDS.map(({ key }) => [key, {
    operations: days.reduce((sum, day) => sum + day.changes[key].operations, 0),
    blocks: days.reduce((sum, day) => sum + day.changes[key].blocks, 0),
  }])) as Record<ChangeKind, ChangeCount>
  const counted = countedBlocks({ groups })
  return {
    history_complete: days.every((day) => day.history_complete),
    planned_share: counted ? percent(groups.ahead.blocks, counted) : null,
    groups,
    changes,
    change_operations: days.reduce((sum, day) => sum + day.change_operations, 0),
  }
}

/** Seven days each, counted from the end, so that the last week ends today. */
export function weeksOf(days: readonly PlanningDay[]): PlanningDay[][] {
  const weeks: PlanningDay[][] = []
  for (let end = days.length; end > 0; end -= 7) weeks.unshift(days.slice(Math.max(0, end - 7), end))
  return weeks
}

// --- History ------------------------------------------------------------------

export function isBeforeHistory(date: string, historyStart: string | null): boolean {
  return historyStart === null || date < historyStart
}

/** A day inside the history whose events do not explain all of its blocks. */
export function hasPartialHistory(day: PlanningDay, historyStart: string | null): boolean {
  return !day.history_complete && !isBeforeHistory(day.date, historyStart)
}

// --- Dates --------------------------------------------------------------------

function civil(date: string, options: Intl.DateTimeFormatOptions): string {
  return new Date(`${date}T12:00:00Z`).toLocaleDateString("en-US", { timeZone: "UTC", ...options })
}

/** `Jan 14` */
export const monthDay = (date: string): string => civil(date, { month: "short", day: "numeric" })
/** `Thu` */
export const weekday = (date: string): string => civil(date, { weekday: "short" })
/** `Thu Jan 14` */
export const shortDay = (date: string): string => `${weekday(date)} ${monthDay(date)}`

/** `Jan 8 – Jan 14, 2027` */
export function periodTitle(from: string, to: string): string {
  const year = from.slice(0, 4) === to.slice(0, 4) ? "" : `, ${from.slice(0, 4)}`
  return `${monthDay(from)}${year} – ${monthDay(to)}, ${to.slice(0, 4)}`
}

/** The local time in `at`, with its date when that is another day than `date`. */
export function momentLabel(at: string, date?: string): string {
  const time = at.slice(11, 16)
  return at.slice(0, 10) === date ? time : `${monthDay(at.slice(0, 10))}, ${time}`
}

// --- Texts --------------------------------------------------------------------

const range = (value: string): string => value.replace("-", "–")

export const blockTime = (block: PlanningBlock): string => `${block.start_time}–${block.end_time}`

/** `Moved 10:30–11:30 → 11:05–12:05` */
export function changeText(change: BlockChange): string {
  if (change.to === null) return changeLabel(change.kind)
  return `${changeLabel(change.kind)} ${range(change.from)} → ${range(change.to)}`
}

/** The time from the creation to the first start, and why a late one still counts. */
export function leadText(block: PlanningBlock, rules: PlanningRules): string {
  const lead = block.lead_minutes
  if (lead === null) return ""
  const moved = block.planned_start !== block.start_time
  const start = moved ? "its first start" : "start"
  if (lead === 0) return `at ${start}`
  if (lead < 0) return `${formatDuration(-lead)} after ${start}`
  const early = block.group === "ahead" && lead < rules.planning_lead_minutes
  return `${formatDuration(lead)} before ${start}${early ? `, before ${rules.planning_morning_time}` : ""}`
}

export function ruleText(rules: PlanningRules): string {
  const { planning_lead_minutes: lead, planning_morning_time: morning } = rules
  if (lead === 0) return "Planned ahead = created before its start."
  const time = lead % 60 === 0 ? plural(lead / 60, "hour") : formatDuration(lead)
  return `Planned ahead = created at least ${time} before its start, or before ${morning} that day and before its start.`
}

export interface PlanAction { operation: number; at: string; text: string }

function changeSentence(block: PlanningBlock, change: BlockChange): string {
  const title = `“${block.title}”`
  if (change.kind === "deleted_before_start") return `deleted ${title} before its start`
  if (change.kind === "deleted_after_start") return `deleted ${title} after its start`
  const verb = change.kind === "corrected" ? "corrected the time of" : change.kind
  return `${verb} ${title} ${range(change.from)} → ${range(change.to ?? "")}`
}

/** One entry per action, in time order, with every block that it changed. */
export function planActions(blocks: readonly PlanningBlock[]): PlanAction[] {
  const byOperation = new Map<number, { at: string; sentences: string[] }>()
  for (const block of blocks) {
    for (const change of block.changes) {
      const action = byOperation.get(change.operation) ?? { at: change.at, sentences: [] }
      action.sentences.push(changeSentence(block, change))
      byOperation.set(change.operation, action)
    }
  }
  return [...byOperation]
    .sort(([a], [b]) => a - b)
    .map(([operation, { at, sentences: [first, ...rest] }]) => ({
      operation,
      at,
      text: `${first[0].toUpperCase()}${first.slice(1)}.${rest.length ? ` The same action ${rest.join(", ")}.` : ""}`,
    }))
}

/** Other blocks changed by the same action, for the details of one block. */
export function sameActionTitles(blocks: readonly PlanningBlock[], block: PlanningBlock, change: BlockChange): string[] {
  return blocks
    .filter((other) => other !== block && other.changes.some(({ operation }) => operation === change.operation))
    .map((other) => other.title)
}

/** One line about a day of the chart; also the name of its column. */
export function daySummary(day: PlanningDay, options: { partial: boolean; today: boolean }): string {
  const groups = PLAN_GROUPS.filter(({ key }) => day.groups[key].blocks)
    .map(({ key, label }) => `${label} ${day.groups[key].blocks}`).join(", ")
  const share = day.planned_share === null
    ? "no share"
    : `${day.planned_share}% planned ahead (${day.groups.ahead.blocks} of ${countedBlocks(day)})`
  return [
    `${shortDay(day.date)}: ${groups ? `${share} · ${groups}` : "no blocks"}`,
    plural(day.change_operations, "action"),
    ...(options.partial ? ["partial history"] : []),
    ...(options.today ? ["today, in progress"] : []),
  ].join(" · ")
}
