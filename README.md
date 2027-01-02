# SteadyClick

A simple auto clicker for Windows. Choose a speed and a spot, then press F6.

Use it to rest your hand, get through long lists, turn pages, test software or play
idle games.

![SteadyClick main screen](https://github.com/Hahnter/SteadyClick/releases/download/v2.7.0/screenshot.png)

## Download

1. Get the **Windows x64 ZIP** from the [latest release](https://github.com/Hahnter/SteadyClick/releases/latest).
2. Extract it and open `SteadyClick.exe`. There's nothing to install.

Works on 64-bit (x64) Windows 10 and 11. The EXE isn't code-signed, so Windows
may show a warning. You can [check your download](#check-your-download) first.

## Quick start

1. Choose a **Speed**.
2. Choose **Follow mouse** to click wherever the mouse is, or **Fixed spot** and then
   **Pick spot** to click one place.
3. Press **F6** to start and **F6** again to stop.

| Key | What it does |
| --- | --- |
| **F6** | Start or stop |
| **F7** | Pause or resume |
| **Esc** | Stop, always |

To stop automatically, check **Stop after** and enter a number. The sentence above
**Start** always says what will happen.

## Do more

**Start with a ready-made setup.** Choose **+ New**, then a setup:

- **Click through a list** clicks a button such as Next every 2 seconds, 10 times.
- **Turn pages** clicks every 30 seconds.
- **Test a button** clicks 1,000 times, quickly.
- **Rest to click** clicks for you when you stop moving the mouse.

The first three ask you to click the button once, then only click inside that window.
**Click through a list** also stops if the button looks different.

**Click without pressing.** With **Rest to click**, move the mouse to where you want to
click and keep it still. A ring shows the time left. Move again for the next click. To
stop, rest on **Stop**. Resting doesn't work while paused, so press F7 to resume. If it's
hard to keep the mouse still, raise **Ignore** in **Advanced > Position**.

**Hold the button for you.** In **Settings > Hotkeys**, set a key for **Click lock**. Press
it to hold the mouse button down, and again to let go. Esc and screen corners also let go.

**Click several spots.** Choose **Click several spots** under Position. Add each spot
with **Add step**, or choose **Record** and do them yourself. Press Esc to finish
recording.

Each step can click, hold, scroll or drag, and has its own wait. Set **Repeat** to do a
step several times before the next one. To change several steps at once, select them with
Ctrl or Shift, or press Ctrl+A for all of them. To reorder steps, drag them in the list.

**Save setups.** Choose **+ New** to make a profile. Each profile saves its own setup.
The **•••** menu can rename, copy, share or delete it. You can also switch profiles from
the mini view and the tray icon.

**Use less space.** **Mini view** shrinks the window to a small bar that stays on top.

**Get an alert.** In **Settings**, turn on **Alert me when a run ends**. You can also
change the hotkeys and theme there.

## Advanced

The **Advanced** tab has everything else. Click a heading to open it.

![SteadyClick Advanced tab](https://github.com/Hahnter/SteadyClick/releases/download/v2.7.0/screenshot-advanced.png)

| Option | What it does |
| --- | --- |
| **Randomize** | Varies the wait between clicks |
| **Triple**, **Hold** | Clicks three times, or holds the button down |
| **Burst** | Clicks several times in a row |
| **Start on hold** | Starts while you hold a mouse button and stops when you let go |
| **Variation** | Clicks at random near the spot |
| **Stop if the spot changes** | Stops if a spot no longer looks the way it did on the first click |
| **Target window** | Clicks only inside one program's window |
| **Run limits** | Stops after a number of clicks or seconds, or waits before starting |
| **Safety** | Screen-corner stop, speed cap and pausing when you move the mouse |

Basic tells you if an advanced option is on. **Reset** turns those options off and
restores the safety defaults. Your saved steps are kept.

## Good to know

- To stop quickly, press **Esc** or push the mouse into a corner of the screen.
- SteadyClick never clicks its own window with **Follow mouse**. Clicking starts when
  the mouse leaves it.
- A double-click or a burst counts as one toward the speed and the limit. For a
  sequence, the limit counts full loops.
- **Stop if the spot changes** checks click steps only, not scrolling or drags. It can also
  stop if the button itself changes, for example when it turns gray.
- The time limit doesn't count the start delay, pauses or time spent waiting for a window.
- With a target window, the run stops if the mouse leaves the window or something
  covers the spot.
- If clicks don't work in a program that runs as administrator, run SteadyClick as
  administrator too.
- Some games and services don't allow auto clickers.

## Settings and privacy

SteadyClick never connects to the internet and collects no usage data. To detect
hotkeys, it checks each key you press and then forgets it. Keys are never saved or sent.

**Stop if the spot changes** looks at a small square of the screen around each spot. The
picture stays in memory and is never saved or sent.

Settings are saved in `%APPDATA%\SteadyClick\settings.json`. To keep them beside the EXE
instead, create an empty file named `SteadyClick.portable` in the same folder.

Shared profiles leave out window titles. If a profile you import turns off the speed
cap or starts on a mouse hold, SteadyClick asks first.

## Check your download

Compare the hash with `SHA256SUMS.txt` from the same release:

```powershell
Get-FileHash .\SteadyClick-2.7.0-windows-x64.zip -Algorithm SHA256
```

Or use [GitHub CLI](https://cli.github.com/) to confirm that GitHub built it from this
repository:

```powershell
gh attestation verify SteadyClick-2.7.0-windows-x64.zip --repo Hahnter/SteadyClick
```

## More

- [What's new](CHANGELOG.md)
- [Run from source, build and test](docs/BUILDING.md)
- [Code signing policy](docs/CODE_SIGNING.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

SteadyClick is free under the [MIT License](LICENSE).
