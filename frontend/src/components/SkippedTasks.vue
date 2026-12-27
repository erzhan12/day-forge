<script setup lang="ts">
import { computed, toRef } from "vue"
import type { TimeBlock, UserCategory } from "../types"
import { getCategoryColor } from "../utils/categoryColors"
import { useActiveTheme } from "../composables/useActiveTheme"
import { useNowMinutes } from "../composables/useNowMinutes"

const props = defineProps<{
  blocks: TimeBlock[]
  date: string
  categories?: UserCategory[]
  timeZone?: string
}>()

const activeTheme = useActiveTheme()
// Shared 60s tick so today's blocks roll into Skipped as their window closes
// (extracted from the previously duplicated Schedule.vue interval).
const { currentHHMM, todayDate } = useNowMinutes(
  toRef(props, "date"), computed(() => props.timeZone ?? "UTC"),
)

const isPastDay = computed(() => props.date < todayDate.value)
const isToday = computed(() => props.date === todayDate.value)

const skipped = computed<TimeBlock[]>(() => {
  if (!isPastDay.value && !isToday.value) return []
  return props.blocks.filter((b) => {
    if (b.is_completed) return false
    if (isPastDay.value) return true
    // Today: only blocks whose end_time has passed are considered skipped.
    // Future-window uncompleted blocks are still active.
    return b.end_time < currentHHMM.value
  })
})

</script>

<template>
  <section class="card s6 skipped-tasks" aria-label="Skipped tasks">
    <div class="card-head"><h2>Skipped</h2></div>
    <p v-if="!skipped.length" class="empty">No skipped blocks.</p>
    <ul v-else>
      <li v-for="b in skipped" :key="b.id" class="skipped-row">
        <span
          class="swatch"
          :style="{ background: getCategoryColor(b.category, activeTheme, props.categories) }"
          aria-hidden="true"
        />
        <span class="time">{{ b.start_time }}–{{ b.end_time }}</span>
        <span class="title">{{ b.title }}</span>
      </li>
    </ul>
  </section>
</template>
