import { afterEach, describe, expect, it, vi } from "vitest"
import { effectScope, nextTick, reactive } from "vue"
import { flushPromises } from "@vue/test-utils"
import { usePlanningReport, type PlanningRequest } from "../src/composables/usePlanningReport"
import { makeDay, makeReport } from "./helpers/planning"

const response = (data: unknown, status = 200) => ({ ok: status < 400, status, text: () => Promise.resolve(JSON.stringify(data)) })
const reportOf = (date: string) => makeReport([makeDay(date)])

let scope = effectScope()
function start(request: PlanningRequest) {
  scope = effectScope()
  return scope.run(() => usePlanningReport(() => request))!
}

afterEach(() => { scope.stop(); vi.unstubAllGlobals() })

describe("usePlanningReport", () => {
  it("loads the requested report", async () => {
    const fetchSpy = vi.fn().mockResolvedValue(response(reportOf("2027-01-14")))
    vi.stubGlobal("fetch", fetchSpy)
    const { status, report } = start({ date: "2027-01-14", days: 1, userId: 7 })
    expect(status.value).toBe("loading")
    await flushPromises()
    expect(fetchSpy.mock.calls[0][0]).toBe("/api/export/planning/2027-01-14/?days=1&format=json")
    expect(status.value).toBe("ready")
    expect(report.value?.to).toBe("2027-01-14")
  })

  it("never shows the answer of an earlier request", async () => {
    const answers: ((value: unknown) => void)[] = []
    const fetchSpy = vi.fn((_url: string, _options: RequestInit) => new Promise((resolve) => answers.push(resolve)))
    vi.stubGlobal("fetch", fetchSpy)
    const request = reactive({ date: "2027-01-13", days: 1, userId: 7 })
    const { status, report } = start(request)
    request.date = "2027-01-14"
    await nextTick()
    expect(fetchSpy.mock.calls[0][1].signal?.aborted).toBe(true)
    answers[1](response(reportOf("2027-01-14")))
    await flushPromises()
    answers[0](response(reportOf("2027-01-13")))
    await flushPromises()
    expect(status.value).toBe("ready")
    expect(report.value?.to).toBe("2027-01-14")
  })

  it.each([["a failed request", response({ errors: {} }, 500)], ["an unexpected body", response({ days: [] })]])(
    "reports %s and loads again on retry", async (_name, failure) => {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(failure).mockResolvedValue(response(reportOf("2027-01-14"))))
      const { status, retry } = start({ date: "2027-01-14", days: 1, userId: 7 })
      await flushPromises()
      expect(status.value).toBe("error")
      retry()
      expect(status.value).toBe("loading")
      await flushPromises()
      expect(status.value).toBe("ready")
    },
  )

  it("drops the report when the account changes and loads nothing after a lost session", async () => {
    const fetchSpy = vi.fn().mockResolvedValue(response(reportOf("2027-01-14")))
    vi.stubGlobal("fetch", fetchSpy)
    const request = reactive<PlanningRequest>({ date: "2027-01-14", days: 1, userId: 7 })
    const { report } = start(request)
    await flushPromises()
    expect(report.value).not.toBeNull()
    request.userId = null
    await nextTick()
    expect(report.value).toBeNull()
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })
})
