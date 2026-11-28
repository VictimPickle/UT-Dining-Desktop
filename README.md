# UT Dining Desktop — v0.1.0

A Python/PySide6 reservation assistant for the University of Tehran dining portal. This is the initial preview release: offline-tested, but not live-validated against the university portal.

## Windows quick start

1. Install Python 3.11 or 3.12 from https://www.python.org/downloads/ (enable the Python launcher). Extract the entire ZIP into a normal folder.
2. Double-click \`run_windows.bat\`. It creates a private virtual environment, installs dependencies and launches the GUI. Internet access is needed for dependency installation.
3. Enter your **current** university username and password and click **Save to OS keyring**. Use a changed password if your HAR contained the old password. The app does not contain any captured credentials.
4. Click **Sign in / load groups**. Select the intended dining account if prompted (the portal can offer multiple accounts).
5. Choose the group, restaurant, wallet and week; click **Load menu**. Review the price and balance (IRR). Meal dates are Gregorian; the week heading is the portal's Persian calendar text. The known meal codes 1 and 3 are shown as lunch and dinner; other codes are shown unchanged.
6. Tick meals in the last column. Select a date/time in **your computer's local timezone** and click **Schedule selected**, or click **Reserve selected now** for available meals. Review the confirmation before proceeding. Known-price disabled meals can be scheduled for later but won't be submitted while disabled.
7. Keep the computer awake, connected, and the app open. The queue is in memory. Click **Stop / clear queue** to stop subsequent actions. A transmitted request cannot be recalled.

Alternatively, in a terminal in the extracted folder:

\`\`\`powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe main.py
\`\`\`

On Linux/macOS, use \`python3 -m venv .venv\`, \`.venv/bin/python -m pip install -r requirements.txt\`, and \`.venv/bin/python main.py\`. A functioning native OS keyring is required (no plaintext fallback).

## Behavior and settings

- 80-second HTTP timeout (per HTTPX network operation, not a strict deadline for the entire workflow).
- 5-second minimum retry delay, exponential backoff capped at 60 seconds; up to 7 attempts per meal, including failed preparation attempts.
- Single worker and one submission at a time; each retry refreshes the reservation page, group/restaurant and menu. No parallel request flooding.
- Automatic reauthentication during reads; after first account selection, reauthentication matches the same account label. If identity cannot be uniquely matched, stop. Session cookies are reused in memory, not persisted on disk. Credentials stay in the OS vault; each new app launch may need account selection.
- A single quantity, regular meals without option or diet selectors; cancellation, top-up, customized meals and purchases beyond the approved price are intentionally unsupported.
- Stop on insufficient balance, increased price, unavailable meal, 429, unrecognized response or other safety condition. After an explicit nonfinancial failure, refresh and retry. A timeout, lost response, unexpected redirect or HTTP 5xx during submission is **ambiguous**: check twice (after 5 and 10 seconds), accept confirmed success, otherwise stop for manual review instead of risking a duplicate transaction. A 200 response alone is not success.
- Stop clears the remaining queue if a job fails. Scheduled selections and logs are not persisted across restarts. Multiple app instances and concurrent use of the official portal are not coordinated; run only one instance and avoid simultaneous manual bookings.

The portal's actual behavior during peak traffic, cookie lifetime, and error messages have not been independently observed. No CAPTCHA bypass or rate-limit bypass is implemented. Use only your own account, subject to university usage rules.

## Project files

- \`auth.py\`: SSO authorization-code login, anti-forgery fields, account selection, credential vault.
- \`client.py\`: HTTP client, group/restaurant discovery, current/next week, HTML parsing, exact regular-meal submission format.
- \`scheduler.py\`: serialized reservation workflow, verification, bounded retries.
- \`ui.py\`: desktop GUI and in-memory timed queue, background worker, status log.
- \`models.py\`, \`config.py\`, \`main.py\`: data types, defaults and entry point.
- \`tests/test_core.py\`: offline unit tests using synthetic HTML and HTTP mocks.

## Verification

Run the offline test suite:

\`\`\`bash
python -m unittest discover -s tests -v
\`\`\`

The development test suite contains 15 offline tests. During development, the uploaded HAR was parsed locally: all 15 observed menu/reservation HTML responses and the group/wallet catalog parsed successfully. Tests cover duplicate mobile/desktop controls, stable meal identity, observed payload format, account selection and reauthentication, seven-attempt limit, price/balance safety, ambiguous responses, cancellation of queued work and unexpected redirects. No HAR, password, token, or live cookie is bundled.

No actual login or reservation was made during development. The GUI was syntax-checked, but PySide6 and keyring were unavailable in the build environment, so their runtime operation and real portal compatibility must be verified on your machine.

## Evidence and known limitations

The API routes used here are observed in the capture: \`/Reserves\`, \`/Reserves/GetRestaurantByPersonGroup\`, \`/Reserves/GetReservePage\`, \`/Reserves/GetCurrentReservePage\`, \`/Reserves/GetNextReservePage\`, \`/Reserves/Index\`. Auth uses the observed \`/\` entry point, SSO \`/ApiContainer.SSO.RCL1/Account/login\` and dining \`/Account/OAuth2UserSelectReturn\`. The application follows server redirects and reads fresh anti-forgery and selection values. It doesn't hardcode captured accounts, session values, authorization codes or a list of restaurant IDs. The meal matching rule excludes the reservation row identifier and DOM UUID; it was checked against captured before/after HTML but must be verified against future portal changes. Failure responses were not present in the HAR; retry handling for explicit failures was tested with mock responses and is conservative. If the site layout or ID format changes the app will stop rather than guess.

## Release status

This is an initial preview release for source review and local testing. It is not a guarantee of successful booking. Validate login, menu parsing, and any real booking with care before relying on scheduled reservations.
