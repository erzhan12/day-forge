import { onMounted, onUnmounted, ref } from "vue"

/** Live `prefers-reduced-motion: reduce` for mobile motion (feature 0118). */
export function usePrefersReducedMotion() {
  const reduced = ref(false)
  let mq: MediaQueryList | null = null

  function sync(): void {
    reduced.value = mq?.matches ?? false
  }

  onMounted(() => {
    mq = window.matchMedia?.("(prefers-reduced-motion: reduce)") ?? null
    if (!mq) return
    sync()
    mq.addEventListener("change", sync)
  })

  onUnmounted(() => {
    mq?.removeEventListener("change", sync)
  })

  return reduced
}