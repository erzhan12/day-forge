/** Pointer samples for swipe release velocity (≈100 ms window, SPEC 11.5). */
export type PointerMotionSample = { clientY: number; timeStamp: number }

export function pushMotionSample(
  samples: PointerMotionSample[],
  sample: PointerMotionSample,
  windowMs = 100,
): PointerMotionSample[] {
  const next = [...samples, sample]
  const latest = sample.timeStamp
  return next.filter((s) => latest - s.timeStamp <= windowMs)
}

const MIN_VELOCITY_SPAN_MS = 16

export function swipeReleaseVelocityPxMs(
  samples: PointerMotionSample[],
  release: PointerMotionSample,
  windowMs = 100,
): number {
  const cutoff = release.timeStamp - windowMs
  let baseline = samples[0] ?? release
  for (const s of samples) {
    if (s.timeStamp >= cutoff) {
      baseline = s
      break
    }
  }
  let dt = release.timeStamp - baseline.timeStamp
  if (dt < MIN_VELOCITY_SPAN_MS) {
    const older = [...samples]
      .reverse()
      .find((s) => s.timeStamp < release.timeStamp - MIN_VELOCITY_SPAN_MS)
    if (older) {
      baseline = older
      dt = release.timeStamp - older.timeStamp
    }
  }
  if (dt < MIN_VELOCITY_SPAN_MS) return 0
  return Math.max(0, (release.clientY - baseline.clientY) / dt)
}