"""Sinyal jeneratörü panelinin osiloskop sekmesi.

Kart, SCOPE: satırlarıyla ham ADC örnekleri gönderir. Bu dosya onları gerilime
çevirir, çizer, ölçer ve kullanıcı ayarlarından SCP: komutunu üretir.
"""
import math
import os
import time

from PyQt5.QtCore import QPointF, QRectF, QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# ---- Giriş devresi: LabBoard osiloskop katı (bir kanal) ----
# ölçülen nokta --R_IN-- A, A --R_UP-- 3V3, A --R_DOWN-- GND, A -> TL072 tamponu -> pin
R_IN = 1_000_000.0             # R1 / R21
R_UP = 300_000.0               # R2+R3 / R22+R23 (150k + 150k)
R_DOWN = 410_000.0             # R4||R5 / R24||R25 (820k || 820k)
ADC_REF_V = 3.3
ADC_MAX = 4095
_G_SUM = 1 / R_IN + 1 / R_UP + 1 / R_DOWN
LSB_V = ADC_REF_V / ADC_MAX * R_IN * _G_SUM      # 1 ADC adımı kaç volt
ZERO_RAW = ADC_MAX / R_UP / _G_SUM               # 0 V'un ham karşılığı
MAX_ZERO_ERROR_V = 0.8         # Sıfır ayarı bundan büyük kaymayı bağlantı hatası sayar

CLOCK_HZ = 72_000_000
SAMPLES = 500
MIN_TICKS = 36                 # Kanal başına en kısa örnekleme aralığı (2 MS/s)
CLEAN_TICKS = 400              # Bu aralıktan başlayarak kart kanalları birbirine karıştırmadan örnekler

H_DIVS, V_DIVS = 10, 8
VOLT_STEPS = [0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0]
TIME_STEPS = [m * 10.0 ** e for e in range(-6, -1) for m in (1, 2, 5)][2:] + [0.1]
MIN_SIGNAL_V = 5 * LSB_V       # Bundan küçük salınım gürültü sayılır

CH_COLORS = {1: "#ffd84a", 2: "#4fd8ff"}
TRIG_COLOR = "#ff9f45"
CURSOR_COLOR = "#c9a6ff"


def eng(value: float, unit: str, digits: int = 3) -> str:
    """1.6e-3, 's' -> '1.6 ms'"""
    if value == 0:
        return f"0 {unit}"
    for scale, prefix in ((1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "µ")):
        if abs(value) >= scale * 0.9995:
            break
    number = f"{value / scale:.{digits}g}"
    if "e" in number:
        number = f"{value / scale:.0f}"
    return f"{number} {prefix}{unit}"


# ---- Kart satırı ve ölçümler ----
def ch2_skew(dt):
    """İki kanalda CH2, CH1'den bu kadar saniye sonra örneklenir; eşikler main.c ile aynıdır."""
    ticks = round(dt * CLOCK_HZ)
    return (194 if ticks >= CLEAN_TICKS else 74 if ticks >= 160 else 32) / CLOCK_HZ


class Frame:
    """Karttan gelen tek yakalama; zaman ekseninde 0 = tetik anı."""

    def __init__(self, dt, mask, pre, triggered, raw):
        self.dt = dt
        self.mask = mask
        self.pre = pre
        self.triggered = triggered
        self.raw = raw            # {kanal: [ham örnekler]}
        self.trig_frac = 0.0      # Tetik, pre. örnekten kaç örnek önce

    @classmethod
    def parse(cls, line: str):
        """'SCOPE:aralik,maske,on_nokta,tetik:veri' satırını çözer; bozuksa None."""
        try:
            _tag, head, data = line.split(":", 2)
            ticks, mask, pre, trig = (int(x) for x in head.split(","))
        except ValueError:
            return None
        channels = [ch for ch in (1, 2) if mask & ch]
        if ticks < MIN_TICKS or not channels or mask > 3 or not 0 < pre < SAMPLES:
            return None
        if len(data) != SAMPLES * 2 * len(channels):
            return None
        codes = [ord(c) - 48 for c in data]
        if min(codes) < 0 or max(codes) > 63:
            return None
        values = [codes[i] * 64 + codes[i + 1] for i in range(0, len(codes), 2)]
        raw = {ch: values[k * SAMPLES:(k + 1) * SAMPLES] for k, ch in enumerate(channels)}
        if trig != 1:
            # Tetiksiz yakalama ADC'nin ilk çevrimiyle başlar; o tek örnek hatalı çıkabiliyor
            for samples in raw.values():
                samples[0] = samples[1]
        return cls(ticks / CLOCK_HZ, mask, pre, trig == 1, raw)

    def align(self, source: int, level_raw: float):
        """Tetik kesişimini iki örnek arasında bulur; hızlı sinyalde titremeyi önler."""
        self.trig_frac = 0.0
        samples = self.raw.get(source)
        if not self.triggered or samples is None:
            return
        a, b = samples[self.pre - 1], samples[self.pre]
        if a != b:
            self.trig_frac = max(0.0, min(1.0, (b - level_raw) / (b - a)))

    def time_of(self, index: float, ch: int) -> float:
        skew = ch2_skew(self.dt) if ch == 2 and self.mask == 3 else 0.0
        return (index - self.pre + self.trig_frac) * self.dt + skew

    def index_of(self, t: float, ch: int) -> float:
        skew = ch2_skew(self.dt) if ch == 2 and self.mask == 3 else 0.0
        return (t - skew) / self.dt + self.pre - self.trig_frac


def rising_crossings(volts):
    """Orta seviyeyi yukarı kesen noktaların (kesirli) örnek sıraları."""
    hi, lo = max(volts), min(volts)
    if hi - lo < MIN_SIGNAL_V:
        return []
    mid, hyst = (hi + lo) / 2, (hi - lo) * 0.15
    armed, last_below, found = False, 0, []
    for i, v in enumerate(volts):
        if v < mid - hyst:
            armed = True
        if v < mid:
            last_below = i
        elif armed and v > mid + hyst:
            a, b = volts[last_below], volts[last_below + 1]
            found.append(last_below + (mid - a) / (b - a))
            armed = False
    return found


def measure(volts, dt):
    """Temel ölçümler. Tam periyot varsa ortalama ve RMS yalnızca tam periyotlardan."""
    crossings = rising_crossings(volts)
    window, freq = volts, None
    if len(crossings) >= 2:
        freq = (len(crossings) - 1) / ((crossings[-1] - crossings[0]) * dt)
        window = volts[int(round(crossings[0])):int(round(crossings[-1]))] or volts
    return {
        "vpp": max(volts) - min(volts),
        "vmax": max(volts),
        "vmin": min(volts),
        "mean": sum(window) / len(window),
        "rms": math.sqrt(sum(v * v for v in window) / len(window)),
        "freq": freq,
        "crossings": crossings,
    }


def gain_phase(frame, volts1, volts2, m1):
    """CH2/CH1 kazancı ve faz farkı (derece), CH1'in temel frekansında."""
    cross = m1["crossings"]
    if len(cross) < 2:
        return None
    start, stop = int(round(cross[0])), int(round(cross[-1]))
    w = 2 * math.pi * m1["freq"]
    mean1 = sum(volts1[start:stop]) / (stop - start)
    mean2 = sum(volts2[start:stop]) / (stop - start)
    parts = []
    for ch, volts, mean in ((1, volts1, mean1), (2, volts2, mean2)):
        re = im = 0.0
        for i in range(start, stop):
            angle = w * frame.time_of(i, ch)
            re += (volts[i] - mean) * math.cos(angle)
            im -= (volts[i] - mean) * math.sin(angle)
        parts.append(complex(re, im) * 2 / (stop - start))
    if abs(parts[0]) < MIN_SIGNAL_V / 2 or abs(parts[1]) < LSB_V / 2:
        return None
    ratio = parts[1] / parts[0]
    return abs(ratio), math.degrees(math.atan2(ratio.imag, ratio.real))


def sinc_interpolate(volts, index):
    """Örnekler arası sin(x)/x (pencereli); hızlı zaman tabanında dalgayı yuvarlar."""
    base = math.floor(index)
    if abs(index - round(index)) < 1e-9:
        return volts[int(round(index))]
    total = weight = 0.0
    for k in range(max(0, base - 7), min(len(volts), base + 9)):
        x = index - k
        w = math.sin(math.pi * x) / (math.pi * x) * (0.5 + 0.5 * math.cos(math.pi * x / 9))
        total += volts[k] * w
        weight += w
    return total / weight


# ---- Ekran ----
class ScopeScreen(QWidget):
    drag_level = pyqtSignal(float)          # Yeni tetik seviyesi (V)
    drag_position = pyqtSignal(int, float)  # Kanal, yeni konum (bölme)
    drag_time = pyqtSignal(float)           # Yatay kayma (bölme)
    zoom_time = pyqtSignal(int)

    def __init__(self, scope):
        super().__init__()
        self.scope = scope
        self.setMinimumSize(560, 400)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)
        self.cursors = {"time": [-2.0, 2.0], "volt": [2.0, -2.0]}   # Bölme cinsinden
        self._drag = None
        self._last_x = 0

    def _area(self) -> QRectF:
        return QRectF(18, 24, self.width() - 40, self.height() - 48)

    def _x(self, div):       # -5 .. +5
        a = self._area()
        return a.left() + (div / H_DIVS + 0.5) * a.width()

    def _y(self, div):       # +4 üst .. -4 alt
        a = self._area()
        return a.top() + (0.5 - div / V_DIVS) * a.height()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#05090c"))
        self._paint_grid(p)
        area = self._area()
        p.save()
        p.setClipRect(area)
        for ch in (2, 1):
            self._paint_trace(p, ch)
        p.restore()
        self._paint_markers(p)
        self._paint_cursors(p)
        self._paint_text(p)

    def _paint_grid(self, p):
        a = self._area()
        p.setPen(QPen(QColor("#1f2e35"), 1))
        for i in range(1, H_DIVS):
            p.drawLine(QPointF(self._x(i - 5), a.top()), QPointF(self._x(i - 5), a.bottom()))
        for i in range(1, V_DIVS):
            p.drawLine(QPointF(a.left(), self._y(i - 4)), QPointF(a.right(), self._y(i - 4)))
        p.setPen(QPen(QColor("#4a626c"), 1))
        for i in range(H_DIVS * 5 + 1):
            x = self._x(i / 5 - 5)
            p.drawLine(QPointF(x, self._y(0) - 3), QPointF(x, self._y(0) + 3))
        for i in range(V_DIVS * 5 + 1):
            y = self._y(i / 5 - 4)
            p.drawLine(QPointF(self._x(0) - 3, y), QPointF(self._x(0) + 3, y))
        p.setBrush(Qt.NoBrush)
        p.drawRect(a)

    def _paint_trace(self, p, ch):
        s = self.scope
        volts = s.volts.get(ch)
        if volts is None or not s.enabled[ch]:
            return
        frame, tb, vdiv = s.frame, s.time_div, s.volt_div(ch)
        left = (-5 - s.h_pos) * tb
        first = frame.index_of(left, ch)
        last = frame.index_of(left + H_DIVS * tb, ch)
        lo, hi = max(0, math.floor(first)), min(len(volts) - 1, math.ceil(last))
        if hi - lo < 1:
            return
        if last - first < 250:
            steps = 500
            a, b = max(0.0, first), min(len(volts) - 1.0, last)
            points = [(a + (b - a) * i / steps) for i in range(steps + 1)]
            points = [(i, sinc_interpolate(volts, i)) for i in points]
        else:
            points = [(i, volts[i]) for i in range(lo, hi + 1)]
        pos = s.v_pos[ch]
        poly = QPolygonF([
            QPointF(self._x(frame.time_of(i, ch) / tb + s.h_pos), self._y(v / vdiv + pos))
            for i, v in points
        ])
        color = QColor(CH_COLORS[ch])
        glow = QColor(color)
        glow.setAlpha(55)
        p.setPen(QPen(glow, 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(poly)
        p.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(poly)

    def _paint_markers(self, p):
        s, a = self.scope, self._area()
        p.setPen(Qt.NoPen)
        p.setFont(self._font(8, True))
        for ch in (1, 2):
            if not s.enabled[ch]:
                continue
            y = self._y(max(-4, min(4, s.v_pos[ch])))
            p.setBrush(QColor(CH_COLORS[ch]))
            p.setPen(Qt.NoPen)
            p.drawPolygon(QPolygonF([QPointF(2, y - 7), QPointF(11, y - 7), QPointF(17, y),
                                     QPointF(11, y + 7), QPointF(2, y + 7)]))
            p.setPen(QColor("#05090c"))
            p.drawText(QRectF(2, y - 7, 10, 14), Qt.AlignCenter, str(ch))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(TRIG_COLOR))
        y = self._y(max(-4, min(4, s.level_div())))
        p.drawPolygon(QPolygonF([QPointF(a.right() + 2, y), QPointF(a.right() + 14, y - 7),
                                 QPointF(a.right() + 14, y + 7)]))
        x = self._x(s.h_pos)
        p.drawPolygon(QPolygonF([QPointF(x, a.top() + 8), QPointF(x - 6, a.top()),
                                 QPointF(x + 6, a.top())]))
        if self._drag == "level" or time.monotonic() < s.level_hint_until:
            p.setPen(QPen(QColor(TRIG_COLOR), 1, Qt.DashLine))
            p.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))

    def _paint_cursors(self, p):
        mode = self.scope.cursor_mode
        if not mode:
            return
        a = self._area()
        p.setPen(QPen(QColor(CURSOR_COLOR), 1.2, Qt.DashLine))
        for div in self.cursors[mode]:
            if mode == "time":
                p.drawLine(QPointF(self._x(div), a.top()), QPointF(self._x(div), a.bottom()))
            else:
                p.drawLine(QPointF(a.left(), self._y(div)), QPointF(a.right(), self._y(div)))

    def _paint_text(self, p):
        s, a = self.scope, self._area()
        p.setFont(self._font(9, True))
        text, color = s.acquisition_state()
        p.setPen(QColor(color))
        p.drawText(QRectF(a.left(), 2, 200, 20), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.setPen(QColor(TRIG_COLOR))
        arrow = "↓" if s.falling else "↑"
        p.drawText(QRectF(a.right() - 240, 2, 240, 20), Qt.AlignVCenter | Qt.AlignRight,
                   f"Tetik CH{s.trigger_source()} {arrow} {eng(s.level_v, 'V')}")
        x = a.left()
        for ch in (1, 2):
            if s.enabled[ch]:
                p.setPen(QColor(CH_COLORS[ch]))
                coupling = " AC" if s.ac[ch] else ""
                p.drawText(QRectF(x, a.bottom() + 2, 150, 20), Qt.AlignVCenter | Qt.AlignLeft,
                           f"CH{ch} {eng(s.volt_div(ch), 'V')}/böl{coupling}")
                x += 150
        p.setPen(QColor("#dbe7ee"))
        p.drawText(QRectF(a.right() - 240, a.bottom() + 2, 240, 20),
                   Qt.AlignVCenter | Qt.AlignRight, f"{eng(s.time_div, 's')}/böl")
        if s.clipped:
            p.setPen(QColor("#ff8f8a"))
            p.drawText(QRectF(a.left(), a.top() + 10, a.width(), 20), Qt.AlignCenter,
                       "Giriş ölçüm sınırını aşıyor")

    @staticmethod
    def _font(size, bold=False):
        font = QFont("Segoe UI", size)
        font.setBold(bold)
        return font

    # Fare: işaretçiler, imleçler ve dalgayı yatay kaydırma
    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        s, a = self.scope, self._area()
        x, y = event.x(), event.y()
        self._last_x = x
        self._drag = "time"
        if x > a.right() - 2:
            self._drag = "level"
        elif x < a.left() + 2:
            enabled = [ch for ch in (1, 2) if s.enabled[ch]]
            self._drag = min(enabled, key=lambda ch: abs(self._y(s.v_pos[ch]) - y))
        elif s.cursor_mode:
            to_px, at = (self._x, x) if s.cursor_mode == "time" else (self._y, y)
            distances = [abs(to_px(d) - at) for d in self.cursors[s.cursor_mode]]
            if min(distances) < 12:
                self._drag = ("cursor", distances.index(min(distances)))
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return
        a = self._area()
        x_div = max(-5.0, min(5.0, ((event.x() - a.left()) / a.width() - 0.5) * H_DIVS))
        y_div = max(-4.0, min(4.0, (0.5 - (event.y() - a.top()) / a.height()) * V_DIVS))
        if self._drag == "level":
            self.drag_level.emit(self.scope.div_to_level(y_div))
        elif self._drag == "time":
            delta = (event.x() - self._last_x) / a.width() * H_DIVS
            if delta:
                self._last_x = event.x()
                self.drag_time.emit(delta)
        elif isinstance(self._drag, tuple):
            mode = self.scope.cursor_mode
            self.cursors[mode][self._drag[1]] = x_div if mode == "time" else y_div
            self.scope.update_readouts()
        else:
            self.drag_position.emit(self._drag, y_div)
        self.update()

    def mouseReleaseEvent(self, _event):
        self._drag = None
        self.update()

    def wheelEvent(self, event):
        self.zoom_time.emit(-1 if event.angleDelta().y() > 0 else 1)
        event.accept()


class Knob(QWidget):
    """Tekerlek, dikey sürükleme veya ok tuşlarıyla dönen düğme."""

    turned = pyqtSignal(int)      # +1 saat yönü, -1 ters yön
    reset = pyqtSignal()          # Çift tık

    def __init__(self, title: str, color: str = "#9fb2c3", tip: str = ""):
        super().__init__()
        self.title, self.color, self.value = title, color, ""
        self.angle = 0
        self._drag_y = 0
        self.setFixedSize(92, 92)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tip or "Tekerlekle veya yukarı/aşağı sürükleyerek çevir")
        self.setAccessibleName(title)

    def set_value(self, text: str):
        if text != self.value:
            self.value = text
            self.update()

    def _turn(self, steps: int):
        for _ in range(abs(steps)):
            self.angle += 18 if steps > 0 else -18
            self.turned.emit(1 if steps > 0 else -1)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isEnabled()
        font = QFont("Segoe UI", 8)
        p.setFont(font)
        p.setPen(QColor("#aebccd" if on else "#596778"))
        p.drawText(QRectF(0, 0, 92, 16), Qt.AlignCenter, self.title)
        center = QPointF(46, 45)
        p.setPen(QPen(QColor("#58a6ff" if self.hasFocus() else "#3a4a5a"), 1.5))
        p.setBrush(QColor("#263240" if on else "#18202a"))
        p.drawEllipse(center, 25, 25)
        p.setPen(QPen(QColor("#33424f" if on else "#1e2832"), 1))
        p.setBrush(QColor("#31404f" if on else "#1c2530"))
        p.drawEllipse(center, 18, 18)
        p.save()
        p.translate(center)
        p.rotate(self.angle)
        p.setPen(QPen(QColor(self.color if on else "#596778"), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(0, -9), QPointF(0, -21))
        p.restore()
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor("#e6edf3" if on else "#596778"))
        p.drawText(QRectF(0, 74, 92, 17), Qt.AlignCenter, self.value)

    def wheelEvent(self, event):
        self._turn(1 if event.angleDelta().y() > 0 else -1)
        event.accept()

    def mousePressEvent(self, event):
        self._drag_y = event.y()

    def mouseMoveEvent(self, event):
        steps = int((self._drag_y - event.y()) / 10)
        if steps:
            self._drag_y -= steps * 10
            self._turn(steps)

    def mouseDoubleClickEvent(self, _event):
        self.reset.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up, Qt.Key_Right):
            self._turn(1)
        elif event.key() in (Qt.Key_Down, Qt.Key_Left):
            self._turn(-1)
        elif event.key() == Qt.Key_Home:
            self.reset.emit()
        else:
            super().keyPressEvent(event)


# ---- Sekme ----
class ScopePage(QWidget):
    command = pyqtSignal(str)     # Karta gönderilecek SCP: komutu

    def __init__(self, generator_strip: QWidget):
        super().__init__()
        self.linked = False
        self.visible_tab = False
        self.running = True
        self.single = False
        self.normal = False
        self.falling = False
        self.source = 1
        self.level_v = 0.0
        self.level_hint_until = 0.0
        self.enabled = {1: True, 2: False}
        self.ac = {1: False, 2: False}
        self.v_index = {1: VOLT_STEPS.index(1.0), 2: VOLT_STEPS.index(1.0)}
        self.v_pos = {1: 0.0, 2: 0.0}
        self.t_index = TIME_STEPS.index(min(TIME_STEPS, key=lambda t: abs(t - 5e-4)))
        self.h_pos = 0.0
        self.cursor_mode = ""

        self.frame = None
        self.volts = {}
        self.means = {1: 0.0, 2: 0.0}
        self.results = {}
        self.clipped = False
        self.last_frame_at = 0.0
        self.autoset_ticks = None     # Oto ayarın beklediği örnekleme aralığı
        self.generator_hz = None      # Çıkış açıksa jeneratörün frekansı

        folder = os.path.dirname(os.path.abspath(__file__))
        self.settings = QSettings(os.path.join(folder, "osiloskop_ayar.ini"), QSettings.IniFormat)
        self.zero = {}
        for ch in (1, 2):
            try:
                self.zero[ch] = float(self.settings.value(f"sifir_ch{ch}", ZERO_RAW))
            except (TypeError, ValueError):
                self.zero[ch] = ZERO_RAW

        # Düğme çevrilirken karta en çok 60 ms'de bir komut gitsin
        self.send_timer = QTimer(self)
        self.send_timer.setSingleShot(True)
        self.send_timer.setInterval(60)
        self.send_timer.timeout.connect(self._send_config)
        self.state_timer = QTimer(self)
        self.state_timer.setInterval(300)
        self.state_timer.timeout.connect(self._refresh_state)
        self.state_timer.start()

        self._build_ui(generator_strip)
        self._refresh_controls()

    # ---- Türetilen değerler ----
    @property
    def time_div(self) -> float:
        return TIME_STEPS[self.t_index]

    def volt_div(self, ch: int) -> float:
        return VOLT_STEPS[self.v_index[ch]]

    def trigger_source(self) -> int:
        if self.enabled[self.source]:
            return self.source
        return 1 if self.enabled[1] else 2

    def level_div(self) -> float:
        ch = self.trigger_source()
        return self.level_v / self.volt_div(ch) + self.v_pos[ch]

    def div_to_level(self, div: float) -> float:
        ch = self.trigger_source()
        return (div - self.v_pos[ch]) * self.volt_div(ch)

    def _level_raw(self) -> float:
        ch = self.trigger_source()
        offset = self.means[ch] if self.ac[ch] else 0.0
        return self.zero[ch] + (self.level_v + offset) / LSB_V

    def config_command(self) -> str:
        if not (self.running and self.visible_tab):
            return "SCP:0"
        mask = (1 if self.enabled[1] else 0) | (2 if self.enabled[2] else 0)
        fastest = MIN_TICKS * (2 if mask == 3 else 1)
        ticks = max(fastest, round(self.time_div * H_DIVS / SAMPLES * CLOCK_HZ))
        dt = ticks / CLOCK_HZ
        pre = round((H_DIVS / 2 + self.h_pos) * self.time_div / dt)
        if self.time_div * H_DIVS / dt < SAMPLES - 1:
            # Ekrandan uzun yakalama: ekranı yakalamanın ortasına yerleştir
            pre += round((SAMPLES - self.time_div * H_DIVS / dt) / 2)
        pre = max(5, min(SAMPLES - 5, pre))
        mode = 3 if self.single else 2 if self.normal else 1
        level = max(0, min(ADC_MAX, round(self._level_raw())))
        return (f"SCP:{mode},{mask},{ticks},{self.trigger_source()},"
                f"{int(self.falling)},{level},{pre}")

    def acquisition_state(self):
        if not self.linked:
            return "Bağlı değil", "#8b9bb0"
        if not self.running:
            return "Durdu", "#ff8f8a"
        wait = max(0.8, 60 * self.time_div)
        if time.monotonic() - self.last_frame_at > wait:
            waiting = self.normal or self.single
            return ("Tetik bekleniyor" if waiting else "Veri bekleniyor"), "#f2cc60"
        if self.frame and self.frame.triggered:
            return "Tetiklendi", "#56d364"
        return "Otomatik (tetik yok)", "#f2cc60"

    # ---- Kurulum ----
    def _build_ui(self, generator_strip):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 12, 0, 0)
        root.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(generator_strip)
        self.screen = ScopeScreen(self)
        self.screen.drag_level.connect(self._set_level)
        self.screen.drag_position.connect(self._set_position)
        self.screen.drag_time.connect(lambda d: self._set_h_pos(self.h_pos + d))
        self.screen.zoom_time.connect(self._turn_time)
        left.addWidget(self.screen, 1)
        left.addWidget(self._build_measurements())
        root.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(self._build_run_box())
        right.addWidget(self._build_vertical_box())
        right.addWidget(self._build_horizontal_box())
        right.addWidget(self._build_cursor_box())
        right.addStretch()
        root.addLayout(right)

    @staticmethod
    def _box(title: str):
        frame = QFrame()
        frame.setObjectName("Panel")
        frame.setFixedWidth(310)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(6)
        if title:
            label = QLabel(title)
            label.setObjectName("RowLabel")
            layout.addWidget(label)
        return frame, layout

    @staticmethod
    def _button(text, slot, checkable=False, tip=""):
        button = QPushButton(text)
        button.setMinimumHeight(30)
        button.setCheckable(checkable)
        if checkable:
            button.setObjectName("ChoiceBtn")
        button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def _build_run_box(self):
        frame, layout = self._box("")
        row = QHBoxLayout()
        self.run_btn = self._button("Durdur", self._toggle_run)
        self.run_btn.setObjectName("OutBtn")
        self.single_btn = self._button("Tek", self._single_shot, tip="Bir tetik yakala ve dur")
        self.auto_btn = self._button("Oto ayar", self.autoset,
                                     tip="Zaman, gerilim ve tetiği sinyale göre ayarla")
        for b in (self.run_btn, self.single_btn, self.auto_btn):
            row.addWidget(b, 1)
        layout.addLayout(row)
        return frame

    def _build_vertical_box(self):
        frame, layout = self._box("Dikey")
        grid = QGridLayout()
        grid.setSpacing(4)
        self.ch_btn, self.ac_btn, self.volt_knob, self.pos_knob = {}, {}, {}, {}
        for col, ch in enumerate((1, 2)):
            pin = "A0" if ch == 1 else "A1"
            self.ch_btn[ch] = self._button(f"CH{ch} ({pin})", lambda _c, c=ch: self._toggle_channel(c),
                                           True, f"Nucleo {pin} pininden okur")
            self.ac_btn[ch] = self._button("AC kuplaj", lambda _c, c=ch: self._toggle_coupling(c),
                                           True, "DC kaymasını ekrandan çıkarır")
            self.volt_knob[ch] = Knob("Volt/böl", CH_COLORS[ch])
            self.volt_knob[ch].turned.connect(lambda d, c=ch: self._turn_volt(c, d))
            self.pos_knob[ch] = Knob("Konum", CH_COLORS[ch], "Çift tık: ortala")
            self.pos_knob[ch].turned.connect(
                lambda d, c=ch: self._set_position(c, self.v_pos[c] + d * 0.2))
            self.pos_knob[ch].reset.connect(lambda c=ch: self._set_position(c, 0.0))
            grid.addWidget(self.ch_btn[ch], 0, col)
            grid.addWidget(self.volt_knob[ch], 1, col, Qt.AlignCenter)
            grid.addWidget(self.pos_knob[ch], 2, col, Qt.AlignCenter)
            grid.addWidget(self.ac_btn[ch], 3, col)
        layout.addLayout(grid)
        self.zero_btn = self._button("Sıfır ayarı", self.calibrate_zero,
                                     tip="Jeneratör çıkışı kapalıyken bas: 0 V çizgisini düzeltir")
        layout.addWidget(self.zero_btn)
        return frame

    def _build_horizontal_box(self):
        frame, layout = self._box("Yatay ve tetik")
        knobs = QHBoxLayout()
        self.time_knob = Knob("Zaman/böl", "#dbe7ee")
        self.time_knob.turned.connect(lambda d: self._turn_time(-d))
        self.h_knob = Knob("Konum", "#dbe7ee", "Çift tık: ortala")
        self.h_knob.turned.connect(lambda d: self._set_h_pos(self.h_pos + d * 0.2))
        self.h_knob.reset.connect(lambda: self._set_h_pos(0.0))
        self.level_knob = Knob("Tetik seviyesi", TRIG_COLOR, "Çift tık: sinyalin ortası")
        self.level_knob.turned.connect(
            lambda d: self._set_level(self.level_v + d * self.volt_div(self.trigger_source()) * 0.1))
        self.level_knob.reset.connect(self._level_to_middle)
        for k in (self.time_knob, self.h_knob, self.level_knob):
            knobs.addWidget(k)
        layout.addLayout(knobs)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.mode_btn = self._button("", self._toggle_mode,
                                     tip="Oto: tetik olmasa da çizer. Normal: yalnızca tetikte çizer")
        self.source_btn = self._button("", self._toggle_source, tip="Tetik kaynağı")
        self.edge_btn = self._button("", self._toggle_edge, tip="Tetik kenarı")
        self.mid_btn = self._button("%50", self._level_to_middle, tip="Tetiği sinyalin ortasına getir")
        for b in (self.mode_btn, self.source_btn, self.edge_btn, self.mid_btn):
            b.setStyleSheet("padding: 4px 6px;")
            row.addWidget(b, 1)
        layout.addLayout(row)
        return frame

    def _build_cursor_box(self):
        frame, layout = self._box("")
        row = QHBoxLayout()
        self.cursor_btn = {}
        for mode, text in (("time", "Zaman imleci"), ("volt", "Gerilim imleci")):
            self.cursor_btn[mode] = self._button(
                text, lambda _c, m=mode: self._select_cursor(m), True, "Çizgileri ekranda sürükle")
            row.addWidget(self.cursor_btn[mode], 1)
        layout.addLayout(row)
        self.cursor_lbl = QLabel("")
        self.cursor_lbl.setObjectName("Muted")
        layout.addWidget(self.cursor_lbl)
        return frame

    def _build_measurements(self):
        frame = QFrame()
        frame.setObjectName("Panel")
        grid = QGridLayout(frame)
        grid.setContentsMargins(14, 8, 14, 8)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(3)
        columns = [("freq", "Frekans"), ("vpp", "Vpp"), ("rms", "Vrms"),
                   ("mean", "Ortalama"), ("vmax", "Vmax"), ("vmin", "Vmin")]
        self.cells = {}
        for col, (key, title) in enumerate(columns, 1):
            label = QLabel(title)
            label.setObjectName("Muted")
            grid.addWidget(label, 0, col)
            grid.setColumnStretch(col, 1)
        for row, ch in enumerate((1, 2), 1):
            name = QLabel(f"CH{ch}")
            name.setStyleSheet(f"color: {CH_COLORS[ch]}; font-weight: 600;")
            grid.addWidget(name, row, 0)
            for col, (key, _title) in enumerate(columns, 1):
                cell = QLabel("—")
                cell.setStyleSheet("font-weight: 600;")
                self.cells[ch, key] = cell
                grid.addWidget(cell, row, col)
        self.compare_lbl = QLabel("")
        self.compare_lbl.setObjectName("Muted")
        grid.addWidget(self.compare_lbl, 3, 0, 1, 7)
        return frame

    # ---- Panelden gelen bilgiler ----
    def set_linked(self, linked: bool):
        """Bağlantı durumu değişince panel çağırır."""
        self.linked = linked
        if linked:
            self.last_frame_at = time.monotonic()
            if self.visible_tab:
                self._send_config()
        self._refresh_state()

    def set_visible_tab(self, visible: bool):
        """Sekme görünmüyorken kart veri göndermesin."""
        if visible == self.visible_tab:
            return
        self.visible_tab = visible
        self.last_frame_at = time.monotonic()
        self._send_config()

    def board_restarted(self):
        if self.visible_tab and self.running:
            self._send_config()

    def set_generator(self, hz: float, output_on: bool):
        self.generator_hz = hz if output_on else None

    def command_failed(self):
        self.running = False
        self.single = False
        self._refresh_controls()

    def on_frame_line(self, line: str):
        if not (self.visible_tab and self.running):
            return
        frame = Frame.parse(line)
        if frame is None:
            return
        frame.align(self.trigger_source(), self._level_raw())
        self.frame = frame
        self.last_frame_at = time.monotonic()
        if self.single:
            self.single = False
            self.running = False
        self._recompute()
        if self.autoset_ticks is not None and round(frame.dt * CLOCK_HZ) == self.autoset_ticks:
            self._finish_autoset()
        self._refresh_controls()

    # ---- Hesap ve gösterim ----
    def _recompute(self):
        self.volts, self.results = {}, {}
        self.clipped = False
        frame = self.frame
        if frame is not None:
            for ch, raw in frame.raw.items():
                if not self.enabled[ch]:
                    continue
                if min(raw) <= 1 or max(raw) >= ADC_MAX - 1:
                    self.clipped = True
                volts = [(r - self.zero[ch]) * LSB_V for r in raw]
                result = measure(volts, frame.dt)
                self.means[ch] = result["mean"]
                if self.ac[ch]:
                    volts = [v - self.means[ch] for v in volts]
                    result = measure(volts, frame.dt)
                self.volts[ch], self.results[ch] = volts, result
        self.update_readouts()
        self.screen.update()

    def update_readouts(self):
        for (ch, key), cell in self.cells.items():
            value = self.results.get(ch, {}).get(key)
            if value is None:
                cell.setText("—")
            elif key == "freq":
                cell.setText(eng(value, "Hz", 4))
            else:
                cell.setText(f"{value:.2f} V")

        text = ""
        if len(self.results) == 2:
            result = gain_phase(self.frame, self.volts[1], self.volts[2], self.results[1])
            if result:
                gain, phase = result
                text = (f"CH2 / CH1: kazanç {gain:.3f} ({20 * math.log10(gain):.1f} dB), "
                        f"faz {phase:+.1f}°")
        elif self.generator_hz and self.results.get(1, {}).get("freq"):
            measured = self.results[1]["freq"]
            error = (measured / self.generator_hz - 1) * 100
            text = f"Ayarlanan {eng(self.generator_hz, 'Hz', 4)}, fark %{error:+.2f}"
        self.compare_lbl.setText(text)

        if self.cursor_mode == "time":
            a, b = self.screen.cursors["time"]
            dt = abs(a - b) * self.time_div
            self.cursor_lbl.setText(f"Δt = {eng(dt, 's')}" + (f"   1/Δt = {eng(1 / dt, 'Hz')}" if dt else ""))
        elif self.cursor_mode == "volt":
            ch = self.trigger_source()
            a, b = self.screen.cursors["volt"]
            self.cursor_lbl.setText(f"CH{ch}: ΔV = {eng(abs(a - b) * self.volt_div(ch), 'V')}")
        else:
            self.cursor_lbl.setText("İmleç kapalı")

    def _refresh_state(self):
        self.screen.update()

    def _refresh_controls(self):
        self.run_btn.setText("Durdur" if self.running else "Çalıştır")
        state = "on" if self.running else "off"
        if self.run_btn.property("state") != state:
            self.run_btn.setProperty("state", state)
            self.run_btn.style().unpolish(self.run_btn)
            self.run_btn.style().polish(self.run_btn)
        for ch in (1, 2):
            self.ch_btn[ch].setChecked(self.enabled[ch])
            self.ac_btn[ch].setChecked(self.ac[ch])
            self.volt_knob[ch].set_value(eng(self.volt_div(ch), "V"))
            self.pos_knob[ch].set_value(f"{self.v_pos[ch]:+.1f} böl")
            for w in (self.ac_btn[ch], self.volt_knob[ch], self.pos_knob[ch]):
                w.setEnabled(self.enabled[ch])
        self.time_knob.set_value(eng(self.time_div, "s"))
        self.h_knob.set_value(f"{self.h_pos:+.1f} böl")
        self.level_knob.set_value(eng(self.level_v, "V"))
        self.mode_btn.setText("Normal" if self.normal else "Oto")
        self.source_btn.setText(f"CH{self.trigger_source()}")
        self.source_btn.setEnabled(self.enabled[1] and self.enabled[2])
        self.edge_btn.setText("↓ Düşen" if self.falling else "↑ Yüks.")
        for mode, btn in self.cursor_btn.items():
            btn.setChecked(self.cursor_mode == mode)
        self.update_readouts()
        self.screen.update()

    def _changed(self, resend: bool = True):
        self._refresh_controls()
        if resend and self.running and not self.send_timer.isActive():
            self.send_timer.start()

    def _send_config(self):
        self.send_timer.stop()
        if self.linked:
            self.command.emit(self.config_command())

    # ---- Kontroller ----
    def _toggle_run(self):
        self.autoset_ticks = None
        self.running = not self.running
        self.single = False
        self.last_frame_at = time.monotonic()
        self._refresh_controls()
        self._send_config()

    def _single_shot(self):
        self.autoset_ticks = None
        self.running = True
        self.single = True
        self.last_frame_at = time.monotonic()
        self._refresh_controls()
        self._send_config()

    def _toggle_channel(self, ch):
        other = 3 - ch
        if self.enabled[ch] and not self.enabled[other]:
            self.enabled[other] = True      # En az bir kanal açık kalsın
        self.enabled[ch] = not self.enabled[ch]
        self._recompute()
        self._changed()

    def _toggle_coupling(self, ch):
        self.ac[ch] = not self.ac[ch]
        self._recompute()
        self._changed()

    def _turn_volt(self, ch, direction):
        # Saat yönü = daha hassas, gerçek osiloskoptaki gibi
        self.v_index[ch] = max(0, min(len(VOLT_STEPS) - 1, self.v_index[ch] - direction))
        self._changed(resend=False)

    def _turn_time(self, direction):
        self.autoset_ticks = None
        self.t_index = max(0, min(len(TIME_STEPS) - 1, self.t_index + direction))
        self._changed()

    def _set_position(self, ch, div):
        self.v_pos[ch] = round(max(-4.0, min(4.0, div)), 2) + 0.0
        self._changed(resend=False)

    def _set_h_pos(self, div):
        self.h_pos = round(max(-4.5, min(4.5, div)), 2) + 0.0
        self._changed()

    def _set_level(self, volts):
        limit = 16.0
        self.level_v = round(max(-limit, min(limit, volts)), 3) + 0.0
        self.level_hint_until = time.monotonic() + 1.0
        self._changed()

    def _level_to_middle(self):
        result = self.results.get(self.trigger_source())
        if result:
            self._set_level((result["vmax"] + result["vmin"]) / 2)

    def _toggle_mode(self):
        self.normal = not self.normal
        self.last_frame_at = time.monotonic()
        self._changed()

    def _toggle_source(self):
        self.source = 3 - self.trigger_source()
        self._changed()

    def _toggle_edge(self):
        self.falling = not self.falling
        self._changed()

    def _select_cursor(self, mode):
        self.cursor_mode = "" if self.cursor_mode == mode else mode
        self._refresh_controls()

    def autoset(self):
        """Ekrana ~3 periyot ve ~6 bölme yükseklik sığdırır."""
        self.running, self.single, self.normal = True, False, False
        self.h_pos = 0.0
        freq = self.generator_hz or self.results.get(self.trigger_source(), {}).get("freq")
        if freq:
            wanted = 3 / freq / H_DIVS
            self.t_index = next((i for i, t in enumerate(TIME_STEPS) if t >= wanted * 0.99),
                                len(TIME_STEPS) - 1)
        # Genlik ve tetik, yeni zaman ayarıyla gelen ilk görüntüden seçilir
        self.autoset_ticks = int(self.config_command().split(",")[2])
        self.last_frame_at = time.monotonic()
        self._refresh_controls()
        self._send_config()

    def _finish_autoset(self):
        self.autoset_ticks = None
        both = self.enabled[1] and self.enabled[2]
        for ch, result in self.results.items():
            height = 3.4 if both else 6.0
            index = next((i for i, v in enumerate(VOLT_STEPS) if v * height >= result["vpp"]),
                         len(VOLT_STEPS) - 1)
            self.v_index[ch] = index
            middle = (result["vmax"] + result["vmin"]) / 2
            place = (2.0 if ch == 1 else -2.0) if both else 0.0
            self.v_pos[ch] = round(max(-4.0, min(4.0, place - middle / VOLT_STEPS[index])), 1) + 0.0
        self._level_to_middle()

    def calibrate_zero(self):
        """Çıkış kapalıyken okunan seviyeyi 0 V kabul eder."""
        if self.generator_hz is not None:
            self.cursor_lbl.setText("Sıfır ayarı için önce jeneratör çıkışını kapat.")
            return
        if self.frame is None or time.monotonic() - self.last_frame_at > 2:
            self.cursor_lbl.setText("Sıfır ayarı için canlı ölçüm gerekli.")
            return
        done, failed = [], []
        for ch, raw in self.frame.raw.items():
            middle = sorted(raw)[SAMPLES // 50:-(SAMPLES // 50)]   # Tek tük sivri uçları at
            mean = sum(middle) / len(middle)
            # Direnç toleransından büyük sapma, bağlantı hatası demektir
            if middle[-1] - middle[0] < 60 and abs(mean - ZERO_RAW) * LSB_V < MAX_ZERO_ERROR_V:
                self.zero[ch] = mean
                self.settings.setValue(f"sifir_ch{ch}", round(mean, 2))
                done.append(f"CH{ch}")
            else:
                failed.append(f"CH{ch}")
        self.settings.sync()
        self._recompute()
        self._changed()
        text = f"{' ve '.join(done)} sıfırlandı. " if done else ""
        if failed:
            text += f"{' ve '.join(failed)} sıfırlanamadı: girişi GND'ye bağla, kartı kontrol et."
        self.cursor_lbl.setText(text.strip())
