<script setup lang="ts">
// "Add to day" on a Todoist or Habitica row (feature 0130). Every state keeps
// the same 28 px box, so the row never moves. A waiting state uses
// `aria-disabled`, not `disabled`: focus must stay on the pressed button.
import { computed, ref } from "vue"
import type { AddToDayState } from "../composables/useAddToDay"
import HintTip from "./HintTip.vue"

const props = defineProps<{
  state: AddToDayState
  /** ID of the element with the item's title. */
  describedBy?: string
}>()

const emit = defineEmits<{ activate: [] }>()

const LABELS: Record<AddToDayState, string> = {
  idle: "Add to day",
  queued: "Waiting for AI chat",
  adding: "Adding to day…",
  "in-day": "In your day",
  disabled: "Can't add right now",
}

const button = ref<HTMLButtonElement | null>(null)
const label = computed(() => LABELS[props.state])
const inert = computed(() => props.state !== "idle" && props.state !== "in-day")

function onClick(): void {
  if (!inert.value) emit("activate")
}
</script>

<template>
  <button
    ref="button"
    type="button"
    class="atd"
    data-testid="add-to-day"
    :data-state="state"
    :aria-label="label"
    :aria-describedby="describedBy"
    :aria-disabled="inert ? 'true' : undefined"
    :aria-busy="state === 'adding' ? 'true' : undefined"
    @click="onClick"
  >
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      stroke-width="1.5"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <template v-if="state === 'queued'">
        <path d="M4 2.25h8M4 13.75h8" />
        <path d="M5 2.25v2.1c0 1.6 3 2.6 3 3.65s-3 2.05-3 3.65v2.1" />
        <path d="M11 2.25v2.1c0 1.6-3 2.6-3 3.65s3 2.05 3 3.65v2.1" />
      </template>
      <path v-else-if="state === 'adding'" d="M13.5 8a5.5 5.5 0 1 1-5.5-5.5" />
      <template v-else>
        <rect x="2.25" y="3.25" width="11.5" height="10.5" rx="2" />
        <path d="M2.25 6.5h11.5M5.25 1.75v2.5M10.75 1.75v2.5" />
        <path v-if="state === 'in-day'" d="M5.5 10.1l1.7 1.7 3.3-3.4" />
        <path v-else d="M5.25 10h4.75M8.25 8.25 10 10l-1.75 1.75" />
        <path v-if="state === 'disabled'" d="M2 14 14 2" />
      </template>
    </svg>
    <HintTip :anchor="button" :text="label" />
  </button>
</template>

<style scoped>
.atd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  /* The box is taller than the row's text; the row keeps its own height. */
  margin-block: -6px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  transition-property: color, border-color, opacity, transform;
  transition-duration: 150ms;
  transition-timing-function: cubic-bezier(0.23, 1, 0.32, 1);
}

.atd svg {
  display: block;
  width: 16px;
  height: 16px;
}

.atd[data-state="idle"]:not(:hover, :focus-visible) {
  opacity: var(--atd-rest-opacity, 0.7);
}

.atd[data-state="idle"]:hover,
.atd[data-state="in-day"]:hover {
  border-color: var(--border-strong);
}

.atd[data-state="idle"]:hover {
  color: var(--text-primary);
}

.atd[data-state="idle"]:active,
.atd[data-state="in-day"]:active {
  transform: scale(0.97);
}

.atd:focus-visible {
  outline: none;
  box-shadow: 0 0 0 2px var(--focus-ring);
}

.atd[data-state="queued"] {
  border-style: dashed;
  border-color: var(--text-secondary);
  cursor: default;
}

.atd[data-state="adding"] {
  color: var(--accent);
  cursor: progress;
}

.atd[data-state="adding"] svg {
  animation: atd-spin 800ms linear infinite;
}

.atd[data-state="in-day"] {
  color: var(--success-text);
}

.atd[data-state="disabled"] {
  cursor: not-allowed;
}

@keyframes atd-spin {
  to { transform: rotate(360deg); }
}

@keyframes atd-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.7; }
}

@media (prefers-reduced-motion: reduce) {
  .atd {
    transition-property: color, border-color, opacity;
  }

  .atd[data-state]:active {
    transform: none;
  }

  .atd[data-state="adding"] svg {
    animation: atd-pulse 1600ms linear infinite;
  }
}

@media (forced-colors: active) {
  .atd {
    border-color: ButtonText;
  }

  .atd[data-state="disabled"] {
    border-color: GrayText;
    color: GrayText;
  }

  .atd:focus-visible {
    outline: 2px solid Highlight;
    outline-offset: 1px;
  }
}
</style>
