"""
J.A.R.V.I.S HUD overlay
=======================
A transparent, click-through, always-on-top window that draws an
Iron-Man style arc-reactor HUD with QPainter.

The drawing lives in `HudRenderer` (pure painting, no window) so it can be
rendered off-screen too (used by `main.py --demo` and for previews).
`HudOverlay` is the actual window that hosts the renderer.

States:  boot -> listening -> thinking -> speaking -> idle (exit animation)
         error  (red flash)
"""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Slot
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

try:  # optional live system stats on the side panel
    import psutil
except Exception:  # pragma: no cover
    psutil = None


# ----------------------------------------------------------------- helpers
def clamp(x: float, a: float = 0.0, b: float = 1.0) -> float:
    return a if x < a else b if x > b else x


def ease_out_cubic(x: float) -> float:
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_out_back(x: float, s: float = 1.6) -> float:
    x = clamp(x) - 1
    return x * x * ((s + 1) * x + s) + 1


def ease_in_out(x: float) -> float:
    x = clamp(x)
    return x * x * (3 - 2 * x)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def mix(c1, c2, t):
    return tuple(int(lerp(c1[i], c2[i], clamp(t))) for i in range(3))


def rgba(c, a) -> QColor:
    return QColor(c[0], c[1], c[2], int(clamp(a, 0, 255)))


def rms_to_level(rms: float) -> float:
    """Map an RMS amplitude (0..1) to a perceptual 0..1 level (dB based)."""
    db = 20 * math.log10(max(rms, 1e-6))
    return clamp((db + 52) / 40)  # -52 dB -> 0 ,  -12 dB -> 1


def hex_to_rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


AMBER = (255, 164, 40)
RED = (255, 60, 70)
WHITE = (235, 252, 255)

LABELS = {
    "boot": "INITIALIZING",
    "listening": "LISTENING",
    "thinking": "PROCESSING",
    "speaking": "SPEAKING",
    "idle": "STANDBY",
    "error": "ERROR",
}


class _Particle:
    __slots__ = ("ang", "r", "v", "life", "max_life", "size")

    def __init__(self, ang, r, v, life, size):
        self.ang, self.r, self.v = ang, r, v
        self.life = self.max_life = life
        self.size = size


# ================================================================ renderer
class HudRenderer:
    W, H = 1000, 780  # logical size at scale 1.0

    def __init__(self, color_hex: str = "#3DF5FF", scale: float = 1.0, title: str = "J.A.R.V.I.S"):
        self.base = hex_to_rgb(color_hex)
        self.scale = scale
        self.title = title

        self.state = "idle"
        self.visible = False
        self.appear = 0.0  # 0 hidden .. 1 fully shown
        self.boot_t = 99.0  # seconds since the last activation
        self.t = 0.0

        self.level = 0.0  # displayed (smoothed) audio level
        self.tf = 0.0  # thinking factor
        self.sf = 0.0  # speaking factor
        self.ef = 0.0  # error factor
        self.spin = 1.0  # ring speed multiplier

        self.ang = [0.0] * 8  # ring rotations (deg)
        self.n_bars = 96
        self.bars = [0.0] * self.n_bars
        self.bar_phase = [random.random() * 6.283 for _ in range(self.n_bars)]
        self.particles: list[_Particle] = []

        self.user_text = ""
        self.reply_text = ""
        self.status_text = ""
        self.error_until = 0.0

        self._cpu = "--"
        self._ram = "--"
        self._stat_timer = 0.0

        f = "Bahnschrift"  # techy font that ships with Windows 10/11
        self.f_label = QFont(f, 10)
        self.f_label.setLetterSpacing(QFont.AbsoluteSpacing, 2.5)
        self.f_label.setBold(True)
        self.f_small = QFont(f, 9)
        self.f_small.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
        self.f_title = QFont(f, 20)
        self.f_title.setLetterSpacing(QFont.AbsoluteSpacing, 9)
        self.f_title.setBold(True)
        self.f_user = QFont("Segoe UI", 13)
        self.f_reply = QFont("Segoe UI", 16)
        self.f_reply.setWeight(QFont.DemiBold)

    # ------------------------------------------------------------ control
    def set_state(self, state: str):
        if state == "idle":
            self.visible = False
        else:
            if not self.visible:
                self.visible = True
                self.boot_t = 0.0 if self.appear < 0.5 else min(self.boot_t, 1.4)
                if self.appear < 0.05:
                    self.user_text = self.reply_text = ""
            if state == "error":
                self.error_until = self.t + 1.6
        self.state = state

    # ------------------------------------------------------------- update
    def update(self, dt: float, mic_rms: float = 0.0, out_rms: float = 0.0):
        dt = min(dt, 0.05)
        self.t += dt
        self.boot_t += dt

        # appear / disappear
        if self.visible:
            self.appear = clamp(self.appear + dt / 0.55)
        else:
            self.appear = clamp(self.appear - dt / 0.65)

        st = self.state
        k = 1 - math.exp(-dt * 6)
        self.tf += ((1.0 if st == "thinking" else 0.0) - self.tf) * k
        self.sf += ((1.0 if st == "speaking" else 0.0) - self.sf) * k
        self.ef += ((1.0 if self.t < self.error_until else 0.0) - self.ef) * (1 - math.exp(-dt * 10))

        # level source depends on state
        if st == "speaking":
            target = rms_to_level(out_rms)
        elif st in ("listening", "boot"):
            target = rms_to_level(mic_rms)
        elif st == "thinking":
            target = 0.22 + 0.12 * math.sin(self.t * 5.0)
        else:
            target = 0.0
        rate = 20 if target > self.level else 6
        self.level += (target - self.level) * (1 - math.exp(-dt * rate))

        # ring spin: faster while thinking and while collapsing
        spin_t = 1.0 + 2.8 * self.tf + 0.8 * self.sf + (3.0 if not self.visible else 0.0)
        self.spin += (spin_t - self.spin) * (1 - math.exp(-dt * 3))
        speeds = [22, -9, 15, -34, 60, 11, -5, 90]
        for i, s in enumerate(speeds):
            self.ang[i] = (self.ang[i] + s * self.spin * dt) % 360

        # spectrum-ish bars
        half = self.n_bars // 2
        for i in range(self.n_bars):
            j = i if i < half else self.n_bars - 1 - i  # mirror symmetry
            ph = self.bar_phase[j]
            wob = 0.5 + 0.5 * math.sin(self.t * (5.3 + j * 0.07) + ph) * math.sin(self.t * 2.1 + ph * 1.7)
            tgt = self.level * (0.25 + 0.75 * wob)
            self.bars[i] += (tgt - self.bars[i]) * (1 - math.exp(-dt * 14))

        # particles
        emit = 0.0
        if self.visible:
            emit = 70 * self.level * (0.4 + self.sf) + (140 if self.boot_t < 0.35 else 0)
        n_new = int(emit * dt + random.random())
        R = 150 * self.scale
        for _ in range(min(n_new, 12)):
            self.particles.append(
                _Particle(
                    random.random() * math.tau,
                    R * 0.3,
                    R * (0.35 + random.random() * 1.1) * (0.6 + self.level),
                    0.7 + random.random() * 0.8,
                    1.2 + random.random() * 2.2,
                )
            )
        alive = []
        for pt in self.particles:
            pt.life -= dt
            pt.r += pt.v * dt
            if pt.life > 0:
                alive.append(pt)
        self.particles = alive[-160:]

        # live stats
        self._stat_timer -= dt
        if self._stat_timer <= 0 and psutil is not None:
            self._stat_timer = 1.0
            try:
                self._cpu = f"{psutil.cpu_percent(interval=None):.0f}%"
                self._ram = f"{psutil.virtual_memory().percent:.0f}%"
            except Exception:
                pass

    # -------------------------------------------------------------- paint
    def paint(self, p: QPainter, w: float, h: float):
        A = ease_in_out(self.appear)
        if A <= 0.003:
            return
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        if self.visible:
            grow = ease_out_back(self.appear)
        else:  # collapse inwards
            grow = 0.55 + 0.45 * ease_out_cubic(self.appear)
        S = self.scale * (0.35 + 0.65 * grow)
        self.cx, self.cy = w / 2, h * 0.40
        R = 150 * S
        self.R, self.A, self.S = R, A, S

        col = mix(self.base, WHITE, 0.25 * self.sf)
        col = mix(col, RED, self.ef)
        acc = mix(col, AMBER, self.tf)  # accent colour
        acc = mix(acc, RED, self.ef)
        self.col, self.acc = col, acc
        lvl = self.level
        bt = self.boot_t

        def prog(delay, dur=0.5):
            return ease_out_cubic((bt - delay) / dur)

        # --- ambient glow
        g = QRadialGradient(QPointF(self.cx, self.cy), R * 2.3)
        g.setColorAt(0.0, rgba(col, 60 * A * (0.6 + 0.4 * lvl)))
        g.setColorAt(0.45, rgba(col, 18 * A))
        g.setColorAt(1.0, rgba(col, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(self.cx, self.cy), R * 2.3, R * 2.3)

        p.setCompositionMode(QPainter.CompositionMode_Plus)  # additive light

        # --- boot shockwaves + scan line
        for delay in (0.0, 0.16, 0.34):
            k = (bt - delay) / 0.9
            if 0 < k < 1:
                kk = ease_out_cubic(k)
                r = R * (0.2 + 2.1 * kk)
                pen = QPen(rgba(col, 230 * (1 - k) * A), max(1.0, 4 * (1 - k) * S))
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(self.cx, self.cy), r, r)
        k = bt / 1.0
        if 0 < k < 1:
            y = self.cy - R * 1.3 + R * 2.6 * ease_in_out(k)
            lg = QLinearGradient(self.cx - R * 1.6, y, self.cx + R * 1.6, y)
            lg.setColorAt(0, rgba(col, 0))
            lg.setColorAt(0.5, rgba(col, 170 * (1 - k) * A))
            lg.setColorAt(1, rgba(col, 0))
            p.setPen(QPen(QBrush(lg), 1.6))
            p.drawLine(QPointF(self.cx - R * 1.6, y), QPointF(self.cx + R * 1.6, y))

        # --- radar sweep (thinking)
        if self.tf > 0.02:
            cg = QConicalGradient(QPointF(self.cx, self.cy), -self.ang[7])
            cg.setColorAt(0.0, rgba(acc, 130 * self.tf * A))
            cg.setColorAt(0.18, rgba(acc, 0))
            cg.setColorAt(1.0, rgba(acc, 0))
            ring = QPainterPath()
            ring.setFillRule(Qt.OddEvenFill)
            ring.addEllipse(QPointF(self.cx, self.cy), R * 1.12, R * 1.12)
            ring.addEllipse(QPointF(self.cx, self.cy), R * 0.52, R * 0.52)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(cg))
            p.drawPath(ring)

        # --- outer rings
        # ring 6: faint outer circle with 4 brackets
        pr = prog(0.30)
        self._arc(R * 1.22, self.ang[6], 360 * pr, col, 1.0 * S, 55 * A, glow=False)
        for q in range(4):
            a0 = self.ang[6] + q * 90 - 8
            self._arc(R * 1.22, a0, 16 * pr, col, 3.0 * S, 180 * A)

        # ring 5: two long arcs + orbiting dot (accent)
        pr = prog(0.24)
        self._arc(R * 1.06, self.ang[3], 118 * pr, acc, 2.0 * S, 200 * A)
        self._arc(R * 1.06, self.ang[3] + 180, 62 * pr, acc, 2.0 * S, 200 * A)
        for a_off in (0, 118 * pr, 180, 180 + 62 * pr):  # end caps
            self._radial_tick(R * 1.06, self.ang[3] + a_off, 7 * S, acc, 1.6 * S, 220 * A)
        self._orbit_dot(R * 1.06, self.ang[4], acc, 3.2 * S, 255 * A * pr)

        # ring 4: dashed
        pr = prog(0.18)
        n_dash = 40
        for i in range(int(n_dash * pr)):
            self._arc(R * 0.94, self.ang[2] + i * 9, 4.5, col, 2.4 * S, 120 * A, glow=False)

        # ring 3: ticks ring
        pr = prog(0.12)
        self._arc(R * 0.83, -self.ang[1], 360 * pr, col, 1.1 * S, 150 * A, glow=False)
        n_t = 72
        for i in range(int(n_t * pr)):
            major = i % 6 == 0
            ln = (9 if major else 4) * S
            self._radial_tick(R * 0.83, -self.ang[1] + i * 5, ln, col, (1.6 if major else 1.0) * S, (210 if major else 120) * A, inward=True)

        # ring 2: thick segmented (accent when thinking)
        pr = prog(0.06)
        for q in range(3):
            self._arc(R * 0.72, self.ang[0] + q * 120, 78 * pr, acc, 6.0 * S, 210 * A)
            self._arc(R * 0.72, self.ang[0] + q * 120 + 84 * pr, 10 * pr, acc, 6.0 * S, 120 * A)

        # --- audio bars
        pr = prog(0.10, 0.6)
        r0 = R * 0.53
        p.setBrush(Qt.NoBrush)
        for i in range(self.n_bars):
            a = math.radians(i * 360 / self.n_bars - 90 + self.ang[0] * 0.15)
            ln = R * (0.015 + 0.13 * self.bars[i]) * pr
            ca, sa = math.cos(a), math.sin(a)
            x1, y1 = self.cx + ca * r0, self.cy + sa * r0
            x2, y2 = self.cx + ca * (r0 + ln), self.cy + sa * (r0 + ln)
            pen = QPen(rgba(col, (120 + 135 * self.bars[i]) * A), 2.2 * S)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        # --- arc reactor coils
        pr = prog(0.0, 0.45)
        self._arc(R * 0.49, 0, 360 * pr, col, 1.6 * S, 200 * A)
        ri, ro = R * 0.32, R * 0.46
        n_c = 10
        for i in range(n_c):
            base_a = self.ang[5] + i * 360 / n_c
            poly = QPolygonF()
            for aa, rr in ((base_a - 12, ro), (base_a + 12, ro), (base_a + 8, ri), (base_a - 8, ri)):
                rad = math.radians(aa)
                rr_s = ri + (rr - ri) * pr
                poly.append(QPointF(self.cx + math.cos(rad) * rr_s, self.cy + math.sin(rad) * rr_s))
            p.setBrush(QBrush(rgba(col, (55 + 120 * lvl) * A)))
            p.setPen(QPen(rgba(col, 200 * A), 1.2 * S))
            p.drawPolygon(poly)

        # --- core
        pulse = 1 + 0.25 * lvl + 0.035 * math.sin(self.t * 3.2)
        flash = max(0.0, 1 - bt / 0.35)  # boot flash
        rc = R * 0.24 * pulse * (0.4 + 0.6 * prog(0.0, 0.35))
        cg2 = QRadialGradient(QPointF(self.cx, self.cy), rc * 2.5)
        cg2.setColorAt(0.0, rgba(WHITE, 255 * A))
        cg2.setColorAt(0.16, rgba(mix(col, WHITE, 0.5), 235 * A))
        cg2.setColorAt(0.42, rgba(col, (90 + 80 * flash) * A))
        cg2.setColorAt(1.0, rgba(col, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(cg2))
        p.drawEllipse(QPointF(self.cx, self.cy), rc * 2.5, rc * 2.5)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rgba(WHITE, 200 * A), 1.6 * S))
        p.drawEllipse(QPointF(self.cx, self.cy), rc * 0.95, rc * 0.95)
        if flash > 0:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(rgba(WHITE, 160 * flash * A)))
            p.drawEllipse(QPointF(self.cx, self.cy), R * 0.6 * (1.2 - flash), R * 0.6 * (1.2 - flash))

        # --- particles
        p.setPen(Qt.NoPen)
        for pt in self.particles:
            fade = pt.life / pt.max_life
            x = self.cx + math.cos(pt.ang) * pt.r
            y = self.cy + math.sin(pt.ang) * pt.r
            p.setBrush(QBrush(rgba(mix(col, WHITE, 0.4), 230 * fade * A)))
            p.drawEllipse(QPointF(x, y), pt.size * S, pt.size * S)

        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

        # --- side panels
        self._side_panels(prog(0.45, 0.6))

        # --- title
        n = int(len(self.title) * prog(0.55, 0.6) + 0.001)
        if n > 0:
            p.setFont(self.f_title)
            p.setPen(rgba(mix(col, WHITE, 0.35), 235 * A))
            rect = QRectF(0, self.cy + R * 1.36, w, 40 * self.scale)
            txt = self.title[:n] + ("_" if n < len(self.title) and int(self.t * 8) % 2 else "")
            p.drawText(rect, Qt.AlignHCenter | Qt.AlignVCenter, txt)

        # --- subtitles
        self._subtitles(w, h)

    # ------------------------------------------------------ draw helpers
    def _arc(self, r, start_deg, span_deg, c, width, alpha, glow=True):
        if span_deg <= 0.2 or alpha <= 1:
            return
        p = self._p
        rect = QRectF(self.cx - r, self.cy - r, 2 * r, 2 * r)
        p.setBrush(Qt.NoBrush)
        if glow:
            pen = QPen(rgba(c, alpha * 0.22), width * 3.0)
            pen.setCapStyle(Qt.FlatCap)
            p.setPen(pen)
            p.drawArc(rect, int(-start_deg * 16), int(-span_deg * 16))
        pen = QPen(rgba(c, alpha), width)
        pen.setCapStyle(Qt.FlatCap)
        p.setPen(pen)
        p.drawArc(rect, int(-start_deg * 16), int(-span_deg * 16))

    def _radial_tick(self, r, ang_deg, length, c, width, alpha, inward=False):
        a = math.radians(ang_deg)
        ca, sa = math.cos(a), math.sin(a)
        r2 = r - length if inward else r + length
        r1 = r if inward else r - length * 0.5
        pen = QPen(rgba(c, alpha), width)
        pen.setCapStyle(Qt.FlatCap)
        self._p.setPen(pen)
        self._p.drawLine(QPointF(self.cx + ca * r1, self.cy + sa * r1), QPointF(self.cx + ca * r2, self.cy + sa * r2))

    def _orbit_dot(self, r, ang_deg, c, size, alpha):
        p = self._p
        for j in range(10):  # trail
            a = math.radians(ang_deg - j * 3.2)
            x, y = self.cx + math.cos(a) * r, self.cy + math.sin(a) * r
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(rgba(c, alpha * (1 - j / 10) * 0.8)))
            p.drawEllipse(QPointF(x, y), size * (1 - j / 14), size * (1 - j / 14))

    def _side_panels(self, pr):
        if pr <= 0:
            return
        p, R, S, A, col = self._p, self.R, self.S, self.A, self.col
        L = 175 * S * pr
        y = self.cy
        pen = QPen(rgba(col, 170 * A), 1.2 * S)
        p.setPen(pen)
        xl0, xr0 = self.cx - R * 1.30, self.cx + R * 1.30
        # left line + bracket
        p.drawLine(QPointF(xl0, y), QPointF(xl0 - L, y))
        p.drawLine(QPointF(xl0 - L, y - 8 * S), QPointF(xl0 - L, y + 8 * S))
        # right line + bracket
        p.drawLine(QPointF(xr0, y), QPointF(xr0 + L, y))
        p.drawLine(QPointF(xr0 + L, y - 8 * S), QPointF(xr0 + L, y + 8 * S))
        # small connector diagonals
        p.drawLine(QPointF(xl0, y), QPointF(xl0 + 14 * S, y - 14 * S))
        p.drawLine(QPointF(xr0, y), QPointF(xr0 - 14 * S, y - 14 * S))

        if pr < 0.6:
            return
        ta = A * clamp((pr - 0.6) / 0.4)
        # left: state + blinking dot + mic meter
        label = LABELS.get(self.state, self.state.upper())
        if self.state == "boot" or self.boot_t < 1.1:
            label = LABELS["boot"]
        if self.status_text:
            label = self.status_text
        p.setFont(self.f_label)
        blink = 0.5 + 0.5 * math.sin(self.t * 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(rgba(self.acc, 255 * blink * ta)))
        p.drawEllipse(QPointF(xl0 - L + 6 * S, y - 16 * S), 3.2 * S, 3.2 * S)
        p.setPen(rgba(mix(col, WHITE, 0.3), 235 * ta))
        p.drawText(QRectF(xl0 - L + 14 * S, y - 28 * S, L, 22 * S), Qt.AlignLeft | Qt.AlignVCenter, label)
        n_seg = 14
        lit = int(round(self.level * n_seg))
        seg_w = (L - 10 * S) / n_seg
        for i in range(n_seg):
            on = i < lit
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(rgba(self.acc if on else col, (230 if on else 45) * ta)))
            p.drawRect(QRectF(xl0 - L + 4 * S + i * seg_w, y + 8 * S, seg_w - 3 * S, 7 * S))
        # right: clock + stats
        p.setFont(self.f_label)
        p.setPen(rgba(mix(col, WHITE, 0.3), 235 * ta))
        p.drawText(QRectF(xr0, y - 28 * S, L - 4 * S, 22 * S), Qt.AlignRight | Qt.AlignVCenter, time.strftime("%H:%M:%S"))
        p.setFont(self.f_small)
        p.setPen(rgba(col, 190 * ta))
        p.drawText(QRectF(xr0, y + 4 * S, L - 4 * S, 18 * S), Qt.AlignRight | Qt.AlignVCenter, f"CPU {self._cpu}   RAM {self._ram}")

    def _subtitles(self, w, h):
        p, A = self._p, self.A
        if not (self.user_text or self.reply_text):
            return
        top = self.cy + self.R * 1.36 + 48 * self.scale
        maxw = min(860 * self.scale, w - 40)
        x0 = (w - maxw) / 2
        flags = Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap
        blocks = []
        if self.user_text:
            blocks.append((self.f_user, rgba((190, 225, 235), 210 * A), self._tail(self.user_text, 140)))
        if self.reply_text:
            blocks.append((self.f_reply, rgba(mix(self.col, WHITE, 0.65), 250 * A), self._tail(self.reply_text, 260)))
        # measure
        rects = []
        y = top
        for font, _c, txt in blocks:
            fm = QFontMetricsF(font)
            br = fm.boundingRect(QRectF(x0, y, maxw, 400), flags, txt)
            br.setHeight(min(br.height(), fm.lineSpacing() * 3 + 2))
            rects.append(QRectF(x0, y, maxw, br.height()))
            y += br.height() + 8 * self.scale
        if not rects:
            return
        tw = max(fm_w for fm_w in [QFontMetricsF(b[0]).boundingRect(QRectF(0, 0, maxw, 400), flags, b[2]).width() for b in blocks])
        bg = QRectF((w - tw) / 2 - 18 * self.scale, top - 10 * self.scale, tw + 36 * self.scale, (y - top) + 12 * self.scale)
        bg = bg.intersected(QRectF(0, 0, w, h))
        p.setPen(QPen(rgba(self.col, 70 * A), 1))
        p.setBrush(QBrush(QColor(2, 12, 20, int(165 * A))))
        p.drawRoundedRect(bg, 10 * self.scale, 10 * self.scale)
        for (font, c, txt), rect in zip(blocks, rects):
            p.setFont(font)
            p.setPen(c)
            p.drawText(rect, flags, txt)

    @staticmethod
    def _tail(text: str, n: int) -> str:
        text = " ".join(text.split())
        return text if len(text) <= n else "… " + text[-n:].split(" ", 1)[-1]

    # used by paint helpers
    def render(self, p: QPainter, w: float, h: float):
        self._p = p
        self.paint(p, w, h)


# ================================================================== window
class HudOverlay(QWidget):
    """Frameless, transparent, click-through window that hosts the HUD."""

    def __init__(self, color_hex="#3DF5FF", scale=1.0, position="center", mic_level=lambda: 0.0, out_level=lambda: 0.0):
        super().__init__(None)
        scr = QGuiApplication.primaryScreen()
        if scr is not None:  # shrink to fit small / high-DPI screens (e.g. 1080p laptop at 150%)
            g = scr.availableGeometry()
            scale = min(scale, g.height() * 0.95 / HudRenderer.H, g.width() * 0.95 / HudRenderer.W)
        self.r = HudRenderer(color_hex, scale)
        self.mic_level = mic_level
        self.out_level = out_level
        self.position = position

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowTransparentForInput
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.resize(int(HudRenderer.W * scale), int(HudRenderer.H * scale))
        self._place()

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._last = time.perf_counter()
        self._hidden_for_capture = False

    def _place(self):
        scr = QGuiApplication.primaryScreen()
        if scr is None:
            return
        g = scr.availableGeometry()
        w, h = self.width(), self.height()
        if self.position == "top":
            x, y = g.center().x() - w // 2, g.top()
        elif self.position == "bottom-right":
            x, y = g.right() - w + 120, g.bottom() - h + 60
        else:
            x, y = g.center().x() - w // 2, g.center().y() - h // 2
        self.move(x, y)

    # ------------------------------------------------------------- slots
    @Slot(bool)
    def set_enabled(self, on: bool):
        """Off while a game is in front: no window on top of the game at all."""
        self._enabled = on
        if not on:
            self.r.set_state("idle")
            self.r.appear = 0.0
            self._timer.stop()
            self.hide()

    @Slot(str)
    def set_state(self, state: str):
        if not getattr(self, "_enabled", True):
            return
        self.r.set_state(state)
        if state != "idle" and not self.isVisible():
            self._place()
            self._last = time.perf_counter()
            self.show()
            self.raise_()
        if not self._timer.isActive():
            self._timer.start(16)

    @Slot(str)
    def set_user_text(self, text: str):
        self.r.user_text = text

    @Slot(str)
    def set_reply_text(self, text: str):
        self.r.reply_text = text

    @Slot(str)
    def set_status(self, text: str):
        self.r.status_text = text

    @Slot(bool)
    def set_capture_hidden(self, hidden: bool):
        """Temporarily hide the HUD (e.g. while taking a screenshot)."""
        self._hidden_for_capture = hidden
        self.setWindowOpacity(0.0 if hidden else 1.0)

    # -------------------------------------------------------------- loop
    def _tick(self):
        now = time.perf_counter()
        dt, self._last = now - self._last, now
        try:
            mic, out = float(self.mic_level()), float(self.out_level())
        except Exception:
            mic = out = 0.0
        self.r.update(dt, mic, out)
        if not self.r.visible and self.r.appear <= 0.0:
            self._timer.stop()
            self.hide()
            return
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        if not self._hidden_for_capture:
            self.r.render(p, self.width(), self.height())
        p.end()
