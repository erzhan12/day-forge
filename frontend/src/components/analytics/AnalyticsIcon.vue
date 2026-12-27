<script setup lang="ts">
const PATHS = {
  left: "M10 3.5 5.5 8l4.5 4.5",
  right: "M6 3.5 10.5 8 6 12.5",
  down: "M3.5 6 8 10.5 12.5 6",
  info: "M14 8A6 6 0 1 1 2 8a6 6 0 0 1 12 0ZM8 7.2v3.6M8 5.2v.1",
  alert: "M8 2.5 14 13H2zM8 6.5v3M8 11.2v.1",
  retry: "M13 8a5 5 0 1 1-1.6-3.7M13.2 2.8v2.6h-2.6",
}

defineProps<{ name: keyof typeof PATHS }>()
</script>

<template>
  <svg class="i" viewBox="0 0 16 16" aria-hidden="true"><path :d="PATHS[name]" /></svg>
</template>
