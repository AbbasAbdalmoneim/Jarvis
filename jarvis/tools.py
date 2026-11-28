"""
PC skills that Claude can call (tool use).

Every tool returns a short JSON string (or, for look_at_screen, an image block)
that goes back to Claude as the tool_result.
"""
from __future__ import annotations

import base64
import ctypes
import difflib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger("jarvis.tools")
IS_WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if IS_WIN else 0


def _ok(**kw) -> str:
    return json.dumps({"ok": True, **kw}, ensure_ascii=False)


def _err(msg, **kw) -> str:
    return json.dumps({"ok": False, "error": msg, **kw}, ensure_ascii=False)


def _ps(cmd: str, timeout=15) -> str:
    """Run a PowerShell command and return stdout (UTF-8)."""
    full = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + cmd
    r = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", full],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW,
    )
    if r.returncode != 0 and r.stderr.strip():
        raise RuntimeError(r.stderr.strip()[:300])
    return r.stdout


def _http_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 JarvisAssistant"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ============================================================ schemas
TOOL_SCHEMAS = [
    {
        "name": "open_app",
        "description": "Open an installed application on the Windows PC by its English name as it appears in the Start menu "
        "(e.g. 'Google Chrome', 'VALORANT', 'Discord', 'Spotify', 'Calculator', 'Notepad', 'Settings', 'Task Manager', 'File Explorer'). "
        "Translate Arabic names first (كروم -> Chrome).",
        "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    {
        "name": "close_app",
        "description": "Close a running application by name (e.g. 'chrome', 'discord', 'valorant'). Use force=true only if the user insists or a normal close failed.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "force": {"type": "boolean", "default": False}},
            "required": ["name"],
        },
    },
    {
        "name": "list_open_windows",
        "description": "List the visible windows/apps currently open (title + process). Useful before closing or switching apps.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "volume",
        "description": "Control the system master volume. action: get | set | up | down | mute | unmute. value: 0-100 for set, step size for up/down (default 10).",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["get", "set", "up", "down", "mute", "unmute"]},
                "value": {"type": "integer", "minimum": 0, "maximum": 100},
            },
            "required": ["action"],
        },
    },
    {
        "name": "media",
        "description": "Control whatever media is playing (Spotify, YouTube, etc.) with the media keys.",
        "input_schema": {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": ["play_pause", "next", "previous", "stop"]}},
            "required": ["action"],
        },
    },
    {
        "name": "brightness",
        "description": "Get or set the laptop screen brightness (0-100). Omit level to read it. Only works on laptop/built-in screens.",
        "input_schema": {"type": "object", "properties": {"level": {"type": "integer", "minimum": 0, "maximum": 100}}},
    },
    {
        "name": "system_status",
        "description": "PC status: battery, charging, CPU %, RAM %, disk space, uptime, GPU temperature/usage.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "weather",
        "description": "Current weather and a short forecast for a city (defaults to the user's city).",
        "input_schema": {
            "type": "object",
            "properties": {"city": {"type": "string", "description": "City name in English, e.g. 'Khartoum', 'Giza'"}, "days": {"type": "integer", "minimum": 1, "maximum": 7}},
        },
    },
    {
        "name": "browse",
        "description": "Open things in the browser: kind='url' opens a website (query = url or site name like 'youtube.com'); "
        "kind='google' searches Google; kind='youtube' finds the best matching video and plays it; kind='spotify' searches in the Spotify app.",
        "input_schema": {
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": ["url", "google", "youtube", "spotify"]}, "query": {"type": "string"}},
            "required": ["kind", "query"],
        },
    },
    {
        "name": "open_folder",
        "description": "Open a folder in File Explorer: downloads, documents, desktop, pictures, music, videos, recycle bin, this pc, or a full path.",
        "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    {
        "name": "timer",
        "description": "Timers and reminders. action='set' needs seconds (and an optional label to say when it rings); 'list' shows active timers; 'cancel' cancels all.",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["set", "list", "cancel"]},
                "seconds": {"type": "integer", "minimum": 1},
                "label": {"type": "string", "description": "What to remind the user about, in the user's language"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "screenshot",
        "description": "Save a screenshot of all screens to Pictures\\Jarvis.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "look_at_screen",
        "description": "Take a screenshot and LOOK at it yourself, to answer questions like 'what's on my screen', 'read this error', 'what do you think of this'.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "power",
        "description": "lock = lock the PC now. sleep / shutdown / restart need confirmed=true, which you may only set after the user explicitly said yes to your confirmation question. cancel = cancel a pending shutdown/restart.",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lock", "sleep", "shutdown", "restart", "cancel"]},
                "confirmed": {"type": "boolean", "default": False},
            },
            "required": ["action"],
        },
    },
    {
        "name": "memory",
        "description": "Long-term memory that survives restarts. save: ONLY when he explicitly asks you to remember/note something "
        "(اتذكر، احفظ، سجّل، remember) - write the fact as a short sentence in his language, with dates as real dates. "
        "search: look something up he told you before (or 'list' recent ones). delete: forget the best match (text='all' wipes everything, ask first).",
        "input_schema": {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": ["save", "search", "list", "delete"]}, "text": {"type": "string"}},
            "required": ["action"],
        },
    },
    {
        "name": "routine",
        "description": "Routines = one phrase that runs several actions (e.g. 'gaming mode', 'work mode', 'وضع المذاكرة'). "
        "run: run one by name (translate the spoken name; unsure -> list first). list: show routines and steps. "
        "save: create/replace a routine from steps he describes. delete: remove one. "
        "Step 'do' types: app/close (target = app name), url/google/youtube/spotify (target = query), folder, project (target = project name), "
        "volume (target = 0-100), media (target = play_pause|next|previous|stop), discord (target = mute|deafen|disconnect), wait (target = seconds).",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["run", "list", "save", "delete"]},
                "name": {"type": "string"},
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "do": {"type": "string", "enum": ["app", "close", "url", "google", "youtube", "spotify", "folder", "project",
                                                              "volume", "media", "discord", "wait"]},
                            "target": {"type": "string"},
                        },
                        "required": ["do", "target"],
                    },
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "discord",
        "description": "Control Discord with its keybinds - works while he is in a game. mute = toggle his mic, deafen = toggle deafen, "
        "disconnect = leave the voice channel, open = open the Discord app. Mute/deafen are toggles: say 'done' rather than guessing the new state.",
        "input_schema": {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": ["mute", "deafen", "disconnect", "open"]}},
            "required": ["action"],
        },
    },
    {
        "name": "valorant_stats",
        "description": "His own VALORANT stats from the Riot Client (needs Riot Client/VALORANT open). "
        "rank = current competitive rank, RR and recent RR changes; last_match = map, result, score, agent, K/D/A, ACS, ADR, headshot %; "
        "recent = summary of the last few matches (count 2-5). Speak only the highlights, numbers said naturally.",
        "input_schema": {
            "type": "object",
            "properties": {"what": {"type": "string", "enum": ["rank", "last_match", "recent"]}, "count": {"type": "integer", "minimum": 1, "maximum": 5}},
            "required": ["what"],
        },
    },
    {
        "name": "clip",
        "description": "Game clips (سجّل دي / clip that / لقطة). save = save the last moments of gameplay (Instant Replay); "
        "record = start or stop a full recording (toggle); open_folder = open where clips are saved.",
        "input_schema": {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": ["save", "record", "open_folder"]}},
            "required": ["action"],
        },
    },
    {
        "name": "project",
        "description": "His code projects. run = open it in VS Code AND start its dev servers in a terminal (شغّل مشروع X); "
        "open = VS Code only; list = list the projects found on the PC; save = remember a project's folder (path), start commands "
        "(e.g. ['npm run dev'] or [{'dir':'server','cmd':'npm run dev'}]) or aliases. Names are fuzzy (e.g. 'chat' finds 'mern-chat-app').",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["run", "open", "list", "save"]},
                "name": {"type": "string"},
                "path": {"type": "string"},
                "commands": {"type": "array", "items": {}},
                "aliases": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["action"],
        },
    },
    {
        "name": "standby",
        "description": "Call this when the user ends the conversation (bye, thanks that's all, خلاص شكراً, مع السلامة) so Jarvis stops listening for follow-ups.",
        "input_schema": {"type": "object", "properties": {}},
    },
]


# ============================================================ toolbox
class ToolBox:
    def __init__(self, cfg, announce=None, hide_hud=None):
        """
        announce(text): called when a timer rings (Jarvis speaks it).
        hide_hud(bool): hide/show the HUD around screenshots.
        """
        self.cfg = cfg
        self.announce = announce or (lambda text: None)
        self.hide_hud = hide_hud or (lambda hidden: None)
        self.standby_requested = False
        self._apps = None
        self._apps_lock = threading.Lock()
        self._timers: list[dict] = []
        from .memory import Memory
        from .projects import Projects
        from .valorant import Valorant

        self.memory = Memory(cfg.DATA_DIR / "memory.json")
        self.projects = Projects(cfg.DATA_DIR / "projects.json", cfg.PROJECT_DIRS)
        self.valorant = Valorant()
        if IS_WIN:
            threading.Thread(target=self._load_apps, daemon=True).start()

    def schemas(self) -> list:
        tools = [dict(t) for t in TOOL_SCHEMAS]
        if self.cfg.ENABLE_WEB_SEARCH:
            tools.append({"type": "web_search_20250305", "name": "web_search", "max_uses": self.cfg.WEB_SEARCH_MAX_USES})
        return tools

    def run(self, name: str, args: dict):
        fn = getattr(self, f"t_{name}", None)
        if fn is None:
            return _err(f"unknown tool {name}")
        try:
            return fn(**(args or {}))
        except TypeError as e:
            return _err(f"bad arguments: {e}")
        except Exception as e:
            log.exception("tool %s failed", name)
            return _err(str(e)[:300])

    # ---------------------------------------------------------- apps
    def _load_apps(self):
        with self._apps_lock:
            if self._apps is not None:
                return self._apps
            apps = []
            try:
                out = _ps("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress", timeout=25)
                data = json.loads(out) if out.strip() else []
                if isinstance(data, dict):
                    data = [data]
                apps = [(d["Name"], d["AppID"]) for d in data if d.get("Name")]
            except Exception as e:
                log.warning("Could not list Start menu apps: %s", e)
            self._apps = apps
            log.info("Indexed %d Start-menu apps", len(apps))
            return apps

    _BUILTIN = {
        "calculator": "calc.exe", "notepad": "notepad.exe", "task manager": "taskmgr.exe", "settings": "ms-settings:",
        "file explorer": "explorer.exe", "explorer": "explorer.exe", "command prompt": "cmd.exe", "cmd": "cmd.exe",
        "terminal": "wt.exe", "powershell": "powershell.exe", "control panel": "control.exe", "paint": "mspaint.exe",
        "snipping tool": "snippingtool.exe", "camera": "microsoft.windows.camera:", "store": "ms-windows-store:",
        "microsoft store": "ms-windows-store:", "clock": "ms-clock:", "alarms": "ms-clock:",
    }

    def t_open_app(self, name: str):
        if not IS_WIN:
            return _err("only supported on Windows")
        q = name.strip().lower()
        if q in self._BUILTIN:
            os.startfile(self._BUILTIN[q])
            return _ok(opened=name)
        apps = self._load_apps()
        names = [a[0] for a in apps]
        low = [n.lower() for n in names]
        idx = None
        if q in low:
            idx = low.index(q)
        else:
            starts = [i for i, n in enumerate(low) if n.startswith(q)]
            contains = [i for i, n in enumerate(low) if q in n]
            pool = starts or contains
            if pool:
                idx = min(pool, key=lambda i: len(low[i]))  # shortest = most likely the app itself
            else:
                close = difflib.get_close_matches(q, low, n=1, cutoff=0.6)
                if close:
                    idx = low.index(close[0])
        if idx is None:
            # last resort: let Windows resolve it (works for things like 'chrome', 'spotify')
            try:
                os.startfile(q if q.endswith(".exe") else q + ".exe")
                return _ok(opened=name, via="shell")
            except OSError:
                pass
            sugg = difflib.get_close_matches(q, low, n=5, cutoff=0.3)
            return _err("app not found", suggestions=[names[low.index(s)] for s in sugg])
        app_name, app_id = apps[idx]
        # the same launch path the Start menu uses; works for Store apps, desktop apps and shortcuts
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"], creationflags=NO_WINDOW)
        return _ok(opened=app_name)

    _PROTECTED = {
        "system", "system idle process", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
        "smss.exe", "dwm.exe", "svchost.exe", "fontdrvhost.exe", "registry", "memory compression", "explorer.exe",
    }

    def _windows(self):
        """Visible top-level windows -> list of (pid, title)."""
        if not IS_WIN:
            return []
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        res = []
        EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                n = user32.GetWindowTextLengthW(hwnd)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, buf, n + 1)
                    pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    res.append((pid.value, buf.value))
            return True

        user32.EnumWindows(EnumProc(cb), 0)
        return res

    def t_list_open_windows(self):
        import psutil

        out = []
        for pid, title in self._windows():
            try:
                pname = psutil.Process(pid).name()
            except Exception:
                pname = "?"
            if title not in ("Program Manager",) and pname.lower() not in ("textinputhost.exe",):
                out.append({"title": title[:80], "process": pname})
        return _ok(windows=out[:30])

    def t_close_app(self, name: str, force: bool = False):
        if not IS_WIN:
            return _err("only supported on Windows")
        import psutil

        q = re.sub(r"\.exe$", "", name.strip().lower())
        if q in ("explorer", "file explorer", "folders", "folder"):  # close folder windows, keep the taskbar alive
            _ps("(New-Object -ComObject Shell.Application).Windows() | ForEach-Object { $_.Quit() }")
            return _ok(closed=["File Explorer windows"])
        me = os.getpid()
        targets = set()
        for p in psutil.process_iter(["pid", "name"]):
            pn = (p.info["name"] or "").lower()
            if p.info["pid"] == me or pn in self._PROTECTED:
                continue
            stem = pn[:-4] if pn.endswith(".exe") else pn
            if q == stem or q in stem or (len(stem) > 3 and difflib.SequenceMatcher(None, q, stem).ratio() > 0.8):
                targets.add(pn)
        if not targets:  # try window titles ("close the youtube tab's browser")
            for pid, title in self._windows():
                if q in title.lower():
                    try:
                        pn = psutil.Process(pid).name().lower()
                        if pn not in self._PROTECTED and pid != me:
                            targets.add(pn)
                    except Exception:
                        pass
        if not targets:
            return _err(f"no running app matches '{name}'")
        if "python.exe" in targets or "pythonw.exe" in targets:
            targets -= {"python.exe", "pythonw.exe"}
        closed = []
        for pn in targets:
            cmd = ["taskkill", "/IM", pn, "/T"] + (["/F"] if force else [])
            r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
            if r.returncode == 0:
                closed.append(pn)
        if not closed:
            return _err("the app refused to close; ask the user if you should force it", processes=list(targets))
        return _ok(closed=closed, forced=force)

    # -------------------------------------------------------- volume
    def _endpoint(self):
        import comtypes

        comtypes.CoInitialize()
        from pycaw.pycaw import AudioUtilities

        dev = AudioUtilities.GetSpeakers()
        if hasattr(dev, "EndpointVolume"):  # pycaw >= 2024
            return dev.EndpointVolume
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import IAudioEndpointVolume

        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(iface, POINTER(IAudioEndpointVolume))

    @staticmethod
    def _key(vk: int, times: int = 1):
        user32 = ctypes.windll.user32
        for _ in range(times):
            user32.keybd_event(vk, 0, 1, 0)  # KEYEVENTF_EXTENDEDKEY
            user32.keybd_event(vk, 0, 1 | 2, 0)  # + KEYUP

    def t_volume(self, action: str, value: int | None = None):
        if not IS_WIN:
            return _err("only supported on Windows")
        try:
            ep = self._endpoint()
            cur = round(ep.GetMasterVolumeLevelScalar() * 100)
            if action == "get":
                return _ok(volume=cur, muted=bool(ep.GetMute()))
            if action == "mute":
                ep.SetMute(1, None)
                return _ok(muted=True)
            if action == "unmute":
                ep.SetMute(0, None)
                return _ok(muted=False, volume=cur)
            step = value if value is not None else 10
            new = {"set": value if value is not None else cur, "up": cur + step, "down": cur - step}[action]
            new = max(0, min(100, int(new)))
            ep.SetMasterVolumeLevelScalar(new / 100.0, None)
            if new > 0:
                ep.SetMute(0, None)
            return _ok(volume=new, previous=cur)
        except Exception as e:  # pycaw problem -> media keys (2% per press)
            log.warning("pycaw failed (%s), using volume keys", e)
            if action in ("up", "down"):
                self._key(0xAF if action == "up" else 0xAE, max(1, (value or 10) // 2))
                return _ok(note="changed with volume keys")
            if action in ("mute", "unmute"):
                self._key(0xAD)
                return _ok(note="toggled mute key")
            return _err(str(e))

    def t_media(self, action: str):
        if not IS_WIN:
            return _err("only supported on Windows")
        vk = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2}[action]
        self._key(vk)
        return _ok(action=action)

    def t_brightness(self, level: int | None = None):
        if not IS_WIN:
            return _err("only supported on Windows")
        try:
            if level is None:
                out = _ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness")
                return _ok(brightness=int(out.strip().split()[0]))
            _ps(
                "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
                f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={int(level)}}} | Out-Null"
            )
            return _ok(brightness=int(level))
        except Exception as e:
            return _err("brightness control isn't supported on this screen (external monitor?)", detail=str(e)[:120])

    # -------------------------------------------------------- status
    def t_system_status(self):
        import psutil

        info = {
            "cpu_percent": psutil.cpu_percent(interval=0.4),
            "ram_percent": psutil.virtual_memory().percent,
            "ram_used_gb": round(psutil.virtual_memory().used / 2**30, 1),
            "ram_total_gb": round(psutil.virtual_memory().total / 2**30, 1),
        }
        try:
            du = psutil.disk_usage("C:\\" if IS_WIN else "/")
            info["disk_c_free_gb"] = round(du.free / 2**30, 1)
            info["disk_c_used_percent"] = du.percent
        except Exception:
            pass
        bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        if bat:
            info["battery_percent"] = round(bat.percent)
            info["charging"] = bool(bat.power_plugged)
            if bat.secsleft not in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN) and bat.secsleft > 0:
                info["battery_time_left_min"] = int(bat.secsleft / 60)
        up = time.time() - psutil.boot_time()
        info["uptime"] = f"{int(up // 3600)}h {int(up % 3600 // 60)}m"
        if shutil.which("nvidia-smi"):
            try:
                r = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name,temperature.gpu,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW,
                )
                n, temp, util, mu, mt = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
                info["gpu"] = {"name": n, "temp_c": int(temp), "usage_percent": int(util), "vram_used_mb": int(mu), "vram_total_mb": int(mt)}
            except Exception:
                pass
        return _ok(**info)

    # ------------------------------------------------------- weather
    _WMO = {
        0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog", 51: "light drizzle",
        53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow",
        75: "heavy snow", 80: "rain showers", 81: "rain showers", 82: "violent rain showers", 95: "thunderstorm",
        96: "thunderstorm with hail", 99: "thunderstorm with hail",
    }

    def t_weather(self, city: str | None = None, days: int = 1):
        city = city or self.cfg.DEFAULT_CITY
        g = _http_json("https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&name=" + urllib.parse.quote(city))
        if not g.get("results"):
            return _err(f"city '{city}' not found")
        loc = g["results"][0]
        url = (
            "https://api.open-meteo.com/v1/forecast?"
            f"latitude={loc['latitude']}&longitude={loc['longitude']}&timezone=auto&forecast_days={max(1, min(7, days))}"
            "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
            "&daily=temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max"
        )
        w = _http_json(url)
        c = w["current"]
        d = w["daily"]
        forecast = [
            {
                "date": d["time"][i],
                "max_c": d["temperature_2m_max"][i],
                "min_c": d["temperature_2m_min"][i],
                "sky": self._WMO.get(d["weather_code"][i], "?"),
                "rain_chance": d["precipitation_probability_max"][i],
            }
            for i in range(len(d["time"]))
        ]
        return _ok(
            place=f"{loc['name']}, {loc.get('country', '')}",
            now={
                "temp_c": c["temperature_2m"],
                "feels_like_c": c["apparent_temperature"],
                "humidity": c["relative_humidity_2m"],
                "wind_kmh": c["wind_speed_10m"],
                "sky": self._WMO.get(c["weather_code"], "?"),
            },
            forecast=forecast,
        )

    # -------------------------------------------------------- browse
    def t_browse(self, kind: str, query: str):
        q = query.strip()
        if kind == "url":
            if " " in q and "." not in q:
                return self.t_browse("google", q)
            if not re.match(r"^[a-z]+://", q):
                q = "https://" + (q if "." in q else q + ".com")
            webbrowser.open(q)
            return _ok(opened=q)
        if kind == "google":
            webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(q))
            return _ok(searched=q)
        if kind == "youtube":
            url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
                html = urllib.request.urlopen(req, timeout=6).read().decode("utf-8", "ignore")
                m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', html) or re.search(r'"videoId":"([\w-]{11})"', html)
                if m:
                    webbrowser.open(f"https://www.youtube.com/watch?v={m.group(1)}")
                    return _ok(playing_on_youtube=q)
            except Exception as e:
                log.warning("YouTube lookup failed: %s", e)
            webbrowser.open(url)
            return _ok(opened_search_results=q)
        if kind == "spotify":
            if IS_WIN:
                os.startfile("spotify:search:" + urllib.parse.quote(q))
            else:
                webbrowser.open("https://open.spotify.com/search/" + urllib.parse.quote(q))
            return _ok(spotify_search=q, note="results are open; the user picks what to play")
        return _err("unknown kind")

    # -------------------------------------------------------- folders
    _FOLDERS = {
        "downloads": "shell:Downloads", "documents": "shell:Personal", "desktop": "shell:Desktop",
        "pictures": "shell:My Pictures", "music": "shell:My Music", "videos": "shell:My Video",
        "recycle bin": "shell:RecycleBinFolder", "this pc": "shell:MyComputerFolder", "computer": "shell:MyComputerFolder",
    }

    def t_open_folder(self, name: str):
        if not IS_WIN:
            return _err("only supported on Windows")
        key = name.strip().lower()
        target = self._FOLDERS.get(key)
        if target is None:
            m = difflib.get_close_matches(key, list(self._FOLDERS), n=1, cutoff=0.6)
            target = self._FOLDERS[m[0]] if m else None
        if target is None:
            p = Path(os.path.expandvars(os.path.expanduser(name)))
            if not p.exists():
                return _err("folder not found")
            target = str(p)
        subprocess.Popen(["explorer.exe", target], creationflags=NO_WINDOW)
        return _ok(opened=name)

    # --------------------------------------------------------- timers
    def t_timer(self, action: str, seconds: int | None = None, label: str | None = None):
        now = time.time()
        self._timers = [t for t in self._timers if t["at"] > now and not t["cancelled"]]
        if action == "list":
            return _ok(timers=[{"label": t["label"], "seconds_left": int(t["at"] - now)} for t in self._timers])
        if action == "cancel":
            for t in self._timers:
                t["cancelled"] = True
                t["obj"].cancel()
            n = len(self._timers)
            self._timers = []
            return _ok(cancelled=n)
        if not seconds:
            return _err("seconds is required")
        entry = {"label": label or "", "at": now + seconds, "cancelled": False}

        def fire():
            if not entry["cancelled"]:
                self.announce(entry["label"])

        entry["obj"] = threading.Timer(seconds, fire)
        entry["obj"].daemon = True
        entry["obj"].start()
        self._timers.append(entry)
        rings = datetime.now() + timedelta(seconds=seconds)
        return _ok(set_for_seconds=seconds, rings_at=rings.strftime("%H:%M"), label=label)

    # ----------------------------------------------------- screenshots
    def _grab(self):
        from PIL import ImageGrab

        self.hide_hud(True)
        time.sleep(0.35)
        try:
            return ImageGrab.grab(all_screens=True)
        finally:
            self.hide_hud(False)

    def t_screenshot(self):
        img = self._grab()
        folder = Path(self.cfg.SCREENSHOT_DIR)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"screenshot_{datetime.now():%Y-%m-%d_%H-%M-%S}.png"
        img.save(path)
        return _ok(saved_to=str(path))

    def t_look_at_screen(self):
        img = self._grab().convert("RGB")
        img.thumbnail((1568, 1568))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=72)
        data = base64.b64encode(buf.getvalue()).decode()
        return [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}},
            {"type": "text", "text": "This is the user's screen right now (the Jarvis HUD was hidden for the capture)."},
        ]

    # ---------------------------------------------------------- power
    def t_power(self, action: str, confirmed: bool = False):
        if not IS_WIN:
            return _err("only supported on Windows")
        if action == "lock":
            ctypes.windll.user32.LockWorkStation()
            return _ok(locked=True)
        if action == "cancel":
            subprocess.run(["shutdown", "/a"], creationflags=NO_WINDOW)
            return _ok(cancelled=True)
        if not confirmed:
            return _err("needs_confirmation: ask the user to confirm out loud first")
        if action == "sleep":
            threading.Timer(3, lambda: subprocess.run(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"], creationflags=NO_WINDOW)).start()
            return _ok(sleeping_in_seconds=3)
        flag = "/s" if action == "shutdown" else "/r"
        subprocess.run(["shutdown", flag, "/t", "20"], creationflags=NO_WINDOW)
        return _ok(action=action, in_seconds=20, note="the user can say 'cancel' to abort")

    # --------------------------------------------------------- memory
    def t_memory(self, action: str, text: str | None = None):
        if action == "save":
            if not text:
                return _err("text is required")
            item = self.memory.add(text)
            return _ok(saved=item["text"])
        if action == "delete":
            if not text:
                return _err("say what to forget")
            gone = self.memory.delete(text)
            return _ok(forgot=[g["text"] for g in gone]) if gone else _err("nothing matching found")
        items = self.memory.search(text if action == "search" else None, limit=15 if action == "search" else 20)
        return _ok(memories=[f"{i['added'][:10]}: {i['text']}" for i in items], total=len(self.memory.items))

    # -------------------------------------------------------- routines
    DEFAULT_ROUTINES = {
        "gaming": [{"do": "app", "target": "Discord"}, {"do": "app", "target": "VALORANT"}],
        "work": [{"do": "app", "target": "Visual Studio Code"}, {"do": "app", "target": "Chrome"}, {"do": "app", "target": "Spotify"}],
        "study": [{"do": "close", "target": "Discord"}, {"do": "youtube", "target": "lofi study music"}],
        "goodnight": [{"do": "media", "target": "stop"}, {"do": "volume", "target": "20"}],
    }

    def _routines(self) -> dict:
        path = self.cfg.DATA_DIR / "routines.json"
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            saved = {}
        out = dict(self.DEFAULT_ROUTINES)
        for k, v in saved.items():
            if v is None:
                out.pop(k, None)
            else:
                out[k] = v
        return out

    def _save_routines(self, changes: dict):
        path = self.cfg.DATA_DIR / "routines.json"
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            saved = {}
        saved.update(changes)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")

    @staticmethod
    def _rkey(name: str) -> str:
        key = re.sub(r"\s+", " ", (name or "").strip().lower())
        for w in (" mode", " routine", "وضع ", "روتين "):
            key = key.replace(w, "")
        return key.strip()

    def _find_routine(self, name: str):
        rs = self._routines()
        k = self._rkey(name)
        if k in rs:
            return k, rs
        close = difflib.get_close_matches(k, list(rs), n=1, cutoff=0.6)
        return (close[0] if close else None), rs

    def _step(self, do: str, target: str):
        t = (target or "").strip()
        if do == "app":
            return self.t_open_app(t)
        if do == "close":
            return self.t_close_app(t)
        if do in ("url", "google", "youtube", "spotify"):
            return self.t_browse(do, t)
        if do == "folder":
            return self.t_open_folder(t)
        if do == "project":
            return json.dumps(self.projects.run(t), ensure_ascii=False)
        if do == "volume":
            return self.t_volume("set", max(0, min(100, int(float(t)))))
        if do == "media":
            return self.t_media(t if t in ("play_pause", "next", "previous", "stop") else "play_pause")
        if do == "discord":
            return self.t_discord(t)
        if do == "wait":
            time.sleep(max(0.0, min(30.0, float(t or 1))))
            return _ok()
        return _err(f"unknown step {do}")

    def t_routine(self, action: str, name: str | None = None, steps: list | None = None):
        if action == "list":
            return _ok(routines={k: [f"{st['do']}: {st['target']}" for st in v] for k, v in self._routines().items()})
        if not name:
            return _err("name is required")
        if action == "save":
            if not steps:
                return _err("steps are required")
            clean = [{"do": str(st.get("do")), "target": str(st.get("target", ""))} for st in steps if isinstance(st, dict) and st.get("do")]
            key = self._rkey(name)
            self._save_routines({key: clean})
            return _ok(saved=key, steps=len(clean))
        key, rs = self._find_routine(name)
        if key is None:
            return _err("routine not found", available=list(rs))
        if action == "delete":
            self._save_routines({key: None})
            return _ok(deleted=key)
        results = []
        for st in rs[key]:
            try:
                r = json.loads(self._step(st["do"], st.get("target", "")))
                ok = r.get("ok", True)
            except Exception as e:
                ok, r = False, {"error": str(e)[:100]}
            results.append(f"{st['do']} {st.get('target', '')}: {'ok' if ok else r.get('error', 'failed')}")
            if st["do"] in ("app", "project", "url", "youtube", "google", "spotify"):
                time.sleep(0.8)
        log.info("Routine %s: %s", key, results)
        return _ok(routine=key, results=results)

    # --------------------------------------------------------- discord
    def t_discord(self, action: str):
        from . import keys

        if action == "open":
            return self.t_open_app("Discord")
        combo = {"mute": self.cfg.DISCORD_MUTE_KEY, "deafen": self.cfg.DISCORD_DEAFEN_KEY,
                 "disconnect": self.cfg.DISCORD_DISCONNECT_KEY}.get(action)
        if not combo:
            return _err("no Discord keybind set for this. In Discord: Settings > Keybinds > add 'Disconnect from voice', "
                        "then put it in .env as JARVIS_DISCORD_DISCONNECT_KEY")
        if IS_WIN and not any(p.lower().startswith("discord") for p in self._process_names()):
            return _err("Discord is not running")
        keys.send(combo)
        return _ok(sent=combo, action=action, note="toggle")

    @staticmethod
    def _process_names() -> set:
        try:
            import psutil

            return {p.info["name"] or "" for p in psutil.process_iter(["name"])}
        except Exception:
            return set()

    # -------------------------------------------------------- valorant
    def t_valorant_stats(self, what: str, count: int | None = None):
        from .valorant import ValorantError

        try:
            if what == "rank":
                return _ok(**self.valorant.rank())
            n = 1 if what == "last_match" else (count or 3)
            return _ok(**self.valorant.recent_matches(n))
        except ValorantError as e:
            msg = str(e)
            hint = {"riot_client_not_running": "Riot Client / VALORANT is not open - open it and ask again",
                    "not_signed_in": "not signed in to Riot",
                    "region_unknown_open_valorant_once": "open VALORANT once so the region is known"}.get(msg, msg)
            return _err(hint)

    # ------------------------------------------------------------ clips
    def _clips_dir(self) -> Path:
        vids = Path.home() / "Videos"
        return vids / "Captures" if self.cfg.CLIP_APP == "gamebar" and (vids / "Captures").is_dir() else vids

    def t_clip(self, action: str):
        from . import keys

        if action == "open_folder":
            d = self._clips_dir()
            subprocess.Popen(["explorer.exe", str(d)], creationflags=NO_WINDOW)
            return _ok(opened=str(d))
        combo = self.cfg.CLIP_SAVE_KEY if action == "save" else self.cfg.CLIP_RECORD_KEY
        keys.send(combo)
        app = "NVIDIA Instant Replay" if self.cfg.CLIP_APP == "nvidia" else "Xbox Game Bar"
        note = ("If nothing was saved, Instant Replay must be turned on in the NVIDIA app (Alt+Z > Instant Replay)."
                if self.cfg.CLIP_APP == "nvidia" else "Game Bar background recording must be on.")
        return _ok(sent=combo, via=app, note=note)

    # -------------------------------------------------------- projects
    def t_project(self, action: str, name: str | None = None, path: str | None = None,
                  commands: list | None = None, aliases: list | None = None):
        if action == "list":
            ps = self.projects.all(refresh=True)
            return _ok(projects=sorted(ps)[:60], count=len(ps))
        if not name:
            return _err("name is required")
        if action == "save":
            return json.dumps(self.projects.save(name, path, commands, aliases), ensure_ascii=False)
        return json.dumps(self.projects.run(name, editor=True, start=(action == "run")), ensure_ascii=False)

    def t_standby(self):
        self.standby_requested = True
        return _ok(standby=True)
