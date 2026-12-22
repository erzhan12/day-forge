<script setup lang="ts">
// Dark 4a phone list (feature 0113, SPEC 11.3): blocks (52 px) and free rows
// (48 px) in time order with 8 px gaps. No hour axis and no time scale. On
// today exactly one of three things marks "now" (feature 0114, SPEC 11.4): the
// current block's progress, the current free row, or a Now line between rows.
// Opening today scrolls that element into the upper third of the visible area;
// a `Now ↓` / `Now ↑` button brings it back after the user scrolls away.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import type { TimeBlock, UserCategory } from "../types"
import type { ScheduleWindowBounds } from "../utils/scheduleTime"
import { buildMobileRows, type MobileRow } from "../utils/mobileRows"
import { mobileBlockProgress, nowAccentColor, resolveMobileNow } from "../utils/mobileNow"
import MobileBlockRow from "./MobileBlockRow.vue"
import MobileGapRow from "./MobileGapRow.vue"
import MobileNowLine from "./MobileNowLine.vue"
import MobileNowButton from "./MobileNowButton.vue"
import { nowDirection, upperThirdDelta, type NowDirection } from "../utils/mobileNowScroll"
import { ScheduleUndoKey } from "../composables/scheduleContext"
import { inject, type Ref } from "vue"
import { useSchedule } from "../composables/useSchedule"
import { useMobileListDrag } from "../composables/useMobileListDrag"
import { prefersReducedMobileMotion } from "../utils/mobileGestureContext"

const props = defineProps<{
  date: string
  blocks: TimeBlock[]
  window: ScheduleWindowBounds
  disabled: boolean
  categories: UserCategory[]
  /** Minutes since midnight on today's date; null off-today. */
  nowMinutes?: number | null
  nowDate?: string | null
  snapshotBlocks?: () => TimeBlock[]
}>()

const emit = defineEmits<{ "add-here-4a": [payload: { start_time: string; end_time: string }] }>()

const rows = computed(() => buildMobileRows(props.blocks, props.window))

const now = computed(() => resolveMobileNow(rows.value, props.nowMinutes ?? null, props.nowDate ?? null, props.date))

const current = computed(() => {
  const mode = now.value
  const progress = mode?.mode === "block" && props.nowMinutes != null
    ? mobileBlockProgress(mode.block, props.nowMinutes)
    : null
  return mode?.mode === "block" && progress
    ? { id: mode.block.id, progress, color: nowAccentColor(mode.block, props.categories) }
    : null
})

type ListItem =
  | { type: "row"; row: MobileRow }
  | { type: "line"; time: string }

// The Now line takes its place in time order among the rows.
const items = computed<ListItem[]>(() => {
  const list: ListItem[] = rows.value.map((row) => ({ type: "row", row }))
  const mode = now.value
  if (mode?.mode !== "line") return list
  const at = mode.beforeKey === null ? list.length : list.findIndex((i) => i.type === "row" && i.row.key === mode.beforeKey)
  list.splice(at, 0, { type: "line", time: mode.time })
  return list
})

function isCurrent(item: ListItem): boolean {
  const mode = now.value
  if (item.type === "line") return mode?.mode === "line"
  if (item.row.kind === "block") return current.value?.id === item.row.block.id
  return mode?.mode === "gap" && mode.key === item.row.key
}

const listRef = ref<{ $el: HTMLElement } | HTMLElement | null>(null)

function listElement(): HTMLElement | null {
  const raw = listRef.value
  if (!raw) return null
  return ("$el" in raw ? raw.$el : raw) as HTMLElement
}
const direction = ref<NowDirection | null>(null)

function currentEl(): HTMLElement | null {
  return listElement()?.querySelector<HTMLElement>("[data-now-current]") ?? null
}

// The strip between the sticky header and the chat dock.
function visibleArea() {
  const header = document.querySelector('[data-testid="mobile-header"]')
  const dock = document.querySelector('[data-testid="command-bar"]')
  return {
    top: header?.getBoundingClientRect().bottom ?? 0,
    bottom: dock?.getBoundingClientRect().top ?? window.innerHeight,
  }
}

function measure(): void {
  const el = currentEl()
  direction.value = el ? nowDirection(el.getBoundingClientRect(), visibleArea()) : null
}

function scrollToNow(): void {
  const el = currentEl()
  if (!el) return
  const delta = upperThirdDelta(el.getBoundingClientRect(), visibleArea())
  if (delta === 0) return
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false
  window.scrollTo({ top: window.scrollY + delta, behavior: reduced ? "instant" : "smooth" })
}

// Once per opening of today (and per return to it), never on the minute tick.
let scrolledFor: string | null = null
const nowDay = computed(() => (now.value ? props.date : null))
watch(nowDay, (day) => {
  if (day === null) { scrolledFor = null; return }
  if (day === scrolledFor) return
  void nextTick(() => requestAnimationFrame(() => {
    if (nowDay.value !== day) return
    scrolledFor = day
    scrollToNow()
    measure()
  }))
}, { immediate: true })

let measuring = false
function onViewportChange(): void {
  if (measuring) return
  measuring = true
  requestAnimationFrame(() => { measuring = false; measure() })
}
watch([now, rows], () => { void nextTick(measure) }, { flush: "post" })
onMounted(() => {
  window.addEventListener("scroll", onViewportChange, { passive: true })
  window.addEventListener("resize", onViewportChange, { passive: true })
  measure()
})
onBeforeUnmount(() => {
  window.removeEventListener("scroll", onViewportChange)
  window.removeEventListener("resize", onViewportChange)
})

function gapRemaining(key: string): number | null {
  const mode = now.value
  return mode?.mode === "gap" && mode.key === key ? mode.remainingMinutes : null
}

const undo = inject(ScheduleUndoKey, undefined)
const { reorderBlocks } = useSchedule(() => props.date)
const listRootRef = computed<HTMLElement | null>(() => {
  const raw = listRef.value
  if (!raw) return null
  return ("$el" in raw ? raw.$el : raw) as HTMLElement
})
const mobileDrag = useMobileListDrag(
  listRootRef as Ref<HTMLElement | null>,
  () => props.blocks,
  () => props.window,
  () => props.disabled,
  prefersReducedMobileMotion,
  reorderBlocks,
  (action) => { undo?.pushUndo(action) },
  () => props.snapshotBlocks?.() ?? props.blocks.map((b) => ({ ...b })),
)
</script>

<template>
  <TransitionGroup
    :key="date"
    ref="listRef"
    tag="ul"
    name="mobile-list"
    class="timeline-mobile"
    data-testid="timeline-mobile"
  >
    <li
      v-for="item in items"
      :key="item.type === 'line' ? 'now-line' : item.row.key"
      :data-now-current="isCurrent(item) || undefined"
    >
      <MobileNowLine v-if="item.type === 'line'" :time="item.time" />
      <MobileBlockRow
        v-else-if="item.row.kind === 'block'"
        :block="item.row.block"
        :date="date"
        :categories="categories"
        :window="window"
        :now-minutes="nowMinutes ?? null"
        :now="current && current.id === item.row.block.id ? current : null"
        :dragging="mobileDrag.dragBlockId.value === item.row.block.id"
        :lift="mobileDrag.liftActive.value && mobileDrag.dragBlockId.value === item.row.block.id"
        :drag-offset-y="mobileDrag.dragBlockId.value === item.row.block.id ? mobileDrag.fingerOffsetY.value : 0"
        :shift-y="mobileDrag.neighborOffsetById.value[item.row.block.id] ?? 0"
        :on-handle-pointer-down="
          (e, row) => mobileDrag.onHandlePointerDown(e, (item.row as Extract<MobileRow, { kind: 'block' }>).block, row)
        "
      />
      <MobileGapRow
        v-else
        :start-time="item.row.start_time"
        :end-time="item.row.end_time"
        :duration-minutes="item.row.duration_minutes"
        :disabled="disabled"
        :now-remaining-minutes="gapRemaining(item.row.key)"
        @add-here-4a="emit('add-here-4a', $event)"
      />
    </li>
  </TransitionGroup>
  <Transition name="mobile-now-button">
    <MobileNowButton v-if="direction" :direction="direction" @click="scrollToNow" />
  </Transition>
</template>

<style scoped>
@media (max-width: 640px) {
  html[data-theme="dark_4a"] .timeline-mobile {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin: 0;
    /* Bottom: the last row scrolls clear of the 56px FAB and its 16px offset. */
    padding: 12px 16px calc(56px + 16px + 8px);
    list-style: none;
  }

  html[data-theme="dark_4a"] .mobile-list-enter-active {
    transition:
      opacity var(--duration-list) var(--ease-out),
      transform var(--duration-list) var(--ease-out);
  }

  html[data-theme="dark_4a"] .mobile-list-leave-active {
    transition:
      opacity var(--duration-press) var(--ease-out),
      transform var(--duration-press) var(--ease-out);
  }

  html[data-theme="dark_4a"] .mobile-list-enter-from {
    opacity: 0;
    transform: translateY(8px);
  }

  html[data-theme="dark_4a"] .mobile-list-leave-to {
    opacity: 0;
    transform: scale(var(--press-scale));
  }

}

@media (max-width: 640px) and (prefers-reduced-motion: reduce) {
  html[data-theme="dark_4a"] .mobile-list-enter-active,
  html[data-theme="dark_4a"] .mobile-list-leave-active {
    transition: opacity var(--duration-fast) var(--ease-out);
  }

  html[data-theme="dark_4a"] .mobile-list-enter-from,
  html[data-theme="dark_4a"] .mobile-list-leave-to {
    transform: none;
  }
}
</style>
