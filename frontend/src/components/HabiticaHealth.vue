<script setup lang="ts">
// Streak, hidden text and tooltip of a Daily's health (feature 0146). The rail
// is drawn by the row itself; this component sits directly inside that row,
// and the tooltip opens for all of it.
import { computed, onMounted, ref } from "vue"
import type { HabiticaHealth } from "../utils/habiticaHealth"
import HintTip from "./HintTip.vue"

const props = defineProps<{
  health: HabiticaHealth
  labelId: string
}>()

const text = ref<HTMLElement | null>(null)
const row = ref<HTMLElement | null>(null)
onMounted(() => { row.value = text.value?.parentElement ?? null })

const parts = computed(() => {
  const { label, value, streak } = props.health
  return [label, `value ${value}`, ...(streak === null ? [] : [`streak ${streak}`])]
})
</script>

<template>
  <span :id="labelId" ref="text" class="sr-only">{{ parts.join(", ") }}</span>
  <span v-if="health.streak !== null" class="habitica-streak" aria-hidden="true" data-testid="habitica-streak">{{ health.streak }}d</span>
  <HintTip :anchor="row" :text="parts.join(' · ')" align="start" skip="[data-testid=add-to-day]" />
</template>

<style scoped>
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.habitica-streak {
  font-size: 13px;
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  transition: opacity 150ms cubic-bezier(0.23, 1, 0.32, 1);
}

@media (prefers-reduced-motion: reduce) {
  .habitica-streak {
    transition: none;
  }
}
</style>
