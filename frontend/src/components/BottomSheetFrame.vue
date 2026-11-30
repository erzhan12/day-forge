<script setup lang="ts">
// Modal bottom sheet frame of the Dark 4a phone layout (feature 0113): a
// backdrop, a titled panel with a Close button, focus in and back, Tab wrap,
// Escape, page scroll lock, and a lift above the on-screen keyboard.
import { ref, useId } from "vue"
import { useMobileDialog } from "../composables/useMobileDialog"
import { useBodyScrollLock } from "../composables/useBodyScrollLock"
import { useVisualViewportInset } from "../composables/useVisualViewportInset"
import { useMobileSwipeDismiss } from "../composables/useMobileSwipeDismiss"
import { MOBILE_SWIPE_SNAP_BACK_MS } from "../utils/mobileSwipeDismiss"
import { mobileGesturesEnabled, prefersReducedMobileMotion } from "../utils/mobileGestureContext"

const props = withDefaults(
  defineProps<{
    title: string
    /** Where focus goes when the opener is gone from the DOM. */
    fallbackFocus?: () => HTMLElement | null
    motion?: "drawer" | "text"
  }>(),
  { motion: "drawer" },
)

const emit = defineEmits<{ close: [] }>()

const sheet = ref<HTMLElement | null>(null)
const backdropEl = ref<HTMLElement | null>(null)
const scrimEl = ref<HTMLElement | null>(null)
const titleId = `sheet-title-${useId()}`
const inset = useVisualViewportInset()
useBodyScrollLock()
useMobileDialog(sheet, { onClose: () => emit("close"), fallbackFocus: props.fallbackFocus })

function clearScrimInline(): void {
  const el = scrimEl.value
  if (el) el.style.backgroundColor = ""
}

function applySheetTransform(translateY: number, animate: boolean): void {
  const el = sheet.value
  if (!el) return
  if (animate) {
    el.style.transition = `transform ${MOBILE_SWIPE_SNAP_BACK_MS}ms var(--ease-out)`
    el.style.transform = `translateY(${translateY}px)`
    window.setTimeout(() => {
      if (sheet.value !== el) return
      el.style.transition = ""
      if (translateY === 0) {
        el.style.transform = ""
        clearScrimInline()
      }
    }, MOBILE_SWIPE_SNAP_BACK_MS + 20)
    return
  }
  el.style.transition = "none"
  el.style.transform = translateY === 0 ? "" : `translateY(${translateY}px)`
  if (translateY === 0) clearScrimInline()
}

function applyOverlay(opacity: number): void {
  const el = scrimEl.value
  if (!el) return
  el.style.backgroundColor = `rgba(0, 0, 0, ${opacity})`
}

function isInteractiveTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false
  return Boolean(
    target.closest(
      "input, textarea, select, button, a, label, [contenteditable='true'], .sheet-body, [data-testid='sheet-close']",
    ),
  )
}

useMobileSwipeDismiss(sheet, {
  enabled: mobileGesturesEnabled,
  getHeight: () => sheet.value?.offsetHeight ?? 0,
  reducedMotion: prefersReducedMobileMotion,
  rubberBandUp: true,
  onDismiss: () => emit("close"),
  applyTransform: applySheetTransform,
  applyOverlayOpacity: applyOverlay,
  isInteractiveTarget,
})
</script>

<template>
  <div
    ref="backdropEl"
    class="sheet-backdrop"
    :class="`sheet-backdrop--${motion}`"
    :style="{ bottom: `${inset}px` }"
    data-testid="sheet-backdrop"
    @click.self="emit('close')"
  >
    <div
      ref="scrimEl"
      class="sheet-backdrop-scrim"
      data-testid="sheet-backdrop-scrim"
      aria-hidden="true"
    />
    <section
      ref="sheet"
      class="sheet"
      :class="`sheet--${motion}`"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
      data-testid="bottom-sheet"
    >
      <header class="sheet-head">
        <h2 :id="titleId">{{ title }}</h2>
        <button
          type="button"
          class="df-btn df-btn--secondary df-mobile-pressable"
          data-testid="sheet-close"
          @click="emit('close')"
        >Close</button>
      </header>
      <div class="sheet-body"><slot /></div>
    </section>
  </div>
</template>

<style scoped>
@media (max-width: 640px) {
  html[data-theme="dark_4a"] .sheet-backdrop {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    z-index: 60;
    display: flex;
    align-items: flex-end;
  }

  html[data-theme="dark_4a"] .sheet-backdrop-scrim {
    position: absolute;
    inset: 0;
    background: rgba(0, 0, 0, 0.55);
    pointer-events: none;
  }

  html[data-theme="dark_4a"] .sheet {
    position: relative;
    z-index: 1;
    box-sizing: border-box;
    display: flex;
    flex-direction: column;
    width: 100%;
    max-height: 85dvh;
    touch-action: none;
    padding-bottom: var(--safe-bottom);
    background: #1f2023;
    border-top: 1px solid #6a6e75;
    border-radius: 16px 16px 0 0;
  }

  html[data-theme="dark_4a"] .sheet-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 16px;
    border-bottom: 1px solid #34363b;
    touch-action: none;
  }

  html[data-theme="dark_4a"] .sheet-head h2 {
    margin: 0;
    font-size: 17px;
    font-weight: 600;
    color: #e5e7eb;
  }

  html[data-theme="dark_4a"] .sheet-body {
    overflow-y: auto;
    padding: 12px 16px 16px;
    touch-action: pan-y;
  }
}

</style>