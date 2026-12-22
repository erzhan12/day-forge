<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from "vue"
import { useMobileSwipeDismiss } from "../composables/useMobileSwipeDismiss"
import { MOBILE_SWIPE_SNAP_BACK_MS } from "../utils/mobileSwipeDismiss"
import { mobileGesturesEnabled, prefersReducedMobileMotion } from "../utils/mobileGestureContext"

const props = withDefaults(
  defineProps<{
    message: string
    actionable?: boolean
    /** Dark 4a phone (feature 0113): tokens, 44px Undo, no close, above the FAB. */
    mobile?: boolean
    /** Countdown for the progress tick (5s on mobile). */
    durationMs?: number
    /** Bumps on every showToast call so the progress bar restarts even when message text is unchanged. */
    restartKey?: number
  }>(),
  { actionable: true, durationMs: 8_000, restartKey: 0 },
)

const emit = defineEmits<{
  undo: []
  dismiss: []
}>()

const rootEl = ref<HTMLElement | null>(null)
const progressEl = ref<HTMLElement | null>(null)

function applyToastTransform(translateY: number, animate: boolean): void {
  const el = rootEl.value
  if (!el) return
  if (animate) {
    el.style.transition = `transform ${MOBILE_SWIPE_SNAP_BACK_MS}ms var(--ease-out)`
    el.style.transform = `translateY(${translateY}px)`
    window.setTimeout(() => {
      if (rootEl.value !== el) return
      el.style.transition = ""
      if (translateY === 0) {
        el.style.transform = ""
      }
    }, MOBILE_SWIPE_SNAP_BACK_MS + 20)
    return
  }
  el.style.transition = "none"
  el.style.transform = translateY === 0 ? "" : `translateY(${translateY}px)`
}

useMobileSwipeDismiss(rootEl, {
  enabled: () => props.mobile && mobileGesturesEnabled(),
  getHeight: () => rootEl.value?.offsetHeight ?? 0,
  reducedMotion: prefersReducedMobileMotion,
  onDismiss: () => emit("dismiss"),
  applyTransform: applyToastTransform,
  isInteractiveTarget: (target) =>
    target instanceof Element && Boolean(target.closest(".toast-undo-btn")),
})

function restartProgress(): void {
  const el = progressEl.value
  if (!el || !props.mobile) return
  el.style.transition = "none"
  el.style.transform = "scaleX(1)"
  void el.offsetWidth
  el.style.transition = `transform ${props.durationMs}ms linear`
  el.style.transform = "scaleX(0)"
}

watch(
  () => [props.restartKey, props.message] as const,
  () => { void nextTick(restartProgress) },
)
onMounted(() => { void nextTick(restartProgress) })
</script>

<template>
  <div
    ref="rootEl"
    class="undo-toast"
    :class="{ 'undo-toast--mobile': mobile }"
    data-testid="undo-toast"
  >
    <span class="toast-message">{{ message }}</span>
    <button
      v-if="actionable !== false"
      class="toast-undo-btn df-mobile-pressable"
      @click="emit('undo')"
    >Undo</button>
    <button v-if="!mobile" class="toast-close-btn" @click="emit('dismiss')">&times;</button>
    <div
      ref="progressEl"
      class="toast-progress"
      :class="{ 'toast-progress--mobile': mobile }"
    />
  </div>
</template>

<style scoped>
.undo-toast {
  position: fixed;
  bottom: 24px;
  right: 24px;
  z-index: 1000;
  background: #1f2937;
  color: white;
  border-radius: 10px;
  padding: 12px 16px;
  min-width: 280px;
  max-width: 400px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
  display: flex;
  align-items: center;
  gap: 12px;
  overflow: hidden;
}

.toast-message {
  flex: 1;
  font-size: 14px;
  line-height: 1.4;
}

.toast-undo-btn {
  background: none;
  border: none;
  color: #60a5fa;
  font-size: 14px;
  font-weight: 600;
  text-decoration: underline;
  cursor: pointer;
  padding: 2px 4px;
  flex-shrink: 0;
}

.toast-undo-btn:hover {
  color: #93bbfd;
}

.toast-close-btn {
  background: none;
  border: none;
  color: var(--text-faint);
  font-size: 18px;
  cursor: pointer;
  padding: 2px 4px;
  line-height: 1;
  flex-shrink: 0;
}

.toast-close-btn:hover {
  color: white;
}

.toast-progress {
  position: absolute;
  bottom: 0;
  left: 0;
  height: 3px;
  background: var(--accent);
  animation: shrink var(--toast-duration, 8s) linear forwards;
}

@keyframes shrink {
  from {
    width: 100%;
  }
  to {
    width: 0%;
  }
}

.toast-progress--mobile {
  inset: auto 0 0 0;
  width: 100%;
  height: 3px;
  transform-origin: left center;
  animation: none;
}

@media (max-width: 640px) {
  html[data-theme="dark_4a"] .undo-toast.undo-toast--mobile {
    --toast-duration: 5s;
    touch-action: none;
    /* Above the header and FAB, below the sheets (60): a toast from the last
     * edit must not cover the fields of the sheet opened next (0127). */
    z-index: 50;
    left: 16px;
    right: calc(16px + 56px + 16px);
    bottom: calc(var(--chat-dock-height, calc(52px + var(--safe-bottom))) + 16px + 56px + 16px);
    min-width: 0;
    max-width: none;
    min-height: 44px;
    padding: 0 16px;
    background: #1F2023;
    color: #E5E7EB;
    border: 1px solid #6A6E75;
    box-shadow: none;
  }

  html[data-theme="dark_4a"] .undo-toast.undo-toast--mobile .toast-message {
    font-size: 14px;
    font-weight: 500;
    color: #E5E7EB;
  }

  html[data-theme="dark_4a"] .undo-toast.undo-toast--mobile .toast-undo-btn {
    color: #FD7562;
    font-weight: 500;
    text-decoration: none;
    min-height: 44px;
    min-width: 44px;
    padding: 0 8px;
  }

  html[data-theme="dark_4a"] .undo-toast.undo-toast--mobile .toast-undo-btn:hover {
    color: #FD7562;
  }

  html[data-theme="dark_4a"] .schedule-page:has(.command-input:focus) .undo-toast.undo-toast--mobile {
    right: 16px;
    bottom: calc(var(--chat-dock-height, calc(52px + var(--safe-bottom))) + 16px);
  }
}

/* Desktop transition classes */
.toast-enter-active {
  transition: opacity 200ms ease-out;
}

.toast-leave-active {
  transition: opacity 150ms ease-in;
}

.toast-enter-from {
  opacity: 0;
  transform: translateY(16px);
}

.toast-leave-to {
  opacity: 0;
}
</style>