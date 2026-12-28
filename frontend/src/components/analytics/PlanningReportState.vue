<script setup lang="ts">
import AnalyticsIcon from "./AnalyticsIcon.vue"

defineProps<{ status: "loading" | "error" }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <section v-if="status === 'error'" class="card s12 report-error" role="alert">
    <div class="err">
      <div>
        <AnalyticsIcon name="alert" />
        <p>The planning report could not be loaded. The rest of this page is still available.</p>
      </div>
      <button type="button" class="btn" @click="$emit('retry')"><AnalyticsIcon name="retry" /> Retry</button>
    </div>
  </section>
  <template v-else>
    <section class="card s12 report-loading" aria-busy="true">
      <h2 class="hero-kicker">Planning</h2>
      <span class="sr" role="status">Loading planning report…</span>
      <span class="skel" style="width: 180px; height: 56px" />
      <span class="skel" style="width: 60%; height: 18px; margin-top: 12px" />
      <span class="skel" style="width: 100%; height: 18px; margin-top: 12px" />
    </section>
    <section v-for="index in 2" :key="index" class="card s6" aria-hidden="true">
      <span class="skel" style="width: 40%; height: 18px" />
      <span class="skel" style="width: 100%; height: 80px; margin-top: 12px" />
    </section>
    <section class="card s12" aria-hidden="true">
      <span class="skel" style="width: 20%; height: 18px" />
      <span class="skel" style="width: 100%; height: 160px; margin-top: 12px" />
    </section>
  </template>
</template>
