// Inertia shows a page of the browser history with the props that it had then.
// app.ts loads all pages eagerly, so this listener sees every step.
let restored = false

if (typeof window !== "undefined") {
  const [entry] = window.performance?.getEntriesByType?.("navigation") ?? []
  restored = (entry as PerformanceNavigationTiming | undefined)?.type === "back_forward"
  window.addEventListener("popstate", () => { restored = true })
}

/**
 * True once after Back or Forward. It can also be true for a page opened later
 * by a link, so use it only to ask the server again.
 */
export function cameFromHistory(): boolean {
  const value = restored
  restored = false
  return value
}
