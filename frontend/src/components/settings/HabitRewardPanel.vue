<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { useHabitReward } from "../../composables/useHabitReward"
import type { HabitRewardItem, HabitRewardLink, RewardResult } from "../../types/habitReward"
import { zonedDateTime } from "../../utils/date"
import { rewardParts } from "../../utils/habitReward"

const props = defineProps<{ timeZone?: string; habiticaUserId?: string | null }>()

const reward = useHabitReward()
const { state } = reward

const apiKey = ref("")
const taskId = ref("")
const habitId = ref("")
/** The pair waiting for its confirmation. A completion in habit-reward is final. */
const pending = ref<{ item: HabitRewardItem; habitId: number } | null>(null)

const PROBLEMS: Record<string, string> = {
  credentials: "habit-reward refused the API key. Nothing is sent until you save a new one.",
  unavailable: "habit-reward did not answer. The next check tries again.",
  no_time_zone: "Save your time zone in Schedule settings. Nothing is sent until then.",
  habitica_disconnected: "Habitica is not connected. Nothing is sent until you connect it.",
  habitica_credentials: "Habitica refused its credentials. Reconnect Habitica.",
  habitica_unavailable: "Habitica did not answer. The next check tries again.",
  configuration: "The server cannot read a stored credential. Save the API key again.",
}

const PAUSES: Record<string, string> = {
  missing: "Paused: the item is no longer in the connected Habitica account.",
  not_found: "Paused: habit-reward has no habit with this ID.",
  inactive: "Paused: the habit is not active in habit-reward.",
  rejected: "Paused: habit-reward refused a completion.",
}

const problem = computed(() => {
  const code = state.status?.problem
  return code ? PROBLEMS[code] ?? "The last check failed. The next one tries again." : null
})

const checkedAt = computed(() => {
  const raw = state.status?.last_checked_at
  if (!raw) return null
  const local = zonedDateTime(new Date(raw), props.timeZone ?? "UTC")
  return `${local.date} ${local.hhmm}`
})

const titles = computed(() => new Map(state.items?.map((item) => [item.id, item.title])))

const unpaired = computed(() => {
  const paired = new Set(state.status?.links.map((link) => link.task_id))
  return (state.items ?? []).filter((item) => !paired.has(item.id))
})
const groups = computed(() => [
  { label: "Dailies", items: unpaired.value.filter((item) => item.type === "daily") },
  { label: "Habits", items: unpaired.value.filter((item) => item.type === "habit") },
].filter((group) => group.items.length > 0))

const parsedHabitId = computed(() => {
  const text = habitId.value.trim()
  return /^[1-9]\d{0,9}$/.test(text) ? Number(text) : null
})

function linkTitle(link: HabitRewardLink): string {
  return titles.value.get(link.task_id) ?? (link.task_type === "daily" ? "Habitica Daily" : "Habitica Habit")
}

function rewardText(reward: RewardResult | null): string {
  if (!reward) return ""
  if (!reward.won) return ", no reward"
  const parts = rewardParts(reward)
  return `, won ${reward.name ? `“${reward.name}”` : "a reward"}${parts ? ` (${parts})` : ""}`
}

function lastResult(link: HabitRewardLink): string {
  const last = link.last
  if (!last) return "Nothing sent yet."
  if (last.state === "waiting") return `${last.date}: waiting to be sent.`
  if (last.state === "cancelled") {
    return last.problem === "expired" ? `${last.date}: not sent within 7 days.` : `${last.date}: mark removed, not sent.`
  }
  const name = last.habit_name ? ` as “${last.habit_name}”` : ""
  const streak = last.streak === null ? "" : `, streak ${last.streak}`
  return `${last.date}: done${name}${streak}${rewardText(last.reward)}.`
}

// Titles come from Habitica, so they are read once both services are connected.
watch(
  () => (state.status?.enabled && state.status.connected && props.habiticaUserId) || null,
  (ready) => {
    pending.value = null
    if (ready) void reward.fetchItems()
    else reward.clearItems()
  },
)

onMounted(() => reward.fetchStatus())

async function onConnect() {
  const result = await reward.connect(apiKey.value.trim())
  if (result.ok) apiKey.value = ""
}

function onReview() {
  const item = unpaired.value.find((candidate) => candidate.id === taskId.value)
  if (item && parsedHabitId.value !== null) pending.value = { item, habitId: parsedHabitId.value }
}

async function onConfirm() {
  if (!pending.value) return
  const result = await reward.addLink(pending.value.item.id, pending.value.habitId)
  pending.value = null
  if (!result.ok) return
  taskId.value = ""
  habitId.value = ""
}
</script>

<template>
  <section v-if="state.status?.enabled" class="settings-panel habit-reward-panel" data-testid="settings-integration-habit-reward">
    <h3 class="subsection-title">habit-reward</h3>
    <p class="reward-text">
      Marks a habit done in habit-reward when you complete its paired Habitica Habit or Daily,
      in Day Forge or in Habitica itself. Day Forge checks every 5 minutes.
    </p>

    <p v-if="state.error" role="alert" class="reward-error" data-testid="habit-reward-error">{{ state.error }}</p>
    <p v-if="state.status.connected && problem" class="reward-warning" data-testid="habit-reward-problem">{{ problem }}</p>

    <form v-if="!state.status.connected || state.status.paused" class="reward-form" @submit.prevent="onConnect">
      <label class="reward-field">
        <span>API key</span>
        <input
          v-model="apiKey"
          type="password"
          autocomplete="off"
          class="df-field"
          data-testid="habit-reward-key"
        />
      </label>
      <p class="reward-text">Create it in the habit-reward Telegram bot. It is stored encrypted.</p>
      <button
        type="submit"
        class="reward-action reward-primary df-btn df-btn--primary"
        data-testid="habit-reward-connect"
        :disabled="state.loading || !apiKey.trim()"
      >{{ state.status.connected ? "Save new key" : "Connect" }}</button>
    </form>

    <template v-if="state.status.connected">
      <p class="reward-status" data-testid="habit-reward-status">
        {{ checkedAt ? `Connected. Last check ${checkedAt}.` : "Connected. Not checked yet." }}
      </p>
      <p v-if="state.status.habitica_zone_differs" class="reward-warning" data-testid="habit-reward-habitica-zone">
        Habitica uses another time zone than Day Forge, so marks near midnight can count for the wrong day.
        Open Habitica on this device to update it.
      </p>
      <p v-if="state.status.reward_time_zone" class="reward-warning" data-testid="habit-reward-zone">
        habit-reward uses the time zone {{ state.status.reward_time_zone }}. Set the same zone there as in Day Forge.
      </p>

      <ul v-if="state.status.links.length" class="reward-links">
        <li v-for="link in state.status.links" :key="link.id" class="reward-link" data-testid="habit-reward-link">
          <div class="reward-link-text">
            <span class="reward-link-title">{{ linkTitle(link) }}</span>
            <span class="reward-text">habit ID {{ link.habit_id }}. {{ lastResult(link) }}</span>
            <span v-if="link.pause_reason" class="reward-pause">
              {{ PAUSES[link.pause_reason] ?? "Paused." }}
            </span>
          </div>
          <button
            v-if="link.pause_reason"
            type="button"
            class="reward-action df-btn df-btn--field"
            :aria-label="`Resume pair: ${linkTitle(link)}`"
            data-testid="habit-reward-resume"
            :disabled="state.loading"
            @click="reward.resumeLink(link.id)"
          >Resume</button>
          <button
            type="button"
            class="reward-action reward-danger"
            :aria-label="`Remove pair: ${linkTitle(link)}`"
            data-testid="habit-reward-remove"
            :disabled="state.loading"
            @click="reward.removeLink(link.id)"
          >Remove</button>
        </li>
      </ul>

      <p v-if="!habiticaUserId" class="reward-text">Connect Habitica to add pairs.</p>
      <div v-else-if="state.itemsError" class="reward-error reward-row" role="status" data-testid="habit-reward-items-error">
        <span>{{ state.itemsError }}</span>
        <button type="button" class="reward-action df-btn df-btn--field" @click="reward.fetchItems">Retry</button>
      </div>
      <p v-else-if="state.items === null" class="reward-text">Loading Habitica items…</p>
      <p v-else-if="!unpaired.length" class="reward-text">No more Habitica Habits or Dailies to pair.</p>

      <div v-else-if="pending" class="reward-confirm" role="group" aria-label="Confirm the pair" data-testid="habit-reward-confirm">
        <p class="reward-status">
          Pair “{{ pending.item.title }}” with habit ID {{ pending.habitId }}? Check the ID: a completion sent to
          habit-reward cannot be undone, even if you untick the item later. Marks made before now are not sent.
        </p>
        <div class="reward-row">
          <button
            type="button"
            class="reward-action reward-primary df-btn df-btn--primary"
            data-testid="habit-reward-confirm-pair"
            :disabled="state.loading"
            @click="onConfirm"
          >Pair</button>
          <button type="button" class="reward-action df-btn df-btn--field" :disabled="state.loading" @click="pending = null">Cancel</button>
        </div>
      </div>

      <form v-else class="reward-form" @submit.prevent="onReview">
        <label class="reward-field">
          <span>Habitica item</span>
          <select v-model="taskId" class="df-field" data-testid="habit-reward-item">
            <option value="" disabled>Choose an item</option>
            <optgroup v-for="group in groups" :key="group.label" :label="group.label">
              <option v-for="item in group.items" :key="item.id" :value="item.id">{{ item.title }}</option>
            </optgroup>
          </select>
        </label>
        <label class="reward-field">
          <span>habit-reward habit ID</span>
          <input
            v-model="habitId"
            type="text"
            inputmode="numeric"
            autocomplete="off"
            class="df-field"
            data-testid="habit-reward-habit-id"
          />
        </label>
        <button
          type="submit"
          class="reward-action df-btn df-btn--field"
          data-testid="habit-reward-add"
          :disabled="state.loading || !taskId || parsedHabitId === null"
        >Add pair</button>
      </form>

      <button
        type="button"
        class="reward-action reward-danger"
        data-testid="habit-reward-disconnect"
        :disabled="state.loading"
        @click="reward.disconnect"
      >Disconnect</button>
    </template>
  </section>
</template>

<style scoped>
/* Mirrors DailyExportTokenPanel.vue: the type styles of
   SettingsIntegrationsPanel.vue do not reach a separately mounted panel. */
.habit-reward-panel,
.reward-form,
.reward-confirm {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.habit-reward-panel {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
}
.subsection-title { margin: 0; font-size: 18px; color: var(--text-primary); }
.reward-text,
.reward-status { margin: 0; font-size: 13px; }
.reward-text { color: var(--text-muted); }
.reward-status { color: var(--text-secondary); }
.reward-error,
.reward-warning {
  margin: 0;
  padding: 8px 10px;
  border-radius: 6px;
  font-size: 13px;
}
.reward-error { background: var(--danger-surface); color: var(--danger-text); }
.reward-warning { border: 1px solid var(--border-strong); color: var(--text-primary); }
.reward-field { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--text-secondary); }
.reward-field .df-field {
  box-sizing: border-box;
  width: 100%;
  padding: 6px 8px;
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  background: var(--bg-input);
  color: var(--text-primary);
}
.reward-links { display: flex; flex-direction: column; gap: 8px; margin: 0; padding: 0; list-style: none; }
.reward-link,
.reward-row { display: flex; align-items: center; gap: 8px; }
.reward-link-text { display: flex; flex: 1 1 auto; flex-direction: column; min-width: 0; overflow-wrap: anywhere; }
.reward-link-title { font-size: 14px; color: var(--text-primary); }
.reward-pause { font-size: 13px; color: var(--danger-text); }
.reward-action {
  flex-shrink: 0;
  align-self: flex-start;
  padding: 6px 14px;
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  cursor: pointer;
  font-size: 13px;
}
.reward-link .reward-action,
.reward-row .reward-action { align-self: center; }
.reward-primary { background: var(--accent); color: var(--bg-page); }
.reward-danger { background: var(--bg-panel); color: var(--danger-text); border-color: var(--danger-border); }
.reward-action:disabled { opacity: 0.6; cursor: not-allowed; }

/* Dark 4a: like Revoke in DailyExportTokenPanel.vue, the danger buttons carry
   no .df-btn, so they restate the control height and the focus ring. */
html[data-theme="dark_4a"] .reward-danger { box-sizing: border-box; height: 36px; padding: 0 14px; }
html[data-theme="dark_4a"] .reward-danger:focus-visible { outline: none; box-shadow: 0 0 0 3px var(--focus-ring); }
</style>
