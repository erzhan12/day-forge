<script setup lang="ts">
// Shown in place of the link badge while a linked item is out of step with its
// block (feature 0130). Short or narrow cards keep only the icon and Retry.
import { computed, ref } from "vue"
import type { BlockSync } from "../composables/useTaskSync"
import HintTip from "./HintTip.vue"

const props = defineProps<{ sync: BlockSync; compact: boolean }>()
const emit = defineEmits<{ retry: [] }>()

const icon = ref<HTMLElement | null>(null)
const name = computed(() => (props.sync.provider === "todoist" ? "Todoist" : "Habitica"))
</script>

<template>
  <span
    class="task-sync"
    :class="{ failed: sync.state === 'failed', compact }"
    :data-state="sync.state"
    data-testid="task-sync"
    role="status"
  >
    <span ref="icon" class="sync-icon" role="img" :tabindex="sync.state === 'failed' ? 0 : undefined" :aria-label="sync.label">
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
        <path v-if="sync.state === 'failed'" d="M8 2.25 14.5 13.5h-13ZM8 6.5v3.25M8 11.75h.01" />
        <path v-else d="M13.25 8a5.25 5.25 0 0 1-9 3.7M2.75 8a5.25 5.25 0 0 1 9-3.7M11.75 1.75v2.75H9M4.25 14.25V11.5H7" />
      </svg>
      <HintTip :anchor="icon" :text="sync.label" />
    </span>
    <!-- The icon already carries the text for assistive technology. -->
    <span class="sync-text" aria-hidden="true">{{ sync.state === "failed" ? `Not synced with ${name}` : "Syncing…" }}</span>
    <!-- `.stop`: the button leaves the page on click, so the phone row could
         no longer tell that the tap was on a control. -->
    <button
      v-if="sync.state === 'failed'"
      type="button"
      class="retry-btn"
      :aria-label="`Retry sync with ${name}`"
      @click.stop="emit('retry')"
    >Retry</button>
  </span>
</template>

<style scoped>
.task-sync {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 6px;
  height: 24px;
  color: var(--text-secondary);
  font-size: 13px;
  white-space: nowrap;
}

.task-sync.failed {
  color: var(--danger-text);
}

.sync-icon {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
}

.sync-icon svg {
  display: block;
  width: 16px;
  height: 16px;
}

.task-sync[data-state="syncing"] svg {
  animation: sync-spin 900ms linear infinite;
}

.retry-btn {
  flex: none;
  height: 24px;
  padding: 0 8px;
  border: 1px solid var(--danger-text);
  border-radius: 6px;
  background: transparent;
  color: var(--danger-text);
  font: inherit;
  font-weight: 600;
  line-height: 22px;
  cursor: pointer;
  transition-property: background-color, transform;
  transition-duration: 150ms;
  transition-timing-function: cubic-bezier(0.23, 1, 0.32, 1);
}

.retry-btn:hover {
  background: var(--bg-elevated);
  box-shadow: inset 0 0 0 1px var(--danger-text);
}

.retry-btn:active {
  transform: scale(0.97);
}

/* Inset: a compact card clips anything outside its 28 px. */
.sync-icon:focus-visible,
.retry-btn:focus-visible {
  outline: none;
  box-shadow: inset 0 0 0 2px var(--focus-ring);
}

.compact .sync-text {
  display: none;
}

/* Phone rows and other narrow cards; the card is the size container. */
@container (max-width: 420px) {
  .sync-text {
    display: none;
  }
}

@keyframes sync-spin {
  to { transform: rotate(360deg); }
}

@keyframes sync-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.7; }
}

@media (prefers-reduced-motion: reduce) {
  .task-sync[data-state="syncing"] svg {
    animation: sync-pulse 1600ms linear infinite;
  }

  .retry-btn {
    transition-property: background-color;
  }

  .retry-btn:active {
    transform: none;
  }
}

@media (forced-colors: active) {
  .retry-btn {
    border-color: ButtonText;
    color: ButtonText;
  }

  .sync-icon:focus-visible,
  .retry-btn:focus-visible {
    outline: 2px solid Highlight;
    outline-offset: -2px;
  }
}
</style>
