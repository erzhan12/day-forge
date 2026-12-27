import { describe, it, expect } from "vitest"
import {
  addUp, daySummary, hasPartialHistory, isPlanningReport, leadText, momentLabel, periodTitle, planActions,
  ruleText, sameActionTitles, weeksOf, type BlockChange,
} from "../src/utils/planningReport"
import { formatDuration } from "../src/utils/duration"
import { makeDay, makeDays, makePlanningBlock, makeReport } from "./helpers/planning"

const change = (overrides: Partial<BlockChange> = {}): BlockChange => ({
  operation: 5, kind: "moved", at: "2027-01-14T09:50:00+05:00", source: "manual", from: "10:30-11:30", to: "11:05-12:05", ...overrides,
})

describe("formatDuration", () => {
  it.each([[0, "0 min"], [45, "45 min"], [60, "1 h"], [90, "1 h 30 min"], [1500, "1 d 1 h"]])("%i minutes is %s", (minutes, text) => {
    expect(formatDuration(minutes)).toBe(text)
  })
})

describe("addUp", () => {
  it("counts only planned, on the go and afterwards blocks in the share", () => {
    const totals = addUp([makeDay("2027-01-13", { ahead: 1, on_the_go: 1, ai_draft: 5 }), makeDay("2027-01-14", { afterwards: 1, unknown: 9 })])
    expect(totals.planned_share).toBe(33)
    expect(totals.groups.unknown.blocks).toBe(9)
  })

  it("rounds a half to even, like the server", () => {
    expect(addUp([makeDay("2027-01-14", { ahead: 1, on_the_go: 7 })]).planned_share).toBe(12) // 12.5
    expect(addUp([makeDay("2027-01-14", { ahead: 3, on_the_go: 5 })]).planned_share).toBe(38) // 37.5
  })

  it("has no share without counted blocks", () => {
    expect(addUp([makeDay("2027-01-14", { ai_draft: 3 })]).planned_share).toBeNull()
    expect(addUp([makeDay("2027-01-14", { on_the_go: 3 })]).planned_share).toBe(0)
  })
})

it("ends the last week today", () => {
  const weeks = weeksOf(makeDays("2027-01-14", 30))
  expect(weeks.map((week) => week.length)).toEqual([2, 7, 7, 7, 7])
  expect(weeks[4][6].date).toBe("2027-01-14")
})

it("calls a day partial only inside the history", () => {
  const day = makeDay("2027-01-10", { unknown: 1 }, { history_complete: false })
  expect(hasPartialHistory(day, "2026-12-27")).toBe(true)
  expect(hasPartialHistory(day, "2027-01-11")).toBe(false)
  expect(hasPartialHistory(day, null)).toBe(false)
})

it("shows both years only when they differ", () => {
  expect(periodTitle("2027-01-08", "2027-01-14")).toBe("Jan 8 – Jan 14, 2027")
  expect(periodTitle("2026-12-16", "2027-01-14")).toBe("Dec 16, 2026 – Jan 14, 2027")
})

it("adds the date to a time on another day", () => {
  expect(momentLabel("2027-01-14T09:50:00+05:00", "2027-01-14")).toBe("09:50")
  expect(momentLabel("2027-01-13T21:45:00+05:00", "2027-01-14")).toBe("Jan 13, 21:45")
})

it("builds the rule from the saved settings", () => {
  const rule = (lead: number) => ruleText({ planning_lead_minutes: lead, planning_morning_time: "08:30" })
  expect(rule(120)).toContain("at least 2 hours before its start, or before 08:30")
  expect(rule(60)).toContain("at least 1 hour before")
  expect(rule(90)).toContain("at least 1 h 30 min before")
  expect(rule(0)).toBe("Planned ahead = created before its start.")
})

it("explains the lead time of a block", () => {
  const rules = { planning_lead_minutes: 120, planning_morning_time: "09:00" }
  expect(leadText(makePlanningBlock({ start_time: "11:05" }), rules)).toBe("12 h 15 min before its first start")
  expect(leadText(makePlanningBlock({ lead_minutes: 40 }), rules)).toBe("40 min before start, before 09:00")
  expect(leadText(makePlanningBlock({ lead_minutes: 40, group: "on_the_go" }), rules)).toBe("40 min before start")
  expect(leadText(makePlanningBlock({ lead_minutes: -15, group: "afterwards" }), rules)).toBe("15 min after start")
})

it("joins the changes of one action", () => {
  const blocks = [
    makePlanningBlock({ title: "Code review", changes: [change()] }),
    makePlanningBlock({ title: "Report", changes: [change({ kind: "resized", from: "09:30-10:30", to: "09:30-11:00" }), change({ operation: 9, kind: "deleted_before_start", to: null })] }),
  ]
  expect(planActions(blocks).map(({ text }) => text)).toEqual([
    "Moved “Code review” 10:30–11:30 → 11:05–12:05. The same action resized “Report” 09:30–10:30 → 09:30–11:00.",
    "Deleted “Report” before its start.",
  ])
  expect(sameActionTitles(blocks, blocks[0], blocks[0].changes[0])).toEqual(["Report"])
})

it("tells no blocks, no share and 0% apart in a day line", () => {
  const plain = { partial: false, today: false }
  expect(daySummary(makeDay("2027-01-14"), plain)).toBe("Thu Jan 14: no blocks · 0 actions")
  expect(daySummary(makeDay("2027-01-14", { ai_draft: 2 }), plain)).toBe("Thu Jan 14: no share · AI draft 2 · 0 actions")
  expect(daySummary(makeDay("2027-01-14", { on_the_go: 2 }), { partial: true, today: true }))
    .toBe("Thu Jan 14: 0% planned ahead (0 of 2) · On the go 2 · 0 actions · partial history · today, in progress")
})

it("rejects a response that is not the requested report", () => {
  const day = makeReport([makeDay("2027-01-14")])
  expect(isPlanningReport(day, 1)).toBe(true)
  expect(isPlanningReport(day, 7)).toBe(false)
  expect(isPlanningReport({ ...day, blocks: undefined }, 1)).toBe(false)
  expect(isPlanningReport(undefined, 1)).toBe(false)
  expect(isPlanningReport("<html>", 1)).toBe(false)
})
