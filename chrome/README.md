# UT Dining for Chrome

Version 1.2.0 reserves lunch or dinner in your signed-in University of Tehran dining tab.

1. Extract the extension ZIP. Open `chrome://extensions`, enable **Developer mode**, and choose **Load unpacked**. Select the folder containing `manifest.json`. After updating, reload the reservation tab.
2. On the portal, choose the lunch or dinner group, restaurant, wallet and week. The popup shows the selected meal and lists its main dishes for Saturday through Wednesday.
3. Check your days and choose a dish for each. If a menu is unpublished, the queue selects the first available main dish when it opens.
4. Choose **انتظار برای باز شدن · هر ۵ دقیقه** for an immediate availability check followed by checks every five minutes until a selected dish is available. You can close the popup. Keep the signed-in portal tab open and your computer awake. Chrome may defer timers in background tabs.
5. **رزرو روزهای انتخابی** starts the quick queue and supports an optional opening time. Use **توقف تلاش‌ها** to cancel further attempts.

The extension uses the portal tab's existing session. It submits sequentially and retries immediately after an explicit rejection while the selected food is still available. It checks uncertain writes before resubmitting, observes server rate limits, and stops on a payment error, login loss or the submission cap. Opening-time results depend on the university server and available capacity.
