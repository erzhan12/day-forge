/** True when SPEC 11.5 mobile gestures apply (Dark 4a, ≤640px). */
export function mobileGesturesEnabled(): boolean {
  if (typeof window === "undefined") return false
  return (
    window.matchMedia("(max-width: 640px)").matches &&
    document.documentElement.getAttribute("data-theme") === "dark_4a"
  )
}

export function prefersReducedMobileMotion(): boolean {
  if (typeof window === "undefined") return false
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches
}