"""Global hotkeys: parsing, matching, and the pynput listener.

A hotkey is stored as text such as "f6", "ctrl+f6" or "ctrl+shift+a".
It fires when its main key goes down while exactly its modifiers are held.
Esc is reserved for the emergency stop and can't be assigned.
"""

from __future__ import annotations

from typing import Callable

MODIFIERS = ("ctrl", "shift", "alt", "win")
RESERVED = "esc"
_MODIFIER_ALIASES = {
    "ctrl_l": "ctrl", "ctrl_r": "ctrl", "shift_l": "shift", "shift_r": "shift",
    "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt", "cmd": "win", "cmd_l": "win", "cmd_r": "win",
}
_DISPLAY = {"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt", "win": "Win", "esc": "Esc",
            "page_up": "PgUp", "page_down": "PgDn", "caps_lock": "CapsLock", "num_lock": "NumLock",
            "scroll_lock": "ScrollLock", "print_screen": "PrtSc", "space": "Space"}


def normalize(name: str) -> str:
    return _MODIFIER_ALIASES.get(name, name)


def parse_hotkey(text: str) -> tuple[frozenset[str], str]:
    """Split "ctrl+shift+a" into ({"ctrl", "shift"}, "a"). Raises ValueError."""
    parts = [p.strip().lower() for p in text.split("+")]
    if not parts or any(not p for p in parts):
        raise ValueError(f"'{text}' is not a valid hotkey.")
    *mods, key = [normalize(p) for p in parts]
    if key in MODIFIERS:
        raise ValueError("A hotkey needs a key besides Ctrl, Shift, Alt or Win.")
    if key == RESERVED:
        raise ValueError("Esc is reserved for the emergency stop.")
    if any(m not in MODIFIERS for m in mods) or len(set(mods)) != len(mods):
        raise ValueError(f"'{text}' is not a valid hotkey.")
    return frozenset(mods), key


def format_hotkey(text: str) -> str:
    """Human-readable form: "ctrl+f6" -> "Ctrl+F6"."""
    if not text:
        return "None"
    mods, key = parse_hotkey(text)
    ordered = [m for m in MODIFIERS if m in mods] + [key]
    return "+".join(_DISPLAY.get(p, p.upper() if len(p) <= 3 else p.capitalize()) for p in ordered)


def combine(held: set[str], key: str) -> str:
    """Canonical hotkey text for `key` pressed while `held` keys are down."""
    mods = [m for m in MODIFIERS if m in held]
    return "+".join(mods + [key])


class HotkeyMatcher:
    """Turns raw key down/up names into hotkey strings. No I/O, easy to test."""

    def __init__(self, modifier_is_down: Callable[[str], bool] | None = None):
        self.held: set[str] = set()
        # Optional physical check, so a key-up lost during e.g. Win+L can't leave
        # a modifier stuck and silently break every hotkey.
        self._modifier_is_down = modifier_is_down

    def key_down(self, name: str) -> str | None:
        """Return the hotkey text this press completes, or None (modifier/repeat)."""
        name = normalize(name)
        if name in self.held:
            return None  # auto-repeat while the key is held
        self.held.add(name)
        if name in MODIFIERS:
            return None
        if self._modifier_is_down:
            self.held = {k for k in self.held if k not in MODIFIERS or self._modifier_is_down(k)}
        return combine(self.held, name)

    def key_up(self, name: str) -> None:
        self.held.discard(normalize(name))

    def reset(self) -> None:
        self.held.clear()


def key_name(key) -> str | None:
    """Stable lowercase name for a pynput key, independent of held modifiers."""
    from pynput import keyboard

    if isinstance(key, keyboard.Key):
        return key.name.lower() if key.name else None
    vk = getattr(key, "vk", None)
    if vk is not None:
        if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
            return chr(vk).lower()
        if 0x60 <= vk <= 0x69:
            return f"num{vk - 0x60}"
        if 0x70 <= vk <= 0x87:
            return f"f{vk - 0x6F}"
    char = getattr(key, "char", None)
    if char and len(char) == 1 and char.isprintable() and char != "+":
        return char.lower()
    return f"vk{vk}" if vk is not None else None


_MODIFIER_VKS = {"ctrl": (0x11,), "shift": (0x10,), "alt": (0x12,), "win": (0x5B, 0x5C)}


def _modifier_is_down(name: str) -> bool:
    from .winapi import user32

    if user32 is None:
        return True
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in _MODIFIER_VKS[name])


class HotkeyListener:
    """Runs a pynput keyboard listener and reports completed combos.

    `on_combo(text)` receives every non-modifier press, such as "ctrl+f6" or
    "esc". It runs on the listener thread, so keep it short and thread-safe.
    """

    def __init__(self, on_combo: Callable[[str], None]):
        from pynput import keyboard

        self._matcher = HotkeyMatcher(_modifier_is_down)
        self._on_combo = on_combo
        self._listener = keyboard.Listener(on_press=self._press, on_release=self._release)

    def start(self) -> None:
        self._listener.start()

    def stop(self) -> None:
        self._listener.stop()

    def _press(self, key) -> None:
        name = key_name(key)
        if name:
            combo = self._matcher.key_down(name)
            if combo:
                self._on_combo(combo)

    def _release(self, key) -> None:
        name = key_name(key)
        if name:
            self._matcher.key_up(name)
