<script setup lang="ts">
import { computed } from "vue"

const props = defineProps<{
  streak: number
  threshold: number
}>()

const tooltip = computed(
  () => `Days with ≥ ${Math.round(props.threshold * 100)}% completion`,
)
</script>

<template>
  <span class="status-badge streak-pill" :title="tooltip">{{ streak }}-day streak</span>
</template>
