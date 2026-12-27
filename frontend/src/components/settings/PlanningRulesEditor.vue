<script setup lang="ts">
import { ref, watch } from "vue"
import { router } from "@inertiajs/vue3"
import { requestJson } from "../../composables/useHttp"
import type { PlanningSettings } from "../../types"

const MAX_LEAD_MINUTES = 24 * 60

const props = defineProps<{ planning: PlanningSettings }>()
// A cleared number input gives an empty string.
const lead = ref<number | string>(props.planning.lead_minutes)
const morning = ref(props.planning.morning_time)
const saving = ref(false)
const saved = ref(false)
const errors = ref<string[]>([])

function reset(): void {
  lead.value = props.planning.lead_minutes
  morning.value = props.planning.morning_time
}

watch(() => props.planning, reset, { deep: true })

function validate(): boolean {
  const next: string[] = []
  const minutes = lead.value === "" ? NaN : Number(lead.value)
  if (!Number.isInteger(minutes) || minutes < 0 || minutes > MAX_LEAD_MINUTES) {
    next.push(`Choose a whole number of minutes from 0 to ${MAX_LEAD_MINUTES}.`)
  }
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(morning.value)) next.push("Use HH:MM format.")
  errors.value = next
  return !next.length
}

async function save(): Promise<void> {
  saved.value = false
  if (!validate()) return
  saving.value = true
  const result = await requestJson("/api/user/schedule-settings/", "PATCH", {
    planning_lead_minutes: Number(lead.value),
    planning_morning_time: morning.value,
  })
  saving.value = false
  if (!result.ok) {
    errors.value = Object.values(result.errors ?? { detail: "Unable to save planning rules." }).flat()
    reset()
    return
  }
  saved.value = true
  router.reload({ only: ["planning_settings"] })
}
</script>

<template>
  <section class="planning-rules" aria-label="Planned ahead">
    <h3 class="section-title">Planned ahead</h3>
    <p id="planning-rules-help" class="section-subtitle">
      The planning report counts a block as planned ahead when you created it this long
      before its start, or before the morning time of its day. Changing these values also
      changes the report of past days.
    </p>
    <div class="inputs">
      <label>Minutes before the start
        <input
          v-model="lead"
          class="df-field"
          type="number"
          min="0"
          :max="MAX_LEAD_MINUTES"
          step="5"
          aria-describedby="planning-rules-help"
          :disabled="saving"
        />
      </label>
      <label>Morning time
        <input
          v-model="morning"
          class="df-field"
          type="time"
          aria-describedby="planning-rules-help"
          :disabled="saving"
        />
      </label>
      <button type="button" class="df-btn df-btn--primary" :disabled="saving" @click="save">{{ saving ? "Saving…" : "Save" }}</button>
    </div>
    <p v-for="message in errors" :key="message" class="error" role="alert">{{ message }}</p>
    <p v-if="saved" class="saved" role="status">Planning rules saved.</p>
  </section>
</template>

<style scoped>
.section-subtitle { margin:0 0 8px; font-size:13px; color:var(--text-muted); }
.inputs { display:flex; gap:10px; align-items:end; flex-wrap:wrap; }
label { display:flex; flex-direction:column; gap:4px; font-size:13px; }
input, button { padding:6px 8px; border:1px solid var(--border-strong); border-radius:6px; background:var(--bg-page); color:var(--text-primary); }
button { cursor:pointer; background:var(--accent); color:var(--bg-page); }
.error, .saved { font-size:13px; margin:6px 0 0; }
.error { color:var(--danger-text); }
</style>
