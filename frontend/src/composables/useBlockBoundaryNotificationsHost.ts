import { provide, ref, watch, type InjectionKey } from "vue"
import { usePage } from "@inertiajs/vue3"
import type { TimeBlock } from "../types"
import { useNowMinutes } from "./useNowMinutes"
import { useSoundNotifications } from "./useSoundNotifications"
import { useDesktopNotifications } from "./useDesktopNotifications"
import { BOUNDARY_WAKE_CATCHUP_GRACE_MINUTES } from "./useBlockBoundaryDetector"
import { useBlockBoundaryAlarm } from "./useBlockBoundaryAlarm"

export interface BlockBoundaryNotificationsHost {
  publishTodaySchedule: (date: string, blocks: TimeBlock[], timeZone: string) => void
}

export const BlockBoundaryNotificationsHostKey: InjectionKey<BlockBoundaryNotificationsHost> =
  Symbol("blockBoundaryNotificationsHost")

function copiedBlocks(blocks: TimeBlock[]): TimeBlock[] {
  return blocks.map((block) => ({ ...block }))
}

export function useBlockBoundaryNotificationsHost(): BlockBoundaryNotificationsHost {
  const page = usePage()
  const todayBlocks = ref<TimeBlock[]>([])
  const publishedDate = ref("")
  const scheduleTimeZone = ref("UTC")
  const viewedToday = ref("")

  watch(
    () => (page?.props?.schedule_window as { time_zone?: string } | undefined)?.time_zone,
    (tz) => {
      if (typeof tz === "string" && tz.length > 0) scheduleTimeZone.value = tz
    },
    { immediate: true },
  )

  const { nowMinutes, nowDate, todayDate, tick } = useNowMinutes(
    viewedToday,
    scheduleTimeZone,
  )

  watch(
    todayDate,
    (d) => {
      if (d) viewedToday.value = d
      if (publishedDate.value && d && publishedDate.value !== d) {
        todayBlocks.value = []
        publishedDate.value = ""
      }
    },
    { immediate: true },
  )

  const getBlocks = () =>
    nowDate.value !== null && publishedDate.value === nowDate.value
      ? todayBlocks.value
      : []

  const sound = useSoundNotifications(nowMinutes, nowDate, getBlocks)
  const desktop = useDesktopNotifications(nowMinutes, nowDate, getBlocks)

  function wakeCatchUp(): void {
    tick()
    sound.resample(BOUNDARY_WAKE_CATCHUP_GRACE_MINUTES)
    desktop.resample(BOUNDARY_WAKE_CATCHUP_GRACE_MINUTES)
  }

  const alarm = useBlockBoundaryAlarm({
    timeZone: scheduleTimeZone,
    nowMinutes,
    nowDate,
    getBlocks,
    onAlarm: () => {
      tick()
      sound.resample(BOUNDARY_WAKE_CATCHUP_GRACE_MINUTES)
      desktop.resample(BOUNDARY_WAKE_CATCHUP_GRACE_MINUTES)
      alarm.reschedule()
    },
  })

  function onVisibility(): void {
    if (document.visibilityState === "visible") {
      wakeCatchUp()
      alarm.reschedule()
    }
  }

  function onFocus(): void {
    wakeCatchUp()
    alarm.reschedule()
  }

  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", onVisibility)
  }
  if (typeof window !== "undefined") {
    window.addEventListener("focus", onFocus)
  }

  watch(
    () => [page?.component, page?.props?.auth_user_id] as const,
    ([component, userId]) => {
      if (component === "Login" || userId === null) {
        todayBlocks.value = []
        publishedDate.value = ""
        viewedToday.value = ""
      }
    },
    { flush: "sync" },
  )

  function publishTodaySchedule(
    date: string,
    blocks: TimeBlock[],
    timeZone: string,
  ): void {
    scheduleTimeZone.value = timeZone
    publishedDate.value = date
    todayBlocks.value = copiedBlocks(blocks)
    viewedToday.value = date
    alarm.reschedule()
  }

  return { publishTodaySchedule }
}

export function provideBlockBoundaryNotificationsHost(): BlockBoundaryNotificationsHost {
  const host = useBlockBoundaryNotificationsHost()
  provide(BlockBoundaryNotificationsHostKey, host)
  return host
}