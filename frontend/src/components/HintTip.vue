<script setup lang="ts">
// The short label of an icon-only control (feature 0130). It repeats the
// control's accessible name, so assistive technology does not read it. The
// task rail and the block cards clip overflow, so it is teleported to <body>.
import { onBeforeUnmount, ref, watch } from "vue"

const props = withDefaults(defineProps<{
  anchor: HTMLElement | null
  text: string
  /** The edge of the anchor the label is aligned with. */
  align?: "start" | "end"
  /** Selector of controls inside the anchor that have a label of their own. */
  skip?: string
}>(), { align: "end", skip: undefined })

const HOVER_DELAY_MS = 300
const open = ref(false)
const style = ref<Record<string, string>>({})
let timer: ReturnType<typeof setTimeout> | undefined
let overSkipped = false

function place(): void {
  const rect = props.anchor?.getBoundingClientRect()
  if (!rect) return
  const above = rect.top >= 40
  style.value = {
    ...(props.align === "start"
      ? { left: `${Math.max(8, Math.round(rect.left))}px` }
      : { right: `${Math.round(document.documentElement.clientWidth - rect.right)}px` }),
    ...(above
      ? { bottom: `${Math.round(window.innerHeight - rect.top + 6)}px` }
      : { top: `${Math.round(rect.bottom + 6)}px` }),
  }
}

function show(delay: number): void {
  clearTimeout(timer)
  timer = setTimeout(() => {
    place()
    open.value = true
  }, delay)
}

function hide(): void {
  clearTimeout(timer)
  open.value = false
}

function skipped(event: Event): boolean {
  return props.skip !== undefined && (event.target as Element).closest(props.skip) !== null
}

const listeners: [string, (event: Event) => void][] = [
  // "mouseover" comes first when the pointer enters the anchor on a skipped control.
  ["mouseover", (event) => {
    overSkipped = skipped(event)
    if (overSkipped) hide()
  }],
  ["mouseenter", () => { if (!overSkipped) show(HOVER_DELAY_MS) }],
  ["mouseleave", () => {
    overSkipped = false
    hide()
  }],
  // Leaving the anchor together with the control ends with "mouseleave".
  ["mouseout", (event) => { if (skipped(event)) show(HOVER_DELAY_MS) }],
  ["focus", (event) => {
    if (!skipped(event) && (event.target as Element).matches(":focus-visible")) show(0)
  }],
  ["blur", hide],
]

watch(() => props.anchor, (next, previous) => {
  for (const [name, listener] of listeners) {
    // Focus does not bubble, and the anchor may only contain the control.
    const capture = name === "focus" || name === "blur"
    previous?.removeEventListener(name, listener, capture)
    next?.addEventListener(name, listener, capture)
  }
}, { immediate: true })

// A scrolled panel would leave the fixed label behind.
watch(open, (value) => {
  if (value) window.addEventListener("scroll", hide, { capture: true, once: true })
  else window.removeEventListener("scroll", hide, { capture: true })
})

onBeforeUnmount(() => {
  hide()
  window.removeEventListener("scroll", hide, { capture: true })
})
</script>

<template>
  <Teleport to="body">
    <Transition name="hint-tip">
      <span v-if="open" class="hint-tip" aria-hidden="true" data-testid="hint-tip" :style="style">{{ text }}</span>
    </Transition>
  </Teleport>
</template>

<style scoped>
.hint-tip {
  position: fixed;
  z-index: 61;
  padding: 4px 8px;
  border: 1px solid transparent;
  border-radius: 6px;
  background: var(--text-primary);
  color: var(--bg-panel);
  font-family: var(--font-family-body);
  font-size: 13px;
  font-weight: 500;
  line-height: 18px;
  white-space: nowrap;
  pointer-events: none;
}

.hint-tip-enter-active,
.hint-tip-leave-active {
  transition: opacity 125ms cubic-bezier(0.23, 1, 0.32, 1);
}

.hint-tip-enter-from,
.hint-tip-leave-to {
  opacity: 0;
}

@media (prefers-reduced-motion: reduce) {
  .hint-tip-enter-active,
  .hint-tip-leave-active {
    transition: none;
  }
}
</style>
