<script setup lang="ts">
// `Now ↓` / `Now ↑` of the Dark 4a phone list (feature 0114, SPEC 11.4): shown
// over the chat dock, centred, when the current row has scrolled out of view.
// Visually 32 px; the button itself is 44 px tall so the tap target is 44 px.
import type { NowDirection } from "../utils/mobileNowScroll"

defineProps<{ direction: NowDirection }>()
const emit = defineEmits<{ click: [] }>()
</script>

<template>
  <button
    type="button"
    class="mobile-now-button"
    :aria-label="`Scroll to now, ${direction}`"
    data-testid="mobile-now-button"
    @click="emit('click')"
  >
    <span class="now-button-face">Now {{ direction === "below" ? "↓" : "↑" }}</span>
  </button>
</template>

<style scoped>
@media (max-width: 640px) {
  /* 16 px of face above the dock; the 6 px above and below it are tap area. */
  html[data-theme="dark_4a"] .mobile-now-button {
    position: fixed;
    bottom: calc(var(--chat-dock-height, calc(52px + var(--safe-bottom))) + 10px);
    left: 50%;
    z-index: 30;
    box-sizing: border-box;
    min-width: 44px;
    height: 44px;
    padding: 6px 0;
    border: 0;
    background: transparent;
    transform: translateX(-50%);
  }

  html[data-theme="dark_4a"] .now-button-face {
    display: flex;
    align-items: center;
    box-sizing: border-box;
    height: 32px;
    padding: 0 12px;
    border: 1px solid #6a6e75;
    border-radius: 16px;
    background: #1f2023;
    color: #e5e7eb;
    font-size: 13px;
    font-weight: 500;
    white-space: nowrap;
  }

  html[data-theme="dark_4a"] .mobile-now-button:focus-visible .now-button-face {
    outline: 2px solid #e5e7eb;
    outline-offset: 2px;
  }

  /* Hidden with the FAB while the chat field has focus or the keyboard is up. */
  html[data-theme="dark_4a"] .schedule-page:has(.command-input:focus) .mobile-now-button {
    display: none;
  }
}
</style>
