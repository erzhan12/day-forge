<script setup lang="ts">
import { computed } from "vue"
import type { UserCategory } from "../../types"
import { formatLongMonthDate } from "../../utils/date"
import {
  countedBlocks, hasPartialHistory, isBeforeHistory, momentLabel, planActions, plural, totalBlocks,
  type PlanningReport,
} from "../../utils/planningReport"
import DoneByGroupCard from "./DoneByGroupCard.vue"
import PlannedShareCard, { type ShareNote } from "./PlannedShareCard.vue"
import PlanningBlocksCard from "./PlanningBlocksCard.vue"

const props = defineProps<{ report: PlanningReport; today: string; categories: UserCategory[] }>()

// With fewer counted blocks one block moves the share by a third or more.
const FEW_BLOCKS = 4

const day = computed(() => props.report.days[0])
const blocks = computed(() => props.report.blocks ?? [])
const total = computed(() => totalBlocks(day.value))
const actions = computed(() => planActions(blocks.value))

const empty = computed(() => {
  if (!total.value) return { title: "No blocks", text: "Nothing was planned or added on this day, so there is no share." }
  const { ai_draft: draft, unknown } = day.value.groups
  if (!draft.blocks) return { title: "No share", text: `None of the ${plural(total.value, "block")} on this day has recorded planning history.` }
  if (!unknown.blocks) return { title: "No share", text: `All ${plural(total.value, "block")} on this day came from an AI draft. AI drafts are not counted.` }
  return { title: "No share", text: "Only AI drafts and blocks without recorded history. Neither is counted." }
})

const notes = computed<ShareNote[]>(() => {
  const list: ShareNote[] = []
  const { date } = day.value
  const start = props.report.history_start
  const unknown = day.value.groups.unknown.blocks
  if (start === null) {
    if (total.value) list.push({ tone: "info", text: "Planning history has not started yet. It begins with the next change to a block." })
  } else if (isBeforeHistory(date, start) || (date === start && !day.value.history_complete)) {
    const partial = date === start ? " History of that first day is partial." : ""
    list.push({ tone: "info", text: `Planning history starts on ${formatLongMonthDate(start)}. Blocks created before that are marked Not recorded and are not counted in the share.${partial}` })
  } else if (hasPartialHistory(day.value, start)) {
    list.push({
      tone: "warn",
      text: unknown
        ? `Partial history: ${plural(unknown, "block")} on this day ${unknown === 1 ? "has" : "have"} no recorded history and ${unknown === 1 ? "is" : "are"} not counted.`
        : "Partial history: some changes on this day were not recorded.",
    })
  }
  const counted = countedBlocks(day.value)
  if (counted && counted < FEW_BLOCKS) {
    list.push({ tone: "plain", text: `Based on ${plural(counted, "block")}. With so few blocks the share moves in large steps.` })
  }
  if (date === props.today && total.value) {
    list.push({ tone: "plain", text: "Today is still in progress. Blocks added later today can change the share." })
  }
  return list
})
</script>

<template>
  <PlannedShareCard
    kicker="Planning"
    :totals="day"
    :rules="report.settings"
    :notes="notes"
    :empty-title="empty.title"
    :empty-text="empty.text"
    :blocks="blocks"
  />
  <section class="card s6 plan-changes" aria-label="Plan changes">
    <div class="card-head">
      <h2>Plan changes</h2>
      <span class="meta">One action can change several blocks</span>
    </div>
    <p v-if="!actions.length" class="empty">No changes to the plan.</p>
    <template v-else>
      <p class="chg-total"><b>{{ actions.length }}</b><span class="muted">{{ actions.length === 1 ? "action" : "actions" }}</span></p>
      <ol class="chg-list">
        <li v-for="action in actions" :key="action.operation">
          <span class="t">{{ momentLabel(action.at, day.date) }}</span><span>{{ action.text }}</span>
        </li>
      </ol>
    </template>
  </section>
  <DoneByGroupCard :totals="day" show-deleted empty-text="No blocks on this day." />
  <PlanningBlocksCard :blocks="blocks" :date="day.date" :rules="report.settings" :categories="categories" />
</template>
