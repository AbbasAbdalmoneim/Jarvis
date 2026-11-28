"""
Code projects: find them on the PC, open them in VS Code and start their dev servers
in Windows Terminal (or cmd) by voice.

Projects are discovered automatically (folders with package.json / .git / Python files
under Documents, Desktop, source\\repos ...). Saved overrides live in data/projects.json.
"""
from __future__ import annotations

import ctypes
import difflib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger("jarvis.projects")
IS_WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if IS_WIN else 0

MARKERS = ("package.json", ".git", "pyproject.toml", "requirements.txt", "manage.py", "go.mod", "Cargo.toml")
SKIP = {
    "node_modules", ".venv", "venv", "env", ".git", "__pycache__", "dist", "build", ".next", "AppData", "site-packages",
    "My Music", "My Pictures", "My Videos", "Riot Games", "Valorant", "Zoom", "WindowsPowerShell", "Custom Office Templates",
}
SUB_APPS = ("client", "server", "frontend", "backend", "api", "web", "app", "admin")


def _known_folder(csidl: int) -> Path | None:
    if not IS_WIN:
        return None
    buf = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0:
        return Path(buf.value)
    return None


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-\.]+", "", s.lower())


class Projects:
    def __init__(self, path: Path, extra_dirs: list[str] | None = None):
        self.path = Path(path)
        self.extra_dirs = [Path(os.path.expandvars(os.path.expanduser(d))) for d in (extra_dirs or []) if d]
        self.lock = threading.Lock()
        self._found: dict[str, dict] | None = None
        self._found_at = 0.0

    # ---------------------------------------------------------- storage
    def _saved(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write(self, data):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    # -------------------------------------------------------- discovery
    def roots(self) -> list[Path]:
        home = Path.home()
        cands = [_known_folder(5), _known_folder(0x10), home / "Documents", home / "Desktop", home / "OneDrive" / "Documents",
                 home / "OneDrive" / "Desktop", home / "source" / "repos", home / "projects", home / "Projects", home / "dev",
                 home / "code", home / "Code", home / "GitHub", home / "Documents" / "GitHub", Path("C:/Projects"), Path("D:/Projects"),
                 *self.extra_dirs]
        out, seen = [], set()
        for c in cands:
            if c and c.is_dir():
                k = str(c.resolve()).lower()
                if k not in seen:
                    seen.add(k)
                    out.append(c)
        return out

    @staticmethod
    def _is_project(d: Path) -> bool:
        try:
            if any((d / m).exists() for m in MARKERS):
                return True
            return any((d / s / "package.json").exists() for s in SUB_APPS)
        except OSError:
            return False

    def _scan(self) -> dict[str, dict]:
        found: dict[str, dict] = {}

        def walk(d: Path, depth: int):
            try:
                kids = [k for k in d.iterdir() if k.is_dir() and k.name not in SKIP and not k.name.startswith(".")]
            except OSError:
                return
            for k in kids:
                if self._is_project(k):
                    key = k.name
                    if key in found and found[key]["path"] != str(k):
                        key = f"{k.name} ({k.parent.name})"
                    found[key] = {"path": str(k)}
                elif depth > 1:
                    walk(k, depth - 1)

        for r in self.roots():
            walk(r, 3)
        return found

    def all(self, refresh=False) -> dict[str, dict]:
        with self.lock:
            if refresh or self._found is None or time.time() - self._found_at > 300:
                self._found = self._scan()
                self._found_at = time.time()
                log.info("Found %d code projects", len(self._found))
            projects = {k: dict(v) for k, v in self._found.items()}
        for name, ov in self._saved().items():
            projects.setdefault(name, {}).update(ov)
        return {k: v for k, v in projects.items() if v.get("path")}

    def find(self, name: str):
        projects = self.all()
        if not projects:
            return None, []
        q = _norm(name)
        keys = list(projects)
        alias = {}
        for k, v in projects.items():
            alias[_norm(k)] = k
            for a in v.get("aliases") or []:
                alias[_norm(a)] = k
        if q in alias:
            k = alias[q]
            return (k, projects[k]), []
        contains = list(dict.fromkeys(k for a, k in alias.items() if q and (q in a or a in q)))
        if len(contains) == 1:
            return (contains[0], projects[contains[0]]), []
        close = [alias[c] for c in difflib.get_close_matches(q, list(alias), n=4, cutoff=0.6)]
        if close and not contains:
            return (close[0], projects[close[0]]), []
        sugg = list(dict.fromkeys([*contains, *close]))
        return None, sugg or difflib.get_close_matches(name, keys, n=5, cutoff=0.2)

    # ---------------------------------------------------------- running
    @staticmethod
    def _scripts(d: Path) -> dict:
        try:
            return json.loads((d / "package.json").read_text(encoding="utf-8")).get("scripts") or {}
        except Exception:
            return {}

    def commands(self, info: dict) -> list[dict]:
        if info.get("commands"):
            return [c if isinstance(c, dict) else {"dir": "", "cmd": c} for c in info["commands"]]
        root = Path(info["path"])
        out = []
        dirs = [("", root)] + [(s, root / s) for s in SUB_APPS if (root / s).is_dir()]
        for rel, d in dirs:
            sc = self._scripts(d)
            for s in ("dev", "start", "serve"):
                if s in sc:
                    out.append({"dir": rel, "cmd": "npm start" if s == "start" else f"npm run {s}"})
                    break
        if not out and (root / "manage.py").exists():
            out.append({"dir": "", "cmd": "python manage.py runserver"})
        # a root package.json that only starts the sub-apps (concurrently) is enough on its own
        if len(out) > 1 and out[0]["dir"] == "" and "concurrently" in json.dumps(self._scripts(root)):
            out = out[:1]
        return out

    @staticmethod
    def _vscode() -> str | None:
        exe = shutil.which("code")
        if exe:
            return exe
        for p in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "Code.exe",
                  Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Microsoft VS Code" / "Code.exe"):
            if p.exists():
                return str(p)
        return None

    def open_editor(self, path: str) -> bool:
        exe = self._vscode()
        if not exe:
            return False
        subprocess.Popen([exe, path], creationflags=NO_WINDOW, shell=exe.lower().endswith(".cmd"))
        return True

    @staticmethod
    def _terminal(title: str, cwd: Path, cmd: str):
        wt = shutil.which("wt")
        if wt:
            subprocess.Popen([wt, "-w", "jarvis", "nt", "--title", title, "-d", str(cwd), "cmd", "/k", cmd])
        else:
            subprocess.Popen(f'start "{title}" /D "{cwd}" cmd /k {cmd}', shell=True)

    def run(self, name: str, editor: bool = True, start: bool = True) -> dict:
        hit, sugg = self.find(name)
        if not hit:
            return {"ok": False, "error": "project not found", "suggestions": sugg[:5]}
        key, info = hit
        root = Path(info["path"])
        res = {"ok": True, "project": key, "path": str(root)}
        if editor:
            res["editor"] = "opened in VS Code" if self.open_editor(str(root)) else "VS Code not found"
        if start:
            cmds = self.commands(info)
            if not cmds:
                res["servers"] = "no start command found (tell him he can save one)"
            else:
                for c in cmds:
                    cwd = root / c["dir"] if c.get("dir") else root
                    self._terminal(f"{key} {c.get('dir') or ''}".strip(), cwd, c["cmd"])
                    time.sleep(0.4)
                res["servers"] = [f"{c.get('dir') or 'root'}: {c['cmd']}" for c in cmds]
        return res

    def save(self, name: str, path: str | None = None, commands: list | None = None, aliases: list | None = None):
        data = self._saved()
        hit, _ = self.find(name)
        key = hit[0] if hit else name
        entry = data.get(key, {})
        if path:
            p = Path(os.path.expandvars(os.path.expanduser(path)))
            if not p.is_dir():
                return {"ok": False, "error": "folder not found"}
            entry["path"] = str(p)
        elif not hit:
            return {"ok": False, "error": "project not found; give the folder path"}
        if commands is not None:
            entry["commands"] = [c if isinstance(c, dict) else {"dir": "", "cmd": str(c)} for c in commands]
        if aliases:
            entry["aliases"] = sorted(set((entry.get("aliases") or []) + list(aliases)))
        data[key] = entry
        self._write(data)
        return {"ok": True, "saved": key, **entry}
