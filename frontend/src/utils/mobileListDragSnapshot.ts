import type { TimeBlock } from "../types"

/** True when no block id/start/end/sort differs from the drag-start snapshot. */
export function mobileBlocksMatchDragSnapshot(
  current: TimeBlock[],
  snapshot: TimeBlock[],
): boolean {
  if (current.length !== snapshot.length) return false
  const byId = new Map(snapshot.map((b) => [b.id, b]))
  for (const block of current) {
    const orig = byId.get(block.id)
    if (!orig) return false
    if (
      block.start_time !== orig.start_time ||
      block.end_time !== orig.end_time ||
      block.sort_order !== orig.sort_order
    ) {
      return false
    }
  }
  return true
}