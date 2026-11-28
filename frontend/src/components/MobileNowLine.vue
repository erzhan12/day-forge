<script setup lang="ts">
// Now line of the Dark 4a phone list (feature 0114, SPEC 11.4 mode C): a 20 px
// row with a 2 px coral line across the list and a clock capsule on its left.
// It only exists when no block and no free row holds now.
defineProps<{ time: string }>()
</script>

<template>
  <div class="mobile-now-line" role="separator" :aria-label="`Now, ${time}`" data-testid="mobile-now-line">
    <span class="now-capsule" data-testid="mobile-now-capsule">{{ time }}</span>
  </div>
</template>

<style scoped>
@media (max-width: 640px) {
  html[data-theme="dark_4a"] .mobile-now-line {
    position: relative;
    display: flex;
    align-items: center;
    height: 20px;
  }

  html[data-theme="dark_4a"] .mobile-now-line::before {
    position: absolute;
    top: 9px;
    right: 0;
    left: 0;
    height: 2px;
    background: #fd7562;
    content: "";
  }

  /* 12 px is the one text exception to the 13 px floor (SPEC 11.9 item 12). */
  html[data-theme="dark_4a"] .now-capsule {
    position: relative;
    box-sizing: border-box;
    height: 20px;
    padding: 0 8px;
    border-radius: 999px;
    background: #fd7562;
    color: #17181a;
    font-size: 12px;
    font-weight: 600;
    line-height: 20px;
    font-variant-numeric: tabular-nums;
  }
}
</style>
