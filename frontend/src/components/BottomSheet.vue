<script setup lang="ts">
// Switch between a modal sheet (Dark 4a phone) and the content in place
// (everything else), so a component keeps one copy of its markup (feature
// 0113). In place, the slot renders exactly as if this wrapper were absent.
import { nextTick, ref, watch } from "vue"
import BottomSheetFrame from "./BottomSheetFrame.vue"

withDefaults(
  defineProps<{
    title: string
    /** Render the slot in place instead of in a sheet. */
    inline?: boolean
    fallbackFocus?: () => HTMLElement | null
    /** `text` uses `--duration-sheet`; forms use `--duration-drawer` (0118). */
    motion?: "drawer" | "text"
  }>(),
  { motion: "drawer" },
)
const emit = defineEmits<{ close: [] }>()

const visible = ref(true)
const enableSheetTransitionCss =
  import.meta.env.VITEST !== true && import.meta.env.VITEST !== "true"
let closeNotified = false

function requestClose(): void {
  if (!visible.value) return
  visible.value = false
}

function notifyClose(): void {
  if (closeNotified) return
  closeNotified = true
  emit("close")
}

function afterLeave(): void {
  notifyClose()
}

function onSheetLeave(_el: Element, done: () => void): void {
  if (!enableSheetTransitionCss) done()
}

watch(visible, (open) => {
  if (open) closeNotified = false
  else if (!enableSheetTransitionCss) void nextTick(() => notifyClose())
})

defineExpose({ requestClose })
</script>

<template>
  <slot v-if="inline" />
  <Teleport v-else to="body">
    <Transition
      name="mobile-sheet"
      appear
      :css="enableSheetTransitionCss"
      @leave="onSheetLeave"
      @after-leave="afterLeave"
    >
      <BottomSheetFrame
        v-if="visible"
        :title="title"
        :fallback-focus="fallbackFocus"
        :motion="motion"
        @close="requestClose"
      >
        <slot />
      </BottomSheetFrame>
    </Transition>
  </Teleport>
</template>