<script setup lang="ts">
import { computed } from "vue"
import { formatLongMonthDate } from "../../utils/date"
import {
  CHANGE_KINDS, addUp, countedBlocks, hasPartialHistory, isBeforeHistory, monthDay, plural, totalBlocks, weeksOf,
  type PlanningReport,
} from "../../utils/planningReport"
import DoneByGroupCard from "./DoneByGroupCard.vue"
import PlannedShareCard, { type ShareNote } from "./PlannedShareCard.vue"
import PlanningChart from "./PlanningChart.vue"

const props = defineProps<{
  report: PlanningReport
  /** Length of the period. Earlier days of the report are only compared with. */
  days: number
}>()
const emit = defineEmits<{ open: [date: string] }>()

const shown = computed(() => props.report.days.slice(-props.days))
const earlier = computed(() => props.report.days.slice(0, -props.days))
const totals = computed(() => addUp(shown.value))
const weeks = computed(() => props.days > 7
  ? weeksOf(shown.value).map((week) => ({ from: week[0].date, to: week[week.length - 1].date, ...addUp(week) }))
  : [])

const comparison = computed(() => {
  if (!earlier.value.length) return undefined
  const before = addUp(earlier.value)
  if (before.planned_share === null) return undefined
  return `Previous ${plural(earlier.value.length, "day")}: ${before.planned_share}% (${before.groups.ahead.blocks} of ${countedBlocks(before)})`
})

const notes = computed<ShareNote[]>(() => {
  const list: ShareNote[] = []
  const start = props.report.history_start
  const before = shown.value.filter((day) => isBeforeHistory(day.date, start)).length
  const partial = shown.value.filter((day) => hasPartialHistory(day, start))
  if (start === null) {
    if (totalBlocks(totals.value)) list.push({ tone: "info", text: "Planning history has not started yet. It begins with the next change to a block." })
  } else if (before) {
    list.push({
      tone: "info",
      text: `Planning history starts on ${formatLongMonthDate(start)}. ${plural(before, "day")} in this period ${before === 1 ? "is" : "are"} before that. Blocks created before the start are Not recorded and not counted.`,
    })
  }
  if (partial.length) {
    const when = partial.length <= 3 ? partial.map((day) => monthDay(day.date)).join(", ") : plural(partial.length, "day")
    list.push({ tone: "warn", text: `Partial history on ${when}: some blocks or changes there were not recorded.` })
  }
  const counted = countedBlocks(totals.value)
  if (counted && counted < 4) list.push({ tone: "plain", text: `Based on ${plural(counted, "block")}. With so few blocks the share moves in large steps.` })
  list.push({ tone: "plain", text: "Today is still in progress and is included." })
  return list
})
</script>

<template>
  <PlannedShareCard
    :kicker="`Planning · ${days} days`"
    :totals="totals"
    :rules="report.settings"
    :notes="notes"
    :empty-title="totalBlocks(totals) ? 'No share' : 'No blocks'"
    empty-text="No counted blocks in this period."
    :comparison="comparison"
  />
  <section class="card s12" aria-label="By day">
    <div class="card-head">
      <h2>By day</h2>
      <span class="meta">Bars: planned ahead share · strip: blocks by group</span>
    </div>
    <PlanningChart
      :key="days"
      :days="shown"
      :share="totals.planned_share"
      :history-start="report.history_start"
      :today="report.to"
      @open="emit('open', $event)"
    />
  </section>
  <section v-if="weeks.length" class="card s12" aria-label="By week">
    <div class="card-head">
      <h2>By week</h2>
      <span class="meta">Planned ahead share per 7 days</span>
    </div>
    <ul class="weeks">
      <li v-for="week in weeks" :key="week.from" class="week">
        <span>{{ week.from === week.to ? monthDay(week.from) : `${monthDay(week.from)} – ${monthDay(week.to)}` }}</span>
        <span class="meter" aria-hidden="true"><span :style="{ width: `${week.planned_share ?? 0}%` }" /></span>
        <span class="val">
          <span v-if="week.planned_share === null" class="muted">No share</span>
          <template v-else>{{ week.planned_share }}% <span class="muted">· {{ week.groups.ahead.blocks }} of {{ countedBlocks(week) }}</span></template>
        </span>
      </li>
    </ul>
  </section>
  <section class="card s6 plan-changes" aria-label="Plan changes">
    <div class="card-head">
      <h2>Plan changes</h2>
      <span class="meta">Actions · blocks affected</span>
    </div>
    <p class="chg-total"><b>{{ totals.change_operations }}</b><span class="muted">{{ totals.change_operations === 1 ? "action" : "actions" }}</span></p>
    <ul class="chg-rows">
      <li v-for="{ key, label } in CHANGE_KINDS" :key="key">
        <span>{{ label }}</span>
        <span class="cnt"><b>{{ totals.changes[key].operations }}</b> {{ totals.changes[key].operations === 1 ? "action" : "actions" }} · {{ plural(totals.changes[key].blocks, "block") }}</span>
      </li>
    </ul>
    <p class="rule">One action can change several blocks, so blocks can be more than actions.</p>
  </section>
  <DoneByGroupCard :totals="totals" empty-text="No blocks in this period." />
</template>
