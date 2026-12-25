<script setup lang="ts">
import type { HabiticaTask } from "../types/habitica"
import type { HabitRewardOfDay } from "../types/habitReward"
import { rewardParts } from "../utils/habitReward"
import { lockLeavingTaskRow } from "../utils/taskRowLeave"
import { useAddToDay } from "../composables/useAddToDay"
import AddToDayButton from "./AddToDayButton.vue"
import { useTaskSync } from "../composables/useTaskSync"

defineProps<{
  tasks: HabiticaTask[]
  newDayDue?: boolean
  habitRewards?: HabitRewardOfDay[]
  loading: boolean
  error: string | null
}>()

const addToDay = useAddToDay()
const taskSync = useTaskSync()

const emit = defineEmits<{
  (e: "retry"): void
  (e: "complete", taskId: string): void
}>()

function rewardText({ habit_name, reward }: HabitRewardOfDay): string {
  const parts = rewardParts(reward)
  const result = reward.won ? (reward.name ?? "reward won") + (parts ? `, ${parts}` : "") : "no reward"
  return `${habit_name ?? "Habit"}: ${result}`
}

// A linked item is completed through its block, which then syncs the item.
async function onComplete(event: Event, id: string) {
  if (!taskSync?.isLinked("habitica", id)) {
    emit("complete", id)
    return
  }
  const checkbox = event.target as HTMLInputElement
  if (!(await taskSync.completeItem("habitica", id))) checkbox.checked = false
}
</script>

<template>
  <div class="habitica-panel" data-testid="habitica-panel">
    <!-- Only while rows are already on screen (background refresh). With an
         empty list the skeleton below covers the loading state, and rendering
         both produced "Loading…" stacked on top of three skeleton rows. -->
    <span
      v-if="loading && tasks.length > 0"
      class="habitica-loading"
      aria-live="polite"
      >Loading…</span
    >

    <div v-if="error" class="habitica-error" role="status">
      <span>{{ error }}</span>
      <button type="button" class="habitica-retry" @click="emit('retry')">
        Retry
      </button>
    </div>

    <p v-if="newDayDue" class="habitica-new-day" data-testid="habitica-new-day">
      Open Habitica to start the new day. Until then, yesterday's ticked Dailies stay ticked there.
    </p>

    <!-- Always mounted so the last completed row can still play its leave
         animation; `.habitica-list:empty` hides it once nothing is left. -->
    <TransitionGroup tag="ul" name="df-task" class="habitica-list" @before-leave="lockLeavingTaskRow">
      <li
        v-for="task in tasks"
        :key="task.id"
        class="habitica-item"
        data-testid="habitica-task"
      >
        <input
          type="checkbox"
          class="habitica-complete df-checkbox"
          data-testid="habitica-complete"
          :aria-label="`Complete Habitica task: ${task.title}`"
          :disabled="taskSync?.isLinked('habitica', task.id) && taskSync.isDisabled.value"
          @change="onComplete($event, task.id)"
        />
        <span :id="`habitica-title-${task.id}`" class="habitica-task-title df-task-title">{{ task.title }}</span>
        <AddToDayButton
          v-if="addToDay"
          :state="addToDay.stateOf('habitica', task.id)"
          :described-by="`habitica-title-${task.id}`"
          @activate="addToDay.activate('habitica', task.id, task.title)"
        />
      </li>
    </TransitionGroup>

    <!-- The rows are decorative, but the state still needs announcing: the
         visible "Loading…" text is suppressed in this branch, so the label
         lives here instead. -->
    <p
      v-if="tasks.length === 0 && loading && !error"
      class="habitica-skeleton"
      role="status"
      aria-label="Loading Habitica tasks"
    >
      <span class="habitica-skel-row" aria-hidden="true"></span>
      <span class="habitica-skel-row" aria-hidden="true"></span>
      <span class="habitica-skel-row" aria-hidden="true"></span>
    </p>

    <p v-if="tasks.length === 0 && !loading && !error" class="habitica-empty">No Habitica tasks for this day.</p>

    <ul v-if="habitRewards?.length" class="habitica-rewards" aria-label="habit-reward results" data-testid="habitica-rewards">
      <li
        v-for="(item, index) in habitRewards"
        :key="index"
        :class="{ 'habitica-reward--won': item.reward.won }"
        data-testid="habitica-reward"
      ><span v-if="item.reward.won" role="img" aria-label="Won">🎁 </span>{{ rewardText(item) }}</li>
    </ul>
  </div>
</template>

<style scoped>
.habitica-panel {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  font-size: 13px;
  overflow: hidden;
}

.habitica-loading,
.habitica-empty {
  font-size: 12px;
  color: var(--text-muted);
}

.habitica-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  background: var(--danger-surface);
  color: var(--danger-text);
  border-radius: 6px;
  flex-shrink: 0;
}

.habitica-retry {
  font-size: 11px;
  padding: 2px 8px;
  border: 1px solid var(--danger-border);
  border-radius: 4px;
  background: transparent;
  color: var(--danger-text);
  cursor: pointer;
}

.habitica-new-day {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
  flex-shrink: 0;
}

.habitica-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  /* No growing: the reward results follow right below. */
  flex: 0 1 auto;
  min-height: 0;
  overflow-y: auto;
}

.habitica-item {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  /* The "Add to day" button takes a third column only where it is offered. */
  grid-auto-flow: column;
  gap: 8px;
  align-items: center;
  padding: 4px 0;
  color: var(--text-primary);
  flex-shrink: 0;
}

.habitica-item:hover {
  --atd-rest-opacity: 1;
}

.habitica-list:empty {
  display: none;
}

.habitica-complete {
  --checkbox-color: var(--provider-habitica);
  --checkbox-tick: var(--provider-habitica-tick);
}

.habitica-task-title {
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.habitica-rewards {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 0 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-wrap: anywhere;
  color: var(--text-secondary);
}

.habitica-reward--won {
  color: var(--text-primary);
}

.habitica-skeleton {
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1 1 auto;
  min-height: 0;
  overflow: hidden;
}

.habitica-skel-row {
  height: 16px;
  background: var(--bg-schedule-gap);
  border-radius: 4px;
  opacity: 0.6;
}

/* Dark 4a text floor (feature 0106): nothing below 13 px. */
html[data-theme="dark_4a"] .habitica-loading,
html[data-theme="dark_4a"] .habitica-empty,
html[data-theme="dark_4a"] .habitica-retry {
  font-size: 13px;
}
</style>
