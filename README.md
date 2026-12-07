# UT Dining

An independent, local-first meal reservation assistant for the University of Tehran dining portal.

## Project status

| Implementation | Status | Platform |
| --- | --- | --- |
| [Chrome Extension v1.2.0](chrome/) | v1.0.0 tested by the maintainer; v1.2.0 tested offline only; recommended | Google Chrome |
| [Desktop Application v0.3.0](desktop/) | Work in progress; reliability improvements needed | Windows / macOS |

The Chrome extension uses the already-open reservation page and the university portal's native controls. The desktop application remains available for development, but its high-traffic reservation workflow is not yet reliable.

## Chrome extension — recommended

1. Download and extract the [source archive](https://github.com/VictimPickle/UT-Dining-Desktop/archive/refs/heads/main.zip).
2. Open `chrome://extensions` in Chrome and enable **Developer mode**.
3. Click **Load unpacked** and select the extracted `chrome/` directory.
4. Sign in to the official dining portal and manually choose your restaurant, meal group, wallet and week.
5. Open the extension, select the desired lunch or dinner days (Saturday–Wednesday) and meals, and start the queue or choose five-minute waiting mode. Keep the reservation tab open. Use the stop button when needed.

See the [extension guide](chrome/README.md) for scope and limitations. No Python installation is required.

## Desktop application — experimental

See [desktop/README.md](desktop/README.md) for the Windows and macOS launchers, configuration and offline tests. All Python source code and tests are kept in the desktop directory.

## Repository layout

```text
.
├── chrome/      # Chrome extension and installation guide
├── desktop/     # Python / PySide6 application, launchers and tests
├── .gitignore
└── README.md
```

## Privacy and disclaimer

This is an independent community project, not affiliated with the University of Tehran. Use only your own account, comply with portal rules, and stop automated activity during prolonged errors or rate limiting. No HAR captures, credentials or session tokens are included.

**Successful reservation is not guaranteed under race conditions, high traffic, limited capacity or university portal errors.**
