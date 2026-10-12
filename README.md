# SteadyClick

A precise, private auto clicker for Windows. Set a speed, choose a spot, and press F6. Built with Python's Tkinter and [pynput](https://pynput.readthedocs.io/).

![SteadyClick window](docs/screenshot.png)

## Features

- Left, right, middle, Back (X1) and Forward (X2) buttons
- Single, double or triple clicks, or hold the button down for a set time
- Speed in milliseconds or clicks per second. Randomize it by up to a set amount, or pick each wait at random between two values.
- Measured speed while it runs: actual clicks per second, average interval and jitter
- Pause and resume without losing the count
- Delayed start, a click limit and a time limit, with what's left shown while it runs
- Click wherever the mouse is, at a fixed spot you pick on screen, or through a sequence of spots
- Sequences: add steps by picking spots or by recording your own clicks, then edit, reorder and set the wait after each step
- Hotkeys you can change, including combinations such as Ctrl+F6. F6 starts and stops, F7 pauses, and you can add separate Start and Stop keys. **Esc** always stops.
- Optionally start clicking by holding the left or right mouse button for a delay you choose, and stop by releasing it.
- Light and dark themes that follow Windows by default
- Settings saved automatically

**More options** widens the window and adds these:

- Profiles: keep several setups, switch between them, reset one to defaults, and import or export them as JSON files
- Burst: repeat each click several times in a row
- Spread: land each click up to a few pixels away from the target
- Put the mouse back where it was after each click
- Time limit
- Window targeting: tie clicks to one program's window. Positions are measured inside that window, so they still line up after it moves, and clicking waits while the window isn't in front.
- Corner failsafe: push the mouse into any corner of the screen it's on to stop
- Speed cap at 100 clicks per second, which you can turn off
- Pause when you move the mouse during a fixed-spot or sequence run. It resumes when you press Resume, or by itself once the mouse has rested for the number of seconds you set.
- Hide in the system tray when minimized

![SteadyClick with More options open](docs/screenshot-advanced.png)

The click counter counts individual clicks, so a double click adds two. "Stop after" counts actions, or full trips through the steps for a sequence.

## Recording a sequence

Choose **Sequence** under Position, click **Edit sequence**, then **Record**. Click wherever you want steps. SteadyClick notes each click's spot, button and timing, turns quick repeats into double or triple clicks and long presses into holds. Press **Esc** or **Stop recording** to finish. Clicks on SteadyClick's own windows aren't recorded.

Only mouse clicks are recorded. The recorder never records keys, and it stops listening as soon as you finish.

## Timing

SteadyClick schedules each click against a fixed timeline, so time spent clicking doesn't add up into drift. If Windows stalls the program, it picks up from the current time and skips the missed clicks. It never fires them all at once to catch up.

In testing on a Windows 11 PC, runs at 10, 50, 100 and 250 ms averaged within 0.1% of the target interval with under 1 ms of jitter. The numbers on your machine appear under the status line while it runs.

## Run from source

Requires Windows and Python 3.10 or newer.

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python run.py
```

Set the speed and options, then click **Start** or press **F6**. **F7** pauses and resumes. Press **Esc** at any time to stop. To click one spot, choose **Fixed spot**, click **Pick spot**, then click the target on screen (Esc cancels). **Show spot** marks the saved point for three seconds.

Global hotkeys and clicks may not reach programs running as administrator unless SteadyClick runs at the same level. Only one copy of SteadyClick runs at a time, so two copies can't both answer the same hotkey.

Under **Click**, set **Start while holding** to **Left** or **Right** and enter the
delay in milliseconds (default: 500 ms). Hold that physical button outside
SteadyClick's windows to start using your current speed, click button and other
settings. Release it to stop, including during a start delay or pause. The
trigger button can differ from the button used for generated clicks. Select
**Off** to disable this option; each profile remembers its own choice and delay.

Short presses and software-generated clicks don't activate this mode. Esc, Stop,
or reaching a run limit ends the run without restarting while you keep holding;
release and press again for another run. Holding doesn't start a run while editing
a sequence, recording, picking a spot, or editing hotkeys. Normal Start and hotkey
runs still work independently of the mouse hold. The existing **Start in** delay
also applies after the hold delay.

## Settings file

Settings and profiles live in `%APPDATA%\SteadyClick\settings.json`. For portable use, create an empty file named `SteadyClick.portable` next to `SteadyClick.exe`, and settings will be kept in `settings.json` in that folder instead.

Settings from version 1 are carried over as a profile named Default. Version 1 ran without high-DPI support, so on a scaled display its saved spot is converted to real screen pixels on first launch. Check it with **Show spot**.

## Build an executable

```powershell
.\.venv\Scripts\python -m pip install pyinstaller
.\.venv\Scripts\python -m PyInstaller --noconfirm SteadyClick.spec
```

The executable is written to `dist\SteadyClick.exe`. `requirements-build.txt` pins the exact versions used for releases.

## Releases

Releases are built by GitHub Actions from a version tag, not on a personal PC. Each release includes `SteadyClick.exe.sha256` and a signed build provenance attestation that ties the executable to the source commit and workflow that produced it. To check a download:

```powershell
gh attestation verify SteadyClick.exe --repo Hahnter/SteadyClick
```

## Development

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

The code is in the `steadyclick` package:

| Module | Purpose |
|--------|---------|
| `engine.py` | Click loop, sequences, pause and stop, limits and failsafes. No Tkinter, so it can be tested on its own. |
| `timing.py` | Speed conversion, the deadline scheduler and run statistics |
| `config.py` | Settings, profiles, validation, migration and storage |
| `recorder.py` | Turns recorded mouse clicks into sequence steps |
| `hotkeys.py` | Hotkey parsing and the keyboard listener |
| `winapi.py` | Windows calls: `SendInput`, cursor and monitors, DPI, finding windows |
| `icon.py` | The app icon, drawn in code |
| `ui/` | The main window, sequence editor, overlays and theme |

The engine releases every button it pressed on every exit path, including errors and closing the window mid-hold.

## Privacy

SteadyClick makes no network connections and collects no data. The only files it writes are its settings file and profiles you export. Exported profiles leave out the target window's title, because titles often name the open document.

To detect hotkeys it watches key presses system-wide. It compares each press to your hotkeys and then discards it. Keys are never stored, logged or sent anywhere.

## Notes

- Windows and some antivirus tools may warn about the downloaded `.exe` because it is unsigned and simulates mouse input. The full source is here, and you can build it yourself with the steps above.
- Use it responsibly. Many online games and services prohibit automated clicking.

## License

[MIT](LICENSE)
