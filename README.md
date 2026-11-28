# UT Dining Desktop

Persian PySide6 desktop assistant for University of Tehran weekly dining reservations.

> Community project; not affiliated with the University of Tehran. Use only your own account and comply with the portal's terms.

## Features

- Persian desktop interface for lunch and dinner groups.
- Select multiple restaurants and reorder their priority.
- Saturday-to-Friday weekly planning, with Tehran-local scheduling.
- Read-only preview before any booking is submitted.
- Per-day, per-restaurant priority fallback and bounded retry settings.
- OS keyring credential storage; no plaintext credential fallback.
- Serialized requests and conservative handling of ambiguous booking responses to reduce duplicate submissions.
- Offline unit tests using synthetic portal responses.

## Requirements

- Python 3.11 or 3.12
- PySide6
- keyring with a supported native OS credential backend
- httpx
- beautifulsoup4
- tzdata

## Run on Windows

1. Install Python 3.11 or 3.12.
2. Download or clone this repository.
3. Run `run_windows.bat`. It creates a local virtual environment, installs dependencies and launches the app.
4. Save your current university credentials in the OS keyring from inside the application.

## Run on Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

A functioning native OS keyring is required. Do not paste passwords into source files, command lines, or issue reports.

## Tests

```bash
python -m unittest discover -s tests -v
```

The current development release has 27 offline unit tests. Live authentication, real booking transactions, and GUI behavior have not been independently validated as part of this publication.

## Safety notes

- The app does not bypass CAPTCHA, portal rate limits, or other authentication controls.
- A lost booking response is treated as ambiguous. The app checks the reservation state and will not blindly submit the same day again if success cannot be ruled out.
- Scheduled tasks are held in memory; keep the app open and the computer awake.
- Do not use the official portal manually at the same time as an automated run.
- Review your existing reservations before starting; bookings made outside the selected restaurant list may not be visible to the app.
- Network timeout values apply to individual network operations, not the entire weekly workflow.

## License

No license has been selected for this repository. All rights reserved by default unless a license is added by the project owner.
