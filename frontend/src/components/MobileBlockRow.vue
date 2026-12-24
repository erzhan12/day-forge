<script setup lang="ts">
// Block row of the Dark 4a phone list (feature 0113, SPEC 11.3): always
// 52 px, one line, category stripe, no end time. The block holding "now" gets
// the progress fill, 2 px bar and "Xm left" (feature 0114, SPEC 11.4 mode A).
// Progress uses `scaleX` in real time (feature 0118, SPEC 11.5).
import { computed, ref, watch, type StyleValue } from "vue"
import type { TimeBlock, UserCategory } from "../types"
import TimeBlockClassic from "./TimeBlock.vue"
import EditBlockSheet from "./EditBlockSheet.vue"
import { getCategoryColor } from "../utils/categoryColors"
import type { MobileBlockProgress } from "../utils/mobileNow"
import { formatRemainingMinutes, type ScheduleWindowBounds } from "../utils/scheduleTime"
import { useMobileLinearScaleX } from "../composables/useMobileLinearScaleX"

const props = defineProps<{
  block: TimeBlock
  date: string
  categories?: UserCategory[]
  window?: ScheduleWindowBounds
  nowMinutes?: number | null
  /** Set on the one block that holds "now" on today's list. */
  now?: { progress: MobileBlockProgress; color: string } | null
  dragging?: boolean
  lift?: boolean
  dragOffsetY?: number
  shiftY?: number
  onHandlePointerDown?: (event: PointerEvent, rowEl: HTMLElement) => void
}>()

const editing = ref(false)
const rowEl = ref<HTMLElement | null>(null)
const CONTROLS = ".check-hit, .delete-btn, .drag-handle, .task-sync, [data-testid=\"sheet-backdrop\"]"

const rowStyle = computed((): StyleValue | undefined => {
  const y = (props.dragging ? props.dragOffsetY ?? 0 : 0) + (props.shiftY ?? 0)
  if (y === 0 && !props.lift) return undefined
  return {
    transform: `translateY(${y}px)${props.lift ? " scale(1.03)" : ""}`,
    transition: props.dragging
      ? "none"
      : "transform 200ms var(--ease-in-out)",
    zIndex: props.dragging ? "3" : undefined,
    boxShadow: props.lift ? "0 8px 24px rgba(0, 0, 0, 0.35)" : undefined,
  }
})

function onRowClick(event: MouseEvent): void {
  const target = event.target
  if (target instanceof Element && target.closest(CONTROLS)) return
  editing.value = true
}

watch([() => props.block.id, () => props.date], () => { editing.value = false })

const nowBlock = computed(() => (props.now ? props.block : null))
const nowMinutesRef = computed(() => (props.now ? props.nowMinutes ?? null : null))
const fillEl = ref<HTMLElement | null>(null)
const barEl = ref<HTMLElement | null>(null)
const scaleTargets = computed(() => [fillEl.value, barEl.value])

useMobileLinearScaleX(nowBlock, nowMinutesRef, scaleTargets)

const fillTint = computed(() =>
  props.now ? `color-mix(in srgb, ${props.now.color} 18%, #232428)` : undefined,
)
</script>

<template>
  <div
    ref="rowEl"
    class="mobile-block-row"
    :class="{
      'mobile-block-row--now': now,
      'mobile-block-row--dragging': dragging,
      'mobile-block-row--lift': lift,
    }"
    :data-block-id="block.id"
    :style="[
      {
        '--category-color': getCategoryColor(block.category, undefined, props.categories),
        ...(now ? { '--now-color': now.color } : {}),
      },
      rowStyle,
    ]"
    data-testid="mobile-block-row"
    @click="onRowClick"
  >
    <span
      v-if="now"
      ref="fillEl"
      class="now-fill"
      data-testid="mobile-now-fill"
      :style="{ background: fillTint }"
      aria-hidden="true"
    />
    <TimeBlockClassic
      :block="props.block"
      :date="props.date"
      :categories="props.categories"
      tooltip
      mobile
      :on-mobile-handle-pointer-down="
        onHandlePointerDown
          ? (e: PointerEvent) => { if (rowEl && onHandlePointerDown) onHandlePointerDown(e, rowEl) }
          : undefined
      "
    >
      <template v-if="now" #after-title>
        <span class="now-left" data-testid="mobile-now-left">{{ formatRemainingMinutes(now.progress.remainingMinutes) }}</span>
      </template>
    </TimeBlockClassic>
    <span v-if="now" class="now-progress" data-testid="mobile-now-progress" aria-hidden="true">
      <i ref="barEl" :style="{ background: now.color }" />
    </span>
    <EditBlockSheet
      v-if="editing"
      :block="props.block"
      :date="props.date"
      :categories="props.categories"
      :window="props.window"
      @close="editing = false"
    />
  </div>
</template>

<style scoped>
@media (max-width: 640px) {
  html[data-theme="dark_4a"] .mobile-block-row {
    box-sizing: border-box;
    height: 52px;
    border-left: 3px solid var(--category-color);
    border-radius: 8px;
    overflow: hidden;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.time-block) {
    position: relative;
    z-index: 1;
    height: 52px;
    padding: 0 4px 0 32px;
    background: #232428;
    border: 1px solid #34363b;
    border-left: 0;
    border-radius: 0 8px 8px 0;
    box-shadow: none;
    opacity: 1;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.block-row) {
    gap: 6px;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.drag-handle) {
    left: 8px;
    width: 20px;
    color: #6b7280;
    font-size: 16px;
    cursor: grab;
    touch-action: none;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.check-hit) {
    position: relative;
    z-index: 1;
    display: inline-flex;
    flex-shrink: 0;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    margin: 0 -12px;
    cursor: pointer;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.df-checkbox) {
    width: 20px;
    height: 20px;
    background-size: 14px 14px;
    border: 1.5px solid #6a6e75;
    transition:
      border-color var(--duration-fast) ease,
      opacity var(--duration-fast) ease;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.df-checkbox:checked) {
    border-color: var(--checkbox-color, var(--accent));
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.title),
  html[data-theme="dark_4a"] .mobile-block-row :deep(.title-completed) {
    transition:
      color var(--duration-fast) ease,
      opacity var(--duration-fast) ease;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.time-badge),
  html[data-theme="dark_4a"] .mobile-block-row :deep(.duration) {
    display: inline-block;
    flex-shrink: 0;
    font-size: 13px;
    font-weight: 500;
    color: #9ca3af;
    font-variant-numeric: tabular-nums;
    transition:
      color var(--duration-fast) ease,
      opacity var(--duration-fast) ease;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.time-badge) {
    width: 38px;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.duration) {
    width: 36px;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.title),
  html[data-theme="dark_4a"] .mobile-block-row :deep(.title-input) {
    font-size: 16px;
    font-weight: 600;
    color: #e5e7eb;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.title-input) {
    box-sizing: border-box;
    height: 36px;
    background: #1f2023;
    border: 1px solid #6a6e75;
    border-radius: 8px;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.title-completed) {
    color: #9ca3af;
    text-decoration: line-through;
  }

  html[data-theme="dark_4a"] .mobile-block-row :deep(.delete-btn) {
    width: 44px;
    height: 44px;
    border-radius: 8px;
    font-size: 20px;
    color: #9ca3af;
  }

  html[data-theme="dark_4a"] .mobile-block-row--now {
    position: relative;
    background: #232428;
  }

  html[data-theme="dark_4a"] .mobile-block-row--now .now-fill {
    position: absolute;
    inset: 0 0 0 3px;
    z-index: 0;
    transform-origin: left center;
    pointer-events: none;
  }

  html[data-theme="dark_4a"] .mobile-block-row--now :deep(.time-block:not(.completed) .time-badge),
  html[data-theme="dark_4a"] .mobile-block-row--now :deep(.time-block:not(.completed) .duration) {
    color: #d1d5db;
  }

  html[data-theme="dark_4a"] .mobile-block-row--now .now-left {
    flex-shrink: 0;
    margin-right: 2px;
    font-size: 13px;
    font-weight: 600;
    color: #e5e7eb;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }

  html[data-theme="dark_4a"] .mobile-block-row--now .now-progress {
    position: absolute;
    right: 0;
    bottom: 0;
    left: 0;
    z-index: 2;
    height: 2px;
    background: #34363b;
    pointer-events: none;
  }

  html[data-theme="dark_4a"] .mobile-block-row--now .now-progress i {
    display: block;
    width: 100%;
    height: 100%;
    transform-origin: left center;
  }
}

@media (max-width: 640px) and (prefers-reduced-motion: reduce) {
  html[data-theme="dark_4a"] .mobile-block-row :deep(.df-checkbox),
  html[data-theme="dark_4a"] .mobile-block-row :deep(.title),
  html[data-theme="dark_4a"] .mobile-block-row :deep(.title-completed),
  html[data-theme="dark_4a"] .mobile-block-row :deep(.time-badge),
  html[data-theme="dark_4a"] .mobile-block-row :deep(.duration) {
    transition: none;
  }
}
</style>