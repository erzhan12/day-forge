const AI_FAILURE_CODES = ["ai_timeout", "ai_provider_error", "ai_invalid_reply"]

/** A 503 with one of these codes is a failed AI call, not an AI that is switched off. */
export function isAiFailureCode(code: string | undefined): boolean {
  return code !== undefined && AI_FAILURE_CODES.includes(code)
}
