# UT Dining

Reserve lunch or dinner for the week through the University of Tehran dining portal. The Chrome extension runs in your signed-in reservation tab and lets you choose a main dish for each day from Saturday through Wednesday.

## Get started in Chrome

1. Download and extract the [repository ZIP](https://github.com/VictimPickle/UT-Dining-Desktop/archive/refs/heads/main.zip).
2. Open `chrome://extensions`, turn on **Developer mode**, and click **Load unpacked**. Select the extracted `chrome` folder containing `manifest.json`.
3. Sign in to the [UT dining portal](https://dining2.ut.ac.ir/Reserves). Select your meal group (ناهار or شام), restaurant, wallet, and week.
4. Open the extension, confirm the meal group shown at the top, then choose your days and dishes.

| When you want to reserve | Button | What happens |
| --- | --- | --- |
| The menu is open or you know the opening time | **رزرو روزهای انتخابی** | Starts the reservation queue. You can enter an opening time before starting. |
| You want to wait for availability | **انتظار برای باز شدن · هر ۵ دقیقه** | Checks immediately, then every five minutes until a selected dish becomes available. |

Keep the portal tab open and your computer awake. You can close the popup and reopen it to see the last check and confirmed days. If you select a day before its menu appears, the extension picks the first available main dish for that day. [Chrome extension guide](chrome/README.md)

## Desktop app

The experimental Python/PySide6 app supports restaurant priorities and separate lunch and dinner plans. Its Windows and macOS launchers, setup instructions, and tests are in the [desktop guide](desktop/README.md).

## Verification and privacy

Chrome v1.2.0 passed 31 browser tests against a simulated portal. An offline replay of a dinner menu also confirmed that the extension recognized all five dinner days. Live opening-time performance for this version remains unverified. [Browser tests](tests/chrome/)

The extension uses your existing portal session. This community project is independent of the University of Tehran. When reporting an issue, share the extension version, meal group, and error message. Keep credentials, cookies, and network captures private.
