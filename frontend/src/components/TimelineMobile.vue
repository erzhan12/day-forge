<script setup lang="ts">
// Dark 4a phone list (feature 0113, SPEC 11.3): blocks (52 px) and free rows
// (48 px) in time order with 8 px gaps. No hour axis and no time scale. On
// today the block that holds "now" shows its progress (feature 0114, SPEC 11.4).
import { computed } from "vue"
import type { TimeBlock, UserCategory } from "../types"
import type { ScheduleWindowBounds } from "../utils/scheduleTime"
import { buildMobileRows } from "../utils/mobileRows"
import { currentMobileBlock, mobileBlockProgress, nowAccentColor } from "../utils/mobileNow"
import MobileBlockRow from "./MobileBlockRow.vue"
import MobileGapRow from "./MobileGapRow.vue"

const props = defineProps<{
  date: string
  blocks: TimeBlock[]
  window: ScheduleWindowBounds
  disabled: boolean
  categories: UserCategory[]
  /** Minutes since midnight on today's date; null off-today. */
  nowMinutes?: number | null
  nowDate?: string | null
}>()

const emit = defineEmits<{ "add-here-4a": [payload: { start_time: string; end_time: string }] }>()

const rows = computed(() => buildMobileRows(props.blocks, props.window))

const current = computed(() => {
  const block = currentMobileBlock(rows.value, props.nowMinutes ?? null, props.nowDate ?? null, props.date)
  const progress = block && props.nowMinutes != null ? mobileBlockProgress(block, props.nowMinutes) : null
  return block && progress
    ? { id: block.id, progress, color: nowAccentColor(block, props.categories) }
    : null
})
</script>

<template>
  <ul class="timeline-mobile" data-testid="timeline-mobile">
    <li v-for="row in rows" :key="row.key">
      <MobileBlockRow
        v-if="row.kind === 'block'"
        :block="row.block"
        :date="date"
        :categories="categories"
        :now="current && current.id === row.block.id ? current : null"
      />
      <MobileGapRow
        v-else
        :start-time="row.start_time"
        :end-time="row.end_time"
        :duration-minutes="row.duration_minutes"
        :disabled="disabled"
        @add-here-4a="emit('add-here-4a', $event)"
      />
    </li>
  </ul>
</template>

<style scoped>
@media (max-width: 640px) {
  html[data-theme="dark_4a"] .timeline-mobile {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin: 0;
    /* Bottom: the last row scrolls clear of the 56px FAB and its 16px offset. */
    padding: 12px 16px calc(56px + 16px + 8px);
    list-style: none;
  }
}
</style>
