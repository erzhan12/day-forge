<script setup lang="ts">
// Marks a block added from a Todoist or Habitica item (feature 0130). The two
// providers differ by shape as well as by colour.
import { computed, ref } from "vue"
import type { TaskProvider } from "../types"
import HintTip from "./HintTip.vue"

const props = defineProps<{ provider: TaskProvider }>()

const badge = ref<HTMLElement | null>(null)
const label = computed(() => `Linked to ${props.provider === "todoist" ? "Todoist" : "Habitica"}`)
</script>

<template>
  <span
    ref="badge"
    class="link-badge"
    data-testid="task-link-badge"
    :data-provider="provider"
    role="img"
    tabindex="0"
    :aria-label="label"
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
      <template v-if="provider === 'todoist'">
        <rect x="2.25" y="2.25" width="11.5" height="11.5" rx="3" />
        <path d="M5 7.6l1.6 1.6 3.2-3.4" />
        <path d="M6.2 10.6l1.3 1.3 3.2-3.4" />
      </template>
      <template v-else>
        <path d="M8 1.75 14.25 8 8 14.25 1.75 8Z" />
        <path d="M8 6.25 9.75 8 8 9.75 6.25 8Z" />
      </template>
    </svg>
    <HintTip :anchor="badge" :text="label" />
  </span>
</template>

<style scoped>
.link-badge {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 6px;
}

.link-badge svg {
  display: block;
  width: 16px;
  height: 16px;
}

.link-badge[data-provider="todoist"] {
  color: var(--provider-todoist);
}

.link-badge[data-provider="habitica"] {
  color: var(--provider-habitica);
}

/* Inset: a compact card clips anything outside its 28 px. */
.link-badge:focus-visible {
  outline: none;
  box-shadow: inset 0 0 0 2px var(--focus-ring);
}

@media (forced-colors: active) {
  .link-badge:focus-visible {
    outline: 2px solid Highlight;
    outline-offset: -2px;
  }
}
</style>
