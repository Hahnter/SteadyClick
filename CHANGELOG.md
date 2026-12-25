# Changelog

## Unreleased

- Mini view: a small bar that stays on top with the status, Pause and Stop. Open it
  from the main window, or have Settings switch to it whenever a run starts. It
  moves off spots about to be clicked and doesn't take focus from other programs.
- Sequence editor: undo and redo, drag to reorder, and keyboard shortcuts.
- Steps can have names. Show all numbers every step on the screen.
- Spot markers close when a run starts, so they can't receive the clicks.

## 2.3.0

- A sentence above Start describes what the current setup will do.
- Advanced is split into sections that open and close. Closed ones show a summary.
- Speed presets, and intervals in seconds or minutes.
- Profiles moved beside the title, with + New and a ••• menu.
- Fields line up, the advanced notice fits one line, and labels have tooltips.
- The selected tab now stands out; before, the other tab looked selected.
- Follow mouse never clicks SteadyClick's own window. After you click Start, the
  run waits until the cursor leaves the window. Target-window runs are unchanged.
- Invalid values turn red with the reason below. Start opens and selects the field.
- Invalid values in fields the current mode doesn't use no longer block a run.
- Sequence step edits save automatically. Save step is gone.
- The scrollbar appears only when there is more to see.

## 2.2.0

- Replaced More options with Basic and Advanced tabs. New sessions open on Basic.
- Basic shows speed, mouse button, single/double click, position and repeat count.
- Advanced contains sequences, triple clicks, holds and additional run controls.
- Basic lists active advanced options, with Open Advanced and Reset advanced actions.
- Reset preserves saved sequence steps and basic choices while restoring safety defaults.
- Moved hotkey editing into Settings. Status, profiles and run buttons stay visible.
- Corrected the safety-cap label to individual clicks/sec.
- Updated documentation, Windows GUI checks and screenshots for the tab layout.

## 2.1.1

### Fixed
- Target-window runs stop if the cursor leaves the window or a click lands
  outside its client area. Covered windows cannot receive stray clicks.
- The 100 clicks/sec cap now applies to individual clicks in bursts too.
- Time limits and screen-corner stopping interrupt long holds and bursts.
- Measured speed is labeled actions/sec, matching the scheduling interval.
- Sequence mode explains that each step supplies its own click settings.

### Changed
- A simpler main screen with extra controls under More options.
- Profiles stay visible; theme and tray options live in Settings.
- Coordinates appear only for fixed spots. Sequence mode hides the base interval.
- Scrollable options keep Start, Pause and Stop accessible on short screens.
- Run settings lock during playback. Detailed statistics are optional.
- Windows x64 ZIP download includes quick-start instructions and licenses.
- Release builds check version metadata and launch the packaged interface
  before publishing. Checksums cover the executable and ZIP.

## 2.1.0
- Added mouse-hold activation under Click: choose Left or Right and a delay
  (500 ms by default). Release the physical button to stop.
- Profiles remember the trigger button and delay. Existing profiles default to Off.
- Esc, Stop and run limits require a fresh press before another hold-triggered run.

## 2.0.0
- Added profiles, sequences and mouse-click recording.
- Added pause/resume, window targeting, bursts, position variation and run limits.
- Added timing statistics, themes and optional tray minimization.
