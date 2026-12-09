# Mouse Interaction Automator

A Python desktop application for configurable random scrolling and single mouse clicks within user-selected screen regions. The application provides a Tkinter interface, global keyboard shortcuts, an optional automatic stop timer, saved settings, and a Windows installer.

## What's new in v1.2.0

- Define **multiple click regions**, using separate Add, Edit, and Remove controls.
- Define optional **click exclusion zones**, which block clicks but still allow scrolling. Each cycle still clicks once at a valid position; excluded positions never consume or cancel a click.
- Random points are sampled uniformly across the combined regions; overlapping regions count only once, and larger regions receive proportionally more clicks.
- When adding or editing a region, existing click areas have **blue outlines** and exclusion zones have **red outlines**.
- Add an optional **automatic stop timer** with hours and minutes, and a live `HH:MM:SS` countdown. The timer counts only while automation is running, pauses with the application, and stops the current cycle as soon as the limit is reached.
- Automatically save and restore regions, timing ranges, and timer configuration across launches.
- Change the default **wait after click** to **10–180 seconds**. The separate **wait after scroll** remains **0.8–1.8 seconds** by default.
- Set **Wait after scroll** minimum and maximum to **0** to click without an added scroll delay, or use `0` as one end of a randomized delay range. Both scroll amounts can also be **0** to disable scrolling entirely (including the after-scroll wait), while continuing to click normally.

## Features

- One random scroll, when enabled, followed by exactly one random left click per cycle.
- Independently randomized scrolling and clicking positions across all click regions.
- Random scroll direction and amount, with configurable timing intervals.
- Optional exclusion zones for clicking; scrolling may still occur inside excluded zones.
- Main-screen region selection, with at least one valid click region required before starting.
- Input validation that prevents starting if exclusion zones cover every usable click position; partially excluded regions still produce one valid click per cycle.
- Global hotkeys, an emergency fail-safe, and a graphical settings interface.
- Standard Windows system tray mode with an `MIA` icon, an Open/Stop/Quit menu, and no popup when the automatic timer expires.
- Windows installation workflow with app-specific Python dependencies and desktop / Start Menu shortcuts.

## Technologies

- Python 3.10+
- Tkinter for the application interface
- PyAutoGUI for mouse movement, clicking, and scrolling
- pynput for global keyboard shortcuts
- pystray for the system tray menu
- Pillow for creating the tray icon
- PowerShell and Windows batch scripts for installation

## Installation

### Windows installer

1. Download the **v1.2.0 Windows installer ZIP** from the GitHub **Releases** page when published.
2. Extract **all** files into a folder. Do not run `Install.cmd` from inside the ZIP preview.
3. Double-click `Install.cmd` and follow any prompts.
4. Launch the application from the **MIA** desktop shortcut or **Mouse Interaction Automator** in the Start Menu.

The installer checks for Python 3.10+ with Tkinter, using Windows Package Manager (`winget`) to install Python 3.13 if needed. It creates a virtual environment inside the application's directory, installs the dependencies, copies both Python modules, and creates shortcuts. Re-running the installer updates the application without deleting its saved configuration.

**Requirements:** Windows 10/11; internet access for missing dependencies; `winget` when Python needs to be installed. This is a script-based installer, not a compiled executable.

### Manual Python setup

Install Python 3.10+ with Tkinter. Download or clone the source repository, then run the following commands from its root folder.

**Windows:**

```powershell
py -m pip install -r requirements.txt
py mouse_interaction_automator.py
```

**macOS:**

```bash
python3 -m pip install -r requirements.txt
python3 mouse_interaction_automator.py
```

On macOS, Accessibility permissions may be needed for keyboard and mouse control. macOS and Linux GUI / tray behaviour has not been verified; the bundled installer is Windows-only.

## Usage

1. Under **Click regions**, choose **Add**, draw a rectangle, and repeat as needed. At least one region is required.
2. Optionally, under **Click exclusion zones**, choose **Add** to draw areas where clicks must not occur. Select a list item to **Edit** or **Remove** it.
3. Adjust the random scroll amount and separate wait ranges. Set both **Wait after scroll** values to `0` for no additional delay between scrolling and clicking. To disable scrolling entirely, set both scroll amounts to `0` (no scrolling or after-scroll delay).
4. Optionally check **Enable automatic stop**, then specify hours and minutes greater than zero.
5. Click **Start** (or use the shortcut). If scrolling is enabled, the application scrolls at a random position and waits. It then clicks exactly once at a valid coordinate outside all exclusion zones, waits, and repeats. With scrolling disabled, it goes directly to the click.
6. Pause, resume, or stop the process as necessary. Configuration editing is disabled while running or paused and is restored after stopping.

Blue rectangles identify click regions and red rectangles identify exclusion zones while drawing a region. Exclusion zones always override clicking, including where regions overlap. Areas covered by multiple click regions do not receive extra weighting. The app samples directly from the remaining allowed coordinates, so a blocked area never uses up a click cycle. If exclusions eliminate all valid click positions, Start is rejected with an error instead of running.

### Shortcuts

| Action | Shortcut |
| --- | --- |
| Start / Pause / Resume | `Ctrl + Shift + S` |
| Stop | `Ctrl + Shift + Q` |
| Emergency PyAutoGUI fail-safe | Move pointer to a corner of the primary display |

### Automatic stop timer

The timer is **off by default**. When enabled, specify a duration from **1 minute** to **999 hours and 59 minutes** using separate Hours and Minutes fields (minutes must be 0–59). The timer begins with **Start**, pauses with the automation, and resumes with it. The remaining duration appears in `HH:MM:SS` format.

When the countdown reaches zero, the app stops the automation without completing any remaining click in the cycle. The settings window stays open if visible. If the app is minimized to the tray, **no notification or popup appears**; reopening the window shows a status message that the timer expired. Starting a new session resets the timer to its configured duration.

### Saved settings

Timing ranges, click regions, exclusion zones, and the optional timer's checkbox, hours, and minutes are automatically saved. The remaining countdown itself is **not saved**.

On Windows, settings are stored in:

```text
%LOCALAPPDATA%\RandomScrollClick\config.json
```

The same app data directory is retained by a normal reinstall/update and removed when the application is uninstalled. On macOS, settings are stored under `~/Library/Application Support/MouseInteractionAutomator/`.

If the **primary screen's dimensions change**, all saved click regions and exclusion zones must be drawn again. Timing and timer settings are preserved. Only the primary display is currently supported.

### Run in background (Windows)

Click **Run in Background (System Tray)** to hide the settings window from the main taskbar and keep the app accessible through its MIA tray icon. The tray menu can open the main window, stop automation, or quit. Global shortcuts continue working. Running the application in the background does not hide its process from Windows or monitoring tools.

## Updating and uninstalling (Windows)

For an update, close the application, extract the newer installer ZIP, and run `Install.cmd` again. This updates source files and checks the dependencies without clearing saved settings.

To uninstall, close the application and run `Uninstall.cmd`. It removes the installed application files, settings, and application shortcuts, but does not uninstall a separately installed copy of Python.

## Testing

The region-sampling and timer logic have automated unit tests that do not require a graphical desktop:

```powershell
py -m unittest discover -s tests -v
```

## Project files

| File | Purpose |
| --- | --- |
| `mouse_interaction_automator.py` | Tkinter GUI, region editor, input handling, automation, and tray |
| `automation_core.py` | Exact allowed-coordinate sampling and pause-aware countdown timer |
| `requirements.txt` | Python dependencies |
| `Install.cmd` / `install.ps1` | Windows installer |
| `Uninstall.cmd` / `uninstall.ps1` | Windows uninstaller |
| `app.ico` | Desktop shortcut and window icon |
| `tests/` | Unit tests for geometry and timer logic |
| `.gitignore` | Version control exclusions |

## Limitations and responsible use

- The interactive region selector supports the **primary display**, not a multi-monitor desktop.
- Moving or resizing windows can change what is under a selected coordinate, even if the same coordinates are used.
- The stop timer is checked frequently but cannot interrupt an operating-system mouse call already in progress.
- Windows GUI installation and system-tray operation should be tested on a Windows machine before publishing this release as stable.
- Use automated input only in workflows and applications where automation is permitted.
