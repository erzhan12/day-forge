// Day Forge steps widget for the Scriptable app (feature 0145).
//
// Shows the WHOOP steps of the running day against a goal, on the Home Screen
// and the Lock Screen. It only reads: Day Forge completes the habit by itself.
//
// The first run in the app asks for the Day Forge export token (Settings →
// Integrations). It is kept in Scriptable's Keychain. Never write it here.

const GOAL = 3000 // the same goal as in Day Forge
const BASE = "https://dayforge.habitreward.org"
const TOKEN_KEY = "dayforge-export-token"
const REFRESH_MINUTES = 15 // the earliest; iOS decides when

const PROBLEMS = {
  401: "Check the token",
  404: "WHOOP is not connected",
  409: "Reconnect WHOOP",
}

async function load() {
  try {
    return await read()
  } catch (error) {
    return { problem: "No data now" } // no connection, or an unexpected answer
  }
}

async function read() {
  if (!Keychain.contains(TOKEN_KEY)) return { problem: "Open in Scriptable", inApp: true }
  const request = new Request(`${BASE}/api/export/whoop/today/?format=json`)
  request.headers = { Authorization: `Bearer ${Keychain.get(TOKEN_KEY)}` }
  request.timeoutInterval = 20
  request.onRedirect = () => null // the token must not follow a redirect
  const body = await request.loadString()
  const status = request.response.statusCode
  if (status !== 200) return { problem: PROBLEMS[status] || "No data now", inApp: status === 401 }
  const day = JSON.parse(body)
  if (!Number.isInteger(day.step_count)) return { problem: "No steps yet" }
  return { steps: day.step_count, ...dayLabel(day), time: clock(new Date()) }
}

// iOS keeps the last picture until it refreshes, so the picture says when it was read.
const clock = (date) =>
  [date.getHours(), date.getMinutes()].map((part) => String(part).padStart(2, "0")).join(":")

// After midnight WHOOP still counts for yesterday, until the next sleep.
function dayLabel(day) {
  if (day.cycle_date === day.date) return { label: "Steps today", today: true }
  return day.cycle_date
    ? { label: "Steps yesterday", short: "yest." }
    : { label: "Steps, day unknown", short: "day ?" }
}

const spaced = (number) => String(number).replace(/\B(?=(\d{3})+$)/g, "\u202f")
const reached = (data) => data.steps >= GOAL

function text(parent, value, font, color, scale = 0.6) {
  const line = parent.addText(value)
  line.font = font
  line.lineLimit = 1
  line.minimumScaleFactor = scale
  if (color) line.textColor = color
  return line
}

function bar(share, width, height, track, fill) {
  const context = new DrawContext()
  context.size = new Size(width, height)
  context.opaque = false
  context.respectScreenScale = true
  const draw = (length, color) => {
    const path = new Path()
    path.addRoundedRect(new Rect(0, 0, length, height), height / 2, height / 2)
    context.addPath(path)
    context.setFillColor(color)
    context.fillPath()
  }
  draw(width, track)
  if (share > 0) draw(Math.max(height, width * Math.min(1, share)), fill)
  return context.getImage()
}

function homeScreen(widget, data) {
  const ink = Color.dynamic(new Color("#14202b"), new Color("#f2f5f7"))
  const quiet = Color.dynamic(new Color("#55636f"), new Color("#a3b0bb"))
  const accent = Color.dynamic(new Color("#0b7a53"), new Color("#3ddc97"))
  widget.backgroundColor = Color.dynamic(new Color("#ffffff"), new Color("#14191d"))
  widget.setPadding(16, 16, 16, 16)
  if (data.problem) {
    text(widget, "WHOOP steps", Font.mediumSystemFont(13), quiet)
    widget.addSpacer()
    const line = text(widget, data.problem, Font.semiboldSystemFont(17), ink)
    line.lineLimit = 3
    widget.addSpacer()
    return
  }
  text(widget, data.label, Font.mediumSystemFont(13), quiet)
  widget.addSpacer()
  text(widget, spaced(data.steps), Font.boldRoundedSystemFont(38), reached(data) ? accent : ink)
  widget.addSpacer(4)
  const rest = reached(data) ? "✓ Goal reached" : `${spaced(GOAL - data.steps)} to go`
  text(widget, `${rest} · ${data.time}`, Font.mediumSystemFont(13), quiet)
  widget.addSpacer()
  const image = widget.addImage(
    // A drawn image does not follow light and dark mode, so these suit both.
    bar(data.steps / GOAL, 110, 8, new Color("#8a97a1", 0.35), new Color("#1fa871")),
  )
  image.imageSize = new Size(110, 8)
}

function lockScreen(widget, data, family) {
  if (family === "accessoryInline") {
    const day = data.today ? (reached(data) ? "✓ " : "") : `${data.short} `
    text(widget, data.problem || `${day}${spaced(data.steps)} steps`, Font.body())
    return
  }
  if (family === "accessoryCircular") {
    widget.addAccessoryWidgetBackground = true
    const value = data.problem ? "–" : spaced(data.steps)
    text(widget, value, Font.boldRoundedSystemFont(16), null, 0.5).centerAlignText()
    const goal = reached(data) ? "✓" : `of ${spaced(GOAL)}`
    const below = data.problem ? "steps" : data.today ? goal : data.short
    text(widget, below, Font.mediumSystemFont(10), null, 0.5).centerAlignText()
    return
  }
  text(widget, data.problem ? "WHOOP steps" : `${data.label} · ${data.time}`, Font.mediumSystemFont(13))
  text(widget, data.problem || `${spaced(data.steps)} of ${spaced(GOAL)}`, Font.boldRoundedSystemFont(17))
  if (data.problem) return
  const image = widget.addImage(
    bar(data.steps / GOAL, 140, 6, new Color("#ffffff", 0.3), new Color("#ffffff")),
  )
  image.imageSize = new Size(140, 6)
}

function build(data, family) {
  const widget = new ListWidget()
  if (!data.inApp) widget.url = BASE // else a tap opens this script
  widget.refreshAfterDate = new Date(Date.now() + REFRESH_MINUTES * 60 * 1000)
  if (family && family.startsWith("accessory")) lockScreen(widget, data, family)
  else homeScreen(widget, data)
  return widget
}

async function askForToken() {
  const alert = new Alert()
  alert.title = "Day Forge export token"
  alert.message = "Create it in Day Forge: Settings → Integrations. It is kept in Scriptable's Keychain."
  alert.addSecureTextField("dfx_…")
  alert.addAction("Save")
  alert.addCancelAction("Cancel")
  if ((await alert.present()) !== 0) return false
  const token = alert.textFieldValue(0).trim()
  if (!token.startsWith("dfx_")) {
    const wrong = new Alert()
    wrong.title = "This is not an export token"
    wrong.message = "It starts with dfx_."
    wrong.addAction("OK")
    await wrong.present()
    return false
  }
  Keychain.set(TOKEN_KEY, token)
  return true
}

async function menu() {
  if (!Keychain.contains(TOKEN_KEY) && !(await askForToken())) return
  const alert = new Alert()
  alert.title = "Steps widget"
  alert.addAction("Show preview")
  alert.addAction("Replace token")
  alert.addDestructiveAction("Delete token")
  alert.addCancelAction("Close")
  const choice = await alert.present()
  if (choice === 2) Keychain.remove(TOKEN_KEY)
  if (choice === 1 && !(await askForToken())) return
  if (choice === 0 || choice === 1) await build(await load(), "small").presentSmall()
}

if (config.runsInApp) await menu()
else Script.setWidget(build(await load(), config.widgetFamily))
Script.complete()
