/** `75` → `1 h 15 min`. Days appear only from 24 hours on. */
export function formatDuration(minutes: number): string {
  const days = Math.floor(minutes / 1440)
  const hours = Math.floor((minutes % 1440) / 60)
  const rest = minutes % 60
  const parts = [[days, "d"], [hours, "h"], [rest, "min"]]
    .filter(([value]) => value)
    .map(([value, unit]) => `${value} ${unit}`)
  return parts.join(" ") || "0 min"
}
