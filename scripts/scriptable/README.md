# iPhone steps widget

`steps-widget.js` shows the day's WHOOP steps against the goal, on the Home Screen or the Lock Screen. It runs in [Scriptable](https://apps.apple.com/us/app/-/id1405459188), a free app (iOS 17 or later), and reads `GET /api/export/whoop/today/?format=json`. It only reads: Day Forge completes the habit in habit-reward by itself, whether or not the widget is installed.

## Setup

1. In Day Forge, open Settings → Integrations → Daily export API token and create a token. There is one token per user, and it is shown once. If you already have one and still know it, use that. Otherwise choose **Revoke token**, then **Create token**. The old one then stops working everywhere it was used, such as the day-forge connector in Claude, so enter the new one there too.
2. In Scriptable, tap +, paste the content of `steps-widget.js` and name the script, for example `Steps`.
3. Run the script. Paste the token when it asks, then choose **Show preview**.
4. On the Home Screen, add a small Scriptable widget, hold it, choose **Edit Widget** and select the script. On the Lock Screen, add a Scriptable widget (rectangle, circle or the line above the clock) and select the script the same way.

If your goal is not 3000, change `GOAL` in the first lines. It is separate from the goal in Day Forge. For another server, change `BASE`.

## What it shows

- **Steps today** or **Steps yesterday**: WHOOP counts from one sleep to the next, so after midnight the count still belongs to yesterday.
- **Goal reached** means the steps reached the goal. It does not say that habit-reward has the completion; Settings → Integrations → habit-reward shows that.
- **day unknown** or **day ?**: WHOOP has no sleep that says which day the count belongs to.
- **Open in Scriptable**, **Check the token**, **WHOOP is not connected**, **Reconnect WHOOP**, **No steps yet** or **No data now**: there is no number to show. The circle only shows a dash.

The rectangle and the Home Screen widget show the time of the last reading. iOS decides when a widget refreshes and keeps the last picture until then. The script asks for 15 minutes at the earliest, and it can take longer. The circle and the line have no room for the time.

## The token

The token also reads the schedule, the planning report and the WHOOP summary. The script keeps it in Scriptable's Keychain, which other scripts in Scriptable may be able to read. Never write it into the script. To replace or delete it, run the script in the app. If the iPhone is lost, revoke the token in Day Forge.
