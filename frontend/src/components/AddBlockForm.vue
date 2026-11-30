<script setup lang="ts">
import { computed, ref, watch, inject } from "vue"
import type { UserCategory } from "../types"
import { ScheduleDisabledKey, ScheduleUndoKey } from "../composables/scheduleContext"
import { useSchedule } from "../composables/useSchedule"
import { registerMutationUndo } from "../composables/useMutationUndo"
import { undoNotice } from "../utils/mobileUndo"
import { defaultCategory, orderedCategories } from "../utils/categories"
import BottomSheet from "./BottomSheet.vue"

const props = defineProps<{
  date: string
  initialStartTime?: string
  initialEndTime?: string
  categories?: UserCategory[]
  /** Dark 4a gap rows bump this to reopen the form with the same prefill. */
  addRequestId?: number
  /** Dark 4a phone (feature 0113): the form opens in a bottom sheet and the
   *  dashed Add Block bar is not rendered; the FAB opens it. */
  mobile?: boolean
}>()

const { createBlock } = useSchedule(() => props.date)

const undo = inject(ScheduleUndoKey, undefined)

const scheduleDisabled = inject(ScheduleDisabledKey, null)
const isDisabled = computed(() => Boolean(scheduleDisabled?.value))

const title = ref("")
const startTime = ref(props.initialStartTime ?? "09:00")
const endTime = ref(props.initialEndTime ?? "10:00")
const category = ref<string>(defaultCategory(props.categories ?? [])?.slug ?? "")
const showForm = ref(false)
const sheetOpen = ref(false)
const sheetRef = ref<InstanceType<typeof BottomSheet> | null>(null)
const submitting = ref(false)
const errorMessage = ref("")

watch(
  () => [props.initialStartTime, props.initialEndTime],
  ([s, e]) => {
    if (s) startTime.value = s
    if (e) endTime.value = e
    if (s || e) showForm.value = true
  },
)
watch(() => props.addRequestId, (id) => {
  if (id === undefined) return
  if (props.initialStartTime) startTime.value = props.initialStartTime
  if (props.initialEndTime) endTime.value = props.initialEndTime
  // A request with no range (the phone FAB) opens the same defaults as the bar.
  if (!props.initialStartTime && !props.initialEndTime) {
    startTime.value = "09:00"
    endTime.value = "10:00"
  }
  showForm.value = true
  if (props.mobile) sheetOpen.value = true
})

watch(showForm, (open) => {
  if (open && props.mobile) sheetOpen.value = true
})
watch(() => props.categories, (categories) => { if (categories?.length) category.value = defaultCategory(categories)?.slug ?? category.value }, { immediate: true })

async function handleSubmit() {
  if (isDisabled.value || submitting.value) return
  if (!title.value.trim()) return
  if (!orderedCategories(props.categories).some((item) => item.slug === category.value)) {
    errorMessage.value = "Category data could not be loaded. Reload the page and try again."
    return
  }
  submitting.value = true
  errorMessage.value = ""
  const blockTitle = title.value.trim()
  const result = await createBlock({
    title: blockTitle,
    start_time: startTime.value,
    end_time: endTime.value,
    category: category.value,
  })
  submitting.value = false
  if (result.ok) {
    registerMutationUndo(result, undo?.pushUndo, undoNotice(
      Boolean(props.mobile),
      "add",
      `Added "${blockTitle}"`,
    ))
    title.value = ""
    showForm.value = false
    if (props.mobile) sheetRef.value?.requestClose()
  } else if (result.code === "outside_window") {
    // Deliberate skip (feature 0053): the block fell fully outside the user's
    // day window. Non-blocking notice, window-derived — NOT a validation error,
    // and no undo is pushed (nothing was created).
    const w = result.window
    errorMessage.value = w
      ? `Skipped — outside your day window ${w.start}–${w.end}`
      : "Skipped — outside your day window"
  } else {
    const errs = result.errors ?? {}
    errorMessage.value = Object.values(errs).flat().join(", ") || "Failed to create block"
  }
}

function onSheetClosed() {
  title.value = ""
  showForm.value = false
  sheetOpen.value = false
}
</script>

<template>
  <div class="add-block" :class="{ 'add-block--mobile': mobile }">
    <BottomSheet
      v-if="!mobile || sheetOpen"
      ref="sheetRef"
      :inline="!mobile"
      title="Add block"
      @close="onSheetClosed"
    >
      <button
        v-if="!showForm && !mobile"
        class="add-btn"
        :disabled="isDisabled"
        @click="showForm = true"
      >
        + Add Block
      </button>
      <form v-else-if="showForm" class="add-form" @submit.prevent="handleSubmit">
        <div v-if="errorMessage" class="error-banner">{{ errorMessage }}</div>
        <input
          v-model="title"
          type="text"
          placeholder="Block title"
          class="input df-field title-input"
          required
        />
        <div class="time-row">
          <label>
            Start
            <input v-model="startTime" type="time" step="300" class="input df-field" />
          </label>
          <label>
            End
            <input v-model="endTime" type="time" step="300" class="input df-field" />
          </label>
          <label>
            Category
            <select v-model="category" class="input df-field">
              <option v-for="item in orderedCategories(props.categories ?? [])" :key="item.id" :value="item.slug">{{ item.label }}</option>
            </select>
          </label>
        </div>
        <div class="form-actions">
          <button type="submit" class="submit-btn df-btn df-btn--primary" :disabled="submitting">
            {{ submitting ? "Adding..." : "Add" }}
          </button>
          <button
            type="button"
            class="cancel-btn df-btn df-btn--field"
            @click="mobile ? sheetRef?.requestClose() : onSheetClosed()"
          >Cancel</button>
        </div>
      </form>
    </BottomSheet>
  </div>
</template>

<style scoped>
.add-block {
  padding: 16px;
}

.add-btn {
  width: 100%;
  padding: 12px;
  border: 2px dashed #d1d5db;
  border-radius: 8px;
  background: transparent;
  color: var(--text-muted);
  font-size: 15px;
  font-weight: 500;
}

.add-btn:hover {
  border-color: var(--text-faint);
  color: var(--text-secondary);
  background: var(--bg-schedule-gap);
}

.error-banner {
  background: var(--danger-surface);
  color: var(--danger-text);
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 13px;
}

.add-form {
  background: var(--bg-panel);
  border-radius: 8px;
  padding: 16px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.input {
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 14px;
}

.title-input {
  width: 100%;
}

.time-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.time-row label {
  display: flex;
  flex: 1 1 90px;
  min-width: 0;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--text-muted);
  font-weight: 500;
}

.time-row .input {
  width: 100%;
  min-width: 0;
}

.form-actions {
  display: flex;
  gap: 8px;
}

.submit-btn {
  padding: 8px 20px;
  background: var(--accent);
  color: var(--accent-contrast);
  border: none;
  border-radius: 6px;
  font-weight: 500;
}

.submit-btn:hover {
  background: var(--accent-hover);
}

.cancel-btn {
  padding: 8px 20px;
  background: var(--bg-panel);
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  color: var(--text-muted);
}

.cancel-btn:hover {
  background: var(--bg-schedule-gap);
}

/* Dark 4a text floor (feature 0106): nothing below 13 px. */
html[data-theme="dark_4a"] .time-row label {
  font-size: 13px;
}

/* Phone: the form lives in a sheet; the empty wrapper must not leave a gap. */
@media (max-width: 640px) {
  /* Start and End share a row; Category takes its own so a 375px sheet does
   * not clip the time fields. The form is teleported out of .add-block, so
   * these selectors cannot hang off that wrapper. */
  html[data-theme="dark_4a"] .time-row label {
    flex: 1 1 calc(50% - 6px);
  }

  html[data-theme="dark_4a"] .time-row label:nth-child(3) {
    flex-basis: 100%;
  }

  html[data-theme="dark_4a"] .add-block.add-block--mobile {
    padding: 0;
  }
}
</style>
