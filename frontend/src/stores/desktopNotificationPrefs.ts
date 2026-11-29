import { computed, ref, type ComputedRef, type Ref } from "vue"
import {
  readDesktopNotificationsEnabled,
  writeDesktopNotificationsEnabled,
} from "../utils/desktopNotificationStorage"

const enabled = ref(false)
const permissionDenied = ref(false)
let storageListener = false
let requestSeq = 0
/** Test-only: re-run mount validation against the current Notification mock. */
export function resetDesktopNotificationPrefsForTests(): void {
  mountInit()
}

function mountInit(): void {
  if (typeof Notification === "undefined") {
    if (readDesktopNotificationsEnabled()) writeDesktopNotificationsEnabled(false)
    enabled.value = false
    return
  }
  if (readDesktopNotificationsEnabled() && Notification.permission === "granted") {
    enabled.value = true
    permissionDenied.value = false
    return
  }
  if (readDesktopNotificationsEnabled()) {
    writeDesktopNotificationsEnabled(false)
  }
  enabled.value = false
  permissionDenied.value = false
}

function attachStorageListener(): void {
  if (storageListener || typeof window === "undefined") return
  storageListener = true
  window.addEventListener("storage", (ev) => {
    if (ev.key !== "day-forge:desktop-notifications:enabled") return
    if (typeof Notification === "undefined") {
      enabled.value = false
      return
    }
    enabled.value =
      readDesktopNotificationsEnabled() && Notification.permission === "granted"
  })
}

export function useDesktopNotificationPrefs(): {
  enabled: Ref<boolean>
  setEnabled: (v: boolean) => Promise<void>
  permissionDenied: Ref<boolean>
  notSupported: ComputedRef<boolean>
} {
  const notSupported = computed(() => typeof Notification === "undefined")
  attachStorageListener()
  mountInit()

  async function setEnabled(v: boolean): Promise<void> {
    if (v === false) {
      ++requestSeq
      writeDesktopNotificationsEnabled(false)
      enabled.value = false
      permissionDenied.value = false
      return
    }

    const token = ++requestSeq

    if (typeof Notification === "undefined") {
      enabled.value = false
      permissionDenied.value = false
      return
    }

    let result: NotificationPermission
    try {
      result = await Notification.requestPermission()
    } catch {
      result = "denied"
    }

    if (token !== requestSeq) return

    if (result === "granted") {
      writeDesktopNotificationsEnabled(true)
      enabled.value = true
      permissionDenied.value = false
    } else {
      enabled.value = false
      permissionDenied.value = true
    }
  }

  return { enabled, setEnabled, permissionDenied, notSupported }
}