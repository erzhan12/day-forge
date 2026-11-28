<script setup lang="ts">
// Dark 4a phone list (feature 0113, SPEC 11.3): blocks (52 px) and free rows
// (48 px) in time order with 8 px gaps. No hour axis and no time scale. On
// today exactly one of three things marks "now" (feature 0114, SPEC 11.4): the
// current block's progress, the current free row, or a Now line between rows.
import { computed } from "vue"
import type { TimeBlock, UserCategory } from "../types"
import type { ScheduleWindowBounds } from "../utils/scheduleTime"
import { buildMobileRows, type MobileRow } from "../utils/mobileRows"
import { mobileBlockProgress, nowAccentColor, resolveMobileNow } from "../utils/mobileNow"
import MobileBlockRow from "./MobileBlockRow.vue"
import MobileGapRow from "./MobileGapRow.vue"
import MobileNowLine from "./MobileNowLine.vue"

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

const now = computed(() => resolveMobileNow(rows.value, props.nowMinutes ?? null, props.nowDate ?? null, props.date))

const current = computed(() => {
  const mode = now.value
  const progress = mode?.mode === "block" && props.nowMinutes != null
    ? mobileBlockProgress(mode.block, props.nowMinutes)
    : null
  return mode?.mode === "block" && progress
    ? { id: mode.block.id, progress, color: nowAccentColor(mode.block, props.categories) }
    : null
})

type ListItem =
  | { type: "row"; row: MobileRow }
  | { type: "line"; time: string }

// The Now line takes its place in time order among the rows.
const items = computed<ListItem[]>(() => {
  const list: ListItem[] = rows.value.map((row) => ({ type: "row", row }))
  const mode = now.value
  if (mode?.mode !== "line") return list
  const at = mode.beforeKey === null ? list.length : list.findIndex((i) => i.type === "row" && i.row.key === mode.beforeKey)
  list.splice(at, 0, { type: "line", time: mode.time })
  return list
})

function gapRemaining(key: string): number | null {
  const mode = now.value
  return mode?.mode === "gap" && mode.key === key ? mode.remainingMinutes : null
}
</script>

<template>
  <ul class="timeline-mobile" data-testid="timeline-mobile">
    <li v-for="item in items" :key="item.type === 'line' ? 'now-line' : item.row.key">
      <MobileNowLine v-if="item.type === 'line'" :time="item.time" />
      <MobileBlockRow
        v-else-if="item.row.kind === 'block'"
        :block="item.row.block"
        :date="date"
        :categories="categories"
        :now="current && current.id === item.row.block.id ? current : null"
      />
      <MobileGapRow
        v-else
        :start-time="item.row.start_time"
        :end-time="item.row.end_time"
        :duration-minutes="item.row.duration_minutes"
        :disabled="disabled"
        :now-remaining-minutes="gapRemaining(item.row.key)"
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
