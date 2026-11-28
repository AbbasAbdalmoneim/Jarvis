"""
Send keyboard shortcuts system-wide (Discord keybinds, NVIDIA Instant Replay, Game Bar).
Works while a game is in front because those apps listen with global hooks.
"""
from __future__ import annotations

import ctypes
import sys
import time

IS_WIN = sys.platform == "win32"

_VK = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "backspace": 0x08,
    "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "printscreen": 0x2C,
    "pause": 0x13, "scrolllock": 0x91,
}
for _i in range(1, 25):
    _VK[f"f{_i}"] = 0x6F + _i
for _c in "abcdefghijklmnopqrstuvwxyz0123456789":
    _VK[_c] = ord(_c.upper())
for _i in range(10):
    _VK[f"num{_i}"] = 0x60 + _i

_EXTENDED = {0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x26, 0x28, 0x25, 0x27, 0x5B, 0x2C}
_MODS = {"ctrl", "control", "shift", "alt", "win"}


def parse(combo: str) -> list[int]:
    keys = [k.strip().lower() for k in combo.replace(" ", "").split("+") if k.strip()]
    if not keys:
        raise ValueError("empty shortcut")
    out = []
    for k in keys:
        if k not in _VK:
            raise ValueError(f"unknown key '{k}' in shortcut '{combo}'")
        out.append(_VK[k])
    return out


def send(combo: str, hold: float = 0.05):
    """Press a shortcut like 'ctrl+shift+m' or 'alt+f10'."""
    vks = parse(combo)
    if not IS_WIN:
        return
    user32 = ctypes.windll.user32

    def ev(vk, up):
        scan = user32.MapVirtualKeyW(vk, 0)
        flags = (0x0002 if up else 0) | (0x0001 if vk in _EXTENDED else 0)
        user32.keybd_event(vk, scan, flags, 0)

    for vk in vks:
        ev(vk, False)
        time.sleep(0.01)
    time.sleep(hold)
    for vk in reversed(vks):
        ev(vk, True)
        time.sleep(0.01)
