import json
import math
import os
from pathlib import Path
import tempfile
import unittest

from steadyclick import config
from steadyclick.config import (Settings, Step, Store, export_profile, from_dict, import_profile,
                                import_warnings, load_store, read_json, save_store,
                                store_from_dict, validate, without_warnings, write_json)


class ValidationTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        validate(Settings())

    def test_interval_bounds(self):
        validate(Settings(interval_ms=1.0))
        validate(Settings(interval_ms=3_600_000.0))
        for bad in (0.0, 0.5, 3_600_001.0, math.nan, math.inf, True, "100"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate(Settings(interval_ms=bad))

    def test_integer_fields_reject_bools_and_floats(self):
        for bad in (True, 1.5, "3"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate(Settings(repeat_count=bad))

    def test_choices(self):
        for button in config.BUTTONS:
            validate(Settings(button=button))
        with self.assertRaises(ValueError):
            validate(Settings(button="Pinky"))
        with self.assertRaises(ValueError):
            validate(Settings(click_type="quadruple"))

    def test_hotkeys(self):
        validate(Settings(toggle_hotkey="ctrl+shift+a", pause_hotkey=""))
        for bad in ("esc", "ctrl", "", "ctrl+ctrl+a"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate(Settings(toggle_hotkey=bad))
        with self.assertRaises(ValueError):
            validate(Settings(toggle_hotkey="f6", pause_hotkey="f6"))


class LoadingTests(unittest.TestCase):
    def test_v1_file_migrates(self):
        v1 = {"interval_ms": 250, "button": "Right", "clicks_per_action": 2, "randomize": True,
              "variance_ms": 30, "start_delay_s": 3, "repeat_count": 10, "position": "Fixed",
              "x": -1200, "y": 40, "hotkey": "f8", "always_on_top": True}
        s = from_dict(v1)
        self.assertEqual(s.interval_ms, 250.0)
        self.assertEqual(s.click_type, "double")
        self.assertEqual(s.toggle_hotkey, "f8")
        self.assertEqual((s.button, s.x, s.y, s.always_on_top), ("Right", -1200, 40, True))

    def test_bad_fields_fall_back_individually(self):
        s = from_dict({"schema": 2, "interval_ms": -5, "button": "Middle", "x": "lots"})
        self.assertEqual(s.interval_ms, Settings().interval_ms)
        self.assertEqual(s.button, "Middle")
        self.assertEqual(s.x, 0)

    def test_hotkey_collision_resets_hotkeys_only(self):
        s = from_dict({"schema": 2, "toggle_hotkey": "f9", "pause_hotkey": "f9", "x": 5})
        self.assertEqual((s.toggle_hotkey, s.pause_hotkey), ("f6", "f7"))
        self.assertEqual(s.x, 5)

    def test_unknown_fields_and_non_dicts_are_ignored(self):
        self.assertEqual(from_dict({"schema": 99, "future": 1}), Settings())
        self.assertEqual(from_dict([1, 2, 3]), Settings())
        self.assertEqual(from_dict(None), Settings())

    def test_v2_coordinates_scale_to_real_pixels(self):
        s = from_dict({"schema": 2, "position": "Fixed", "x": 800, "y": -400}, legacy_scale=1.25)
        self.assertEqual((s.x, s.y), (1000, -500))
        s = from_dict({"schema": 3, "x": 800}, legacy_scale=1.25)
        self.assertEqual(s.x, 800)

    def test_sequence_drops_only_bad_steps(self):
        s = from_dict({"schema": 3, "sequence": [
            {"x": 1, "y": 2}, {"x": "bad"}, "junk", {"x": 3, "y": 4, "button": "Back",
                                                  "click_type": "hold", "hold_ms": 250}]})
        self.assertEqual(s.sequence, (Step(1, 2), Step(3, 4, "Back", "hold", 250)))
        self.assertEqual(from_dict({"schema": 3, "sequence": "nope"}).sequence, ())


class StoreTests(unittest.TestCase):
    def test_flat_file_becomes_default_profile(self):
        store = store_from_dict({"schema": 2, "interval_ms": 40.0, "always_on_top": True})
        self.assertEqual(store.names(), ["Default"])
        self.assertEqual(store.current().interval_ms, 40.0)
        self.assertTrue(store.current().always_on_top)

    def test_profiles_keep_their_own_setup_but_share_app_prefs(self):
        store = Store()
        store.update(Settings(interval_ms=50.0, toggle_hotkey="f8"))
        store.add("Fast", Settings(interval_ms=20.0))
        store.active = "Fast"
        self.assertEqual(store.current().interval_ms, 20.0)
        self.assertEqual(store.current().toggle_hotkey, "f8")
        self.assertEqual(store.compose("Default").interval_ms, 50.0)

    def test_names(self):
        store = Store()
        with self.assertRaises(ValueError):
            store.add("default", Settings())  # case-insensitive clash
        for bad in ("", "   ", "x" * 41, "bell\x07"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                store.add(bad, Settings())
        self.assertEqual(store.add("  Game   A ", Settings()), "Game A")
        self.assertEqual(store.unique_name("Game A"), "Game A 2")
        store.rename("Game A", "Game B")
        self.assertIn("Game B", store.profiles)
        store.active = "Game B"
        store.delete("Game B")
        self.assertEqual(store.active, "Default")
        with self.assertRaises(ValueError):
            store.delete("Default")

    def test_bad_profile_entries_are_skipped(self):
        store = store_from_dict({"schema": 3, "active": "Gone", "app": [],
                                 "profiles": {"Good": {"x": 9}, "": {}, "nul\x00": {},
                                              "good": {"x": 1}}})
        self.assertEqual(store.names(), ["Good"])
        self.assertEqual(store.active, "Good")
        self.assertEqual(store.current().x, 9)

    def test_export_import(self):
        name, s = import_profile(export_profile("Work", Settings(sequence=(Step(5, 6),))))
        self.assertEqual((name, s.sequence), ("Work", (Step(5, 6),)))
        exported = export_profile("Work", Settings(window_exe="excel.exe", window_title="Taxes.xlsx"))
        self.assertEqual(exported["settings"]["window_title"], "")
        self.assertEqual(exported["settings"]["window_exe"], "excel.exe")
        for bad in ({}, [], {"steadyclick_profile": 2, "settings": {}}, {"settings": {}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                import_profile(bad)

    def test_round_trip_and_corrupt_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sub" / "settings.json"
            store = Store()
            store.update(Settings(interval_ms=33.3, click_type="hold", hold_ms=400,
                                  sequence=(Step(1, 2), Step(3, 4, delay_ms=0))))
            store.add("Other", Settings(position="Sequence"))
            save_store(store, path)
            self.assertEqual(json.loads(path.read_text())["schema"], config.SCHEMA)
            loaded = load_store(path)
            self.assertEqual(loaded.current(), store.current())
            self.assertEqual(loaded.compose("Other").position, "Sequence")
            for junk in ("{not json", "[" * 100_000):
                path.write_text(junk, encoding="utf-8")
                self.assertEqual(load_store(path).names(), ["Default"])
            path.write_bytes(b" " * (config.MAX_FILE_BYTES + 1))
            self.assertEqual(load_store(path).current(), Settings())
            self.assertEqual(load_store(Path(folder) / "missing.json").current(), Settings())


class UntrustedFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_huge_numbers_fall_back(self):
        raw = json.loads('{"schema": 3, "interval_ms": 1' + "0" * 400 + ', "x": 1' + "0" * 400 + "}")
        self.assertEqual(from_dict(raw), Settings())

    def test_hostile_files_never_crash_loading(self):
        path = self.folder / "settings.json"
        for data in (b"\xff\xfe", b"[" * 100_000, b"1" * 5000, b'{"schema": 3, "profiles": [1]}',
                     b'{"schema": 3, "profiles": {"A": {}}, "active": []}',
                     b" " * (config.MAX_FILE_BYTES + 1)):
            path.write_bytes(data)
            with self.subTest(data=data[:40]):
                self.assertIsInstance(load_store(path), Store)

    def test_size_limit(self):
        path = self.folder / "big.json"
        path.write_bytes(b" " * (config.MAX_FILE_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "too large"):
            read_json(path)

    def test_malformed_window_title_can_still_be_saved(self):
        path = self.folder / "settings.json"
        store = Store(profiles={"A": Settings(window_title="bad \ud800 title")}, active="A")
        save_store(store, path)
        self.assertEqual(load_store(path).profiles["A"].window_title, "bad \ud800 title")

    def test_saving_leaves_other_files_alone(self):
        other = self.folder / "profile.tmp"
        other.write_text("mine")
        write_json(self.folder / "profile.json", {"name": "Été"})
        self.assertEqual(read_json(self.folder / "profile.json"), {"name": "Été"})
        self.assertEqual(other.read_text(), "mine")
        with self.assertRaises(TypeError):
            write_json(self.folder / "profile.json", object())
        self.assertEqual(sorted(os.listdir(self.folder)), ["profile.json", "profile.tmp"])

    def test_risky_imports_are_named_and_can_be_declined(self):
        self.assertEqual(import_warnings(Settings()), [])
        risky = Settings(speed_guard=False, trigger_button="Left", x=5)
        self.assertEqual(len(import_warnings(risky)), 2)
        self.assertEqual(without_warnings(risky), Settings(x=5))


if __name__ == "__main__":
    unittest.main()
