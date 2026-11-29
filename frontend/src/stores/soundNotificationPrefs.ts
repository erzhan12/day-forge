import { ref, type Ref } from "vue"
import {
  readSoundNotificationsEnabled,
  writeSoundNotificationsEnabled,
} from "../utils/soundNotificationStorage"
import { unlockAudioContext } from "../utils/audioContext"

const enabled = ref(readSoundNotificationsEnabled())
let storageListener = false

function attachStorageListener(): void {
  if (storageListener || typeof window === "undefined") return
  storageListener = true
  window.addEventListener("storage", (ev) => {
    if (ev.key !== "day-forge:sound-notifications:enabled") return
    enabled.value = readSoundNotificationsEnabled()
  })
}

/** Test-only: re-read storage into the shared ref. */
export function resetSoundNotificationPrefsForTests(): void {
  enabled.value = readSoundNotificationsEnabled()
}

export function useSoundNotificationPrefs(): {
  enabled: Ref<boolean>
  setEnabled: (v: boolean) => void
} {
  attachStorageListener()
  enabled.value = readSoundNotificationsEnabled()

  function setEnabled(v: boolean): void {
    writeSoundNotificationsEnabled(v)
    enabled.value = v
    if (v) unlockAudioContext()
  }

  return { enabled, setEnabled }
}