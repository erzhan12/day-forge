<script setup lang="ts">
// Switch between a modal sheet (Dark 4a phone) and the content in place
// (everything else), so a component keeps one copy of its markup (feature
// 0113). In place, the slot renders exactly as if this wrapper were absent.
import { computed, ref } from "vue"
import BottomSheetFrame from "./BottomSheetFrame.vue"
import { mobileCssTransitionsEnabled, useMobileLeaveNotify } from "../composables/useMobileLeaveNotify"

const props = withDefaults(
  defineProps<{
    title: string
    /** Render the slot in place instead of in a sheet. */
    inline?: boolean
    fallbackFocus?: () => HTMLElement | null
    /** `text` uses `--duration-sheet`; forms use `--duration-drawer` (0118). */
    motion?: "drawer" | "text"
    /** Tests: force CSS leave (production path) under Vitest. */
    cssTransitions?: boolean
  }>(),
  { motion: "drawer" },
)
const emit = defineEmits<{ close: [] }>()

const visible = ref(true)
const enableSheetTransitionCss = computed(() => mobileCssTransitionsEnabled(props.cssTransitions))
const leaveDurationMs = computed(() => (props.motion === "text" ? 400 : 500))
const transitionDuration = computed(() =>
  enableSheetTransitionCss.value
    ? { enter: leaveDurationMs.value, leave: leaveDurationMs.value }
    : 0,
)

const { requestClose, afterLeave } = useMobileLeaveNotify(
  visible,
  () => enableSheetTransitionCss.value,
  () => leaveDurationMs.value,
  () => emit("close"),
)

defineExpose({ requestClose })
</script>

<template>
  <slot v-if="inline" />
  <Teleport v-else to="body">
    <Transition
      name="mobile-sheet"
      appear
      :css="enableSheetTransitionCss"
      :duration="transitionDuration"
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