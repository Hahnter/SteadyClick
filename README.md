# SteadyClick

A compact Windows auto clicker with precise timing and a clear stop control. Built with Python's Tkinter and [pynput](https://pynput.readthedocs.io/).

![SteadyClick window](docs/screenshot.png)

## Features

- Left, right, or middle button; single or double click
- Interval in milliseconds with optional random variance
- Delayed start and a repeat limit, or run until stopped
- Click wherever the mouse is, or at a fixed spot you pick and preview with **Show spot**
- Changeable global toggle hotkey (default **F6**) and **Esc** to stop
- Optional always-on-top window
- Settings saved automatically in `%APPDATA%\SteadyClick\settings.json`

The click counter counts individual mouse clicks. A double-click action adds two. The repeat limit counts actions.

## Run from source

Requires Windows and Python 3.10 or newer.

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python steadyclick.py
```

Set the speed and options, then click **Start** or press **F6**. Press **Esc** at any time to stop. To click one spot, choose **Fixed spot**, click **Pick spot**, then click the target on screen (Esc cancels). **Show spot** marks the saved point on screen for three seconds so you can check it before starting.

Global hotkeys and clicks may not work in elevated applications unless SteadyClick runs at the same privilege level. Windows can also limit the effective speed at very short intervals.

## Build an executable

```powershell
.\.venv\Scripts\python -m pip install pyinstaller
.\.venv\Scripts\python -m PyInstaller --noconfirm SteadyClick.spec
```

The standalone executable is written to `dist\SteadyClick.exe`. Build output and the virtual environment are ignored by Git, so publish the exe as a GitHub Release asset.

## Development

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
```

The program uses the Windows mouse API for clicks. Its worker and hotkey listener pass messages to the Tkinter main thread through a queue, keeping UI updates on the main thread.

## Privacy

SteadyClick makes no network connections and collects no data. The only file it writes is its settings file.

## Notes

- Windows and some antivirus tools may warn about the downloaded `.exe` because it is unsigned and simulates mouse input. The full source is here, and you can build it yourself with the steps above.
- Use it responsibly. Many online games and services prohibit automated clicking.

## License

[MIT](LICENSE)
