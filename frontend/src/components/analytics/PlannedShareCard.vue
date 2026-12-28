<script setup lang="ts">
import { computed } from "vue"
import { Link } from "@inertiajs/vue3"
import GroupSwatch from "./GroupSwatch.vue"
import AnalyticsIcon from "./AnalyticsIcon.vue"
import {
  PLAN_GROUPS, countedBlocks, groupLabel, plural, ruleText, totalBlocks,
  type PlanningBlock, type PlanningRules, type PlanningTotals,
} from "../../utils/planningReport"

export interface ShareNote { tone: "plain" | "info" | "warn"; text: string }

const props = defineProps<{
  kicker: string
  totals: PlanningTotals
  rules: PlanningRules
  notes: ShareNote[]
  /** What to say instead of a share when no block counts. */
  emptyTitle: string
  emptyText: string
  comparison?: string
  /** One mark per block. Without them the groups are drawn as one bar. */
  blocks?: PlanningBlock[]
}>()

// More marks than this no longer read as single blocks.
const MAX_MARKS = 60

const counted = computed(() => countedBlocks(props.totals))
const total = computed(() => totalBlocks(props.totals))
const present = computed(() => PLAN_GROUPS.filter(({ key }) => props.totals.groups[key].blocks))
const excluded = computed(() => present.value.filter((group) => !group.counted))
const marks = computed(() => props.blocks && props.blocks.length <= MAX_MARKS ? props.blocks : null)
const marksLabel = computed(() => (marks.value ?? [])
  .map((block) => `${groupLabel(block.group)}${block.deleted ? " (deleted)" : ""}`).join(", "))
const barLabel = computed(() => present.value
  .map(({ key, label }) => `${label} ${props.totals.groups[key].blocks}`).join(", "))
</script>

<template>
  <section class="card s12 share-card" aria-label="Planning">
    <div class="hero">
      <div>
        <h2 class="hero-kicker">{{ kicker }}</h2>
        <template v-if="totals.planned_share !== null">
          <div class="hero-num">
            <span class="hero-pct">{{ totals.planned_share }}%</span>
            <span class="hero-of">{{ totals.groups.ahead.blocks }} of {{ plural(counted, "counted block") }}</span>
          </div>
          <p class="hero-sub">of blocks were planned ahead</p>
        </template>
        <template v-else>
          <div class="hero-none">{{ emptyTitle }}</div>
          <p class="hero-sub">{{ emptyText }}</p>
        </template>
        <p v-if="comparison" class="hero-sub">{{ comparison }}</p>
        <div v-if="notes.length" class="notes-stack">
          <div v-for="note in notes" :key="note.text" class="note" :class="`note-${note.tone}`">
            <AnalyticsIcon :name="note.tone === 'warn' ? 'alert' : 'info'" />
            <span>{{ note.text }}</span>
          </div>
        </div>
        <p class="rule">
          {{ ruleText(rules) }} Moving a block later does not change its group.
          <Link class="link" href="/settings/#schedule">Change rule in Settings</Link>
        </p>
      </div>
      <div v-if="total" class="hero-right">
        <div v-if="marks" class="waffle" role="img" :aria-label="marksLabel">
          <GroupSwatch
            v-for="(block, index) in marks"
            :key="index"
            :group="block.group"
            :class="{ 'is-deleted': block.deleted }"
          />
        </div>
        <div v-else class="stack-bar" role="img" :aria-label="barLabel">
          <span
            v-for="{ key } in present"
            :key="key"
            :class="[`g-${key}`, `pat-${key}`]"
            :style="{ flex: totals.groups[key].blocks }"
          />
        </div>
        <ul class="legend">
          <li v-for="{ key, label } in PLAN_GROUPS.filter((group) => group.counted)" :key="key">
            <GroupSwatch :group="key" />{{ label }} <span class="n">{{ totals.groups[key].blocks }}</span>
          </li>
          <li v-if="excluded.length" class="ex">Not counted:</li>
          <li v-for="{ key, label } in excluded" :key="key" class="ex">
            <GroupSwatch :group="key" />{{ label }} <span class="n">{{ totals.groups[key].blocks }}</span>
          </li>
        </ul>
        <p v-if="marks?.some((block) => block.deleted)" class="rule">
          A crossed-out mark is a deleted block. Deleted blocks stay in their group.
        </p>
      </div>
    </div>
  </section>
</template>
