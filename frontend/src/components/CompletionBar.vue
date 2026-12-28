<script setup lang="ts">
import { computed } from "vue"

const props = defineProps<{
  completed: number
  planned: number
}>()

const isRestDay = computed(() => props.planned === 0)
const ratio = computed(() =>
  isRestDay.value ? 0 : Math.round((props.completed / props.planned) * 100),
)
</script>

<template>
  <section class="card s6 completion-bar" aria-label="Completion summary">
    <div class="card-head"><h2>Completion</h2></div>
    <p v-if="isRestDay" class="empty rest-day">Rest day — nothing planned.</p>
    <template v-else>
      <div class="header">
        <span class="ratio">{{ completed }}/{{ planned }}</span>
        <span class="percent">{{ ratio }}%</span>
      </div>
      <div class="track" role="progressbar" aria-label="Completed blocks" :aria-valuenow="ratio" aria-valuemin="0" aria-valuemax="100">
        <div class="fill" :style="{ width: `${ratio}%` }" />
      </div>
    </template>
  </section>
</template>
