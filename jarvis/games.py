"""Detects when a game is in front, so Jarvis can get out of its way."""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time

log = logging.getLogger("jarvis.games")

KNOWN_GAMES = {
    "valorant-win64-shipping.exe", "leagueoflegends.exe", "league of legends.exe", "cs2.exe", "csgo.exe",
    "fortnitesclient-win64-shipping.exe", "fortniteclient-win64-shipping.exe", "r5apex.exe", "gta5.exe",
    "rocketleague.exe", "overwatch.exe", "eldenring.exe", "sekiro.exe", "dyinglightgame.exe", "brawlhalla.exe",
    "minecraft.exe", "javaw.exe", "robloxplayerbeta.exe", "cod.exe", "fifa23.exe", "fc24.exe", "fc25.exe",
    "crimsondesert.exe", "ghostoftsushima.exe", "aimlab_tb.exe", "dota2.exe", "pubg-win64-shipping.exe",
}
NOT_GAMES = {
    "explorer.exe", "chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "code.exe", "vlc.exe",
    "mpc-hc64.exe", "potplayermini64.exe", "claude.exe", "python.exe", "pythonw.exe", "discord.exe", "spotify.exe",
    "whatsapp.exe", "telegram.exe", "applicationframehost.exe", "searchhost.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "lockapp.exe", "powerpnt.exe", "winword.exe", "excel.exe",
}


def foreground_game():
    """(name, pid) of the game process in front, or None."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    import psutil

    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        name = psutil.Process(pid.value).name().lower()
    except Exception:
        name = "unknown"  # some anti-cheats hide the process: fall back to the fullscreen test
    if name in KNOWN_GAMES:
        return name, pid.value
    if name in NOT_GAMES:
        return None
    # any other app covering the whole monitor counts as a game
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    mon = user32.MonitorFromWindow(hwnd, 2)
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    if not user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
        return None
    m = mi.rcMonitor
    if r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom:
        return name, pid.value
    return None


def _alive(pid):
    import psutil

    return psutil.pid_exists(pid)


class GameWatcher(threading.Thread):
    """
    Two separate signals:
      on_front(name | None)  - a game is / isn't the window in front right now
      on_session(bool)       - a game is running, even if you alt-tabbed out of it

    The second one decides who owns the graphics card. Following the front window
    there would reload the big speech model onto the GPU on every alt-tab.
    """

    GRACE = 60.0  # apps that only look like games (fullscreen video...) are let go after this

    def __init__(self, on_front, on_session, interval=2.0):
        super().__init__(daemon=True, name="game-watch")
        self.on_front = on_front
        self.on_session = on_session
        self.interval = interval
        self.front = None
        self.game = None  # (name, pid) that started the session
        self.last_front = 0.0

    def run(self):
        while True:
            try:
                self.step(foreground_game(), time.monotonic())
            except Exception:
                log.exception("game mode switch failed")
            time.sleep(self.interval)

    def step(self, g, now):
        name = g[0] if g else None
        if (name is None) != (self.front is None):
            self.front = name
            self.on_front(name)
        if g:
            self.last_front = now
            started = self.game is None
            self.game = g
            if started:
                self.on_session(True)
        elif self.game:
            known = self.game[0] in KNOWN_GAMES
            if not _alive(self.game[1]) or (not known and now - self.last_front > self.GRACE):
                self.game = None
                self.on_session(False)
