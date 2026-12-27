<script setup lang="ts">
import { computed, ref, useId } from "vue"
import type { UserCategory } from "../../types"
import { effectiveCategory } from "../../utils/categories"
import {
  blockTime, changeText, groupLabel, leadText, momentLabel, plural, sameActionTitles, sourceLabel,
  type PlanningBlock, type PlanningRules,
} from "../../utils/planningReport"
import AnalyticsIcon from "./AnalyticsIcon.vue"
import GroupSwatch from "./GroupSwatch.vue"

const props = defineProps<{
  blocks: PlanningBlock[]
  date: string
  rules: PlanningRules
  categories: UserCategory[]
}>()

const id = useId()
const expanded = ref(new Set<number>())
const deleted = computed(() => props.blocks.filter((block) => block.deleted).length)

function toggle(index: number) {
  if (!expanded.value.delete(index)) expanded.value.add(index)
}
function status(block: PlanningBlock): string {
  return block.deleted ? "Deleted" : block.is_completed ? "Done" : "Not done"
}
function firstTime(block: PlanningBlock): string {
  return block.planned_start === null ? "Not recorded" : `${block.planned_start}–${block.planned_end}`
}
function sameAction(block: PlanningBlock, change: PlanningBlock["changes"][number]): string {
  const titles = sameActionTitles(props.blocks, block, change)
  return titles.length ? `same action as for ${titles.map((title) => `“${title}”`).join(", ")}` : ""
}
</script>

<template>
  <section class="card s12 blocks-card" aria-label="Blocks">
    <div class="card-head">
      <h2>Blocks</h2>
      <span v-if="blocks.length" class="meta">
        {{ plural(blocks.length, "block") }} in the report{{ deleted ? `, ${deleted} deleted` : "" }} · select a block for details
      </span>
    </div>
    <p v-if="!blocks.length" class="empty">No blocks on this day.</p>
    <template v-else>
      <div class="blocks-head" aria-hidden="true">
        <span>Time</span><span>Block</span><span>Group</span><span class="h-chg">Changes</span><span>Status</span><span />
      </div>
      <ul class="blocks">
        <li v-for="(block, index) in blocks" :key="index" class="blk" :class="{ 'is-deleted': block.deleted }">
          <button
            type="button"
            class="blk-btn"
            :aria-expanded="expanded.has(index)"
            :aria-controls="`${id}-${index}`"
            @click="toggle(index)"
          >
            <span class="blk-time">{{ blockTime(block) }}</span>
            <span class="blk-title">{{ block.title }}</span>
            <span class="chip"><GroupSwatch :group="block.group" />{{ groupLabel(block.group) }}</span>
            <span class="blk-chg">{{ block.changes.map(changeText).join("; ") || "—" }}</span>
            <span class="blk-status" :class="{ done: status(block) === 'Done' }">{{ status(block) }}</span>
            <span class="blk-chev"><AnalyticsIcon name="down" /></span>
            <span class="blk-meta-m">
              <span class="chip"><GroupSwatch :group="block.group" />{{ groupLabel(block.group) }}</span>
              <span class="blk-status" :class="{ done: status(block) === 'Done' }">{{ status(block) }}</span>
              <span v-if="block.changes.length" class="blk-chg">{{ block.changes.map(changeText).join("; ") }}</span>
            </span>
          </button>
          <div :id="`${id}-${index}`" class="blk-detail" :class="{ open: expanded.has(index) }" :inert="!expanded.has(index) || undefined">
            <div>
              <dl>
                <dt>Category</dt>
                <dd>{{ effectiveCategory(block.category, categories)?.label ?? block.category }}</dd>
                <dt>Group</dt>
                <dd>
                  <span class="chip"><GroupSwatch :group="block.group" />{{ groupLabel(block.group) }}</span>
                  <span v-if="block.group === 'ahead' && block.changes.length" class="muted"> · stays Planned ahead after changes</span>
                </dd>
                <dt>Source</dt>
                <dd>{{ sourceLabel(block.source) }}</dd>
                <dt>Created</dt>
                <dd v-if="block.created_at">
                  {{ momentLabel(block.created_at) }} <span class="muted">· {{ leadText(block, rules) }}</span>
                </dd>
                <dd v-else>Not recorded</dd>
                <dt>First planned time</dt>
                <dd>
                  {{ firstTime(block) }}
                  <span v-if="block.planned_start !== null && firstTime(block) !== blockTime(block)" class="muted">
                    · {{ block.deleted ? "last" : "now" }} {{ blockTime(block) }}
                  </span>
                </dd>
                <dt>Changes</dt>
                <dd v-if="!block.changes.length">None</dd>
                <dd v-else>
                  <ol>
                    <li v-for="change in block.changes" :key="change.operation">
                      {{ momentLabel(change.at, date) }} · {{ changeText(change) }}
                      <span v-if="sameAction(block, change)" class="muted">({{ sameAction(block, change) }})</span>
                    </li>
                  </ol>
                </dd>
                <dt>Status</dt>
                <dd>{{ status(block) }}</dd>
              </dl>
            </div>
          </div>
        </li>
      </ul>
    </template>
  </section>
</template>
