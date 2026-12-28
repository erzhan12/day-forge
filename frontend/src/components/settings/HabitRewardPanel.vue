<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue"
import { useHabitReward } from "../../composables/useHabitReward"
import type { HabitRewardDelivery, HabitRewardItem, HabitRewardLink, RewardResult } from "../../types/habitReward"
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
  habitica_disconnected: "Habitica is not connected. No Habitica completions are sent until you connect it.",
  habitica_credentials: "Habitica refused its credentials. Reconnect Habitica.",
  habitica_unavailable: "Habitica did not answer. The next check tries again.",
  configuration: "The server cannot read a stored credential. Save the API key again.",
}

const PAUSES: Record<string, string> = {
  missing: "Paused: the item is no longer in the connected Habitica account.",
  not_found: "Paused: habit-reward has no habit with this ID.",
  inactive: "Paused: the habit is not active in habit-reward.",
  rejected: "Paused: habit-reward refused a completion.",
  whoop_missing: "Paused: WHOOP is not connected. Connect it, then resume.",
  whoop_auth: "Paused: WHOOP refused access. Connect it again, then resume.",
}

const MAX_STEP_GOAL = 100000
const stepGoal = ref("3000")
const stepHabitId = ref("")
/** The step goal waiting for its confirmation. */
const pendingSteps = ref<{ goal: number; habitId: number } | null>(null)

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

function positiveInteger(text: string): number | null {
  return /^[1-9]\d{0,9}$/.test(text.trim()) ? Number(text) : null
}

const parsedHabitId = computed(() => positiveInteger(habitId.value))
const parsedSteps = computed(() => {
  const goal = positiveInteger(stepGoal.value)
  const id = state.status?.steps?.habit_id ?? positiveInteger(stepHabitId.value)
  return goal !== null && goal <= MAX_STEP_GOAL && id !== null ? { goal, habitId: id } : null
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

function lastResult(last: HabitRewardDelivery | null, dropped = "mark removed, not sent"): string {
  if (!last) return "Nothing sent yet."
  if (last.state === "waiting") return `${last.date}: waiting to be sent.`
  if (last.state === "cancelled") {
    return last.problem === "expired" ? `${last.date}: not sent within 7 days.` : `${last.date}: ${dropped}.`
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

// The form shows the saved goal, also after another change of the status.
watch(
  () => state.status?.steps?.goal,
  (goal) => { stepGoal.value = String(goal ?? 3000) },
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

/** Only a new pair needs the confirmation; a new goal changes nothing already sent. */
async function onSaveSteps() {
  if (!parsedSteps.value) return
  if (state.status?.steps) await reward.saveSteps(parsedSteps.value.goal, parsedSteps.value.habitId)
  else pendingSteps.value = parsedSteps.value
}

async function onConfirmSteps() {
  if (!pendingSteps.value) return
  const result = await reward.saveSteps(pendingSteps.value.goal, pendingSteps.value.habitId)
  pendingSteps.value = null
  if (result.ok) stepHabitId.value = ""
}
</script>

<template>
  <section v-if="state.status?.enabled" class="settings-panel habit-reward-panel" data-testid="settings-integration-habit-reward">
    <h3 class="subsection-title">habit-reward</h3>
    <p class="reward-text">
      Marks a habit done in habit-reward when you complete its paired Habitica Habit or Daily,
      in Day Forge or in Habitica itself<template v-if="state.status.whoop">, or reach a step goal in WHOOP</template>.
      Day Forge checks every 5 minutes.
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
            <span class="reward-text">habit ID {{ link.habit_id }}. {{ lastResult(link.last) }}</span>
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
          Pair “{{ pending.item.title }}” with habit ID {{ pending.habitId }}? Check the ID: Day Forge
          cannot undo a completion, even if you untick the item later;
          you can undo it only in habit-reward. Marks made before now are not sent.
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

      <div v-if="state.status.whoop || state.status.steps" class="reward-steps" data-testid="habit-reward-steps">
        <h4 class="reward-steps-title">WHOOP steps</h4>
        <p class="reward-text">
          Marks a habit done when your steps of the day reach the goal. Day Forge asks WHOOP every 5 minutes until
          then, also while it is closed. It stores and sends the date, not the number of steps.
        </p>

        <div v-if="state.status.steps" class="reward-link">
          <div class="reward-link-text">
            <span class="reward-link-title">{{ state.status.steps.goal }} steps</span>
            <span class="reward-text">habit ID {{ state.status.steps.habit_id }}. {{ lastResult(state.status.steps.last, "not sent, the goal was paused or disconnected") }}</span>
            <span v-if="state.status.steps.pause_reason" class="reward-pause">
              {{ PAUSES[state.status.steps.pause_reason] ?? "Paused." }}
            </span>
            <span v-else-if="state.status.steps.problem" class="reward-pause" data-testid="habit-reward-steps-problem">
              WHOOP could not be read. The next check tries again.
            </span>
          </div>
          <button
            v-if="state.status.steps.pause_reason"
            type="button"
            class="reward-action df-btn df-btn--field"
            aria-label="Resume the step goal"
            data-testid="habit-reward-steps-resume"
            :disabled="state.loading"
            @click="reward.resumeLink(state.status.steps.id)"
          >Resume</button>
          <button
            type="button"
            class="reward-action reward-danger"
            aria-label="Remove the step goal"
            data-testid="habit-reward-steps-remove"
            :disabled="state.loading"
            @click="reward.removeLink(state.status.steps.id)"
          >Remove</button>
        </div>

        <p v-if="state.status.whoop === 'disconnected'" class="reward-text">
          <a href="/api/whoop/connect/" data-testid="habit-reward-whoop-connect">Connect WHOOP</a>, then come back here.
        </p>
        <p v-else-if="state.status.steps?.pause_reason === 'whoop_auth'" class="reward-text">
          <a href="/api/whoop/connect/" data-testid="habit-reward-whoop-connect">Connect WHOOP again</a>
        </p>

        <div v-if="pendingSteps" class="reward-confirm" role="group" aria-label="Confirm the step goal" data-testid="habit-reward-steps-confirm">
          <p class="reward-status">
            Complete habit ID {{ pendingSteps.habitId }} at {{ pendingSteps.goal }} steps? Check the ID: Day Forge
            cannot undo a completion; you can undo it only in habit-reward. Today counts at once if the goal is already reached. If you remove
            the goal and add it again, a day you reverted in habit-reward can be completed again.
          </p>
          <div class="reward-row">
            <button
              type="button"
              class="reward-action reward-primary df-btn df-btn--primary"
              data-testid="habit-reward-steps-confirm-save"
              :disabled="state.loading"
              @click="onConfirmSteps"
            >Turn on</button>
            <button type="button" class="reward-action df-btn df-btn--field" :disabled="state.loading" @click="pendingSteps = null">Cancel</button>
          </div>
        </div>
        <form v-else-if="state.status.whoop === 'connected'" class="reward-form" @submit.prevent="onSaveSteps">
          <label class="reward-field">
            <span>Steps a day</span>
            <input v-model="stepGoal" type="text" inputmode="numeric" autocomplete="off" class="df-field" data-testid="habit-reward-steps-goal" />
          </label>
          <label v-if="!state.status.steps" class="reward-field">
            <span>habit-reward habit ID for the steps</span>
            <input v-model="stepHabitId" type="text" inputmode="numeric" autocomplete="off" class="df-field" data-testid="habit-reward-steps-habit-id" />
          </label>
          <button
            type="submit"
            class="reward-action df-btn df-btn--field"
            data-testid="habit-reward-steps-save"
            :disabled="state.loading || !parsedSteps || parsedSteps.goal === state.status.steps?.goal"
          >{{ state.status.steps ? "Change goal" : "Add step goal" }}</button>
        </form>
      </div>

      <button
        type="button"
        class="reward-action reward-danger reward-disconnect"
        data-testid="habit-reward-disconnect"
        :disabled="state.loading"
        @click="reward.disconnect"
      >Disconnect habit-reward</button>
    </template>
  </section>
</template>

<style scoped>
/* Mirrors DailyExportTokenPanel.vue: the type styles of
   SettingsIntegrationsPanel.vue do not reach a separately mounted panel. */
.habit-reward-panel,
.reward-form,
.reward-steps,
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
.reward-steps,
.reward-disconnect { margin-top: 8px; }
.reward-steps-title { margin: 0; font-size: 15px; color: var(--text-primary); }
.reward-steps a { color: var(--accent); }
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
