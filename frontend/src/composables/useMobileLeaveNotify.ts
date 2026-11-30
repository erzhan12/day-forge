import { nextTick, onBeforeUnmount, watch, type Ref } from "vue"

const RUNNING_IN_VITEST =
  import.meta.env.VITEST === true || import.meta.env.VITEST === "true"

/** True when Vue should run CSS transition hooks (production or forced in tests). */
export function mobileCssTransitionsEnabled(force?: boolean): boolean {
  if (force === true) return true
  if (force === false) return false
  return !RUNNING_IN_VITEST
}

/** Close overlay after leave; Vitest skips CSS and notifies on nextTick. */
export function useMobileLeaveNotify(
  visible: Ref<boolean>,
  enableCss: boolean | (() => boolean),
  leaveDurationMs: number | (() => number),
  onNotify: () => void,
): { requestClose: () => void; afterLeave: () => void } {
  const cssEnabled = () => (typeof enableCss === "function" ? enableCss() : enableCss)
  const leaveMs = () => (typeof leaveDurationMs === "function" ? leaveDurationMs() : leaveDurationMs)
  let notified = false
  let fallbackTimer: ReturnType<typeof setTimeout> | null = null

  function clearFallback(): void {
    if (fallbackTimer !== null) {
      clearTimeout(fallbackTimer)
      fallbackTimer = null
    }
  }

  function notifyClose(): void {
    if (notified) return
    notified = true
    clearFallback()
    onNotify()
  }

  function requestClose(): void {
    if (!visible.value) return
    visible.value = false
    if (cssEnabled()) {
      clearFallback()
      fallbackTimer = setTimeout(notifyClose, leaveMs() + 80)
    } else {
      void nextTick(notifyClose)
    }
  }

  watch(visible, (open) => {
    if (open) {
      notified = false
      clearFallback()
    }
  })

  onBeforeUnmount(clearFallback)

  return { requestClose, afterLeave: notifyClose }
}