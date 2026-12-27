<script setup lang="ts">
import type { PlanningSettings, ScheduleSettingsWire } from "../../types"
import DayWindowEditor from "../DayWindowEditor.vue"
import DefaultBlockGapEditor from "./DefaultBlockGapEditor.vue"
import PlanningRulesEditor from "./PlanningRulesEditor.vue"

defineProps<{ window: ScheduleSettingsWire; planning: PlanningSettings }>()
</script>

<template>
  <section class="settings-panel">
    <h2 id="settings-topic-schedule" class="settings-topic-heading" tabindex="-1">Schedule</h2>
    <DayWindowEditor :window="window" />
    <DefaultBlockGapEditor />
    <PlanningRulesEditor :planning="planning" />
  </section>
</template>

<style scoped>
.settings-panel { display: flex; flex-direction: column; gap: 16px; }
h2 { margin: 0; color: var(--text-primary); }
h2:focus-visible { outline: 2px solid var(--accent); outline-offset: 4px; }
</style>
