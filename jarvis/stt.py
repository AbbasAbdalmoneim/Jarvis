"""
Speech-to-text with faster-whisper.

Two models:
  * wake model  (small, "base")  -> only answers "did they say Jarvis?"
  * main model  ("large-v3-turbo" on GPU, "small" on CPU) -> the real command,
    Sudanese Arabic or English, language auto-detected (restricted to ar/en).
"""
from __future__ import annotations

import logging
import time

import numpy as np

from . import cuda_paths
from .textutil import has_wake_word, is_hallucination

log = logging.getLogger("jarvis.stt")

SR = 16000
# a little context helps Whisper with names, apps and mixed Arabic/English
PROMPT_AR = "جارفيس، افتح كروم. شغّل لي أغنية في يوتيوب. داير أعرف الطقس. علّي الصوت شوية. Valorant, Discord, Spotify."
PROMPT_EN = "Jarvis, open Chrome. Play some music on YouTube. What's the weather? Turn the volume up. Valorant, Discord, Spotify."


class STT:
    def __init__(self, cfg):
        cuda_paths.setup()
        from faster_whisper import WhisperModel  # heavy import

        self._WM = WhisperModel
        self.cfg = cfg
        self.device = "cpu"
        self.last_lang = "ar"
        import threading

        self.lock = threading.RLock()
        self._gpu_model = None
        self._cpu_model = None
        self.game_mode = False
        self.model = self._load_main()
        if self.device == "cuda":
            self._gpu_model = self.model
        wake_name = cfg.WAKE_MODEL
        if wake_name == "same":
            self.wake = self.model
        else:
            t = time.time()
            # always on the CPU: keeps the graphics card free for your games
            self.wake = WhisperModel(wake_name, device="cpu", compute_type="int8", cpu_threads=2)
            log.info("Wake model %s ready on CPU (%.1fs)", wake_name, time.time() - t)

    # ------------------------------------------------------------- load
    def _load_main(self):
        cfg = self.cfg
        want = cfg.WHISPER_DEVICE
        if want in ("auto", "cuda"):
            try:
                import ctranslate2

                if ctranslate2.get_cuda_device_count() > 0:
                    t = time.time()
                    m = self._WM(cfg.WHISPER_MODEL, device="cuda", compute_type="int8_float16")
                    self._warmup(m)  # surfaces missing cuBLAS/cuDNN DLLs right now
                    self.device = "cuda"
                    log.info("Whisper %s ready on GPU (%.1fs)", cfg.WHISPER_MODEL, time.time() - t)
                    return m
                log.warning("No CUDA GPU visible to CTranslate2 -> CPU")
            except Exception as e:
                log.warning("GPU Whisper failed (%s) -> falling back to CPU. Run setup.bat GPU step to fix.", e)
        t = time.time()
        name = cfg.WHISPER_MODEL_CPU
        m = self._WM(name, device="cpu", compute_type="int8")
        log.info("Whisper %s ready on CPU (%.1fs)", name, time.time() - t)
        return m

    @staticmethod
    def _warmup(m):
        segs, _ = m.transcribe(np.zeros(SR, np.float32), language="en", beam_size=1, without_timestamps=True)
        list(segs)

    # ------------------------------------------------------------- wake
    def check_wake(self, audio: np.ndarray) -> tuple[bool, str]:
        """Cheap check: does this clip contain the word 'Jarvis'?"""
        if self.wake is None:  # WAKE_MODEL=same while a game has the GPU
            self.prepare()
        texts = []
        for lang in ("en", "ar"):
            segs, _ = self.wake.transcribe(
                audio,
                language=lang,
                beam_size=1,
                without_timestamps=True,
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                vad_filter=False,
            )
            text = " ".join(s.text for s in segs).strip()
            texts.append(text)
            if has_wake_word(text):
                return True, text
            if lang == "en" and not text:
                break  # nothing intelligible at all, skip the Arabic pass
        return False, " | ".join(texts)

    # ------------------------------------------------------------- games
    def _set_main(self, model):
        if self.cfg.WAKE_MODEL == "same":
            self.wake = model
        self.model = model

    def prepare(self):
        """Load the in-game CPU model if it isn't there yet (called when you press the hotkey)."""
        with self.lock:
            if self.model is None:
                t = time.time()
                # 2 threads: a command may take a moment longer, but the game keeps its cores
                self._cpu_model = self._WM(self.cfg.WHISPER_MODEL_CPU, device="cpu", compute_type="int8", cpu_threads=2)
                self._set_main(self._cpu_model)
                log.info("Game mode: CPU speech model ready (%.1fs)", time.time() - t)

    def set_game_mode(self, on: bool):
        """In a game: free the graphics card and load nothing until a command is actually given."""
        import gc

        with self.lock:
            if on == self.game_mode:
                return
            self.game_mode = on
            if on and self.device == "cuda":
                old, self._gpu_model = self._gpu_model, None
                self._set_main(None)
                try:
                    old.model.unload_model()  # hand the VRAM back now, don't wait for the garbage collector
                except Exception as e:
                    log.debug("unload_model: %s", e)
                del old
                gc.collect()
                log.info("Game mode: speech model moved off the GPU")
            elif not on and self.device == "cuda":
                self._gpu_model = self._WM(self.cfg.WHISPER_MODEL, device="cuda", compute_type="int8_float16")
                self._set_main(self._gpu_model)
                self._cpu_model = None  # give the RAM back
                gc.collect()
                log.info("Game over: speech model back on the GPU")

    def transcribe(self, audio: np.ndarray, skip_sec: float = 0.0) -> tuple[str, str]:
        """Return (text, lang) where lang is 'ar' or 'en'."""
        with self.lock:
            self.prepare()
            return self._transcribe(audio, skip_sec)

    def _transcribe(self, audio, skip_sec):
        if len(audio) < SR * 0.3:
            return "", self.last_lang
        # detect the language on the part *after* the wake word when possible
        probe = audio[int(skip_sec * SR) :] if len(audio) - skip_sec * SR > SR * 0.8 else audio
        try:
            lang, prob, all_probs = self.model.detect_language(probe)
            probs = dict(all_probs or [])
        except Exception:
            lang, prob, probs = self.last_lang, 0.0, {}
        ar, en = probs.get("ar", 0.0), probs.get("en", 0.0)
        pref = getattr(self.cfg, "PREFERRED_LANG", "ar")
        if lang not in ("ar", "en"):
            # Sudanese Arabic is sometimes detected as Urdu/Persian/Somali etc.
            lang = "en" if en > ar * 1.5 else "ar"
        elif lang == "en" and pref == "ar" and prob < 0.8 and ar > 0.04:
            # short Arabic commands full of English app names ("افتح كروم") look English to Whisper
            lang = "ar"
        elif prob < 0.5:
            lang = pref
        log.debug("lang %s (p=%.2f, ar=%.2f, en=%.2f)", lang, prob, ar, en)

        segs, _ = self.model.transcribe(
            audio,
            language=lang,
            beam_size=5,
            initial_prompt=PROMPT_AR if lang == "ar" else PROMPT_EN,
            condition_on_previous_text=False,
            without_timestamps=True,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 400},
        )
        text = " ".join(s.text.strip() for s in segs).strip()
        if is_hallucination(text) or text in (PROMPT_AR, PROMPT_EN):
            text = ""
        from .textutil import strip_wake

        if strip_wake(text):  # "Jarvis." alone says nothing about the language you speak
            self.last_lang = lang
        return text, lang
