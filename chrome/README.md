# UT Dining Chrome Extension

**Version:** 1.1.0  
**Status:** Successfully tested on the live portal by the project maintainer; recommended over the experimental desktop implementation.

This Persian-language Manifest V3 extension runs in the current University of Tehran reservation tab. It uses the existing signed-in browser session and the portal's own reservation controls. It does not collect or store your login credentials.

## Installation

1. Download and extract the repository source archive.
2. Open `chrome://extensions`.
3. Enable **Developer mode**.
4. Choose **Load unpacked** and select this `chrome/` directory.

## Usage

1. Sign in to the university dining portal.
2. Manually open the intended restaurant, wallet, meal group and week on the reservation page.
3. Open the extension and select the desired lunch days and main dishes.
4. Optionally set the opening time (e.g. `12:00`). If set, the extension measures the portal's clock from its `Date` header and judges the opening on server time. If the week's meals are already visible (disabled) in the last minute, it prepares the request and sends it at the opening moment; otherwise it polls about every 1.5 s from the opening time. A time up to 30 minutes in the past counts as a late start; an empty field starts polling immediately.
5. Start the queue and keep the tab open. The extension sends one reservation request at a time for the selected days.
6. The status line shows the number of submitted attempts, the number of status checks, the confirmed days, the last portal message, and the food the extension picked for days you did not choose.
7. Use **Stop** to end further attempts. A request already transmitted may still complete.

## Scope and limitations

- Lunch only, Saturday through Wednesday.
- The extension does not switch restaurants or weeks automatically.
- If the menu is not published yet and you did not choose a food, the extension picks the first main food for that day.
- It stops after 15 submitted attempts, after 20 minutes of fast polling, on login loss, or on a balance error.
- It honours the portal's `Retry-After` header and waits at least 60 s on HTTP 429.
- It has not been tested against the live portal at opening time yet.
- The maintainer reported a successful real-world test; this is not a guarantee of success under all conditions.
- The supplied implementation can continue retrying until stopped. Stop during prolonged outages, rate limiting, or uncertain payment outcomes, and verify your reservations directly in the official portal before retrying.
- Use only your own account and comply with university portal rules.

Successful reservation is not guaranteed under race conditions, high traffic, limited capacity or portal errors.
