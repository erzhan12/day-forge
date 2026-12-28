import type { HabiticaTask } from "../types/habitica"

export type HabiticaTier = "darkred" | "red" | "orange" | "yellow" | "green" | "lightblue" | "brightblue"

export interface HabiticaHealth {
  tier: HabiticaTier
  label: string
  /** The value with at most one decimal, rounded down so it never leaves its tier. */
  value: string
  /** Days, from the length that is worth showing. */
  streak: number | null
}

const MIN_STREAK = 2

// Habitica's own tiers; each starts at its lower bound and ends below the next.
const TIERS: [from: number, tier: HabiticaTier, label: string][] = [
  [10, "brightblue", "Thriving"],
  [5, "lightblue", "Strong"],
  [1, "green", "Steady"],
  [-1, "yellow", "Neutral"],
  [-10, "orange", "Slipping"],
  [-20, "red", "Struggling"],
  [-Infinity, "darkred", "Critical"],
]

export function habiticaHealth(task: Pick<HabiticaTask, "type" | "value" | "streak">): HabiticaHealth | null {
  const { type, value, streak } = task
  if (type !== "daily" || value == null || !Number.isFinite(value)) return null
  const [, tier, label] = TIERS.find(([from]) => value >= from)!
  return {
    tier,
    label,
    value: String(Math.floor(value * 10 + 1e-6) / 10),
    streak: streak != null && streak >= MIN_STREAK ? streak : null,
  }
}
