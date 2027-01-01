# Times Gate Studio

A Windows desktop dashboard for the **Divoom Times Gate II**. Studio renders five 128 × 128 images and decides which activities get space as you switch apps, start a print or receive an alert.

![Five examples rendered from simulated activity, including a print job and a game sharing the display](docs/Five-panel-examples.png)

[0.11.2 efficiency report](docs/EFFICIENCY-0112.md) · [Native LCD comparison](docs/efficiency/native.png) · [0.11.1 camera settings](docs/REVIEW-0111.md) · [Screen atlas](docs/SCREEN-ALLOCATION-011.md)

## Try it without the clock

Use Windows 10/11 x64 with Python 3.13 x64. In PowerShell, from the repository root, run the following commands.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe studio_app.py
```

Open **Simulator** and choose a scenario. Try a printer fault during gaming, then end the game. The warning stays in the printer's space during play and can expand into diagnostics when the game releases its screens. The five-panel preview works offline. **Use live inputs** and **Connect display** are separate choices.

## What goes on the display?

| Activity | Example cards |
|---|---|
| 3D printing | Animated characters, progress, time remaining, temperatures, model thumbnails, material changes and faults |
| Gaming | Session timer, resource use and optional Diablo IV load timing |
| AI tools | Foreground app, elapsed time and opt-in task status signals |
| Creative software | App focus, CPU/GPU load, render and export events from supported adapters |
| System | CPU, memory, GPU and available sensor alerts |
| Home Assistant | Selected events, weather, calendar and Bambu Lab telemetry |
| Productivity | App activity, calendar reminders and tasks |
| Personal | Clock, weather, calendar, tasks and pixel art |
| Uptime Kuma | Grouped outages, downtime and recovery |

The allocator protects at least one panel for active printing and two for a recognized game. Ordinary printer failures stay within the printer allocation. Only explicitly designated emergency events can override all five. [See how screens are assigned](docs/Screens.md).

## Connect a display

1. Begin with a restorable whole-device preset. Custom backgrounds cannot be reconstructed by Studio.
2. Check the device address in the Divoom app. This source snapshot uses **192.168.1.0/24** as its example LAN restriction. If you use another private subnet, adjust the matching checks in `setup.ps1`, `gate.py`, `panels.py`, `studio/device.py` and `studio/discovery.py` before pairing or building. Keep the restriction specific to your LAN.
3. Run `.\setup.ps1` in Windows PowerShell. Enter the clock address and its local token in the Windows credential dialog. Settings are stored under `%LOCALAPPDATA%\DivoomLAN` and `%LOCALAPPDATA%\TimesGateStudio`.
4. Choose **Connect display**. The clock fetches images from a temporary local HTTP server on your PC. Use a trusted private network and keep the ports off the public internet. Use **Disconnect** to restore the preset.

On a link error Studio falls back to fresh stills. After a stable period it automatically tests one animated panel and progressively restores eligible animations on scheduled refreshes. Quiet and still preferences take priority. See [recovery timing and diagnostics](docs/REVIEW-011.md).

## Integrations

Configure your own endpoints under **Connections**. Studio can read Moonraker, Home Assistant (including ha-bambulab), resin printer feeds and Uptime Kuma. Bambu Cloud can stay enabled. The companion scripts in [browser](browser/) provide optional local activity signals. App focus alone cannot confirm a running job. The desktop client uses its own LAN adapter. The standalone `gate.py` hardware diagnostic additionally expects a matching local Codex MCP installation.

For optional event snapshots, use the disabled Frigate template under Connections. It needs Home Assistant MQTT subscription access and object crops. See [snapshot behavior and outstanding checks](docs/REVIEW-011.md).

## Build and test

In a PowerShell session with the virtual environment activated, run these from the repository root.

```powershell
python -B -m unittest discover -s checks
python -B -m checks.regression
python -B -m checks.matrix
```

Run `.\build.ps1` for the full checks, animation validation and a portable PyInstaller folder under `dist\TimesGateStudio`. Run `python -B -m checks.acceptance` with Studio closed to test that build. The `checks/panel_*.py` and `checks/m1.py` scripts are opt-in hardware trials that can replace display content. Run them only on a paired device with a restorable preset.

## Project files

- [studio](studio/) contains the allocator, device transport, integrations, renderer and Windows controls.
- [assets/familiars](assets/familiars/) contains the runtime character packs. [Original artwork](artwork/) and [atlas generator](checks/atlas.cjs) support rebuilding the packs.
- [checks](checks/) contains the offline tests, Simulator render checks and optional hardware checks.
- [notices](notices/) contains third-party notices. The Blender helper carries its own license. This repository is an independent project. Divoom and Times Gate are trademarks of their respective owners.
