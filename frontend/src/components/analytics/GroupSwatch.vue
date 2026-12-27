<script setup lang="ts">
import type { PlanGroup } from "../../utils/planningReport"

defineProps<{ group: PlanGroup }>()
</script>

<template>
  <span class="psw" :class="[`g-${group}`, `pat-${group}`]" aria-hidden="true" />
</template>
