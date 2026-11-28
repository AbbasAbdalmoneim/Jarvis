"""System-wide hotkey (default Ctrl+Alt+J) using the Win32 RegisterHotKey API."""
from __future__ import annotations

import ctypes
import logging
import sys
import threading

log = logging.getLogger("jarvis.hotkey")

MODS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
SPECIAL = {"space": 0x20, "enter": 0x0D, "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
           "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B}


def parse(combo: str):
    mods, vk = 0, None
    for part in combo.lower().replace(" ", "").split("+"):
        if part in MODS:
            mods |= MODS[part]
        elif part in SPECIAL:
            vk = SPECIAL[part]
        elif len(part) == 1:
            vk = ord(part.upper())
    if vk is None:
        raise ValueError(f"bad hotkey: {combo}")
    return mods, vk


class GlobalHotkey(threading.Thread):
    def __init__(self, combo: str, callback):
        super().__init__(daemon=True, name="hotkey")
        self.combo = combo
        self.callback = callback

    def run(self):
        if sys.platform != "win32":
            return
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        try:
            mods, vk = parse(self.combo)
        except ValueError as e:
            log.error(e)
            return
        import time

        for _ in range(20):  # an older Jarvis may still be closing
            if user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
                break
            time.sleep(0.5)
        else:
            log.error("Could not register hotkey %s (already used by another app?)", self.combo)
            return
        log.info("Hotkey %s registered", self.combo)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == WM_HOTKEY:
                try:
                    self.callback()
                except Exception:
                    log.exception("hotkey callback failed")
