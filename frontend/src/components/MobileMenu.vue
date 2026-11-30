<script setup lang="ts">
// Gear menu of the Dark 4a mobile header (feature 0113, SPEC 11.2). A modal
// panel under the header: Settings, View analytics, Calendars, Log out.
import { nextTick, ref, watch } from "vue"
import { Link } from "@inertiajs/vue3"
import { useMobileDialog } from "../composables/useMobileDialog"
import { useBodyScrollLock } from "../composables/useBodyScrollLock"

const props = defineProps<{
  date: string
  showAnalytics: boolean
  showCalendars: boolean
}>()

const emit = defineEmits<{ close: []; calendars: []; logout: [] }>()

const visible = ref(true)
const enableMenuTransitionCss =
  import.meta.env.VITEST !== true && import.meta.env.VITEST !== "true"
const pending = ref<"calendars" | "logout" | null>(null)
let closeNotified = false
const panel = ref<HTMLElement | null>(null)
useBodyScrollLock()
useMobileDialog(panel, { onClose: () => requestClose() })

function requestClose(): void {
  if (!visible.value) return
  visible.value = false
}

function notifyClose(): void {
  if (closeNotified) return
  closeNotified = true
  if (pending.value === "calendars") emit("calendars")
  else if (pending.value === "logout") emit("logout")
  else emit("close")
  pending.value = null
}

function afterLeave(): void {
  notifyClose()
}

watch(visible, (open) => {
  if (open) closeNotified = false
  else if (!enableMenuTransitionCss) void nextTick(() => notifyClose())
})

function onMenuLeave(_el: Element, done: () => void): void {
  if (!enableMenuTransitionCss) done()
}

function openCalendars(): void {
  pending.value = "calendars"
  requestClose()
}

function logout(): void {
  pending.value = "logout"
  requestClose()
}
</script>

<template>
  <Transition
    name="mobile-gear-menu"
    appear
    :css="enableMenuTransitionCss"
    @leave="onMenuLeave"
    @after-leave="afterLeave"
  >
    <div v-if="visible" class="mobile-menu-backdrop" data-testid="mobile-menu-backdrop" @click.self="requestClose">
      <div
        ref="panel"
        class="mobile-menu"
        role="dialog"
        aria-modal="true"
        aria-label="Menu"
        data-testid="mobile-menu"
      >
        <Link href="/settings/" class="menu-item" data-testid="mobile-menu-settings">Settings</Link>
        <Link
          v-if="props.showAnalytics"
          :href="`/analytics/${props.date}/`"
          class="menu-item"
          data-testid="mobile-menu-analytics"
        >View analytics</Link>
        <button
          v-if="props.showCalendars"
          type="button"
          class="menu-item"
          data-testid="mobile-menu-calendars"
          @click="openCalendars"
        >Calendars</button>
        <div class="menu-footer">
          <button
            type="button"
            class="df-btn df-btn--secondary menu-logout df-mobile-pressable"
            data-testid="mobile-menu-logout"
            @click="logout"
          >Log out</button>
        </div>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
html[data-theme="dark_4a"] .mobile-menu-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(0, 0, 0, 0.45);
}

html[data-theme="dark_4a"] .mobile-menu {
  position: absolute;
  top: calc(var(--safe-top) + 56px);
  right: 8px;
  width: min(260px, calc(100vw - 16px));
  padding: 4px 0;
  background: #1f2023;
  border: 1px solid #6a6e75;
  border-radius: 12px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5);
  transform-origin: top right;
}

html[data-theme="dark_4a"] .menu-item {
  display: flex;
  align-items: center;
  width: 100%;
  min-height: 44px;
  padding: 0 16px;
  border: 0;
  background: transparent;
  color: #e5e7eb;
  font: inherit;
  font-size: 16px;
  text-align: left;
  text-decoration: none;
}

html[data-theme="dark_4a"] .menu-item:focus-visible {
  outline: 2px solid #fd7562;
  outline-offset: -2px;
}

html[data-theme="dark_4a"] .menu-footer {
  margin-top: 4px;
  padding: 8px 12px 8px;
  border-top: 1px solid #34363b;
}

html[data-theme="dark_4a"] .menu-logout {
  width: 100%;
  min-height: 44px;
}

@media (max-width: 640px) {
  html[data-theme="dark_4a"] .mobile-gear-menu-enter-active .mobile-menu {
    transition:
      opacity var(--duration-popover) var(--ease-out),
      transform var(--duration-popover) var(--ease-out);
  }

  html[data-theme="dark_4a"] .mobile-gear-menu-leave-active .mobile-menu {
    transition:
      opacity var(--duration-press) var(--ease-out),
      transform var(--duration-press) var(--ease-out);
  }

  html[data-theme="dark_4a"] .mobile-gear-menu-enter-from .mobile-menu,
  html[data-theme="dark_4a"] .mobile-gear-menu-leave-to .mobile-menu {
    opacity: 0;
    transform: scale(0.95);
  }
}

@media (max-width: 640px) and (prefers-reduced-motion: reduce) {
  html[data-theme="dark_4a"] .mobile-gear-menu-enter-active .mobile-menu,
  html[data-theme="dark_4a"] .mobile-gear-menu-leave-active .mobile-menu {
    transition: opacity var(--duration-fast) var(--ease-out);
    transform: none;
  }

  html[data-theme="dark_4a"] .mobile-gear-menu-enter-from .mobile-menu,
  html[data-theme="dark_4a"] .mobile-gear-menu-leave-to .mobile-menu {
    transform: none;
  }
}
</style>