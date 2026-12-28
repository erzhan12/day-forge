<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, toRef, watch } from "vue"
import { Link, router, usePage } from "@inertiajs/vue3"
import type { DailyReview, Schedule, ScheduleSettingsWire, StreakInfo, TimeBlock, UserCategory } from "../types"
import TimeZoneMismatchPrompt from "../components/TimeZoneMismatchPrompt.vue"
import CompletionBar from "../components/CompletionBar.vue"
import CategoryBreakdown from "../components/CategoryBreakdown.vue"
import StreakCounter from "../components/StreakCounter.vue"
import SkippedTasks from "../components/SkippedTasks.vue"
import DailyExportDialog from "../components/DailyExportDialog.vue"
import AnalyticsIcon from "../components/analytics/AnalyticsIcon.vue"
import DayPlanningReport from "../components/analytics/DayPlanningReport.vue"
import PeriodPlanningReport from "../components/analytics/PeriodPlanningReport.vue"
import PlanningReportState from "../components/analytics/PlanningReportState.vue"
import { notesSaved, useAnalytics } from "../composables/useAnalytics"
import { useNowMinutes } from "../composables/useNowMinutes"
import { usePlanningReport } from "../composables/usePlanningReport"
import { provideScheduleRevision } from "../composables/useScheduleRevision"
import { addCivilDays, formatCivilDate } from "../utils/date"
import { cameFromHistory } from "../utils/historyNavigation"
import { periodTitle, shortDay } from "../utils/planningReport"
import { useThemeFromProps } from "../composables/useThemeFromProps"
import { hasValidCategoryCatalog } from "../utils/categories"
import "../app.css"
import "../styles/analytics.css"

useThemeFromProps()

const props = withDefaults(defineProps<{
  /** Null, like the schedule, on a day that has no schedule. */
  review: DailyReview | null
  streak: StreakInfo
  schedule: Schedule | null
  blocks: TimeBlock[]
  date: string
  schedule_window?: ScheduleSettingsWire
  categories: UserCategory[]
  auth_user_id?: number | null
}>(), {
  schedule_window: () => ({ start: "06:00", end: "23:00", time_zone: "UTC" }),
})
const categoryCatalogValid = computed(() => hasValidCategoryCatalog(props.categories))

const scheduleRevision = provideScheduleRevision(() => props.date, () => props.schedule ?? undefined, { getBlocks: () => props.blocks, getUserId: () => props.auth_user_id })
const { isMarkingReviewed, lastError, markReviewed, saveNotes } = useAnalytics(scheduleRevision)

const isReviewed = computed(() => scheduleRevision.schedule.value?.status === "reviewed")
const hasCurrentReview = computed(() => isReviewed.value
  && props.review?.snapshot_kind === "frozen"
  && props.review.schedule_id === scheduleRevision.schedule.value?.id
  && props.review.reviewed_revision === scheduleRevision.revision.value)
const summaryLabel = computed(() => hasCurrentReview.value ? "Reviewed summary"
  : props.review?.snapshot_kind === "frozen" ? "Summary needs update" : "Current progress")
const statusLabel = computed(() => {
  const status = scheduleRevision.schedule.value?.status
  return status === "reviewed" ? "Reviewed" : status === "draft" ? "Draft" : status === "active" ? "Active" : ""
})
const isDailyExportOpen = ref(false)

// --- Day and period views (feature 0142) ---
const PERIODS = [7, 30, 90] as const
const page = usePage()
// The view lives in the address, so Back, a reload and a shared link keep it.
const period = computed(() => {
  const query = new URLSearchParams((page.url ?? "").split("?")[1])
  if (query.get("view") !== "period") return null
  return PERIODS.find((days) => String(days) === query.get("days")) ?? PERIODS[0]
})
const { todayDate } = useNowMinutes(toRef(props, "date"), computed(() => props.schedule_window.time_zone))
const title = computed(() => period.value === null
  ? formatCivilDate(props.date)
  : periodTitle(addCivilDays(todayDate.value, 1 - period.value), todayDate.value))
const previousDate = computed(() => addCivilDays(props.date, -1))
const nextDate = computed(() => addCivilDays(props.date, 1))

// A week is short enough to load together with the week to compare it with.
const { status: reportStatus, report, retry: retryReport } = usePlanningReport(() => ({
  date: period.value === null ? props.date : todayDate.value,
  days: period.value === null ? 1 : period.value === 7 ? 14 : period.value,
  userId: props.auth_user_id,
}))

const heading = ref<HTMLElement | null>(null)
function showView(days: number | null) {
  // Only the address changes: the props of the day stay valid in both views.
  router.push({
    url: `/analytics/${props.date}/${days === null ? "" : `?view=period&days=${days}`}`,
    preserveState: true,
    preserveScroll: true,
  })
}
function openDay(date: string) {
  router.visit(`/analytics/${date}/`, {
    preserveState: true,
    // The control that opened the day is gone, so focus moves to the new title.
    onSuccess: () => void nextTick(() => heading.value?.focus()),
  })
}

const NOTES_DEBOUNCE_MS = 1000
const notesDraft = ref(props.review?.notes ?? "")
const notesEdited = ref(false)
let saveTimer: ReturnType<typeof setTimeout> | null = null
let pendingNotes: { date: string; userId?: number; notes: string } | null = null

function cancelPendingNotes() {
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = null
  pendingNotes = null
}

function flushPendingNotes() {
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = null
  const pending = pendingNotes
  pendingNotes = null
  if (pending) void saveNotes(pending.date, pending.notes, pending.userId)
}

watch(
  () => [props.date, props.auth_user_id] as const,
  ([, userId], [, previousUserId]) => {
    if (userId !== previousUserId) cancelPendingNotes()
    else flushPendingNotes()
    notesDraft.value = userId === null ? "" : props.review?.notes ?? ""
    notesEdited.value = false
  },
)

watch(() => props.review?.notes ?? "", (notes) => {
  if (!notesEdited.value) notesDraft.value = notes
  else if (notes === notesDraft.value) {
    notesEdited.value = false
    cancelPendingNotes()
  }
})

scheduleRevision.subscribeScopeReset((reason) => {
  if (reason !== "user" && reason !== "session") return
  cancelPendingNotes()
  notesDraft.value = reason === "session" || props.auth_user_id === null ? "" : props.review?.notes ?? ""
  notesEdited.value = false
})

function onNotesInput() {
  if (saveTimer) clearTimeout(saveTimer)
  notesEdited.value = true
  pendingNotes = { date: props.date, userId: props.auth_user_id ?? undefined, notes: notesDraft.value }
  saveTimer = setTimeout(flushPendingNotes, NOTES_DEBOUNCE_MS)
}

onUnmounted(flushPendingNotes)

// Autosave does not touch the page props, so a history entry keeps the notes from
// before an edit. Without a refresh, Back shows them and the next keystroke saves
// them over the newer text. The field is read-only until the server has answered.
const notesRefresh = ref<"done" | "loading" | "failed">(cameFromHistory() ? "loading" : "done")
let cancelNotesRefresh: (() => void) | null = null
async function refreshNotes() {
  cancelNotesRefresh?.()
  let cancelled = false
  let cancelVisit = () => {}
  const cancel = cancelNotesRefresh = () => { cancelled = true; cancelVisit() }
  notesRefresh.value = "loading"
  // The page that Back replaced may still be saving its last edit.
  await nextTick()
  await notesSaved()
  if (cancelled) return
  let loaded = false
  router.reload({
    // With the day and its owner: the entry can be older than either.
    only: ["review", "schedule", "blocks", "auth_user_id"],
    onCancelToken: (token) => { cancelVisit = token.cancel },
    onSuccess: () => { loaded = true },
    onFinish: () => {
      if (cancelled) return
      if (cancelNotesRefresh === cancel) cancelNotesRefresh = null
      notesRefresh.value = loaded ? "done" : "failed"
    },
  })
}
onMounted(() => { if (notesRefresh.value === "loading") void refreshNotes() })
// The answer belongs to the address that asked. Another view of the same day asks
// again; another day arrives with fresh notes.
watch(() => [props.date, page.url] as const, ([date], [previousDate]) => {
  if (date !== previousDate) {
    cancelNotesRefresh?.()
    cancelNotesRefresh = null
    notesRefresh.value = "done"
  } else if (cancelNotesRefresh) void refreshNotes()
})
onUnmounted(() => cancelNotesRefresh?.())

async function onMarkReviewed() {
  const notes = notesEdited.value ? notesDraft.value : undefined
  flushPendingNotes()
  await markReviewed(props.date, notes)
}
</script>

<template>
  <div v-if="categoryCatalogValid" class="analytics-page">
    <TimeZoneMismatchPrompt :time-zone="schedule_window.time_zone" />
    <DailyExportDialog
      v-if="isDailyExportOpen"
      :date="props.date"
      :blocks="scheduleRevision.blocks.value"
      @close="isDailyExportOpen = false"
    />
    <main class="df-analytics">
      <div class="an-wrap">
        <Link :href="`/schedule/${date}/`" class="an-back back-link"><AnalyticsIcon name="left" /> Back to schedule</Link>
        <header class="an-head">
          <div class="an-title">
            <div class="datenav">
              <Link
                v-if="period === null"
                :href="`/analytics/${previousDate}/`"
                class="icon-btn"
                preserve-state
                preserve-scroll
                :aria-label="`Previous day, ${shortDay(previousDate)}`"
              >
                <AnalyticsIcon name="left" />
              </Link>
              <h1 ref="heading" tabindex="-1">{{ title }}</h1>
              <template v-if="period === null">
                <Link
                  v-if="date < todayDate"
                  :href="`/analytics/${nextDate}/`"
                  class="icon-btn"
                  preserve-state
                  preserve-scroll
                  :aria-label="`Next day, ${shortDay(nextDate)}`"
                >
                  <AnalyticsIcon name="right" />
                </Link>
                <button v-else type="button" class="icon-btn" disabled aria-label="Next day (future days are not available)">
                  <AnalyticsIcon name="right" />
                </button>
              </template>
            </div>
            <template v-if="period === null">
              <span v-if="date === todayDate" class="today-tag">Today</span>
              <span
                v-if="scheduleRevision.schedule.value"
                class="status-badge"
                :class="{ 'status-reviewed': isReviewed, 'status-active': !isReviewed }"
              >
                {{ statusLabel }}
              </span>
              <StreakCounter :streak="streak.current" :threshold="streak.threshold" />
            </template>
          </div>
          <div v-if="period === null" class="an-actions">
            <button
              v-if="schedule && !hasCurrentReview"
              type="button"
              class="btn btn-primary mark-reviewed-btn"
              :disabled="isMarkingReviewed || scheduleRevision.busy.value"
              @click="onMarkReviewed"
            >
              {{ isMarkingReviewed || scheduleRevision.busy.value ? "Saving…" : isReviewed ? "Update reviewed summary" : "Mark reviewed" }}
            </button>
            <button type="button" class="btn daily-export-btn" @click="isDailyExportOpen = true">Daily export</button>
          </div>
        </header>
        <p v-if="lastError" class="error an-error" role="alert">{{ lastError }}</p>

        <div class="view-row">
          <div class="seg" role="group" aria-label="View">
            <button type="button" :aria-pressed="period === null" @click="period !== null && showView(null)">Day</button>
            <button type="button" :aria-pressed="period !== null" @click="period === null && showView(PERIODS[0])">Period</button>
          </div>
          <div v-if="period !== null" class="seg" role="group" aria-label="Period length">
            <button
              v-for="days in PERIODS"
              :key="days"
              type="button"
              :aria-pressed="period === days"
              @click="period !== days && showView(days)"
            >
              {{ days }} days
            </button>
          </div>
          <p v-else-if="schedule" class="summary-label">{{ summaryLabel }}</p>
        </div>

        <div class="grid">
          <PlanningReportState v-if="!report" :status="reportStatus === 'error' ? 'error' : 'loading'" @retry="retryReport" />
          <PeriodPlanningReport v-else-if="period !== null" :report="report" :days="period" @open="openDay" />
          <DayPlanningReport v-else :report="report" :today="todayDate" :categories="categories" />

          <template v-if="period === null">
            <CompletionBar :completed="review?.completed_count ?? 0" :planned="review?.planned_count ?? 0" />
            <CategoryBreakdown
              :planned="review?.planned_minutes_by_category ?? {}"
              :completed="review?.completed_minutes_by_category ?? {}"
              :window-start="schedule_window.start"
              :window-end="schedule_window.end"
              :categories="categories"
            />
            <SkippedTasks :blocks="scheduleRevision.blocks.value" :date="date" :categories="categories" :time-zone="schedule_window.time_zone" />
            <section class="card s6 notes-card" aria-label="Notes">
              <div class="card-head"><h2>Notes</h2></div>
              <textarea
                v-if="schedule"
                v-model="notesDraft"
                class="notes-input"
                maxlength="2000"
                placeholder="What worked? What didn't?"
                aria-label="Notes about the day"
                :readonly="notesRefresh !== 'done'"
                :aria-busy="notesRefresh === 'loading' || undefined"
                @input="onNotesInput"
              />
              <p v-if="schedule && notesRefresh === 'failed'" class="notes-stale" role="alert">
                The latest notes could not be loaded, so editing is off.
                <button type="button" class="btn btn-sm" @click="refreshNotes">Retry</button>
              </p>
              <p v-if="!schedule" class="empty">This day has no schedule, so notes cannot be saved.</p>
            </section>
          </template>
        </div>
      </div>
    </main>
  </div>
  <div v-else class="analytics-page" role="alert">
    Category data could not be loaded. <a href="">Reload the page</a> to try again.
  </div>
</template>

<style scoped>
.analytics-page {
  min-height: 100vh;
  background: var(--bg-page);
}
</style>
