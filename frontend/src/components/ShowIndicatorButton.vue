<script setup lang="ts">
import { computed, onMounted, onUnmounted } from "vue"

// Persistent header control for the focus indicator. Its state is deliberately
// independent of active-block data so it stays available with no current block
// and off-today (0049 plan § Schedule-page control). Feature 0120 / SPEC §13:
// 32x32 picture-in-picture icon, hidden entirely when Document PiP is missing.
const props = defineProps<{
  supported: boolean
  isOpen: boolean
  shouldRestore?: boolean
  error: string | null
}>()

const emit = defineEmits<{ (e: "open"): void; (e: "close"): void }>()

const label = computed(() =>
  props.isOpen ? "Hide indicator (⌥I)" : "Show indicator (⌥I)",
)

function handleClick() {
  if (!props.supported) return
  if (props.isOpen) emit("close")
  else emit("open")
}

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  const tag = target.tagName.toLowerCase()
  if (tag === "input" || tag === "textarea" || tag === "select") return true
  if (target.isContentEditable) return true
  return Boolean(target.closest("[contenteditable]:not([contenteditable='false'])"))
}

function handleKeydown(e: KeyboardEvent) {
  if (!props.supported) return
  if (e.repeat || e.defaultPrevented) return
  if (!e.altKey || e.metaKey || e.ctrlKey) return
  // macOS Option+I is a dead key (`e.key` is "Dead" or "ˆ"); match the physical key.
  const isI = e.code === "KeyI" || e.key === "i" || e.key === "I"
  if (!isI) return
  if (isTypingTarget(e.target)) return
  e.preventDefault()
  handleClick()
}

onMounted(() => {
  document.addEventListener("keydown", handleKeydown)
})

onUnmounted(() => {
  document.removeEventListener("keydown", handleKeydown)
})
</script>

<template>
  <div
    v-if="supported"
    class="show-indicator-control"
    :class="{ 'has-error': Boolean(error) }"
    :data-tooltip="error ? undefined : label"
  >
    <button
      type="button"
      class="show-indicator-btn df-btn df-btn--secondary"
      :class="{ 'is-on': isOpen }"
      :aria-label="label"
      :aria-pressed="isOpen"
      :aria-description="shouldRestore && !isOpen ? 'Reopen focus indicator' : undefined"
      :title="label"
      @click="handleClick"
    >
      <svg
        class="show-indicator-icon"
        viewBox="0 0 16 16"
        width="16"
        height="16"
        aria-hidden="true"
        focusable="false"
      >
        <rect
          x="1.25"
          y="2.25"
          width="13.5"
          height="11.5"
          rx="1.5"
          fill="none"
          stroke="currentColor"
          stroke-width="1.25"
        />
        <rect x="7.5" y="7.75" width="6" height="5" rx="0.75" fill="currentColor" />
      </svg>
    </button>
    <span v-if="error" class="show-indicator-error" role="alert">
      {{ error }}
    </span>
  </div>
</template>

<style scoped>
.show-indicator-control {
  position: relative;
  display: inline-flex;
}

.show-indicator-btn {
  box-sizing: border-box;
  width: 32px;
  height: 32px;
  min-width: 32px;
  min-height: 32px;
  padding: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--border-color, #ccc);
  border-radius: 6px;
  background: var(--surface, #fff);
  color: var(--text-color, #222);
  cursor: pointer;
}

.show-indicator-icon {
  display: block;
  flex: none;
}

.show-indicator-btn:hover:not(:disabled) {
  background: var(--surface-hover, #f2f2f2);
}

.show-indicator-error {
  position: absolute;
  z-index: 27;
  top: calc(100% + 6px);
  right: 0;
  width: max-content;
  max-width: min(260px, 80vw);
  padding: 6px 9px;
  border: 1px solid var(--danger-border);
  border-radius: 6px;
  background: var(--danger-surface);
  color: var(--danger-text);
  font-size: 12px;
  line-height: 1.3;
  white-space: normal;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.12);
}

.show-indicator-control::after {
  content: attr(data-tooltip);
  position: absolute;
  z-index: 26;
  top: calc(100% + 6px);
  right: 0;
  width: max-content;
  max-width: min(240px, 70vw);
  padding: 4px 8px;
  border: 1px solid #34363b;
  border-radius: 6px;
  background: #232428;
  color: #e5e7eb;
  font-size: 13px;
  line-height: 1.3;
  white-space: nowrap;
  pointer-events: none;
  opacity: 0;
  transform: none;
}

.show-indicator-control:hover::after,
.show-indicator-control:focus-within::after {
  opacity: 1;
}

.show-indicator-control.has-error::after,
.show-indicator-control.has-error:hover::after,
.show-indicator-control.has-error:focus-within::after {
  opacity: 0;
}

/* Dark 4a text floor (feature 0106): nothing below 13 px. */
html[data-theme="dark_4a"] .show-indicator-error {
  font-size: 13px;
}

html[data-theme="dark_4a"] .show-indicator-btn {
  --ease-out: cubic-bezier(0.23, 1, 0.32, 1);
  --duration-press: 160ms;
  --press-scale: 0.97;
  --duration-tooltip: 125ms;
  --duration-fast: 150ms;
  width: 32px;
  min-width: 32px;
  height: 32px;
  padding: 0;
  background: transparent;
  border-color: var(--border-control);
  color: var(--text-secondary);
  transform-origin: center;
  transition:
    background-color 120ms ease,
    border-color 120ms ease,
    color 120ms ease,
    transform var(--duration-press) var(--ease-out);
}

html[data-theme="dark_4a"] .show-indicator-btn:hover:not(:disabled) {
  background: transparent;
}

html[data-theme="dark_4a"] .show-indicator-btn:active:not(:disabled) {
  transform: scale(var(--press-scale));
}

html[data-theme="dark_4a"] .show-indicator-control::after {
  transition: opacity var(--duration-tooltip) var(--ease-out);
  transition-delay: 0ms;
}

html[data-theme="dark_4a"] .show-indicator-control:hover::after,
html[data-theme="dark_4a"] .show-indicator-control:focus-within::after {
  transition-delay: var(--duration-tooltip);
}

@media (prefers-reduced-motion: reduce) {
  html[data-theme="dark_4a"] .show-indicator-btn,
  html[data-theme="dark_4a"] .show-indicator-btn:active:not(:disabled) {
    transform: none;
    transition:
      opacity var(--duration-fast) var(--ease-out),
      background-color var(--duration-fast) var(--ease-out),
      border-color var(--duration-fast) var(--ease-out),
      color var(--duration-fast) var(--ease-out);
  }

  html[data-theme="dark_4a"] .show-indicator-control::after {
    transition: opacity var(--duration-fast) var(--ease-out);
    transition-delay: 0ms;
  }

  html[data-theme="dark_4a"] .show-indicator-control:hover::after,
  html[data-theme="dark_4a"] .show-indicator-control:focus-within::after {
    transition-delay: 0ms;
  }
}
</style>
