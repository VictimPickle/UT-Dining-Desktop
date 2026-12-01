# UT Dining Desktop — Experimental

> **Status:** Work in progress. The desktop implementation still needs reliability improvements, especially under high server load. The [Chrome extension](../chrome/) is the recommended option and has been successfully tested by the project maintainer.

A privacy-first desktop assistant for University of Tehran supplementary dining reservations. Configure your lunch and dinner preferences, choose your days, and let the application wait for reservation availability on your own computer.

This is an independent community project, not affiliated with the University of Tehran. Use only your own account and comply with the university's portal rules.

## What's new in v0.3.0

- **Wait for reservations:** checks availability immediately and then every five minutes while waiting; no scheduled start time is required.
- **Flexible weekly plans:** choose the desired days (Saturday–Friday), the current or next calendar week, and lunch, dinner, or both.
- **Independent restaurant priorities:** check the restaurants you want for each meal and reorder them by dragging or using the priority buttons.
- **Local preferences:** your day selections, meal choices, restaurant priorities and retry settings are restored on subsequent launches.
- **Desktop notifications and system tray:** receive notifications when availability is detected and when processing finishes; closing the window keeps the app running if the system tray is available.
- **Automatic network recovery:** temporary connection or server failures resume at the next polling cycle, without discarding confirmed results or resetting submission budgets.
- **Windows and macOS launchers:** automatically create a virtual environment, install dependencies, and start the application.

## Getting started

Install Python **3.11 or 3.12** from [python.org](https://www.python.org/downloads/), then download and extract the [current source archive](https://github.com/VictimPickle/UT-Dining-Desktop/archive/refs/heads/main.zip) and open its `desktop/` directory. The original v0.3.0 release archive does not include subsequent reliability fixes.

### Windows

Double-click `run_windows.bat`. It creates a local `.venv`, installs the requirements and starts the desktop application.

### macOS (Intel and Apple Silicon)

Double-click `run_macos.command`. If necessary, grant execute permission from Terminal in the extracted project directory:

```bash
chmod +x run_macos.command
./run_macos.command
```

A native macOS Keychain must be available. The launcher uses the installed Python interpreter; it does not install Python itself. Internet access is needed to install dependencies. Native macOS runtime testing is still pending.

### Manual setup

```bash
python3 -m venv .venv
source .venv/bin/activate  # macOS/Linux
python -m pip install -r requirements.txt
python main.py
```

On Windows, use `.venv\Scripts\activate` instead of `source .venv/bin/activate`. A supported native operating-system keyring is required.

## How to use

1. Save your university username and password securely in the app, then sign in and choose your dining account if prompted.
2. Select your wallet, target week, preferred days and desired meal types.
3. Check and reorder your lunch and dinner restaurants independently. Unchecked restaurants are never booked.
4. Choose **Preview** (`پیش‌نمایش`) to inspect current availability without submitting any reservation, **Reserve now** (`رزرو اکنون`) for an immediate pass with automatic recovery from temporary outages, or **Wait for reservations** (`انتظار برای رزرو`) to monitor availability.
5. Keep the computer awake, connected to the internet, and the application running. Use the tray icon to reopen the window, stop the operation or quit completely. When there is no system tray, closing the window exits the application.
6. Review the final report for each selected day and meal, especially any ambiguous outcome. Check existing reservations in the official portal before starting, and do not book manually during an automated run.

The interface remains in Persian. All calendar and log times use Tehran time. Reservation endpoint logs include the HTTP method, endpoint path, elapsed time, HTTP status or transport error class. They omit request bodies, response bodies, headers, cookies and query strings.

## How reservation monitoring works

The application sends sequential read requests to the existing university menu endpoints; there is no webhook or remote worker. It validates the target week using the returned meal dates. It searches selected restaurants in priority order, processing all pending selected days for one restaurant before moving to the next. If no active reservation option is seen, it may read other supplementary restaurants, including the other meal group, for an availability signal; those restaurants are never booked unless explicitly selected.

An enabled, unreserved option in the target week signals observed availability. Once this is observed, completed priority passes finish and remaining unavailable days are reported; temporary network failures resume on the next five-minute cycle. If all options are absent or disabled, the portal does not reliably distinguish an unopened window from sold-out capacity, so monitoring continues until availability appears, selected days expire, or the user stops it. The shared opening signal assumes supplementary restaurants open together. A five-minute polling interval does not guarantee immediate detection.

Lunch and dinner requests are serialized. Confirmed and ambiguous reservations are not resubmitted within the same operation. After a lost or uncertain response, the app pauses all new reservation submissions until the next five-minute cycle. It performs read-only verification for up to six cycles; if verification fails due to a temporary network error, it does not submit more reservations during that cycle. An unresolved write is recorded locally before submission and is never automatically replayed, even after restarting the application or changing restaurant priorities. If it remains unresolved, check the official portal manually; absence of a confirmed reservation is not proof that the original request failed. Explicit non-financial failures use bounded retries, and HTTP 429 stops the operation rather than circumventing the portal's rate limit. Prices and wallet balance are checked per meal. Only ordinary single-quantity meals are supported; cancellation, top-up and customized food options are not supported.

### Retry settings

| Setting | Default |
| --- | --- |
| HTTP timeout per network operation | Patient (80 seconds) |
| Minimum retry delay | Fast (5 seconds) |
| Attempts per day and restaurant | 7 (configurable from 1 to 20) |
| Availability polling | 5 minutes after a completed check |

Explicit-failure retry delays grow up to 60 seconds. Temporary read or session-recovery failures use the next five-minute polling cycle in both wait and reserve-now modes. After availability has been observed, or in reserve-now mode, six consecutive failed sweeps per meal group exhaust the recovery budget. Before availability is observed in wait mode, monitoring may continue until selected days expire or the user stops it. Preview does not submit or retry indefinitely. An expired session triggers one fresh login per logical read; if expiration persists, recovery is deferred to the next cycle. Session-dependent menu navigation restarts from the beginning after login. Authentication rejection, inability to confirm the previous account, and server rate limits require manual intervention. A stop request cannot undo an already transmitted reservation.

## Privacy and security

- No central database, external processing server, telemetry or product account is required.
- Credentials are stored in the native OS keyring, not in source files or local preferences.
- Preferences are stored locally through Qt settings; authenticated cookies and active plans remain in memory.
- Unresolved writes are recorded in a local JSON journal under `~/.ut-dining-desktop/`, scoped by a hash of the saved university username. It stores only the unresolved group/date/restaurant information, not credentials or cookies. Do not delete the journal to force a retry. The journal conservatively applies to all dining accounts associated with the same university username. Active plans do not restart automatically.
- Only the user's own device communicates with the university portal. HAR captures, credentials, personal account information and session tokens are not included in the repository.
- A local instance lock helps avoid running multiple app instances; it does not coordinate manual reservations or other devices. Fully quitting the app stops monitoring; saved preferences do not automatically restart a reservation operation.

## Tests

```bash
python -m unittest discover -s tests -v
```

The previous desktop version was successfully used for a real university meal reservation. Before the directory reorganization, the desktop implementation passed 72 offline tests covering authentication, parsing, priority passes, polling, dual-meal plans, expired-session recovery, menu navigation, delayed confirmation, outage recovery, bounded retries and local write-ahead protection across restarts. A live high-traffic test of the previous revision failed to confirm any reservations; the revised recovery workflow has not yet been tested against the live portal under those conditions. Native GUI and macOS runtime testing remain pending.

**Disclaimer:** Successful reservation is not guaranteed under race conditions, high traffic, limited capacity or university portal errors.

## Project structure

| File | Purpose |
| --- | --- |
| `auth.py` | SSO authentication and native keyring integration |
| `client.py` | HTTP client and portal response parsing |
| `watcher.py` | Local polling and serialized multi-meal reservation workflow |
| `recovery.py` | Local atomic journal of unresolved reservation writes |
| `priority.py`, `scheduler.py` | Existing priority and retry logic; shared helpers |
| `preferences.py` | Tehran calendar, day names and qualitative settings |
| `ui.py` | Persian desktop interface, local preferences, notifications and tray |
| `main.py` | Application entry point and local instance lock |
| `tests/` | Offline tests using synthetic HTML and mocked requests |
