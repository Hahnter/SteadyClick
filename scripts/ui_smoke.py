"""Exercise the real Tk interface on Windows without generating mouse input."""
from pathlib import Path
import sys
import tkinter as tk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steadyclick import winapi
from steadyclick.config import Settings, Store
from steadyclick.ui.main import MainWindow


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
        assert app.body_canvas.bbox("all")[3] <= app.body_canvas.winfo_height(), "Basic needs scrolling"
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
        root.update()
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
