<script setup lang="ts">
import { computed, nextTick, ref } from "vue"
import { MOBILE_VIEWPORT_QUERY } from "../../composables/useViewport"
import {
  PLAN_GROUPS, daySummary, hasPartialHistory, monthDay, shortDay, totalBlocks, weekday,
  type PlanningDay,
} from "../../utils/planningReport"
import AnalyticsIcon from "./AnalyticsIcon.vue"
import GroupSwatch from "./GroupSwatch.vue"

const props = defineProps<{
  days: PlanningDay[]
  share: number | null
  historyStart: string | null
  today: string
}>()
const emit = defineEmits<{ open: [date: string] }>()

const count = computed(() => props.days.length)
const density = computed(() => count.value > 45 ? "dense" : count.value > 14 ? "mid" : "")
const largest = computed(() => Math.max(1, ...props.days.map(totalBlocks)))

const columns = computed(() => props.days.map((day) => {
  const total = totalBlocks(day)
  const partial = hasPartialHistory(day, props.historyStart)
  const today = day.date === props.today
  return {
    date: day.date,
    share: day.planned_share,
    partial,
    today,
    summary: daySummary(day, { partial, today }),
    // A quarter of the strip keeps the pattern of a single block readable.
    height: total ? Math.max(25, (100 * total) / largest.value) : 0,
    parts: PLAN_GROUPS.filter(({ key }) => day.groups[key].blocks)
      .map(({ key }) => ({ key, height: (100 * day.groups[key].blocks) / total })),
  }
}))

const labels = computed(() => {
  const mondays = props.days.flatMap((day, index) => weekday(day.date) === "Mon" ? [index] : [])
  const shown = count.value <= 7 ? props.days.map((_, index) => index) : mondays
  return shown.map((index, order) => {
    const position = (100 * (index + 0.5)) / count.value
    return {
      date: props.days[index].date,
      position,
      classes: {
        today: props.days[index].date === props.today,
        // A phone has room for every third Monday of 90 days, counted from the end.
        sparse: density.value === "dense" && (shown.length - 1 - order) % 3 !== 0,
      },
    }
  })
})

// The day of the line under the chart. The pointer only previews a day; focus,
// the arrows and a tap select it.
const selected = ref(count.value - 1)
const hovered = ref<number | null>(null)
const current = computed(() => Math.min(selected.value, count.value - 1))
const shown = computed(() => columns.value[hovered.value ?? current.value])
const touched = ref(false)
const columnElements = ref<HTMLButtonElement[]>([])

// Under a finger a column of 30 or 90 days is only a few pixels wide: the first
// tap selects the day, the next one opens it. Focus comes before the click, so
// the day selected at the start of the tap decides.
let tap: { index: number } | null = null
function onPointerDown(event: PointerEvent) {
  tap = event.pointerType === "touch" && density.value ? { index: touched.value ? current.value : -1 } : null
}
function onColumnClick(index: number) {
  const previous = tap
  tap = null
  selected.value = index
  touched.value = true
  if (!previous || previous.index === index) emit("open", props.days[index].date)
}
function onHover(event: PointerEvent, index: number | null) {
  if (event.pointerType !== "touch") hovered.value = index
}
function select(index: number) {
  selected.value = Math.max(0, Math.min(count.value - 1, index))
  touched.value = true
}
async function onKeydown(event: KeyboardEvent) {
  // Alt+Left and Cmd+Left belong to the browser.
  if (event.altKey || event.ctrlKey || event.metaKey) return
  const target = { ArrowRight: current.value + 1, ArrowLeft: current.value - 1, Home: 0, End: count.value - 1 }[event.key]
  if (target === undefined) return
  event.preventDefault()
  hovered.value = null
  select(target)
  await nextTick()
  columnElements.value[current.value]?.focus()
}

const tableOpen = window.matchMedia?.(MOBILE_VIEWPORT_QUERY).matches ?? false
</script>

<template>
  <div class="chart" :class="density">
    <p class="chart-sub">Planned ahead share by day</p>
    <div class="plot">
      <span v-for="value in [100, 50, 0]" :key="value" class="yl" :style="{ bottom: `${value}%` }" aria-hidden="true">{{ value }}%</span>
      <span v-for="value in [50, 100]" :key="value" class="gridline" :style="{ bottom: `${value}%` }" />
      <div
        class="cols"
        role="group"
        aria-label="Planned ahead share for each day. Select a day to open it."
        @keydown="onKeydown"
        @pointerdown="onPointerDown"
        @pointerleave="hovered = null"
      >
        <button
          v-for="(column, index) in columns"
          :key="column.date"
          ref="columnElements"
          type="button"
          class="col"
          :class="{ 'is-today': column.today, 'is-selected': touched && index === current }"
          :aria-label="`${column.summary}. Open this day`"
          :tabindex="index === current ? 0 : -1"
          @click="onColumnClick(index)"
          @focus="selected = index"
          @pointerenter="onHover($event, index)"
        >
          <span v-if="column.share" class="sbar" :style="{ height: `${column.share}%` }" />
          <span v-else-if="column.share === 0" class="sbar zero" />
          <span v-else class="no-share" />
          <span v-if="column.partial" class="partial-mk" />
        </button>
      </div>
      <span v-if="share !== null" class="avgline" :style="{ bottom: `${share}%` }" aria-hidden="true" />
    </div>
    <p class="chart-sub comp">Blocks by group</p>
    <div class="strips" aria-hidden="true">
      <span v-for="column in columns" :key="column.date" class="strip">
        <span v-if="column.parts.length" class="strip-stack" :style="{ height: `${column.height}%` }">
          <span v-for="part in column.parts" :key="part.key" :class="[`g-${part.key}`, `pat-${part.key}`]" :style="{ height: `${part.height}%` }" />
        </span>
      </span>
    </div>
    <div class="xl" :class="{ 'with-short': count <= 7 }" aria-hidden="true">
      <span v-for="label in labels" :key="label.date" :class="label.classes" :style="{ '--at': `${label.position}%` }">
        <template v-if="count <= 7">
          <span class="l-long">{{ shortDay(label.date) }}</span>
          <span class="l-short">{{ weekday(label.date) }}<br>{{ Number(label.date.slice(8)) }}</span>
        </template>
        <template v-else>{{ monthDay(label.date) }}</template>
      </span>
    </div>
    <div class="chart-legend" aria-hidden="true">
      <span><i class="lg-bar" />Planned ahead share</span>
      <span v-if="share !== null"><i class="lg-avg" />Period share {{ share }}%</span>
      <span v-for="{ key, label } in PLAN_GROUPS" :key="key"><GroupSwatch :group="key" />{{ label }}</span>
      <span><i class="lg-none" />No share</span>
      <span v-if="columns.some((column) => column.partial)"><i class="lg-part" />Partial history</span>
      <span><i class="lg-today" />Today</span>
    </div>
    <div class="readout">
      <span class="ro-text" aria-live="polite">{{ shown.summary }}</span>
      <span class="ro-nav">
        <button type="button" class="icon-btn" aria-label="Previous day in chart" :disabled="current === 0" @click="select(current - 1)">
          <AnalyticsIcon name="left" />
        </button>
        <button type="button" class="icon-btn" aria-label="Next day in chart" :disabled="current === count - 1" @click="select(current + 1)">
          <AnalyticsIcon name="right" />
        </button>
        <button type="button" class="btn btn-sm" @click="emit('open', days[current].date)">Open {{ shortDay(days[current].date) }}</button>
      </span>
    </div>
    <details class="tbl-details" :open="tableOpen">
      <summary>Show as table</summary>
      <div class="tbl-scroll">
        <table class="tbl">
          <caption class="sr">Blocks by planning group, planned ahead share and actions for each day</caption>
          <thead>
            <tr>
              <th scope="col">Day</th>
              <th v-for="group in PLAN_GROUPS" :key="group.key" scope="col" class="num">
                <span class="l-long">{{ group.label }}</span><span class="l-short">{{ group.short }}</span>
              </th>
              <th scope="col" class="num">Share</th>
              <th scope="col" class="num actions">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(day, index) in days" :key="day.date">
              <td>
                <button type="button" class="day-link" @click="emit('open', day.date)">{{ shortDay(day.date) }}</button>
                <span v-if="columns[index].partial" class="muted"> partial</span>
              </td>
              <td v-for="{ key } in PLAN_GROUPS" :key="key" class="num">{{ day.groups[key].blocks }}</td>
              <td class="num">{{ day.planned_share === null ? "—" : `${day.planned_share}%` }}</td>
              <td class="num actions">{{ day.change_operations }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>
  </div>
</template>
