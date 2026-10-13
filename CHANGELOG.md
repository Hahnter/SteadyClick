# Changelog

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
