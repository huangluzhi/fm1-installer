<div align="center">

# FM‑1 Installer

**A portable Windows firmware manager for the M‑VAVE FM‑1.**

[![Download Windows x64](https://img.shields.io/badge/Download-Windows%20x64-2ea87d?style=for-the-badge&logo=github)](https://github.com/huangluzhi/fm1-installer/releases/latest)
[![Tests](https://github.com/huangluzhi/fm1-installer/actions/workflows/test.yml/badge.svg)](https://github.com/huangluzhi/fm1-installer/actions/workflows/test.yml)
[![License MIT](https://img.shields.io/badge/License-MIT-72e1b7)](LICENSE)

**English** · [简体中文](README.zh-CN.md)

</div>

[![FM‑1 Installer on Windows with release checks complete and the OP dream 1.2.3 preview visible](docs/images/installer.png)](docs/images/installer.png)

See what an individual firmware preview looks like in [OP dream’s gallery](https://thefirmwarehub.com/firmware/opdream/).

## What you can do

| Feature | How it works |
| --- | --- |
| **Explore 29 firmware entries** | Check upstream releases, inspect source links, and click a firmware image to enlarge it. Includes [FM Lab](https://github.com/jsmith13/fm_lab). |
| **Check your flash chip** | The installer checks device compatibility before writing. Firmware stays unavailable on newer flash chips when compatibility is unconfirmed. |
| **Flash with a recovery path** | The installer verifies the package, saves a full flash backup, writes the firmware, verifies the result, and restarts the device. |

## Quick start

1. Download the Windows x64 ZIP from [Releases](https://github.com/huangluzhi/fm1-installer/releases/latest), extract the entire folder, and run `FM1 Installer.exe`.
2. Connect one FM‑1 using a USB data cable. Pick a firmware and check its compatibility. Preview images load on demand and are cached locally.
3. Click **安装最新版** (Install latest). Keep the device powered and connected until it restarts.

To restore, open **恢复备份** (Restore backup), choose a full backup from the same device, and keep its matching JSON file alongside it. Some firmware may require entering USB download mode as described by its author.

> **Verification:** Windows executable startup, firmware package checks, and simulated flashing have been verified. Flashing and recovery on physical hardware are still pending verification. The application interface is currently in Simplified Chinese.

## Build from source

On Windows x64 with Python 3.11:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe build.py
```

The build verifies the pinned M‑Flasher archive, packages the app, extracts and launches the resulting EXE for a smoke test, and writes the ZIP and SHA‑256 checksum to `dist/`. To run from source, put the upstream Windows `M-Flasher.exe` in `backend/` and run `python app.py`.

| File | Responsibility |
| --- | --- |
| [`app.py`](app.py) | UI, previews, and installation progress |
| [`sources.py`](sources.py) | Release discovery, caching, and package verification |
| [`device.py`](device.py) | Device detection, backups, and flashing |

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Third-party notices](THIRD_PARTY.md) · [MIT license](LICENSE)
