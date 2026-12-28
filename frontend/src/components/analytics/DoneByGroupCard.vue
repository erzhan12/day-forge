<script setup lang="ts">
import { computed } from "vue"
import GroupSwatch from "./GroupSwatch.vue"
import { PLAN_GROUPS, totalBlocks, type PlanningTotals } from "../../utils/planningReport"

const props = defineProps<{ totals: PlanningTotals; showDeleted?: boolean; emptyText: string }>()

const rows = computed(() => PLAN_GROUPS
  .map((group) => ({ ...group, ...props.totals.groups[group.key] }))
  .filter((row) => row.counted || row.blocks))
</script>

<template>
  <section class="card s6 done-by-group" aria-label="Done by group">
    <div class="card-head">
      <h2>Done by group</h2>
      <span class="meta">Deleted blocks are not counted as done</span>
    </div>
    <p v-if="!totalBlocks(totals)" class="empty">{{ emptyText }}</p>
    <template v-else>
      <div class="tbl-scroll">
        <table class="tbl">
          <caption class="sr">Blocks and done blocks by planning group</caption>
          <thead>
            <tr>
              <th scope="col">Group</th>
              <th scope="col" class="num">Blocks</th>
              <th scope="col" class="num">Done</th>
              <td class="meter-cell" />
              <th v-if="showDeleted" scope="col" class="num">Deleted</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.key">
              <td>
                <span class="grp">
                  <GroupSwatch :group="row.key" />{{ row.label }}
                  <span v-if="!row.counted" class="muted">(not counted)</span>
                </span>
              </td>
              <td class="num">{{ row.blocks }}</td>
              <td class="num">{{ row.blocks ? `${row.completed} of ${row.blocks}` : "—" }}</td>
              <td class="meter-cell">
                <span class="meter" aria-hidden="true">
                  <span :style="{ width: `${row.blocks ? (100 * row.completed) / row.blocks : 0}%` }" />
                </span>
              </td>
              <td v-if="showDeleted" class="num">{{ row.deleted }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="totals.groups.afterwards.blocks" class="rule">
        Added afterwards blocks are usually entered after they happened, so a high Done count there
        is expected and is not a sign of follow-through.
      </p>
    </template>
  </section>
</template>
