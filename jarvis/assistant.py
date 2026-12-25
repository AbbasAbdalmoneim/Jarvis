"""
The conductor: listens for "Jarvis", records the command, asks Claude,
speaks the answer, keeps listening for follow-ups, then goes back to standby.
Runs in its own thread; talks to the Qt HUD through `Bridge` signals.
"""
from __future__ import annotations

import logging
import queue
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

from .audio import (
    ClapDetector,
    DefaultDeviceWatcher,
    MicStream,
    Player,
    Recorder,
    sfx_ack,
    sfx_activate,
    sfx_alarm,
    sfx_deactivate,
    sfx_error,
    sfx_startup,
)
from .brain import Brain, friendly_error
from .textutil import has_wake_word, strip_wake
from .tools import ToolBox
from .tts import TTS, Speaker

log = logging.getLogger("jarvis")

TOOL_LABELS = {
    "open_app": "LAUNCHING", "close_app": "TERMINATING", "list_open_windows": "SCANNING", "volume": "AUDIO CONTROL",
    "media": "MEDIA CONTROL", "brightness": "DISPLAY", "system_status": "DIAGNOSTICS", "weather": "WEATHER UPLINK",
    "browse": "BROWSING", "open_folder": "FILE SYSTEM", "timer": "TIMER SET", "screenshot": "CAPTURE",
    "look_at_screen": "VISUAL SCAN", "power": "POWER CONTROL", "standby": "STANDBY",
}


class Bridge(QObject):
    state = Signal(str)
    user_text = Signal(str)
    reply_text = Signal(str)
    status = Signal(str)
    capture_hidden = Signal(bool)
    hud_enabled = Signal(bool)
    notify = Signal(str, str)


class Assistant(threading.Thread):
    def __init__(self, cfg, bridge: Bridge):
        super().__init__(daemon=True, name="assistant")
        self.cfg = cfg
        self.bridge = bridge
        self.mic = MicStream(cfg.SAMPLE_RATE, cfg.BLOCK, cfg.MIC_DEVICE)
        self.player = Player(cfg.OUTPUT_DEVICE)
        self.tts = TTS(cfg)
        self.speaker = Speaker(self.tts, self.player, on_first_audio=lambda: self.bridge.state.emit("speaking"))
        self.tools = ToolBox(cfg, announce=self._queue_announcement, hide_hud=self._hide_hud)
        if cfg.BRAIN == "api":
            self.brain = Brain(cfg, self.tools)
            self._friendly = friendly_error
        else:
            from .brain_pro import ProBrain, friendly_pro_error

            self.brain = ProBrain(cfg, self.tools)
            self._friendly = friendly_pro_error
        self.recorder = Recorder(self.mic, cfg.MIC_SENSITIVITY, cfg.MIN_SPEECH_RMS)
        self.stt = None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wake")
        self.clap = ClapDetector(cfg.CLAP_MODE, cfg.CLAP_SENSITIVITY, debug=cfg.CLAP_DEBUG) if cfg.CLAP_WAKE else None
        self.acks: list = []  # pre-synthesized "Yes, sir?" clips

        self.ready = False
        self.active = False
        self.paused = False
        self.stopping = False
        self.force_listen = False
        self.interrupt = threading.Event()
        self.announcements: queue.Queue[str] = queue.Queue()
        self._stop_reply = False
        self.lang = "ar"
        self.in_game = None

    # --------------------------------------------------- public (any thread)
    def mic_level(self) -> float:
        return self.mic.level

    def out_level(self) -> float:
        return self.player.level

    def request_listen(self):
        """Hotkey / tray: start listening now (and cut Jarvis off if he's talking)."""
        if not self.ready:
            return
        self._stop_reply = True
        self.speaker.stop()
        self.force_listen = True
        self.interrupt.set()

    def set_paused(self, paused: bool):
        self.paused = paused
        log.info("Wake word listening %s", "paused" if paused else "resumed")

    def shutdown(self):
        self.stopping = True
        self.interrupt.set()
        try:
            self.speaker.stop()
            self.mic.stop()
            self.player.close()
        except Exception:
            pass

    # ------------------------------------------------------------- helpers
    def _queue_announcement(self, label: str):
        self.announcements.put(label)
        self.interrupt.set()

    def _hide_hud(self, hidden: bool):
        self.bridge.capture_hidden.emit(hidden)

    def _sfx(self, samples):
        if self.in_game and not self.cfg.GAME_SOUNDS:
            return
        if self.cfg.SOUND_FX:
            self.player.enqueue(samples)

    def _activate(self, sound=True):
        if not self.active:
            self.active = True
            self.bridge.user_text.emit("")
            self.bridge.reply_text.emit("")
            self.bridge.state.emit("boot")
            if sound:
                self._sfx(sfx_activate())

    def _deactivate(self):
        if self.active:
            self.active = False
            self.bridge.status.emit("")
            self.bridge.state.emit("idle")
            self._sfx(sfx_deactivate())

    # ----------------------------------------------------------------- run
    def run(self):
        try:
            self.mic.start()
            log.info("Loading speech recognition (first run downloads the models, be patient)...")
            self.bridge.notify.emit("J.A.R.V.I.S", "Loading speech models…")
            from .stt import STT

            self.stt = STT(self.cfg)
            if hasattr(self.brain, "warmup"):
                try:
                    self.brain.warmup()
                except Exception as e:
                    log.error("Claude session failed to start: %s", e)
                    self.bridge.notify.emit("J.A.R.V.I.S", "Couldn't connect to Claude. Run login.bat, then restart Jarvis.")
            self.recorder.calibrate()
            threading.Thread(target=self._prepare_acks, daemon=True).start()
            if self.cfg.GAME_MODE:
                from .games import GameWatcher

                GameWatcher(self._on_game, self._on_game_session).start()
            if self.cfg.FOLLOW_DEFAULT_DEVICES and not self.cfg.MIC_DEVICE and not self.cfg.OUTPUT_DEVICE:
                try:
                    DefaultDeviceWatcher(self.player.reopen, self.mic.reopen).start()
                except Exception as e:
                    log.warning("device following disabled: %s", e)
            self.ready = True
            log.info("Jarvis is online. Say 'Jarvis' or press %s.", self.cfg.HOTKEY)
            self.bridge.notify.emit("J.A.R.V.I.S", f"Online. Say “Jarvis” or press {self.cfg.HOTKEY}.")
            if self.cfg.GREETING:
                self._greet()
            self._loop()
        except Exception as e:
            log.exception("Assistant crashed")
            self.bridge.notify.emit("J.A.R.V.I.S error", str(e)[:200])

    def _greet(self):
        self._activate(sound=False)
        self._sfx(sfx_startup())
        time.sleep(1.5)  # the voice lands on the "lock-in" chord
        hour = time.localtime().tm_hour
        part = "صباح الخير" if 5 <= hour < 12 else "مساء الخير"
        self._say_now(f"{part} يا {self.cfg.USER_NAME}. جارفيس جاهز، ناديني متين ما دايرني.")
        time.sleep(0.4)
        self._deactivate()

    def _on_game(self, game):
        self.in_game = game
        log.info("Game in front: %s", game) if game else log.info("No game in front")
        if not self.cfg.GAME_HUD:
            self.bridge.hud_enabled.emit(game is None)
        if self._game_quiet() and not self.active:
            self.interrupt.set()  # leave the wake-word recorder right away

    def _on_game_session(self, running: bool):
        """A game started / was closed (alt-tabbing doesn't count)."""
        if self.stt:
            self.stt.set_game_mode(running)

    def _game_quiet(self) -> bool:
        """
        True while a game is in front and the wake word is off.
        Every sound the mic picks up (gunfire, team chat, your own callouts) would
        otherwise go through Whisper on the CPU, back to back, for the whole match.
        """
        return self.in_game is not None and self.cfg.GAME_WAKE != "voice"

    def _prepare_acks(self):
        clips = []
        for phrase in dict.fromkeys(self.cfg.ACK_PHRASES):  # unique, keep order
            try:
                a = self.tts.synth(phrase, lang="en")
                if a is not None:
                    clips.extend([(phrase, a)] * self.cfg.ACK_PHRASES.count(phrase))  # keep the weighting
            except Exception as e:
                log.warning("could not prepare '%s': %s", phrase, e)
        self.acks = clips
        log.info("Prepared %d wake replies", len(clips))

    def _ack(self):
        """'Yes, sir?' — instantly, from the pre-made clips."""
        if self.acks:
            phrase, audio = random.choice(self.acks)
        else:
            phrase = self.cfg.ACK_PHRASES[0] if self.cfg.ACK_PHRASES else ""
            audio = self.tts.synth(phrase, lang="en") if phrase else None
        if audio is None:
            return
        self.bridge.reply_text.emit(phrase)
        self.mic.enabled = False
        self.bridge.state.emit("speaking")
        self.player.enqueue(audio)
        self._mic_back()

    def _say_now(self, text: str):
        self.bridge.reply_text.emit(text)
        self.mic.enabled = False
        self.speaker.begin()
        self.speaker.say(text)
        self.speaker.finish(timeout=30)
        self._mic_back()

    def _mic_back(self):
        end = time.time() + 4
        while self.player.busy() and time.time() < end:  # don't record our own sounds
            time.sleep(0.03)
        time.sleep(0.12)  # let the speaker tail die out
        self.mic.flush()
        self.mic.enabled = True

    # ----------------------------------------------------------- wake loop
    def _handle_pending(self) -> bool:
        if self.force_listen:
            self.force_listen = False
            self.interrupt.clear()
            threading.Thread(target=self.stt.prepare, daemon=True).start()  # loads while he says "Yes, sir?"
            self._activate(sound=True)
            self._ack()
            self._conversation("", self.lang, first_timeout=self.cfg.LISTEN_TIMEOUT_SEC)
            if self.clap:
                self.clap.reset()
            return True
        try:
            label = self.announcements.get_nowait()
        except queue.Empty:
            self.interrupt.clear()
            return False
        self.interrupt.clear()
        self._announce(label)
        return True

    def _loop(self):
        cfg = self.cfg
        while not self.stopping:
            if self._handle_pending():
                continue
            if self.paused or self._game_quiet():
                self.interrupt.wait(0.2)  # the hotkey and reminders still get through
                self.mic.flush()
                continue
            if self.player.busy():  # don't wake-check our own sounds
                self._mic_back()

            woke = threading.Event()
            checked = threading.Event()

            def early(clip):
                def job():
                    try:
                        ok, heard = self.stt.check_wake(clip)
                        if heard:
                            log.debug("wake check: %s -> %s", heard, ok)
                        if ok:
                            woke.set()
                            self._activate(sound=False)  # HUD boots while you're still talking
                    except Exception:
                        log.exception("wake check failed")
                    finally:
                        checked.set()

                self.pool.submit(job)

            audio = self.recorder.record(
                end_silence=cfg.END_SILENCE_SEC,
                max_sec=cfg.MAX_UTTERANCE_SEC,
                early_sec=cfg.WAKE_CHECK_SEC,
                on_early=early,
                should_abort=lambda: checked.is_set() and not woke.is_set(),
                interrupt=self.interrupt,
                clap=self.clap,
            )
            if audio is Recorder.CLAP:  # 👏👏
                log.info("double clap -> waking up")
                self._activate(sound=True)
                self._ack()
                self._conversation("", self.lang, first_timeout=cfg.LISTEN_TIMEOUT_SEC)
                self.clap.reset()
                continue
            if audio is Recorder.INTERRUPTED or audio is None:
                continue
            checked.wait(6)
            if not woke.is_set():
                continue

            # "Jarvis ..." confirmed
            self._sfx(sfx_activate())
            self.bridge.state.emit("thinking")
            text, lang = self.stt.transcribe(audio, skip_sec=0.7)
            log.info("heard [%s]: %s", lang, text)
            cmd = strip_wake(text)
            if cmd:
                self.lang = lang
                self._conversation(cmd, lang)
            else:  # just "Jarvis" -> "Yes, sir?" and wait for the command
                self._ack()
                self._conversation("", lang, first_timeout=cfg.LISTEN_TIMEOUT_SEC)
            if self.clap:
                self.clap.reset()

    # -------------------------------------------------------- conversation
    def _conversation(self, cmd: str, lang: str, first_timeout: float | None = None):
        cfg = self.cfg
        timeout = first_timeout or cfg.FOLLOWUP_SEC
        misses = 0
        while not self.stopping:
            if not cmd:
                self.bridge.state.emit("listening")
                self.bridge.status.emit("")
                self._mic_back()
                audio = self.recorder.record(
                    start_timeout=timeout, end_silence=cfg.END_SILENCE_SEC, max_sec=cfg.MAX_UTTERANCE_SEC, interrupt=self.interrupt
                )
                if audio is Recorder.INTERRUPTED:
                    if self.force_listen:  # hotkey pressed again -> just keep listening
                        self.force_listen = False
                        self.interrupt.clear()
                        timeout = cfg.LISTEN_TIMEOUT_SEC
                        continue
                    if not self.announcements.empty():
                        self.interrupt.clear()
                        self._announce(self.announcements.get_nowait(), nested=True)
                        continue
                    break
                if audio is None:
                    break  # silence -> back to standby
                self._sfx(sfx_ack())
                self.bridge.state.emit("thinking")
                text, lang = self.stt.transcribe(audio)
                log.info("heard [%s]: %s", lang, text)
                cmd = strip_wake(text) if has_wake_word(text) else text
                if not cmd:
                    misses += 1
                    if misses >= 2:
                        break
                    timeout = cfg.FOLLOWUP_SEC
                    continue
            misses = 0
            self.lang = lang
            self.bridge.user_text.emit(cmd)
            self._respond(cmd, lang)
            cmd = ""
            timeout = cfg.FOLLOWUP_SEC
            if self.tools.standby_requested:
                self.tools.standby_requested = False
                break
            if self.force_listen:  # interrupted with the hotkey while talking
                self.force_listen = False
                self.interrupt.clear()
                timeout = cfg.LISTEN_TIMEOUT_SEC
            elif self._game_quiet():
                break  # one command per key press: don't take game audio for a follow-up
        self._deactivate()

    def _respond(self, cmd: str, lang: str):
        self.bridge.state.emit("thinking")
        self.bridge.reply_text.emit("")
        self.mic.enabled = False
        self._stop_reply = False
        self.speaker.begin()
        parts: list[str] = []

        def on_sentence(s: str):
            if self._stop_reply:
                return
            parts.append(s)
            self.bridge.reply_text.emit(" ".join(parts))
            self.speaker.say(s)

        def on_tool(name, _inp):
            self.bridge.status.emit(TOOL_LABELS.get(name, name.upper()))

        try:
            self.brain.ask(cmd, lang, on_sentence, on_tool, should_stop=lambda: self._stop_reply)
        except Exception as e:
            log.exception("Claude request failed")
            self.bridge.state.emit("error")
            self._sfx(sfx_error())
            on_sentence(self._friendly(e, lang))
        finally:
            self.bridge.status.emit("")
        log.info("reply: %s", " ".join(parts)[:300])
        if not self._stop_reply:
            self.speaker.finish(timeout=120)
        self._mic_back()

    # -------------------------------------------------------- reminders
    def _announce(self, label: str, nested: bool = False):
        self._activate(sound=False)
        self._sfx(sfx_alarm())
        time.sleep(0.9)
        name = self.cfg.USER_NAME
        if self.lang == "ar":
            text = f"يا {name}، تذكير: {label}" if label else f"يا {name}، الوقت انتهى."
        else:
            text = f"Sir, a reminder: {label}" if label else "Sir, your timer is up."
        self.bridge.user_text.emit("")
        self._say_now(text)
        if self._game_quiet() and not nested:
            self._deactivate()
        elif not nested:
            self._conversation("", self.lang, first_timeout=self.cfg.FOLLOWUP_SEC)
