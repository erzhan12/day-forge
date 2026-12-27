import { CHANGE_KINDS, PLAN_GROUPS, addUp, type PlanGroup, type PlanningBlock, type PlanningDay, type PlanningReport } from "../../src/utils/planningReport"
import { addCivilDays } from "../../src/utils/date"

export function makeDay(date: string, counts: Partial<Record<PlanGroup, number>> = {}, overrides: Partial<PlanningDay> = {}): PlanningDay {
  const day: PlanningDay = {
    date,
    history_complete: true,
    planned_share: null,
    groups: Object.fromEntries(PLAN_GROUPS.map(({ key }) => [key, { blocks: counts[key] ?? 0, completed: 0, deleted: 0 }])) as PlanningDay["groups"],
    changes: Object.fromEntries(CHANGE_KINDS.map(({ key }) => [key, { operations: 0, blocks: 0 }])) as PlanningDay["changes"],
    change_operations: 0,
  }
  return { ...day, planned_share: addUp([day]).planned_share, ...overrides }
}

/** Consecutive days that end on `to`. */
export function makeDays(to: string, count: number, make: (date: string, index: number) => PlanningDay = (date) => makeDay(date)): PlanningDay[] {
  return Array.from({ length: count }, (_, index) => make(addCivilDays(to, index + 1 - count), index))
}

export function makePlanningBlock(overrides: Partial<PlanningBlock> = {}): PlanningBlock {
  return {
    title: "Focus",
    start_time: "10:00",
    end_time: "11:00",
    category: "work",
    is_completed: false,
    deleted: false,
    group: "ahead",
    source: "manual",
    created_at: "2027-01-13T21:45:00+05:00",
    planned_start: "10:00",
    planned_end: "11:00",
    lead_minutes: 735,
    changes: [],
    ...overrides,
  }
}

export function makeReport(days: PlanningDay[], overrides: Partial<PlanningReport> = {}): PlanningReport {
  return {
    from: days[0].date,
    to: days[days.length - 1].date,
    settings: { planning_lead_minutes: 120, planning_morning_time: "09:00" },
    history_start: "2026-12-27",
    total: addUp(days),
    days,
    ...(days.length === 1 ? { blocks: [] } : {}),
    ...overrides,
  }
}
