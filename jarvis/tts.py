"""
Text-to-speech.
Primary: Microsoft Edge neural voices via `edge-tts` (free, needs internet).
Fallback: Windows' built-in SAPI voices (offline).

`Speaker` runs a small pipeline: sentences go in, get synthesized in a
background thread, and are queued into the Player gap-free, so Jarvis starts
talking while Claude is still writing the rest of the answer.
"""
from __future__ import annotations

import logging
import os
import queue
import sys
import tempfile
import threading
import time
import wave

import numpy as np

from .textutil import clean_for_tts, is_arabic

log = logging.getLogger("jarvis.tts")
SR = 24000


class GeminiError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class TTS:
    def __init__(self, cfg):
        self.cfg = cfg
        self._edge_ok = True

    def synth(self, text: str, lang: str | None = None) -> np.ndarray | None:
        text = clean_for_tts(text)
        if not text:
            return None
        ar = is_arabic(text) if lang is None else lang == "ar"
        c = self.cfg
        voice, rate, pitch = (c.VOICE_AR, c.TTS_RATE_AR, c.TTS_PITCH_AR) if ar else (c.VOICE_EN, c.TTS_RATE_EN, c.TTS_PITCH_EN)
        audio = None
        if self._use_gemini(ar):
            try:
                audio = self._gemini(text, ar)
            except Exception as e:
                self._gemini_fail(e)
        if audio is None and self._edge_ok:
            try:
                audio = self._edge(text, voice, rate, pitch)
            except Exception as e:
                log.warning("edge-tts failed (%s), using Windows voice", e)
        if audio is None:
            audio = self._sapi(text)
        if audio is not None and self.cfg.VOICE_FX:
            audio = self._fx(audio)
        return audio

    # ------------------------------------------------------------ Gemini
    def _use_gemini(self, ar: bool) -> bool:
        c = self.cfg
        if not c.GEMINI_API_KEY or c.GEMINI_FOR == "off" or (c.GEMINI_FOR == "ar" and not ar):
            return False
        return time.time() >= getattr(self, "_gemini_pause", 0)

    def _gemini_fail(self, e):
        code = getattr(e, "code", None)
        if code == 429:
            wait, why = 120, "free-tier limit reached"
        elif code in (400, 401, 403, 404):
            wait, why = 600, f"rejected: {getattr(e, 'message', e)}"[:200]
        else:
            wait, why = 20, str(e)[:120]
        self._gemini_pause = time.time() + wait
        log.warning("Gemini voice unavailable: %s -> Edge voice for %ds", why, wait)

    def _gemini(self, text: str, ar: bool) -> np.ndarray:
        import base64
        import io
        import json
        import urllib.request

        c = self.cfg
        style = c.GEMINI_STYLE_AR if ar else c.GEMINI_STYLE_EN
        body = {
            "contents": [{"role": "user", "parts": [{"text": f"{style}:\n{text}"}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": c.GEMINI_VOICE}}},
            },
        }
        t = time.time()
        try:
            data = self._gemini_post(body)
        except GeminiError as e:
            # the model sometimes refuses a styled prompt ("tried to generate text"): retry with the bare text
            if e.code != 400 or "key" in e.message.lower():
                raise
            log.info("gemini retry without style: %s", e.message[:150])
            body["contents"][0]["parts"][0]["text"] = text
            data = self._gemini_post(body)
        part = next(p for p in data["candidates"][0]["content"]["parts"] if "inlineData" in p)["inlineData"]
        raw = base64.b64decode(part["data"])
        if raw[:4] == b"RIFF":
            with wave.open(io.BytesIO(raw)) as w:
                sr, pcm = w.getframerate(), w.readframes(w.getnframes())
        else:
            mime = part.get("mimeType", "")
            sr = int(mime.split("rate=")[1].split(";")[0]) if "rate=" in mime else 24000
            pcm = raw
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        if sr != SR:
            from .audio import _resample

            x = _resample(x, sr, SR)
        log.info("gemini voice: %.1fs for %d chars", time.time() - t, len(text))
        return x

    def _gemini_post(self, body: dict) -> dict:
        import json
        import urllib.error
        import urllib.request

        c = self.cfg
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{c.GEMINI_TTS_MODEL}:generateContent",
            data=json.dumps(body).encode(), method="POST",
            headers={"x-goog-api-key": c.GEMINI_API_KEY.strip(), "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8", "replace"))["error"]["message"]
            except Exception:
                msg = str(e)
            raise GeminiError(e.code, msg) from None

    # ---------------------------------------------------------- edge-tts
    def _edge(self, text, voice, rate="+0%", pitch="+0Hz"):
        import asyncio

        import edge_tts
        import miniaudio

        async def collect():
            comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, connect_timeout=8, receive_timeout=20)
            return b"".join([c["data"] async for c in comm.stream() if c["type"] == "audio"])

        # our own event loop (edge-tts' stream_sync can hang forever on network errors)
        mp3 = asyncio.run(asyncio.wait_for(collect(), timeout=25))
        if not mp3:
            raise RuntimeError("no audio received")
        dec = miniaudio.decode(mp3, output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=SR)
        return np.asarray(dec.samples, dtype=np.float32)

    # -------------------------------------------------- Windows SAPI5
    def _sapi(self, text):
        if sys.platform != "win32":
            return None
        try:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            if is_arabic(text):  # pick an Arabic voice if one is installed
                toks = voice.GetVoices()
                for i in range(toks.Count):
                    if "arab" in toks.Item(i).GetDescription().lower():
                        voice.Voice = toks.Item(i)
                        break
            stream = comtypes.client.CreateObject("SAPI.SpFileStream")
            path = os.path.join(tempfile.gettempdir(), "jarvis_sapi.wav")
            stream.Open(path, 3)  # SSFMCreateForWrite
            voice.AudioOutputStream = stream
            voice.Speak(text)
            stream.Close()
            with wave.open(path, "rb") as w:
                sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
                raw = w.readframes(w.getnframes())
            x = np.frombuffer(raw, dtype=np.int16 if sw == 2 else np.uint8).astype(np.float32)
            x = x / 32768.0 if sw == 2 else (x - 128) / 128.0
            if ch > 1:
                x = x.reshape(-1, ch).mean(axis=1)
            from .audio import _resample

            return _resample(x, sr, SR)
        except Exception as e:
            log.error("SAPI fallback failed: %s", e)
            return None

    # ----------------------------------------------------- voice colour
    @staticmethod
    def _fx(x: np.ndarray) -> np.ndarray:
        """Subtle comb/chorus shimmer for a slightly 'digital' assistant voice."""
        y = x.copy()
        for delay_ms, g in ((9, 0.16), (17, 0.09)):
            d = int(SR * delay_ms / 1000)
            y[d:] += g * x[:-d]
        peak = float(np.max(np.abs(y)) + 1e-9)
        return (y / max(1.0, peak / 0.95)).astype(np.float32)


class Speaker:
    """Sentence queue -> synth thread -> player. Thread-safe."""

    _END = object()

    def __init__(self, tts: TTS, player, on_first_audio=None):
        self.tts = tts
        self.player = player
        self.on_first_audio = on_first_audio
        self.q: queue.Queue = queue.Queue()
        self._done = threading.Event()
        self._done.set()
        self._gen = 0  # bumps on stop() so stale sentences are dropped
        self._last_id = 0
        self._started = False
        threading.Thread(target=self._worker, daemon=True, name="tts").start()

    def begin(self):
        self._done.clear()
        self._started = False
        self._last_id = 0

    def say(self, sentence: str):
        if sentence and sentence.strip():
            self._done.clear()
            self.q.put((self._gen, sentence))

    def finish(self, timeout=120) -> bool:
        """Block until everything queued so far has been spoken."""
        self.q.put((self._gen, self._END))
        return self._done.wait(timeout)

    def stop(self):
        self._gen += 1
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self.player.stop_all()
        self._done.set()

    def _worker(self):
        while True:
            gen, item = self.q.get()
            if gen != self._gen:
                continue
            if item is self._END:
                if self._last_id:
                    self.player.wait(self._last_id, timeout=90)
                self._done.set()
                continue
            try:
                audio = self.tts.synth(item)
            except Exception as e:
                log.error("TTS error: %s", e)
                audio = None
            if audio is None or gen != self._gen:
                continue
            if not self._started:
                self._started = True
                if self.on_first_audio:
                    self.on_first_audio()
            self._last_id = self.player.enqueue(audio, SR)
