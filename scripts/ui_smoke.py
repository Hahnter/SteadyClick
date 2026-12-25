"""Exercise the real Tk interface on Windows without generating mouse input."""
from pathlib import Path
import sys
import time
import tkinter as tk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steadyclick import winapi
from steadyclick.config import Settings, Step, Store
from steadyclick.ui.main import MainWindow
from steadyclick.ui.theme import Tooltip


def sizes(app, root):
    """Measurements that explain a layout failure on a machine we can't see."""
    return dict(content=app.run_controls.winfo_reqheight(), canvas=app.body_canvas.winfo_height(),
                window=root.winfo_height(), shell=app.shell.winfo_reqheight(),
                shell_actual=app.shell.winfo_height(),
                pages=[page.winfo_reqheight() for page in app.tab_pages], scale=app.scale,
                geometry=root.geometry(), work=winapi.work_area(root.winfo_rootx(), root.winfo_rooty()))


def open_sections(app, root):
    for card in app.cards:
        if card.name not in app.open_cards:
            app._toggle_card(card)
    root.update()


def check_speed(app, root):
    """Unit changes are exact, and presets set the speed."""
    for unit in ("minutes", "seconds", "actions/sec", "ms"):
        app.unit_box.set(unit)
        app._unit_changed()
        assert app._settings().interval_ms == 100, unit
    app.unit_box.set("minutes")
    app._unit_changed()
    app.vars["interval"].set("5")
    app._save_if_valid()
    assert app.store.current().interval_ms == 300_000
    assert "every 5 min" in app.run_summary.cget("text")
    app.unit_box.set("ms")
    app._unit_changed()
    app.preset_buttons[2][0].invoke()
    assert app.store.current().interval_ms == 50
    app.preset_buttons[1][0].invoke()
    assert app.vars["interval"].get() == "100"


class RecordingMouse(winapi.WindowsMouse):
    """The real cursor and windows, but presses are recorded instead of sent."""

    def __init__(self):
        self.presses = []

    def press(self, button):
        self.presses.append(self.position())

    def release(self, button):
        pass


def check_start_button(app, root):
    """Clicking Start in Follow mouse mode must not click SteadyClick itself."""
    def pump(done, what):
        end = time.monotonic() + 5
        while not done():
            assert time.monotonic() < end, f"Timed out: {what} ({app.status_label.cget('text')})"
            root.update()
            time.sleep(0.01)

    real, mouse = app.engine._mouse, RecordingMouse()
    before = mouse.position()
    app.engine._mouse = mouse
    root.attributes("-topmost", True)
    root.update()
    button = app.start_btn
    try:
        mouse.move(button.winfo_rootx() + button.winfo_width() // 2,
                   button.winfo_rooty() + button.winfo_height() // 2)
        assert mouse.over_app(*mouse.position()), "Own window not recognised under the cursor"
        button.invoke()
        pump(lambda: "Move the mouse" in app.status_label.cget("text"), "waiting over the app")
        settled = time.monotonic() + 0.5
        pump(lambda: time.monotonic() > settled, "settling")
        assert app.run_id is not None and not mouse.presses, "Clicked its own window"
        outside = root.winfo_rootx() + root.winfo_width() + 100, root.winfo_rooty() + 200
        mouse.move(*outside)
        pump(lambda: len(mouse.presses) >= 3, "clicking after leaving the app")
        assert set(mouse.presses) == {outside}, mouse.presses
    finally:
        app.engine.stop()
        pump(lambda: app.run_id is None, "stopping")
        assert app.engine.join(2)
        app.engine._mouse = real
        root.attributes("-topmost", app.vars["always_on_top"].get())
        mouse.move(*before)


def check_tooltip(app, root):
    tip = Tooltip(app.kit, app.start_btn, "Starts the run")
    tip.show()
    root.update()
    assert tip.win.winfo_ismapped()
    tip.hide()
    assert tip.win is None


def check_sections(app, root):
    """Advanced sections open, close and summarise; invalid ones say so."""
    app._select_tab(True)
    root.update()
    safety = next(card for card in app.cards if card.name == "Safety")
    assert not safety.content.winfo_ismapped()
    assert "Corners on" in safety.summary.cget("text")
    app._toggle_card(safety)
    root.update()
    assert safety.content.winfo_ismapped() and not safety.summary.cget("text")
    app._toggle_card(safety)
    app._select_tab(False)
    root.update()


def check_fields(app, root):
    """Invalid values are explained in place, and unused ones don't block a run."""
    app.vars["interval"].set("abc")
    app._save_if_valid()
    root.update()
    label = app.error_labels[app.base_speed_row]
    assert label.winfo_ismapped() and "number" in label.cget("text")
    assert not app.scrollbar.winfo_ismapped(), f"Basic needs scrolling with an error showing: {sizes(app, root)}"
    app.vars["interval"].set("5")
    app._save_if_valid()
    assert "cap" in label.cget("text")
    app.vars["interval"].set("100")
    app._save_if_valid()
    root.update()
    assert not label.winfo_ismapped()
    app.vars["x"].set("bad")  # Follow mouse doesn't use X
    assert app._settings().x == 0
    app.vars["x"].set("0")
    app.vars["time_limit_s"].set("bad")
    app._focus_problem()
    root.update()
    assert app.vars["show_advanced"].get(), "Hidden invalid field wasn't revealed"
    assert app.error_labels[app.time_row].winfo_ismapped()
    app.vars["time_limit_s"].set("0")
    app._select_tab(False)
    root.update()


def check_sequence_edits(app, root):
    """Edits survive moving to another step; invalid ones keep the step selected."""
    app.set_sequence([Step(1, 1), Step(2, 2)])
    app.open_editor()
    editor = app.editor
    root.update()
    editor.vars["x"].set("50")
    editor.tree.selection_set("1")
    root.update()
    assert app.sequence[0].x == 50 and editor.vars["x"].get() == "2"
    editor.vars["wait"].set("oops")
    editor.tree.selection_set("0")
    root.update()
    assert editor.selected() == 1 and editor.vars["wait"].get() == "oops"
    assert not editor.flush()
    editor.vars["wait"].set("75")
    editor.request_close()
    root.update()
    assert app.editor is None and app.sequence[1].delay_ms == 75
    app.set_sequence([])
    root.update()


def main():
    winapi.enable_dpi_awareness()
    root = tk.Tk()
    failures = []
    root.report_callback_exception = lambda *args: failures.append(args)
    app = MainWindow(root, Store(app=Settings(theme="dark")), save=lambda _: None)
    try:
        root.geometry("+20+20")
        root.update()
        assert app.profile_bar.winfo_ismapped()
        assert not app.xy_row.winfo_ismapped()
        assert not app.trigger_row.winfo_ismapped()
        assert not app.vars["show_advanced"].get()
        assert app.basic_repeat_row.winfo_ismapped()
        assert not app.repeat_row.winfo_ismapped()
        assert app.body_canvas.bbox("all")[3] <= app.body_canvas.winfo_height(), f"Basic needs scrolling: {sizes(app, root)}"
        assert not app.scrollbar.winfo_ismapped()
        check_speed(app, root)
        check_sections(app, root)
        check_tooltip(app, root)
        check_start_button(app, root)
        check_fields(app, root)
        check_sequence_edits(app, root)
        assert not app.position_radios[2].winfo_ismapped()
        assert not app.type_radios[2].winfo_ismapped()
        assert not app.advanced_notice.winfo_ismapped()
        assert app.start_btn.winfo_rooty() + app.start_btn.winfo_height() <= root.winfo_rooty() + root.winfo_height()
        app.vars["position"].set("Fixed")
        app._position_changed()
        root.update()
        assert app.xy_row.winfo_ismapped()
        app.vars["position"].set("Sequence")
        app._position_changed()
        root.update()
        assert not app.seq_row.winfo_ismapped()
        assert app.advanced_notice.winfo_ismapped()
        assert not app.base_speed_row.winfo_ismapped()
        app.vars["position"].set("Cursor")
        app._position_changed()
        app._select_tab(not app.vars["show_advanced"].get())
        open_sections(app, root)
        assert app.trigger_row.winfo_ismapped()
        assert app.position_radios[2].winfo_ismapped()
        assert app.type_radios[2].winfo_ismapped()
        assert not app.advanced_notice.winfo_ismapped()
        app.vars["randomize"].set(True)
        app._random_changed()
        app._select_tab(False)
        root.update()
        assert app.advanced_notice.winfo_ismapped()
        assert "random timing" in app.advanced_summary.cget("text")
        app.vars["burst_count"].set("invalid")
        app._reset_advanced()
        root.update()
        assert app.vars["burst_count"].get() == "1"
        assert not app.advanced_notice.winfo_ismapped()
        assert not app.vars["randomize"].get()
        app._select_tab(True)
        root.update()
        visible_windows = len(app._own_hwnds())
        app._open_settings()
        root.update()
        assert app.preferences_window.winfo_ismapped()
        assert len(app._own_hwnds()) == visible_windows + 1
        app.preferences_window.withdraw()
        root.update()
        assert len(app._own_hwnds()) == visible_windows
        app.run_id = 123
        app.run_settings = Settings()
        app._set_running_labels()
        app._set_running_labels()  # repeated updates must not lose original states
        assert str(app.interval_entry.cget("state")) == "disabled"
        assert app.tabs.tab(0, "state") == "disabled"
        app.run_id = None
        app._set_idle_labels()
        assert str(app.interval_entry.cget("state")) == "normal"
        assert str(app.trigger_box.cget("state")) == "readonly"
        assert app.tabs.tab(0, "state") == "normal"
        app._select_tab(not app.vars["show_advanced"].get())
        root.update()
        if "--screenshots" in sys.argv:
            from PIL import ImageGrab
            app.open_cards = {"Speed", "Click"}
            destination = Path("dist")
            destination.mkdir(exist_ok=True)
            for advanced, name in ((False, "screenshot.png"), (True, "screenshot-advanced.png")):
                if app.vars["show_advanced"].get() != advanced:
                    app._select_tab(not app.vars["show_advanced"].get())
                root.update()
                left, top = root.winfo_rootx(), root.winfo_rooty()
                work = winapi.work_area(left, top)
                assert top + root.winfo_height() <= work[3], "Window overlaps the taskbar"
                ImageGrab.grab(bbox=(left, top, left + root.winfo_width(), top + root.winfo_height())).save(destination / name)
        assert not failures, failures
        print("Real Tk UI checks passed; no mouse input generated.")
    finally:
        app.close()


if __name__ == "__main__":
    main()
