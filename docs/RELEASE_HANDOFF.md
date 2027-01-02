# SteadyClick 2.7.0 handoff

## 2.7.0 spot check, scroll, drag and repeat

`Step` gained `repeat`, `amount`, `to_x` and `to_y`, plus the `scroll_down`, `scroll_up`
and `drag` click types. A drag's `hold_ms` is how long it takes. Version 2.6.0 drops
scroll and drag steps when it opens them, and ignores repeats.
The spot check (`spot_guard`) compares a 15 x 15 pixel square with the first visit of the
same run. Nothing is saved. A spot may look different for up to half a second, so hover
and press effects don't stop a run. Spots are checked at most every 50 ms.
Touchpads send partial wheel turns, so recorded touchpad scrolling may not match exactly.
The source suite has 156 tests. Scrolling and dragging haven't been tested by hand on
Windows.

## 2.6.0 ready-made setups, resting and click lock

Setups are in `steadyclick/templates.py`. Rest to click is a fourth `position` value,
`Rest`, and needs a move before every click. That also keeps it from clicking Start or
Pause again. It may click SteadyClick's own buttons, so users can rest on Stop.
The countdown ring ignores the mouse and never covers the cursor.
Version 2.5.0 doesn't know `Rest` and opens those profiles as Follow mouse.
Click lock (`steadyclick/click_lock.py`) runs outside the engine and is released on
close, Esc, screen corners and when a run starts.
The source suite has 141 tests. Not tested by hand on Windows, or by anyone who relies
on resting to click.

## 2.5.0 clearer limits, alerts and security

`repeat_count`, `time_limit_s`, `start_delay_s` and `resume_after_s` are still saved as
zero when off, so settings files work in both directions. The checkboxes exist only in
the window (`OPTIONAL` in `steadyclick/ui/main.py`).

`requirements-build.txt` pins hashes for Python 3.14 on Windows x64. When changing a
version, update its hash too. `scripts/screenshot.py` takes the release screenshots
with Windows calls, so Pillow is gone.

`release.yml` now builds with read-only access and publishes from a second job. That
split hasn't run yet, so watch the first release.
`(0, 0)` counts as an unpicked fixed spot unless a target window is used.
The source suite has 128 tests. Not tested by hand on Windows.

Import both files in `.github/rulesets` under Settings > Rules > Rulesets. They make
`main` accept only pull requests that pass the Windows checks, and stop `v*` tags from
being moved or deleted. GitHub doesn't apply these files by itself.

## 2.4.0 mini view and sequence editing

The mini view (`steadyclick/ui/mini.py`) replaces the main window with a small bar.
It uses WS_EX_NOACTIVATE so clicking it doesn't take focus. During Follow mouse runs,
neither window closes while the cursor is on it, since that would expose whatever is
behind to the clicks. The Windows GUI check covers both swaps, focus and placement.
Steps gain an optional `name`; older versions ignore it. Undo lives in the editor.
The source suite has 118 tests. Not tested by hand with a physical mouse.

## 2.3.0 redesign

Advanced is split into collapsible sections with summaries (`steadyclick/summary.py`).
Speed gains presets and the `s` and `min` units; 2.2.0 does not recognise those two.
Invalid fields are marked in place, and fields the mode doesn't use can't block a run.
Follow-mouse runs wait while the cursor is over SteadyClick's own windows. The GUI
check covers this with the real cursor and window, recording presses instead of
sending them. The source suite has 110 tests.
No one has tested this version by hand with a physical mouse.

## 2.2.0 tab update

Basic and Advanced now share one settings model, with real notebook tabs.
Both tabs keep one compact window width, with scrolling for Advanced.
Every launch opens Basic without discarding existing profile options.
Advanced options that affect playback appear in a Basic notice. Reset advanced
keeps saved sequence steps and basic choices, and restores safety defaults.
Hotkeys moved into Settings. Tabs and reset lock during playback.
The Windows GUI smoke check covers both tabs, notices, reset and run locking.
Basic includes its repeat count in Click, and the check verifies it fits without scrolling.
The current source suite has 102 tests.
Config regression tests cover active-option detection and preservation during reset.

## Previous 2.1.1 safety update

## Scope

Review baseline: 592ed0cdb8f9183d62a78368eb28d3220b8a4ac1 (v2.1.0).
The review reproduced three safety inconsistencies: target-window cursor runs
could click elsewhere, bursts exceeded the individual-click speed cap, and
long actions overran time limits and delayed corner stopping.

## Implementation

- Engine checks target ownership/client bounds and safety conditions before
  each press and during waits inside actions. Interrupted holds release buttons.
- Each capped button press is at least 10 ms after the previous one.
- Run-time statistics now update when a run finishes, even mid-action.
- Statistics and speed controls use actions/sec consistently.
- Main options scroll; run buttons remain outside the scroll area.
- Profiles stay visible; appearance preferences moved into Settings.
- Additional timing, trigger and limit controls live under More options.
- Irrelevant coordinate and base-interval controls are hidden by position mode.
- Run settings lock until playback ends; repeated state updates preserve their
  original enabled/disabled states.
- Release ZIP includes the EXE, quick start, changelog, project license,
  third-party notices/license texts and an executable checksum.
- Workflow validates metadata, exercises real Tk widgets, launches the EXE,
  creates a ZIP and attests both downloadable binaries before publication.
- README screenshots are generated from the real Windows interface during
  release validation and published as release assets.

## Checks

The source suite has 97 tests, including new target confinement, burst spacing,
long-hold/time-limit, long-burst/time-limit and mid-hold interruption coverage.
Metadata checking and Python compilation are required before publication.
Windows CI also checks interface state changes and clean EXE launch/close.

These automated checks do not replace a physical Windows mouse/keyboard test.
Before a later release, manually check hold activation with the same/opposite
click button, multiple monitors, scaled displays, tray restoration, overlays
and administrator-level target programs.

## Release procedure

1. Update package version, Windows metadata, quick start, changelog and README links.
2. Open a pull request to main and wait for the Tests workflow to pass.
3. Merge the pull request. Changing version_info.txt triggers Release.
4. Release creates the matching tag only after all checks and packaging pass.
5. Confirm hashes, assets and provenance on the published release page.

A tag push still works when the tag already matches the checked-out metadata.
Do not replace a published tag or release binary silently; use a new version.
