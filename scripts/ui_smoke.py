"""Exercise the real Tk interface on Windows without generating mouse input."""
from pathlib import Path
import sys
import time
import tkinter as tk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steadyclick import winapi
from steadyclick.config import Settings, Step, Store
from steadyclick.engine import looks_different
from steadyclick.templates import TEMPLATES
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
    for unit in ("minutes", "seconds", "per second", "milliseconds"):
        app.unit_box.set(unit)
        app._unit_changed()
        assert app._settings().interval_ms == 100, unit
    app.unit_box.set("minutes")
    app._unit_changed()
    app.vars["interval"].set("5")
    app._save_if_valid()
    assert app.store.current().interval_ms == 300_000
    assert "every 5 min" in app.run_summary.cget("text")
    app.unit_box.set("milliseconds")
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


def pump(root, done, what, seconds=5):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, f"Timed out: {what}"
        root.update()
        time.sleep(0.01)


def check_mini_view(app, root):
    """The mini view swaps in without taking focus or exposing what's behind it."""
    app.enter_mini()
    root.update()
    mini = app.mini
    assert mini.win.winfo_ismapped() and not root.winfo_ismapped()
    if winapi.IS_WINDOWS:
        hwnd = winapi.user32.GetParent(mini.win.winfo_id())
        assert winapi.user32.GetForegroundWindow() != hwnd, "Mini view took focus"
        assert hwnd in app._own_hwnds()
        rect = winapi.window_rect(hwnd)
        assert winapi.over_app(rect[0] + 5, rect[1] + 5)
    app.leave_mini()
    root.update()
    assert app.mini is None and root.winfo_ismapped()

    real, mouse = app.engine._mouse, RecordingMouse()
    before = mouse.position()
    app.engine._mouse = mouse
    root.attributes("-topmost", True)
    app.vars["mini_view"].set(True)
    root.update()
    try:
        # Follow mouse: the main window stays until the cursor has left it.
        mouse.move(app.start_btn.winfo_rootx() + 20, app.start_btn.winfo_rooty() + 10)
        app.start_btn.invoke()
        pump(root, lambda: "Move the mouse" in app.status[0], "waiting over the app")
        assert app.mini is None and app.mini_pending and not mouse.presses
        outside = root.winfo_rootx() + root.winfo_width() + 60, root.winfo_rooty() + 60
        mouse.move(*outside)
        pump(root, lambda: app.mini is not None, "switching to the mini view")
        root.update()
        assert not app.mini.contains(*outside), "Mini view opened under the cursor"
        assert set(mouse.presses) == {outside}
        # Open must not uncover what's behind the bar while the cursor is on it.
        button = app.mini.open_btn
        spot = button.winfo_rootx() + 5, button.winfo_rooty() + 5
        mouse.move(*spot)
        pump(root, lambda: "Move the mouse" in app.status[0], "waiting over the mini view")
        button.invoke()
        settled = time.monotonic() + 0.3
        pump(root, lambda: time.monotonic() > settled, "settling")
        assert app.mini is not None and spot not in mouse.presses
        mouse.move(*outside)
        pump(root, lambda: app.mini is None, "closing the mini view")
        app.toggle()
        pump(root, lambda: app.run_id is None, "stopping")
        # Fixed spot: the bar avoids it, and the result stays in the bar.
        work = winapi.work_area(root.winfo_rootx(), root.winfo_rooty())
        app.mini_pos = None
        corner = work[2] - 60, work[3] - 40
        app.vars["position"].set("Fixed")
        app.vars["x"].set(str(corner[0]))
        app.vars["y"].set(str(corner[1]))
        app.optional_on["repeat_count"].set(True)
        app.vars["repeat_count"].set("2")
        app._position_changed()
        mouse.presses.clear()
        app.toggle()
        assert app.mini is not None and not app.mini.contains(*corner)
        pump(root, lambda: app.run_id is None, "finishing")
        assert mouse.presses == [corner] * 2
        assert "Finished" in app.mini.status.cget("text")
        assert app.mini.count.cget("text") == "2 clicks"
        assert app.mini.start_btn.cget("text") == "Start"
        app.leave_mini()
    finally:
        app.engine.stop()
        assert app.engine.join(2)
        app.engine._mouse = real
        for name, value in (("position", "Cursor"), ("x", "0"), ("y", "0"),
                            ("repeat_count", "100"), ("mini_view", False)):
            app.vars[name].set(value)
        app.optional_on["repeat_count"].set(False)
        app._position_changed()
        root.attributes("-topmost", app.vars["always_on_top"].get())
        mouse.move(*before)
        root.update()


def check_sequence_tools(app, root):
    """Names, undo, dragging and the numbered markers."""
    first, second, third = (Step(100 * i, 200, delay_ms=5) for i in (3, 4, 5))
    app.set_sequence([first, second, third])
    app.open_editor()
    editor, tree = app.editor, app.editor.tree
    root.update()
    editor.vars["name"].set("  Log   in ")
    assert editor.flush() and app.sequence[0].name == "Log in"
    editor.undo()
    assert app.sequence == [first, second, third]
    editor.redo()
    assert app.sequence[0].name == "Log in"
    editor.undo()
    x, y, _w, h = tree.bbox("0")
    last = tree.bbox("2")[1]
    tree.event_generate("<ButtonPress-1>", x=x + 5, y=y + h // 2)
    root.update()
    for at in (y + h, last + h - 3):
        tree.event_generate("<B1-Motion>", x=x + 5, y=at)
    assert editor.drop_line.winfo_manager()
    tree.event_generate("<ButtonRelease-1>", x=x + 5, y=last + h - 3)
    root.update()
    assert app.sequence == [second, third, first] and editor.selected() == 2
    editor.remove()
    assert app.sequence == [second, third]
    editor.undo()
    editor.undo()
    assert app.sequence == [first, second, third]
    editor.show_all()
    root.update()
    assert app.marker.win.winfo_ismapped()
    app._clear_marker()
    app.set_sequence([])  # changed elsewhere, so there is nothing to undo
    editor.refresh()
    assert not editor.history and str(editor.buttons["undo"].cget("state")) == "disabled"
    editor.request_close()
    root.update()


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
    assert "Corner stop on" in safety.summary.cget("text")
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
    assert app._settings().time_limit_s == 0  # its checkbox is off
    app.optional_on["time_limit_s"].set(True)
    app._optional_changed("time_limit_s")
    app._focus_problem()
    root.update()
    assert app.vars["show_advanced"].get(), "Hidden invalid field wasn't revealed"
    assert app.error_labels[app.time_row].winfo_ismapped()
    app.vars["time_limit_s"].set("60")
    app.optional_on["time_limit_s"].set(False)
    app._optional_changed("time_limit_s")
    app._select_tab(False)
    root.update()


def check_limits(app, root):
    """A checkbox turns the limit on; its unit follows the click type."""
    check, entry = app.optional_entries["repeat_count"][0]
    assert str(entry.cget("state")) == "disabled" and app._settings().repeat_count == 0
    check.invoke()
    root.update()
    assert str(entry.cget("state")) == "normal" and app.store.current().repeat_count == 100
    assert app.repeat_units[0].cget("text") == "clicks"
    app.type_radios[1].invoke()
    assert app.repeat_units[0].cget("text") == "double-clicks"
    assert "stopping after 100 double-clicks" in app.run_summary.cget("text")
    app.vars["repeat_count"].set("0")
    app._save_if_valid()
    assert "at least 1" in app.error_labels[app.basic_repeat_row].cget("text")
    app.vars["repeat_count"].set("100")
    app.type_radios[0].invoke()
    check.invoke()
    assert app.store.current().repeat_count == 0


def check_several_spots(app, root):
    """Basic leads to the sequence editor, and a fixed spot must be picked first."""
    app.vars["position"].set("Fixed")
    app._position_changed()
    assert "Pick spot" in app.run_summary.cget("text")
    try:
        app._preflight(app._settings())
    except ValueError:
        pass
    else:
        raise AssertionError("Started without a spot")
    assert app.several_btn.winfo_ismapped()
    app.several_btn.invoke()
    root.update()
    assert app.editor and app.vars["show_advanced"].get() and app.seq_row.winfo_ismapped()
    assert not app.several_btn.winfo_ismapped()
    app.editor.request_close()
    app.vars["position"].set("Cursor")
    app._position_changed()
    app.open_cards.discard("Position")
    app._select_tab(False)
    root.update()


def check_rest(app, root):
    """Resting clicks once, and the countdown ring never gets in the way."""
    real, mouse = app.engine._mouse, RecordingMouse()
    before = mouse.position()
    app.engine._mouse = mouse
    for name, value in (("position", "Rest"), ("rest_ms", "600")):
        app.vars[name].set(value)
    app._select_tab(True)
    app.open_cards.add("Position")
    app._layout(True)
    app._position_changed()
    root.update()
    try:
        assert app.rest_rows.winfo_ismapped() and app.speed_note.winfo_ismapped()
        assert not app.random_row.winfo_ismapped() and not app.base_speed_row.winfo_ismapped()
        assert "rests for 600 ms" in app.run_summary.cget("text")
        mouse.move(app.start_btn.winfo_rootx() + 20, app.start_btn.winfo_rooty() + 10)
        app.start_btn.invoke()
        settled = time.monotonic() + 1
        pump(root, lambda: time.monotonic() > settled, "resting on Start")
        assert not mouse.presses, "Clicked Stop without a move first"
        spot = root.winfo_rootx() + root.winfo_width() + 120, root.winfo_rooty() + 120
        mouse.move(*spot)
        pump(root, lambda: app.rest_ring and app.rest_ring.win.winfo_viewable(), "showing the ring")
        if winapi.IS_WINDOWS:
            ring = app.rest_ring.win
            middle = ring.winfo_rootx() + 4, ring.winfo_rooty() + ring.winfo_height() // 2
            assert not winapi.over_app(*middle), "The ring catches clicks"
        pump(root, lambda: mouse.presses, "clicking after a rest")
        settled = time.monotonic() + 1
        pump(root, lambda: time.monotonic() > settled, "resting longer")
        assert mouse.presses == [spot], mouse.presses
        assert not app.rest_ring.win.winfo_viewable()
    finally:
        app.engine.stop()
        pump(root, lambda: app.run_id is None, "stopping")
        assert app.engine.join(2) and app.rest_ring is None
        app.engine._mouse = real
        for name, value in (("position", "Cursor"), ("rest_ms", "1000")):
            app.vars[name].set(value)
        app.open_cards.discard("Position")
        app._position_changed()
        app._select_tab(False)
        mouse.move(*before)
        root.update()


def check_click_lock(app, root):
    """The lock holds outside the app only, and Esc or a real click ends it."""
    class Mouse(RecordingMouse):
        down = None

        def press(self, button):
            self.down = button

        def release(self, button):
            self.down = None

    real, mouse = app.click_lock._mouse, Mouse()
    app.click_lock._mouse = mouse
    before, on_app, app._cursor_on_app = app._cursor_on_app, True, lambda: on_app
    app.lock_hotkey = "f9"
    try:
        app._combo("f9")
        assert mouse.down is None and "Move the mouse" in app.status[0]
        on_app = False
        app._combo("f9")
        assert mouse.down == "Left" and "Holding the left button" in app.status[0]
        app._combo("f9")
        assert mouse.down is None and "Ready" in app.status[0]
        app._combo("f9")
        app._combo("esc")
        assert mouse.down is None
        app._combo("f9")
        app._mouse_hold(0, 0, "Left", False, 0)
        assert app.click_lock.held is None and "Ready" in app.status[0]
    finally:
        app.click_lock._mouse, app._cursor_on_app, app.lock_hotkey = real, before, ""


def check_setups(app, root):
    """Ready-made profiles ask for a spot, and the mini view can switch profiles."""
    start = app.store.active
    app._new_from(TEMPLATES[0])
    root.update()
    assert app.picker and app.store.active == TEMPLATES[0].name
    app.picker.finish(False)
    root.update()
    assert "Pick spot" in app.run_summary.cget("text") and not app.vars["use_window"].get()
    app._new_from(TEMPLATES[0])
    assert app.store.active == f"{TEMPLATES[0].name} 2"
    patched = (app, "_window_under", lambda point: 1), (app, "show_point", lambda x, y: None), \
        (winapi, "screen_to_client", lambda hwnd, x, y: (5, 6)), \
        (winapi, "describe_window", lambda hwnd: {"exe": "a.exe", "cls": "A", "title": "List"})
    saved = [(owner, name, getattr(owner, name)) for owner, name, _new in patched]
    for owner, name, new in patched:
        setattr(owner, name, new)
    try:
        app.picker.finish(True)
    finally:
        for owner, name, old in saved:
            setattr(owner, name, old)
    s = app.store.current()
    assert (s.x, s.y, s.use_window, s.window_exe, s.repeat_count) == (5, 6, True, "a.exe", 10)
    assert "in List" in app.run_summary.cget("text")
    app.enter_mini()
    root.update()
    assert TEMPLATES[0].name[:10] in app.mini.profile_btn.cget("text")
    menu = tk.Menu(root, tearoff=False)
    app.fill_profile_menu(menu)
    menu.invoke(app.store.names().index(start))
    root.update()
    assert app.store.active == start and start in app.mini.profile_btn.cget("text")
    app.leave_mini()
    for name in [name for name in app.store.names() if name != start]:
        app.store.delete(name)
    app._refresh_profiles()
    root.update()


def check_alert(app):
    """Runs that end by themselves alert the user; ones the user stops don't."""
    sounds, real = [], winapi.play_alert
    winapi.play_alert = sounds.append
    try:
        for on, reason in ((False, "Finished"), (True, "Stopped"), (True, "Finished"),
                           (True, "Error: blocked")):
            app.vars["finish_alert"].set(on)
            app._alert({"reason": reason})
    finally:
        winapi.play_alert = real
        app.vars["finish_alert"].set(False)
    assert sounds == [True, False], sounds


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


def check_step_actions(app, root):
    """Several steps can be edited at once, and drags ask where to end."""
    app.set_sequence([Step(1, 1), Step(2, 2, delay_ms=900), Step(3, 3, "Right")])
    app.open_editor()
    editor = app.editor
    root.update()
    editor.tree.selection_set(("0", "1", "2"))
    root.update()
    assert editor.vars["wait"].get() == "" and editor.button_box.get() == ""
    assert editor.vars["repeat"].get() == "1" and str(editor.x_entry.cget("state")) == "disabled"
    editor.vars["wait"].set("250")
    assert editor.flush()
    assert [s.delay_ms for s in app.sequence] == [250] * 3
    assert [(s.x, s.button) for s in app.sequence] == [(1, "Left"), (2, "Left"), (3, "Right")]
    editor.type_box.set("Drag")
    editor._type_picked()
    assert app.sequence[0].click_type == "single" and "one step" in editor.status.cget("text")
    editor.undo()
    assert [s.delay_ms for s in app.sequence] == [500, 900, 500]
    editor.tree.selection_set(("1", "2"))
    root.update()
    editor.move(-1)
    assert [s.x for s in app.sequence] == [2, 3, 1] and editor.selection() == [0, 1]
    editor.duplicate()
    assert [s.x for s in app.sequence] == [2, 3, 2, 3, 1] and editor.selection() == [2, 3]
    editor.remove()
    root.update()
    editor.tree.selection_set("0")
    root.update()
    assert not editor.extra_row.winfo_ismapped()
    editor.type_box.set("Scroll down")
    editor._type_picked()
    root.update()
    assert editor.amount_part.winfo_ismapped() and not editor.hold_part.winfo_ismapped()
    assert str(editor.button_box.cget("state")) == "disabled"
    real, app.pick_point = app.pick_point, lambda prompt, done, extra_hide=(): done((70, 80))
    try:
        editor.type_box.set("Drag")
        editor._type_picked()
    finally:
        app.pick_point = real
    root.update()
    step = app.sequence[0]
    assert (step.click_type, step.to_x, step.to_y, step.hold_ms) == ("drag", 70, 80, 300)
    assert editor.end_part.winfo_ismapped() and editor.hold_part.winfo_ismapped()
    assert str(editor.button_box.cget("state")) == "readonly"
    bottom = editor.status.winfo_rooty() + editor.status.winfo_height()
    assert bottom <= editor.win.winfo_rooty() + editor.win.winfo_height(), "Editor is cut off"
    editor.request_close()
    app.set_sequence([])
    root.update()


def check_spot_look(root):
    """The spot check notices a window that covers the spot, see-through ones included."""
    if not winapi.IS_WINDOWS:
        return

    def cover(color, **attributes):
        win = tk.Toplevel(root, bg=color)
        win.overrideredirect(True)
        win.attributes("-topmost", True, *(x for k, v in attributes.items() for x in (f"-{k}", v)))
        win.geometry("120x120+40+40")
        win.lift()
        end = time.monotonic() + 0.5
        while time.monotonic() < end:
            root.update()
            time.sleep(0.02)
        return win

    windows = [cover("#208040")]
    try:
        first = winapi.look(100, 100)
        assert len(first) == winapi.LOOK_SIZE ** 2 * 4
        assert tuple(first[:3]) == (0x40, 0x80, 0x20), tuple(first[:3])
        assert not looks_different(first, winapi.look(100, 100))
        windows.append(cover("white", alpha=0.95))
        assert looks_different(first, winapi.look(100, 100)), "A layered window went unnoticed"
    finally:
        for win in windows:
            win.destroy()
        root.update()


def wait_until_drawn(root, picture, still_s=0.5, timeout_s=10):
    """Windows shows changes a little after Tk makes them, so wait for a steady picture."""
    last, since, end = None, time.monotonic(), time.monotonic() + timeout_s
    while time.monotonic() - since < still_s:
        assert time.monotonic() < end, "The window never finished drawing"
        root.update()
        now = picture()
        if now != last:
            last, since = now, time.monotonic()
        time.sleep(0.05)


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
        check_mini_view(app, root)
        check_sequence_tools(app, root)
        check_fields(app, root)
        check_limits(app, root)
        check_alert(app)
        check_several_spots(app, root)
        check_rest(app, root)
        check_click_lock(app, root)
        check_setups(app, root)
        check_sequence_edits(app, root)
        check_step_actions(app, root)
        check_spot_look(root)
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
            from scripts.screenshot import capture, save_screenshot
            app.open_cards = {"Speed", "Click"}
            app._status("●  Ready", "accent")
            app.count_label.config(text="0 clicks")
            destination = Path("dist")
            destination.mkdir(exist_ok=True)
            for advanced, name in ((False, "screenshot.png"), (True, "screenshot-advanced.png")):
                if app.vars["show_advanced"].get() != advanced:
                    app._select_tab(not app.vars["show_advanced"].get())
                root.update()
                assert app.count_label.cget("text") == "0 clicks"
                left, top = root.winfo_rootx(), root.winfo_rooty()
                work = winapi.work_area(left, top)
                assert top + root.winfo_height() <= work[3], "Window overlaps the taskbar"
                box = left, top, root.winfo_width(), root.winfo_height()
                wait_until_drawn(root, lambda: capture(*box))
                save_screenshot(destination / name, *box)
        app.vars["interval"].set("250")  # typed, but the field never loses focus
        assert not failures, failures
    finally:
        app.close()
    return app


if __name__ == "__main__":
    closed = main()
    assert closed.store.current().interval_ms == 250, "Closing lost an unsaved edit"
    print("Real Tk UI checks passed; no mouse input generated.")
