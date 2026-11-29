<script setup lang="ts">
import FrontendReleaseNotice from "./FrontendReleaseNotice.vue"
import { provideFocusIndicatorController } from "../composables/useFocusIndicatorController"
import { provideScheduleWriteCoordinator } from "../composables/scheduleWriteCoordinator"
import { provideBlockBoundaryNotificationsHost } from "../composables/useBlockBoundaryNotificationsHost"

provideScheduleWriteCoordinator()
provideFocusIndicatorController()
provideBlockBoundaryNotificationsHost()
</script>

<template><FrontendReleaseNotice /><slot /></template>
