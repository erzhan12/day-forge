<script setup lang="ts">
// Edit sheet of the Dark 4a phone list (feature 0113, SPEC 11.3): title, start,
// end and category in one write (feature 0127, issue #333).
import { computed, inject, ref } from "vue"
import type { TimeBlock, UserCategory } from "../types"
import { ScheduleDisabledKey, ScheduleUndoKey } from "../composables/scheduleContext"
import { useSchedule } from "../composables/useSchedule"
import { registerMutationUndo } from "../composables/useMutationUndo"
import { roundUpDuration } from "../composables/useDrag"
import { effectiveCategory, orderedCategories } from "../utils/categories"
import { undoNotice } from "../utils/mobileUndo"
import { minutesToTime, SNAP_MINUTES, timeToMinutes, type ScheduleWindowBounds } from "../utils/scheduleTime"
import BottomSheet from "./BottomSheet.vue"

const LAST_SLOT_MINUTES = 24 * 60 - SNAP_MINUTES

const props = defineProps<{
  block: TimeBlock
  date: string
  categories?: UserCategory[]
  window?: ScheduleWindowBounds
}>()
const emit = defineEmits<{ close: [] }>()

const { updateBlock } = useSchedule(() => props.date)
const undo = inject(ScheduleUndoKey, undefined)
const scheduleDisabled = inject(ScheduleDisabledKey, null)
const disabled = computed(() => Boolean(scheduleDisabled?.value))

// Edits are compared with the values the sheet opened with, not with the live
// prop: a background refresh may move the block while the sheet is open, and a
// field the user did not touch must not be written back at its old value.
const opened = {
  title: props.block.title,
  start: props.block.start_time,
  end: props.block.end_time,
  category: effectiveCategory(props.block.category, props.categories)?.slug ?? props.block.category,
}

const title = ref(opened.title)
const startTime = ref(opened.start)
const endTime = ref(opened.end)
const category = ref(opened.category)
const saving = ref(false)
const errorMessage = ref("")

// Moving Start carries End along. The length is kept apart from the fields, so
// passing through a late start (where End is capped) does not shorten it.
let length = timeToMinutes(opened.end) - timeToMinutes(opened.start)

function onStartInput(): void {
  errorMessage.value = ""
  if (!startTime.value) return
  if (startTime.value === opened.start && length === timeToMinutes(opened.end) - timeToMinutes(opened.start)) {
    endTime.value = opened.end
    return
  }
  const end = timeToMinutes(startTime.value) + roundUpDuration(length)
  endTime.value = minutesToTime(Math.min(end, LAST_SLOT_MINUTES))
}

function onEndInput(): void {
  errorMessage.value = ""
  if (!startTime.value || !endTime.value) return
  const next = timeToMinutes(endTime.value) - timeToMinutes(startTime.value)
  if (next > 0) length = next
}

/** Problems the server would reject, or fix silently by trimming to the day window. */
function timeProblem(startChanged: boolean, endChanged: boolean): string | null {
  if (!startTime.value || !endTime.value) return "Set both start and end times."
  const start = timeToMinutes(startTime.value)
  const end = timeToMinutes(endTime.value)
  if (start >= end) return "End time must be after start time."
  if ((startChanged && start % SNAP_MINUTES !== 0) || (endChanged && end % SNAP_MINUTES !== 0)) {
    return "Times must be in 5-minute steps."
  }
  const day = props.window
  const outside = (minutes: number) => day !== undefined && (minutes < day.startMinutes || minutes > day.endMinutes)
  if (day && ((startChanged && outside(start)) || (endChanged && outside(end)))) {
    return `Your day runs ${day.start}–${day.end}. Choose times inside it.`
  }
  return null
}

async function save(): Promise<void> {
  if (saving.value || disabled.value) return
  const trimmed = title.value.trim()
  if (!trimmed) {
    errorMessage.value = "Title cannot be empty."
    return
  }
  const timesChanged = startTime.value !== opened.start || endTime.value !== opened.end
  const changes: Record<string, string> = {}
  if (trimmed !== opened.title) changes.title = trimmed
  if (timesChanged) {
    changes.start_time = startTime.value
    changes.end_time = endTime.value
  }
  if (category.value !== opened.category) changes.category = category.value
  if (Object.keys(changes).length === 0) {
    emit("close")
    return
  }
  // Both edges are sent, and the server compares them with the live block: after a
  // background move, an edge the user did not touch is a change there too.
  const problem = timesChanged
    ? timeProblem(startTime.value !== props.block.start_time, endTime.value !== props.block.end_time)
    : null
  if (problem) {
    errorMessage.value = problem
    return
  }
  saving.value = true
  errorMessage.value = ""
  const result = await updateBlock(props.block.id, changes)
  saving.value = false
  if (result.ok) {
    registerMutationUndo(result, undo?.pushUndo, undoNotice(true, "edit", `Edited "${opened.title}"`))
    emit("close")
  } else {
    errorMessage.value = Object.values(result.errors ?? {}).flat().join(", ") || "Failed to update block"
  }
}
</script>

<template>
  <BottomSheet title="Edit block" @close="emit('close')">
    <!-- novalidate: native step checks would block a rename of an imported 10:07 block. -->
    <form class="edit-form" data-testid="edit-block-form" novalidate @submit.prevent="save">
      <label class="edit-label">
        Title
        <input
          v-model="title"
          class="df-field edit-field"
          type="text"
          autocomplete="off"
          data-testid="edit-block-title"
        />
      </label>
      <div class="edit-times">
        <label class="edit-label">
          Start
          <input
            v-model="startTime"
            class="df-field edit-field"
            type="time"
            step="300"
            data-testid="edit-block-start"
            @input="onStartInput"
          />
        </label>
        <label class="edit-label">
          End
          <input
            v-model="endTime"
            class="df-field edit-field"
            type="time"
            step="300"
            data-testid="edit-block-end"
            @input="onEndInput"
          />
        </label>
      </div>
      <label class="edit-label">
        Category
        <select v-model="category" class="df-field edit-field" data-testid="edit-block-category">
          <option v-for="item in orderedCategories(categories)" :key="item.id" :value="item.slug">{{ item.label }}</option>
        </select>
      </label>
      <p v-if="errorMessage" class="edit-error" role="alert">{{ errorMessage }}</p>
      <div class="edit-actions">
        <button type="submit" class="df-btn df-btn--primary" :disabled="saving || disabled" data-testid="edit-block-save">Save</button>
        <button type="button" class="df-btn df-btn--field" data-testid="edit-block-cancel" @click="emit('close')">Cancel</button>
      </div>
    </form>
  </BottomSheet>
</template>

<style scoped>
@media (max-width: 640px) {
  html[data-theme="dark_4a"] .edit-form {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  html[data-theme="dark_4a"] .edit-label {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 13px;
    font-weight: 500;
    color: #9ca3af;
  }

  html[data-theme="dark_4a"] .edit-times {
    display: flex;
    gap: 12px;
  }

  html[data-theme="dark_4a"] .edit-times .edit-label {
    flex: 1 1 0;
    min-width: 0;
  }

  html[data-theme="dark_4a"] .edit-field {
    box-sizing: border-box;
    width: 100%;
    min-width: 0;
  }

  html[data-theme="dark_4a"] .edit-error {
    margin: 0;
    font-size: 13px;
    color: var(--danger-text);
  }

  html[data-theme="dark_4a"] .edit-actions {
    display: flex;
    gap: 8px;
  }

  html[data-theme="dark_4a"] .edit-actions .df-btn {
    flex: 1;
    min-height: 44px;
  }
}
</style>
