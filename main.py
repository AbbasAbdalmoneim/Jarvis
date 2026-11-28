"""
J.A.R.V.I.S — voice assistant for Windows
Run:   python main.py            (normal)
       python main.py --demo     (just the HUD animation, no mic / AI needed)
"""
from __future__ import annotations

import argparse
import logging
import math
import os
import random
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

if sys.stdout is None or sys.stderr is None:  # pythonw.exe: no console -> give libraries somewhere to write
    _null = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or _null
    sys.stderr = sys.stderr or _null
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import config as cfg
from jarvis.overlay import HudOverlay


def setup_logging(debug=False):
    cfg.LOG_DIR.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    fh = RotatingFileHandler(cfg.LOG_DIR / "jarvis.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stdout is not None and getattr(sys.stdout, "name", "") != os.devnull:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        root.addHandler(sh)
    for noisy in ("httpx", "httpx2", "httpcore", "anthropic", "faster_whisper", "urllib3", "comtypes", "claude_agent_sdk"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


_MUTEX = None


def single_instance() -> bool:
    """Newest Jarvis wins: if an older one is running, close it and take over."""
    global _MUTEX
    if sys.platform != "win32":
        return True
    import ctypes
    import time as _time

    k32 = ctypes.windll.kernel32
    for attempt in range(30):
        h = k32.CreateMutexW(None, False, "JARVIS_Assistant_SingleInstance")
        if k32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
            _MUTEX = h
            return True
        k32.CloseHandle(h)
        if attempt == 0:
            kill_other_instances()
        _time.sleep(0.2)
    return False


def release_instance():
    global _MUTEX
    if _MUTEX and sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.CloseHandle(_MUTEX)
        _MUTEX = None


def kill_other_instances():
    import psutil

    skip = {os.getpid(), os.getppid()}
    base = str(cfg.BASE_DIR).lower()
    victims = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if p.info["pid"] in skip or not (p.info["name"] or "").lower().startswith("python"):
                continue
            cmd = " ".join(p.info["cmdline"] or []).lower()
            if "main.py" not in cmd:
                continue
            try:
                cwd = p.cwd().lower().rstrip("\\/")
            except Exception:
                cwd = ""
            if base in cmd or cwd == base.rstrip("\\/"):
                victims.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    for p in victims:
        try:
            p.terminate()
        except Exception:
            pass
    psutil.wait_procs(victims, timeout=4)
    if victims:
        logging.getLogger("jarvis").info("Closed %d older Jarvis process(es)", len(victims))


def watch_for_updates(app, on_change):
    """Restart automatically when Jarvis' code or .env changes (so updates apply by themselves)."""
    files = [cfg.BASE_DIR / ".env", *cfg.BASE_DIR.glob("*.py"), *(cfg.BASE_DIR / "jarvis").glob("*.py")]

    def stamp():
        out = []
        for f in files + list((cfg.BASE_DIR / "jarvis").glob("*.py")):
            try:
                out.append((str(f), f.stat().st_mtime))
            except OSError:
                pass
        return sorted(set(out))

    state = {"base": stamp(), "pending": None}

    def tick():
        cur = stamp()
        if cur == state["base"]:
            state["pending"] = None
            return
        if state["pending"] != cur:  # wait until files stop changing
            state["pending"] = cur
            return
        logging.getLogger("jarvis").info("Code/settings changed -> restarting Jarvis")
        on_change()

    t = QTimer(app)
    t.timeout.connect(tick)
    t.start(2000)
    app._update_timer = t


def restart_self(assistant, tray, app):
    import subprocess

    try:
        assistant.shutdown()
        tray.hide()
    except Exception:
        pass
    release_instance()
    subprocess.Popen([sys.executable, str(cfg.BASE_DIR / "main.py"), *sys.argv[1:]], cwd=str(cfg.BASE_DIR))
    app.quit()


def tray_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(cfg.HUD_COLOR)
    p.setPen(QPen(c, 4))
    p.drawEllipse(QPointF(32, 32), 26, 26)
    p.setPen(QPen(c, 6))
    for i in range(3):
        p.drawArc(QRectF(14, 14, 36, 36), int((i * 120 + 20) * 16), int(80 * 16))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(235, 252, 255))
    p.drawEllipse(QPointF(32, 32), 7, 7)
    p.end()
    return QIcon(pm)


# ------------------------------------------------------------------ demo
def run_demo(app, overlay):
    """Cycle through all HUD states with fake audio so you can see the animation."""
    try:
        from jarvis.audio import Player, sfx_ack, sfx_activate, sfx_deactivate

        player = Player(cfg.OUTPUT_DEVICE)
    except Exception:
        player = None

    fake = {"mic": 0.0, "out": 0.0}
    overlay.mic_level = lambda: fake["mic"]
    overlay.out_level = lambda: fake["out"]
    t = {"v": 0.0}
    reply = "حاضر يا {n}، فتحت ليك فالورانت ورفعت الصوت لسبعين في المية. بالتوفيق في الماتش!".format(n=cfg.USER_NAME)
    steps = [
        (0.0, "boot", lambda: player and player.enqueue(sfx_activate())),
        (1.4, "listening", lambda: overlay.set_user_text("")),
        (3.4, "thinking", lambda: (overlay.set_user_text("جارفيس، افتح فالورانت وعلّي الصوت شوية"), player and player.enqueue(sfx_ack()))),
        (5.2, "speaking", lambda: None),
        (8.6, "idle", lambda: player and player.enqueue(sfx_deactivate())),
        (10.5, "restart", lambda: None),
    ]
    state = {"i": 0}

    def tick():
        t["v"] += 0.03
        now = t["v"]
        while state["i"] < len(steps) and now >= steps[state["i"]][0]:
            _, st, fn = steps[state["i"]]
            state["i"] += 1
            if st == "restart":
                t["v"] = 0.0
                state["i"] = 0
                return
            overlay.set_state(st)
            fn()
        talk = abs(math.sin(now * 7.3)) * abs(math.sin(now * 2.2)) * 0.16 + random.random() * 0.015
        st = overlay.r.state
        fake["mic"] = talk if st in ("boot", "listening") else 0.002
        fake["out"] = talk * 1.4 if st == "speaking" else 0.0
        if st == "speaking":
            overlay.set_reply_text(reply[: int((now - 5.2) * 28)])

    timer = QTimer(app)
    timer.timeout.connect(tick)
    timer.start(30)
    app._demo_timer = timer  # keep a reference


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="show the HUD animation only")
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()
    os.chdir(cfg.BASE_DIR)
    setup_logging(args.debug)
    try:  # games get the CPU first; Jarvis takes what's left
        import psutil

        if sys.platform == "win32":
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    except Exception:
        pass
    log = logging.getLogger("jarvis")

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("J.A.R.V.I.S")

    overlay = HudOverlay(cfg.HUD_COLOR, cfg.HUD_SCALE, cfg.HUD_POSITION)

    if args.demo:  # the demo never replaces a running Jarvis
        run_demo(app, overlay)
        return app.exec()

    if not single_instance():
        QMessageBox.information(None, "J.A.R.V.I.S", "Another Jarvis is still running and couldn't be closed.")
        return 0

    if cfg.BRAIN == "api" and not cfg.ANTHROPIC_API_KEY:
        QMessageBox.warning(
            None,
            "J.A.R.V.I.S",
            "ANTHROPIC_API_KEY is missing.\n\nOpen the .env file in the Jarvis folder and paste your Claude API key, "
            "or set JARVIS_BRAIN=pro to use your Claude subscription instead.",
        )
        return 1
    if cfg.BRAIN != "api":
        from jarvis.login import status

        st = status()
        if st is not None and not st.get("loggedIn"):
            QMessageBox.warning(
                None,
                "J.A.R.V.I.S",
                "Jarvis isn't signed in to your Claude account yet.\n\nRun login.bat once (sign in with your Pro account), then start Jarvis again.",
            )
            return 1

    from jarvis.assistant import Assistant, Bridge
    from jarvis.hotkey import GlobalHotkey

    bridge = Bridge()
    try:
        assistant = Assistant(cfg, bridge)
    except Exception as e:
        log.exception("startup failed")
        QMessageBox.critical(None, "J.A.R.V.I.S", f"Could not start audio:\n{e}\n\nIs a microphone connected?")
        return 1

    overlay.mic_level = assistant.mic_level
    overlay.out_level = assistant.out_level
    bridge.state.connect(overlay.set_state)
    bridge.user_text.connect(overlay.set_user_text)
    bridge.reply_text.connect(overlay.set_reply_text)
    bridge.status.connect(overlay.set_status)
    bridge.capture_hidden.connect(overlay.set_capture_hidden)
    bridge.hud_enabled.connect(overlay.set_enabled)

    # tray icon + menu
    tray = QSystemTrayIcon(tray_icon(), app)
    tray.setToolTip("J.A.R.V.I.S — say “Jarvis”")
    menu = QMenu()
    act_talk = QAction(f"Talk to Jarvis  ({cfg.HOTKEY})", menu)
    act_talk.triggered.connect(assistant.request_listen)
    act_pause = QAction("Pause wake word", menu, checkable=True)
    act_pause.toggled.connect(assistant.set_paused)
    act_logs = QAction("Open logs folder", menu)
    act_logs.triggered.connect(lambda: os.startfile(cfg.LOG_DIR) if sys.platform == "win32" else None)
    act_quit = QAction("Quit", menu)

    def quit_app():
        assistant.shutdown()
        tray.hide()
        app.quit()

    act_quit.triggered.connect(quit_app)
    for a in (act_talk, act_pause, act_logs):
        menu.addAction(a)
    menu.addSeparator()
    menu.addAction(act_quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: assistant.request_listen() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()
    bridge.notify.connect(lambda title, text: tray.showMessage(title, text, tray_icon(), 4000))
    app._tray, app._menu = tray, menu  # keep references alive

    GlobalHotkey(cfg.HOTKEY, assistant.request_listen).start()
    watch_for_updates(app, lambda: restart_self(assistant, tray, app))
    assistant.start()
    code = app.exec()
    assistant.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
