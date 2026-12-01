# UT Dining Chrome Extension

**Version:** 1.0.0  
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
4. Start the queue and keep the tab open. The extension processes the selected lunches in order.
5. Use **Stop** to end further attempts. A request already transmitted may still complete.

## Scope and limitations

- Lunch only, Saturday through Wednesday.
- The extension does not switch restaurants or weeks automatically.
- The maintainer reported a successful real-world test; this is not a guarantee of success under all conditions.
- The supplied implementation can continue retrying until stopped. Stop during prolonged outages, rate limiting, or uncertain payment outcomes, and verify your reservations directly in the official portal before retrying.
- Use only your own account and comply with university portal rules.

Successful reservation is not guaranteed under race conditions, high traffic, limited capacity or portal errors.
