"""
Audio I/O:
  MicStream  - always-on microphone at 16 kHz, pushes 30 ms blocks to a queue
  Player     - one persistent output stream, gapless queue, live output level
  Recorder   - energy VAD: waits for speech, records until a pause
  sfx        - synthesized UI sounds (no asset files needed)
"""
from __future__ import annotations

import collections
import logging
import queue
import threading
import time

import numpy as np

try:
    import sounddevice as sd
except Exception as e:  # PortAudio missing etc.
    sd = None
    _SD_ERR = e

log = logging.getLogger("jarvis.audio")


def _resample(x: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or len(x) == 0:
        return x.astype(np.float32, copy=False)
    n = int(round(len(x) * dst / src))
    xp = np.linspace(0, 1, len(x), endpoint=False)
    fp = np.linspace(0, 1, n, endpoint=False)
    return np.interp(fp, xp, x).astype(np.float32)


def _device(dev):
    if dev is None:
        return None
    try:
        return int(dev)
    except (TypeError, ValueError):
        return dev  # name substring, sounddevice resolves it


# ================================================================== mic
class MicStream:
    def __init__(self, sample_rate=16000, block=480, device=None):
        if sd is None:
            raise RuntimeError(f"sounddevice not available: {_SD_ERR}")
        self.sr = sample_rate
        self.block = block
        self.q: queue.Queue[np.ndarray] = queue.Queue(maxsize=3000)
        self.enabled = True  # when False, audio is dropped (e.g. while Jarvis talks)
        self.muted = False  # user "pause listening"
        self.level = 0.0  # last block RMS (for the HUD)
        self._stream = None
        self._dev_sr = sample_rate
        self.device = _device(device)

    def start(self):
        try:
            self._open(self.sr)
        except Exception as e:
            info = sd.query_devices(self.device, "input")
            sr = int(info["default_samplerate"])
            log.warning("Mic does not accept %d Hz (%s); using %d Hz + resampling", self.sr, e, sr)
            self._open(sr)

    def reopen(self):
        """Re-open on the (new) Windows default microphone."""
        old = self._stream
        self._stream = None
        try:
            if old:
                old.stop()
                old.close()
        except Exception:
            pass
        self.start()

    def _open(self, sr):
        self._dev_sr = sr
        blk = int(self.block * sr / self.sr)
        self._stream = sd.InputStream(
            samplerate=sr, channels=1, dtype="float32", blocksize=blk, device=self.device, callback=self._cb
        )
        self._stream.start()

    def _cb(self, indata, frames, t, status):
        x = indata[:, 0]
        if self._dev_sr != self.sr:
            x = _resample(x, self._dev_sr, self.sr)
        else:
            x = x.copy()
        self.level = float(np.sqrt(np.mean(x * x)) + 1e-9)
        if self.enabled and not self.muted:
            try:
                self.q.put_nowait(x)
            except queue.Full:
                pass

    def read(self, timeout=0.1):
        try:
            return self.q.get(timeout=timeout)
        except queue.Empty:
            return None

    def flush(self):
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                return

    def stop(self):
        if self._stream:
            self._stream.stop()
            self._stream.close()


# ================================================================ player
class Player:
    SR = 24000

    def __init__(self, device=None):
        if sd is None:
            raise RuntimeError(f"sounddevice not available: {_SD_ERR}")
        self._buf: collections.deque = collections.deque()
        self._cur = None
        self._cur_id = 0
        self._pos = 0
        self._next_id = 0
        self._played_id = 0
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self.level = 0.0
        self.device = _device(device)
        self.sr = self.SR
        try:
            self._stream = self._make(self.SR)
        except Exception:
            info = sd.query_devices(self.device, "output")
            self.sr = int(info["default_samplerate"])
            self._stream = self._make(self.sr)
        self._stream.start()

    def reopen(self):
        """Re-open on the (new) Windows default output device; queued audio is kept."""
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass
        try:
            self._stream = self._make(self.sr)
        except Exception:
            info = sd.query_devices(self.device, "output")
            self.sr = int(info["default_samplerate"])
            self._stream = self._make(self.sr)
        self._stream.start()

    def _make(self, sr):
        return sd.OutputStream(samplerate=sr, channels=1, dtype="float32", blocksize=int(sr * 0.02), device=self.device, callback=self._cb)

    def _cb(self, outdata, frames, t, status):
        out = outdata[:, 0]
        filled = 0
        with self._lock:
            while filled < frames:
                if self._cur is None:
                    if not self._buf:
                        break
                    self._cur_id, self._cur = self._buf.popleft()
                    self._pos = 0
                n = min(frames - filled, len(self._cur) - self._pos)
                out[filled : filled + n] = self._cur[self._pos : self._pos + n]
                filled += n
                self._pos += n
                if self._pos >= len(self._cur):
                    self._played_id = self._cur_id
                    self._cur = None
                    self._cond.notify_all()
            out[filled:] = 0.0
        rms = float(np.sqrt(np.mean(out * out)) + 1e-9)
        self.level = rms if rms > self.level else self.level * 0.85 + rms * 0.15

    def enqueue(self, samples: np.ndarray, sr: int = SR) -> int:
        x = _resample(np.asarray(samples, dtype=np.float32), sr, self.sr)
        with self._lock:
            self._next_id += 1
            self._buf.append((self._next_id, x))
            return self._next_id

    def wait(self, item_id: int, timeout: float | None = None) -> bool:
        end = None if timeout is None else time.time() + timeout
        with self._cond:
            while self._played_id < item_id:
                if end is not None and time.time() > end:
                    return False
                self._cond.wait(0.05)
        return True

    def play(self, samples, sr=SR):
        self.wait(self.enqueue(samples, sr), timeout=len(samples) / sr + 3)

    def busy(self) -> bool:
        with self._lock:
            return self._cur is not None or bool(self._buf)

    def stop_all(self):
        with self._cond:
            self._buf.clear()
            self._cur = None
            self._played_id = self._next_id
            self._cond.notify_all()

    def close(self):
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass


# ============================================================== recorder
class Recorder:
    """Energy-based voice activity detection with an adaptive noise floor."""

    INTERRUPTED = "interrupted"
    CLAP = "clap"

    def __init__(self, mic: MicStream, sensitivity=1.0, min_rms=0.008, block_sec=0.03):
        self.mic = mic
        self.sens = max(0.2, sensitivity)
        self.min_rms = min_rms
        self.block_sec = block_sec
        self.floor = 0.004
        self.preroll = collections.deque(maxlen=int(0.35 / block_sec))

    def _thr(self):
        on = max(self.min_rms / self.sens, self.floor * 3.2 / self.sens)
        return on, on * 0.55

    def calibrate(self, seconds=0.8):
        vals = []
        end = time.time() + seconds
        while time.time() < end:
            b = self.mic.read(0.2)
            if b is not None:
                vals.append(float(np.sqrt(np.mean(b * b))))
        if vals:
            self.floor = float(np.percentile(vals, 40))
        log.info("Noise floor %.4f -> speech threshold %.4f", self.floor, self._thr()[0])

    def record(
        self,
        start_timeout: float | None = None,
        end_silence: float = 0.8,
        max_sec: float = 15.0,
        early_sec: float | None = None,
        on_early=None,
        should_abort=None,
        interrupt: threading.Event | None = None,
        min_speech_sec: float = 0.25,
        clap=None,
    ):
        """
        Wait for speech, then record until `end_silence` seconds of quiet.
        Returns float32 audio, None on timeout/abort, or Recorder.INTERRUPTED.
        `on_early(audio)` is called once after `early_sec` of speech (or at the end).
        """
        t_start = time.time()
        bs = self.block_sec
        on_run = 0
        while True:  # ---- wait for speech start
            if interrupt is not None and interrupt.is_set():
                return self.INTERRUPTED
            if start_timeout is not None and time.time() - t_start > start_timeout:
                return None
            b = self.mic.read(0.1)
            if b is None:
                continue
            if clap is not None and clap.feed(b, self.floor):
                return self.CLAP
            rms = float(np.sqrt(np.mean(b * b)))
            thr_on, _ = self._thr()
            self.preroll.append(b)
            if rms > thr_on:
                on_run += 1
                if on_run >= 3:
                    break
            else:
                on_run = 0
                self.floor = self.floor * 0.97 + min(rms, 0.05) * 0.03  # adapt to room noise

        chunks = list(self.preroll)
        self.preroll.clear()
        voiced = 3 * bs
        silence = 0.0
        early_done = False
        _, thr_off = self._thr()
        while True:  # ---- record
            if interrupt is not None and interrupt.is_set():
                return self.INTERRUPTED
            b = self.mic.read(0.2)
            if b is None:
                silence += 0.2
            else:
                if clap is not None and clap.feed(b, self.floor):
                    return self.CLAP
                chunks.append(b)
                rms = float(np.sqrt(np.mean(b * b)))
                if rms > thr_off:
                    voiced += bs
                    silence = 0.0
                else:
                    silence += bs
            dur = len(chunks) * bs
            # check early: after early_sec of speech, or at the first short pause ("Jarvis ...")
            if on_early and not early_done and early_sec and (voiced >= early_sec or (silence >= 0.3 and voiced >= 0.3)):
                early_done = True
                on_early(np.concatenate(chunks))
            if should_abort is not None and should_abort():
                return None
            if silence >= end_silence or dur >= max_sec:
                break
        if voiced < min_speech_sec:
            return None
        audio = np.concatenate(chunks)
        if on_early and not early_done:
            on_early(audio)
        return audio


# ============================================================ clap wake
class ClapDetector:
    """
    Detects hand claps in 30 ms blocks: a sudden, short, broadband 'crack'
    that dies within ~100 ms. Default needs a DOUBLE clap in an otherwise
    quiet moment, so speech, typing and desk knocks don't wake Jarvis.
    """

    def __init__(self, mode="double", sensitivity=1.0, block_sec=0.03, debug=False):
        self.debug = debug
        self.mode = mode
        self.sens = max(0.3, sensitivity)
        self.bs = block_sec
        self.hist = collections.deque(maxlen=6)  # recent block RMS (onset reference)
        self.cand = None  # clap candidate being confirmed
        self.first = None  # time of the first clap
        self.second = None  # time of the second clap (waiting for quiet)
        self.first_level = 0.0
        self.prev_event = -10.0
        self.last_clap_t, self.last_clap_rms = -10.0, 0.0
        self.last_noise = -10.0  # last time something non-clap was loud
        self.t = 0.0

    def reset(self):
        self.hist.clear()
        self.cand = self.first = self.second = None
        self.last_noise = -10.0

    def feed(self, b: np.ndarray, floor: float = 0.004) -> bool:
        self.t += self.bs
        x = b.astype(np.float32, copy=False)
        e = float(np.mean(x * x)) + 1e-12
        rms = e ** 0.5
        peak = float(np.max(np.abs(x)))
        prev = self.hist[-1] if self.hist else floor
        self.hist.append(rms)
        floor = max(floor, 0.0003)
        noisy = rms > max(floor * 8, 0.006 / self.sens)
        in_tail = self.t - self.last_clap_t < 0.35 and rms < self.last_clap_rms * 0.5  # echo of the last clap

        if self.cand is not None:  # confirm: the burst must die out fast
            c = self.cand
            c["age"] += 1
            if c["age"] == 1 and c["late"] and rms < c["rms"] * 0.5:
                c["loud"] = 9  # tiny click at the block edge that didn't continue: a key press
            elif c["age"] == 1 and rms > c["rms"]:  # the clap straddled two blocks: same event
                c["rms"], c["peak"] = rms, max(c["peak"], peak)
            elif c["age"] <= 3 and rms > c["rms"] * 0.5:
                c["loud"] += 1  # stays loud: a word or a knock, not a clap
            if c["age"] >= 4:
                self.cand = None
                ok = c["loud"] <= 1 and rms < c["rms"] * 0.4
                self._debug("clap?", c, rms, ok)
                if ok:
                    self.last_clap_t, self.last_clap_rms = c["t"], c["rms"]
                    return self._clap(c["t"], c["rms"])
                self.last_noise = self.t
            return False

        n = len(x) // 80 * 80
        sub = np.sqrt(np.mean(x[:n].reshape(-1, 80) ** 2, axis=1))  # 5 ms slices
        spread = int(np.sum(sub > sub.max() * 0.2))  # clicks are ~1 slice, claps several
        late = int(np.argmax(sub)) >= len(sub) - 2  # burst starts at the very end of this block
        hf = float(np.mean(np.diff(x) ** 2)) / e  # voiced speech ~0.03, claps (1-4 kHz) ~0.15-1.5
        loud = rms > max(floor * 12, 0.006) / self.sens
        sharp = rms > max(prev, floor) * (4.0 / self.sens)
        crack = peak > max(floor * 40, 0.025) / self.sens and hf > 0.12 and (spread >= 2 or late)
        if loud and sharp and crack:
            self.cand = {"rms": rms, "peak": peak, "hf": hf, "spread": spread, "late": late and spread < 2,
                         "age": 0, "loud": 0, "t": self.t}
            return False
        if self.debug and loud and sharp:  # a sudden sound that was NOT taken as a clap
            log.info("clap-debug: rejected onset rms=%.3f peak=%.3f hf=%.2f spread=%d floor=%.4f", rms, peak, hf, spread, floor)
        if noisy and not in_tail:
            self.last_noise = self.t
            if self.second is not None:  # sound right after the 2nd clap -> not a clean double clap
                self.first = self.second = None
        # double clap confirmed after a short quiet moment
        if self.second is not None and self.t - self.second >= 0.4:
            self.first = self.second = None
            log.info("clap-debug: DOUBLE CLAP")
            return True
        if self.first is not None and self.t - self.first > 0.95:
            self.first = None
        return False

    def _debug(self, what, c, rms_after, ok):
        if self.debug:
            log.info(
                "clap-debug: %s rms=%.3f peak=%.3f hf=%.2f spread=%d loud_after=%d tail=%.3f -> %s",
                what, c["rms"], c["peak"], c["hf"], c["spread"], c["loud"], rms_after, "clap" if ok else "not a clap",
            )

    def _clap(self, tc, level) -> bool:
        self.prev_event = self.last_noise
        isolated = tc - self.last_noise >= 0.6
        self.last_noise = max(self.last_noise, tc - 0.0001)  # every clap is also an "event" for isolation
        if self.second is not None:  # a 3rd hit -> it's a rhythm (typing, music), not a double clap
            self.first = self.second = None
            return False
        if self.mode != "double":
            return isolated
        if self.first is None:
            if isolated:
                self.first, self.first_level = tc, level
            return False
        similar = 1 / 4 <= level / max(self.first_level, 1e-9) <= 4  # two claps sound alike
        if 0.15 <= tc - self.first <= 0.55 and self.prev_event <= self.first and similar:
            self.second = tc
            return False
        self.first, self.first_level = (tc, level) if isolated else (None, 0.0)
        return False


# ===================================================== default devices
def default_device_ids():
    """(output_id, input_id) of the current Windows default devices, or None."""
    try:
        import comtypes
        from pycaw.constants import CLSID_MMDeviceEnumerator
        from pycaw.pycaw import IMMDeviceEnumerator

        comtypes.CoInitialize()
        en = comtypes.CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER)
        out_id = en.GetDefaultAudioEndpoint(0, 1).GetId()  # eRender, eMultimedia
        try:
            in_id = en.GetDefaultAudioEndpoint(1, 1).GetId()  # eCapture
        except Exception:
            in_id = None
        return out_id, in_id
    except Exception:
        return None


class DefaultDeviceWatcher(threading.Thread):
    """Follows Windows: when you switch speakers/headset or mic, Jarvis switches too."""

    def __init__(self, on_output_change, on_input_change, interval=1.5):
        super().__init__(daemon=True, name="device-watch")
        self.on_out, self.on_in = on_output_change, on_input_change
        self.interval = interval
        self.stopped = False

    def run(self):
        last = default_device_ids()
        if last is None:
            log.info("Default-device following not available on this system")
            return
        while not self.stopped:
            time.sleep(self.interval)
            cur = default_device_ids()
            if cur is None:
                continue
            try:
                if cur[0] != last[0]:
                    log.info("Default output device changed -> switching")
                    self.on_out()
                if cur[1] != last[1] and cur[1] is not None:
                    log.info("Default microphone changed -> switching")
                    self.on_in()
            except Exception:
                log.exception("device switch failed")
            last = cur


# ================================================================== sfx
SR_FX = Player.SR


def _t(sec, sr=SR_FX):
    return np.arange(int(sec * sr)) / sr


def _env(n, a, r):
    e = np.ones(n, np.float32)
    na, nr = int(a * n), int(r * n)
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr:
        e[-nr:] = np.linspace(1, 0, nr) ** 2
    return e


def _place(dst, src, at_sec, gain=1.0, sr=SR_FX):
    i = int(at_sec * sr)
    n = min(len(src), len(dst) - i)
    if n > 0:
        dst[i : i + n] += src[:n] * gain


def _onepole(x, cutoff_hz, sr=SR_FX):
    """Low-pass; cutoff can be a number or an array (time-varying sweep)."""
    c = np.broadcast_to(np.asarray(cutoff_hz, dtype=np.float64), x.shape)
    a = 1 - np.exp(-2 * np.pi * c / sr)
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc += a[i] * (x[i] - acc)
        y[i] = acc
    return y


def _noise(sec, seed=0):
    return np.random.default_rng(seed).standard_normal(int(sec * SR_FX)).astype(np.float32)


def _glide(f0, f1, sec, partials=((1, 1.0),), curve="exp"):
    n = int(sec * SR_FX)
    f = np.geomspace(f0, f1, n) if curve == "exp" else np.linspace(f0, f1, n)
    ph = 2 * np.pi * np.cumsum(f) / SR_FX
    return sum(a * np.sin(ph * k) for k, a in partials).astype(np.float32)


def _bell(freq, sec, decay=6.0, ratios=((1, 1.0), (2.76, 0.45), (5.4, 0.22), (8.93, 0.1))):
    t = _t(sec)
    out = np.zeros_like(t)
    for r, a in ratios:
        out += a * np.sin(2 * np.pi * freq * r * t) * np.exp(-t * decay * (0.7 + r * 0.3))
    return out.astype(np.float32)


def _reverb(x, sec=1.4, mix=0.28, seed=7):
    n = int(sec * SR_FX)
    ir = np.random.default_rng(seed).standard_normal(n) * np.exp(-np.arange(n) / (SR_FX * sec / 5.5))
    ir = _onepole(ir.astype(np.float32), 5000)
    ir /= np.sqrt(np.sum(ir * ir)) + 1e-9
    L = len(x) + n
    size = 1 << (L - 1).bit_length()
    wet = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:L]
    out = np.zeros(L, np.float32)
    out[: len(x)] += x * (1 - mix)
    out += (wet * mix).astype(np.float32)
    return out


def _finish(x, peak=0.5, floor_db=-42):
    """Normalize, cut the inaudible reverb tail (so Jarvis isn't 'busy' for nothing), fade out."""
    x = x - np.mean(x)
    m = float(np.max(np.abs(x))) + 1e-9
    x = x / m
    env = np.convolve(np.abs(x), np.ones(240) / 240, "same")
    loud = np.nonzero(env > 10 ** (floor_db / 20))[0]
    if len(loud):
        x = x[: min(len(x), loud[-1] + 1)]
    fade = min(len(x), int(0.06 * SR_FX))
    x[-fade:] *= np.linspace(1, 0, fade) ** 2
    return (x * peak).astype(np.float32)


def sfx_startup():
    """~2.6 s power-up: drone swell, turbine spin-up, data chirps, bright lock-in chord."""
    out = np.zeros(int(2.4 * SR_FX), np.float32)
    # low drone swell
    t = _t(1.6)
    drone = (np.sin(2 * np.pi * 55 * t) + 0.5 * np.sin(2 * np.pi * 110 * t) + 0.25 * np.sin(2 * np.pi * 165 * t))
    _place(out, (drone * _env(len(t), 0.85, 0.2) * 0.45).astype(np.float32), 0.0)
    # turbine spin-up with filtered noise
    spin = _glide(90, 880, 1.35, partials=((1, 1.0), (2, 0.35), (3, 0.18)))
    _place(out, spin * _env(len(spin), 0.6, 0.12) * 0.4, 0.1)
    air = _onepole(_noise(1.35, 3), np.geomspace(200, 2500, int(1.35 * SR_FX)))
    _place(out, air * _env(len(air), 0.8, 0.1) * 0.22, 0.1)
    # data chirps
    rng = np.random.default_rng(11)
    for k in range(9):
        f = rng.uniform(1700, 3400)
        blip = np.sin(2 * np.pi * f * _t(0.045)) * np.exp(-_t(0.045) * 60)
        _place(out, blip.astype(np.float32), 0.35 + k * 0.1, 0.12)
    # lock-in: sub hit + bright chord + shimmer
    sub = np.sin(2 * np.pi * np.cumsum(np.geomspace(120, 40, int(0.5 * SR_FX))) / SR_FX) * np.exp(-_t(0.5) * 7)
    _place(out, sub.astype(np.float32), 1.42, 0.8)
    for f, g in ((659.25, 0.5), (987.77, 0.42), (1318.5, 0.32), (1975.5, 0.16)):
        _place(out, _bell(f, 1.0, decay=3.2), 1.45, g)
    hit = _onepole(_noise(0.25, 5), 3000) * np.exp(-_t(0.25) * 30)
    _place(out, hit.astype(np.float32), 1.44, 0.12)
    return _finish(_reverb(out, 1.6, 0.3), 0.55)


def sfx_activate():
    """~0.9 s wake: whoosh + rising shimmer + double chirp + bell ping."""
    out = np.zeros(int(0.75 * SR_FX), np.float32)
    sub = np.sin(2 * np.pi * np.cumsum(np.geomspace(95, 45, int(0.25 * SR_FX))) / SR_FX) * np.exp(-_t(0.25) * 12)
    _place(out, sub.astype(np.float32), 0.0, 0.55)
    whoosh = _onepole(_noise(0.38, 1), np.geomspace(300, 3000, int(0.38 * SR_FX)))
    _place(out, whoosh * _env(len(whoosh), 0.8, 0.2) * 0.35, 0.0)
    rise = _glide(440, 880, 0.3, partials=((1, 1.0), (1.5, 0.5), (2, 0.25)))
    rise += _glide(443, 886, 0.3)  # slight detune = chorus
    _place(out, rise * _env(len(rise), 0.5, 0.3) * 0.2, 0.05)
    for at, f in ((0.27, 2637.0), (0.33, 3520.0)):
        blip = np.sin(2 * np.pi * f * _t(0.04)) * np.exp(-_t(0.04) * 70)
        _place(out, blip.astype(np.float32), at, 0.22)
    _place(out, _bell(1760, 0.45, decay=7.0), 0.36, 0.42)
    return _finish(_reverb(out, 1.1, 0.25), 0.5)


def sfx_ack():
    """Short double blip: 'got it, thinking'."""
    out = np.zeros(int(0.16 * SR_FX), np.float32)
    for at, f in ((0.0, 1320.0), (0.08, 1760.0)):
        blip = np.sin(2 * np.pi * f * _t(0.06)) * np.exp(-_t(0.06) * 45)
        _place(out, blip.astype(np.float32), at, 1.0)
    return _finish(out, 0.16)


def sfx_deactivate():
    """Soft power-down: falling glide + low thump."""
    out = np.zeros(int(0.55 * SR_FX), np.float32)
    fall = _glide(900, 200, 0.4, partials=((1, 1.0), (2, 0.25)))
    _place(out, fall * _env(len(fall), 0.05, 0.7) * 0.5, 0.0)
    thump = np.sin(2 * np.pi * 60 * _t(0.2)) * np.exp(-_t(0.2) * 18)
    _place(out, thump.astype(np.float32), 0.3, 0.6)
    return _finish(_reverb(out, 0.8, 0.2), 0.22)


def sfx_alarm():
    out = np.zeros(int(1.1 * SR_FX), np.float32)
    for k in range(3):
        _place(out, _bell(1568, 0.3, decay=9.0), k * 0.3, 0.6)
        _place(out, _bell(2093, 0.3, decay=9.0), k * 0.3 + 0.1, 0.4)
    return _finish(_reverb(out, 0.9, 0.2), 0.45)


def sfx_error():
    t = _t(0.3)
    x = (np.sign(np.sin(2 * np.pi * 140 * t)) * 0.5 + np.sin(2 * np.pi * 70 * t)) * _env(len(t), 0.05, 0.5)
    return _finish(x.astype(np.float32), 0.15)
