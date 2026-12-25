import type { RewardResult } from "../types/habitReward"

/** "2 of 5" for a reward collected in parts, otherwise null. */
export function rewardParts(reward: RewardResult): string | null {
  const { pieces_earned: earned, pieces_required: required } = reward
  return earned !== null && required !== null && required > 1 ? `${earned} of ${required}` : null
}
