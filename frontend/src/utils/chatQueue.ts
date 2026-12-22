/** Warning shown before an action that drops messages still waiting in the chat queue. */
export function queuedDiscardMessage(count: number): string {
  return count === 1 ? "1 queued message will be discarded." : `${count} queued messages will be discarded.`
}
