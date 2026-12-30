"""Sinyal jeneratörü panelinin Devre Dedektifi sekmesi.

Jeneratörün frekansını adım adım değiştirir, her adımda osiloskobun iki kanalından
devrenin girişini (CH1) ve çıkışını (CH2) okur, Bode grafiğini çizer ve devreyi tahmin eder.
Karttaki FREQ, WAVE, OUT ve SCP komutları yeterlidir; STM32 kodunda değişiklik gerekmez.
"""
import json
import math
import os
import time

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import dedektif_analiz as analiz
from dedektif_analiz import Point, Reading, si
from osiloskop import CH_COLORS, CLEAN_TICKS, CLOCK_HZ, MIN_TICKS, SAMPLES, ZERO_RAW, Frame

GAIN_COLOR = "#4fd8ff"
PHASE_COLOR = "#ff9f45"
FIT_COLOR = "#c9a6ff"

CHECK_HZ = 1000.0            # Taramadan önce bağlantının denendiği frekans
MAX_FRAMES = 6               # Yerleşmesi için bir noktada en çok bu kadar görüntü beklenir
MAX_EXTRA = 24               # Rezonans çevresine eklenen en çok nokta
STARTS = [1.0, 5.0, 20.0, 100.0]
STOPS = [1e4, 5e4, 1e5]
DENSITY = [("Hızlı", 8), ("Ayrıntılı", 16)]
KINDS = [("R", "Direnç (R)"), ("C", "Kondansatör (C)"), ("L", "Bobin (L)"), ("", "Bilmiyorum")]
VALUES = {                       # Listede hazır duran değerler; başkası elle yazılabilir
    "R": ["1k", "2,2k", "3,3k", "4,7k", "10k", "22k", "33k", "47k", "100k"],
    "C": ["1n", "2,2n", "4,7n", "10n", "22n", "47n", "100n", "220n", "470n", "1u", "2,2u", "4,7u", "10u"],
    "L": ["100u", "470u", "1m", "4,7m", "10m", "47m", "100m"],
    "": [],
}
QUESTIONS = {
    "R": ("Hangi direnci taktın?", "Kondansatörün (veya bobinin) değerini ben bulacağım."),
    "C": ("Hangi kondansatörü taktın?", "Direncin (veya bobinin) değerini ben bulacağım."),
    "L": ("Hangi bobini taktın?", "Direncin veya kondansatörün değerini ben bulacağım."),
    "": ("Hiçbirini bilmiyorum", "Bode diyagramı çizilir ve devrenin türü bulunur; eleman değerleri çıkmaz."),
}
DEFAULTS = {"R": "10k", "C": "1u", "L": "10m", "": ""}
REFERENCE_RANGE = (20.0, 1e5, 5)

HELP = ("VOUT → devrenin girişi ve J1-1 (CH1)\n"
        "Devrenin çıkışı → J2-1 (CH2)\n"
        "Devrenin GND'si → ortak GND\n"
        "Nucleo A0/A1'e doğrudan bağlama.")


def exact_hz(freq):
    """AD9833'ün gerçekte ürettiği frekans (kayıt adımı 0.093 Hz)."""
    return round(freq * 2 ** 28 / 25e6) * 25e6 / 2 ** 28


def sweep_ticks(freq):
    """Bir nokta için örnekleme aralığı; kanalların birbirine karıştığı kısa aralıklara inmez."""
    ticks = round((2.2 if freq < 20 else 4.2) / freq / SAMPLES * CLOCK_HZ)
    if ticks >= CLEAN_TICKS:
        return ticks
    ticks = CLEAN_TICKS
    while freq * ticks / CLOCK_HZ > 0.1:
        # Seyrek örneklenen yüksek frekansta harmoniklerin sinüsün üstüne katlandığı aralıklar atlanır
        r = freq * ticks / CLOCK_HZ % 1
        r = min(r, 1 - r)
        if 0.1 <= r <= 0.4 and all(abs(r - bad) > 0.02 for bad in (1 / 6, 1 / 4, 1 / 3)):
            break
        ticks += 1
    return ticks


def unwrap(values):
    out = []
    for v in values:
        if out:
            v += 360 * round((out[-1] - v) / 360)
        out.append(v)
    return out


def font(size, bold=False):
    f = QFont("Segoe UI", size)
    f.setBold(bold)
    return f


# ---- Bode grafiği ----
class BodePlot(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(520, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.points, self.fit = [], None
        self.low, self.high = 5.0, 1e5
        self.empty_text = "Bode diyagramı burada çizilir.\nDevreyi bağla ve taramayı başlat."
        self.mouse_x = None

    def show_data(self, points, fit, low, high):
        self.points, self.fit, self.low, self.high = points, fit, low, high
        self.update()

    def _areas(self):
        w, h = self.width() - 66, self.height() - 58
        top = h * 0.55
        return QRectF(52, 22, w, top), QRectF(52, 22 + top + 14, w, h - top - 8)

    def _x(self, area, freq):
        return area.left() + math.log(freq / self.low) / math.log(self.high / self.low) * area.width()

    @staticmethod
    def _y(area, value, lo, hi):
        return area.bottom() - (value - lo) / (hi - lo) * area.height()

    def _ranges(self, strong, phases):
        gains = [p.db for p in strong] or [0.0]
        step = 20 if max(gains) - min(gains) > 30 else 10 if max(gains) - min(gains) > 12 else 5
        g_lo = step * math.floor((min(gains) - 1) / step)
        g_hi = step * math.ceil((max(gains) + 1) / step)
        p_lo = 45 * math.floor((min(phases or [0]) - 3) / 45)
        p_hi = 45 * math.ceil((max(phases or [0]) + 3) / 45)
        return (g_lo, g_hi, step), (min(p_lo, -90) if p_hi <= 45 else p_lo,
                                    max(p_hi, 0) if p_lo < 0 else max(p_hi, 90), 45)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#05090c"))
        areas = self._areas()
        strong = [pt for pt in self.points if not pt.weak]
        phases = unwrap([pt.phase for pt in strong])
        scales = self._ranges(strong, phases)
        for area, scale, title, color, unit in (
                (areas[0], scales[0], "Kazanç (CH2 / CH1)", GAIN_COLOR, " dB"),
                (areas[1], scales[1], "Faz farkı", PHASE_COLOR, "°")):
            self._grid(p, area, scale, title, color, unit)
        if not self.points:
            p.setPen(QColor("#8b9bb0"))
            p.setFont(font(11))
            p.drawText(areas[0], Qt.AlignCenter, self.empty_text)
            return
        series = ([pt.db for pt in strong], phases)
        for area, (lo, hi, _s), values, color, which in zip(
                areas, scales, series, (GAIN_COLOR, PHASE_COLOR), ("db", "phase")):
            p.save()
            p.setClipRect(area.adjusted(-5, -5, 5, 5))
            if self.fit:
                self._fit_curve(p, area, lo, hi, which, strong, phases)
            else:
                p.setPen(QPen(QColor(color), 1.4))
                p.drawPolyline(QPolygonF([QPointF(self._x(area, pt.freq), self._y(area, v, lo, hi))
                                          for pt, v in zip(strong, values)]))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color))
            for pt, v in zip(strong, values):
                p.drawEllipse(QPointF(self._x(area, pt.freq), self._y(area, v, lo, hi)), 3.4, 3.4)
            p.restore()
        self._legend(p, areas[0], len(strong) < len(self.points))
        self._hover(p, areas, strong)

    def _grid(self, p, area, scale, title, color, unit):
        lo, hi, step = scale
        p.setFont(font(8))
        value = lo
        while value <= hi:
            y = self._y(area, value, lo, hi)
            p.setPen(QPen(QColor("#40535c" if value == 0 else "#1f2e35"), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(QColor("#8b9bb0"))
            p.drawText(QRectF(0, y - 8, area.left() - 5, 16), Qt.AlignRight | Qt.AlignVCenter,
                       f"{value}{unit}")
            value += step
        last = area.top() > 100
        decade = 10 ** math.floor(math.log10(self.low))
        while decade <= self.high:
            for m in range(1, 10):
                f = decade * m
                if self.low * 0.999 <= f <= self.high * 1.001:
                    x = self._x(area, f)
                    p.setPen(QPen(QColor("#33454e" if m == 1 else "#141f25"), 1))
                    p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
                    if last and m == 1:
                        p.setPen(QColor("#8b9bb0"))
                        left = min(x - 40, self.width() - 62)
                        p.drawText(QRectF(left, area.bottom() + 3, 60 if left < x - 40 else 80, 16), Qt.AlignCenter,
                                   si(f, "Hz"))
            decade *= 10
        p.setPen(QPen(QColor("#4a626c"), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(area)
        p.setFont(font(8, True))
        p.setPen(QColor(color))
        p.drawText(QRectF(area.left() + 6, area.top() + 3, 200, 16), Qt.AlignLeft, title)

    def _fit_curve(self, p, area, lo, hi, which, strong, phases):
        n = 400
        freqs = [self.low * (self.high / self.low) ** (i / n) for i in range(n + 1)]
        values = [self.fit.at(f) for f in freqs]
        if which == "db":
            ys = [20 * math.log10(max(abs(v), 1e-9)) for v in values]
        else:
            ys = unwrap([math.degrees(math.atan2(v.imag, v.real)) for v in values])
            if strong:
                near = min(range(n + 1), key=lambda i: abs(math.log(freqs[i] / strong[0].freq)))
                shift = 360 * round((phases[0] - ys[near]) / 360)
                ys = [y + shift for y in ys]
        p.setPen(QPen(QColor(FIT_COLOR), 1.8))
        p.drawPolyline(QPolygonF([QPointF(self._x(area, f), self._y(area, y, lo, hi))
                                  for f, y in zip(freqs, ys)]))
        p.setPen(QPen(QColor(FIT_COLOR), 1, Qt.DashLine))
        for f in self.fit.corners():
            if self.low < f < self.high:
                x = self._x(area, f)
                p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))

    def _legend(self, p, area, weak):
        parts = [("Bode diyagramı", "#e6edf3"), ("● ölçüm", GAIN_COLOR)]
        if self.fit:
            parts.append(("— tahmin edilen devre", FIT_COLOR))
        if weak:
            parts.append(("çok küçük noktalar gizlendi", "#8b9bb0"))
        p.setFont(font(8))
        x = area.left()
        for text, color in parts:
            p.setPen(QColor(color))
            p.drawText(QRectF(x, 2, 240, 18), Qt.AlignLeft | Qt.AlignVCenter, text)
            x += p.fontMetrics().horizontalAdvance(text) + 18

    def _hover(self, p, areas, strong):
        if self.mouse_x is None or not strong:
            return
        pt = min(strong, key=lambda q: abs(self._x(areas[0], q.freq) - self.mouse_x))
        x = self._x(areas[0], pt.freq)
        p.setPen(QPen(QColor("#dbe7ee"), 1, Qt.DotLine))
        p.drawLine(QPointF(x, areas[0].top()), QPointF(x, areas[1].bottom()))
        text = f"{si(pt.freq, 'Hz', 4)}:  {abs(pt.h):.3f}  ({pt.db:.1f} dB),  {pt.phase:+.1f}°"
        p.setFont(font(9, True))
        p.setPen(QColor("#e6edf3"))
        p.drawText(QRectF(areas[0].right() - 330, 2, 330, 18), Qt.AlignRight | Qt.AlignVCenter, text)

    def mouseMoveEvent(self, event):
        self.mouse_x = event.x()
        self.update()

    def leaveEvent(self, _event):
        self.mouse_x = None
        self.update()


# ---- Devre şeması ----
class SchematicView(QWidget):
    """Tahmin edilen devreyi çizer; seri elemanlar üstte, GND'ye gidenler altta."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(330, 190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.circuit = None

    def show_circuit(self, circuit):
        self.circuit = circuit
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        y, ground = 56.0, h - 22.0
        left, right = 46.0, w - 46.0
        stages = self.circuit.stages if self.circuit else []
        self._node(p, left, y, "VOUT\nCH1", CH_COLORS[1], Qt.AlignLeft)
        self._node(p, right, y, "CH2", CH_COLORS[2], Qt.AlignRight)
        if not stages:
            box = QRectF(w / 2 - 34, y - 26, 68, 52)
            self._wire(p, left, y, box.left(), y)
            self._wire(p, box.right(), y, right, y)
            self._wire(p, w / 2, box.bottom(), w / 2, ground)
            self._ground(p, w / 2, ground)
            p.setPen(QPen(QColor("#aebccd"), 1.8))
            p.setBrush(QColor("#161d26"))
            p.drawRoundedRect(box, 6, 6)
            p.setFont(font(20, True))
            p.drawText(box, Qt.AlignCenter, "?")
            return
        tail = 34.0 if any(s[2] for s in stages) else 0.0
        width = (right - left - tail) / len(stages)
        x = left
        for series, series_par, shunt, shunt_par in stages:
            end = x + width
            self._row(p, x, y, end, series, series_par)
            if shunt:
                self._column(p, end, y, ground, shunt, shunt_par)
            x = end
        self._wire(p, x, y, right, y)

    @staticmethod
    def _wire(p, x0, y0, x1, y1):
        p.setPen(QPen(QColor("#aebccd"), 1.8))
        p.drawLine(QPointF(x0, y0), QPointF(x1, y1))

    @staticmethod
    def _node(p, x, y, text, color, align):
        p.setPen(QColor(color))
        p.setFont(font(8, True))
        rect = QRectF(0, y - 40, 60, 32) if align == Qt.AlignLeft else QRectF(x - 14, y - 40, 60, 32)
        p.drawText(rect, align | Qt.AlignBottom if align == Qt.AlignLeft else Qt.AlignCenter, text)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(x, y), 4, 4)

    def _ground(self, p, x, y):
        for i, half in enumerate((11, 7, 3)):
            self._wire(p, x - half, y + i * 4, x + half, y + i * 4)

    def _row(self, p, x0, y, x1, parts, parallel):
        if not parts:
            self._wire(p, x0, y, x1, y)
        elif parallel:
            a, b = x0 + 14, x1 - 14
            for part, dy in zip(parts, (-14, 14)):
                self._wire(p, a, y, a, y + dy)
                self._wire(p, b, y, b, y + dy)
                self._part(p, a, y + dy, b, part, above=dy < 0)
            self._wire(p, x0, y, a, y)
            self._wire(p, b, y, x1, y)
        else:
            step = (x1 - x0) / len(parts)
            for i, part in enumerate(parts):
                self._part(p, x0 + i * step, y, x0 + (i + 1) * step, part)

    def _column(self, p, x, y, ground, parts, parallel):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#aebccd"))
        p.drawEllipse(QPointF(x, y), 3, 3)
        if parallel:
            top, bottom = y + 12, ground - 6
            self._wire(p, x, y, x, top)
            for part, dx in zip(parts, (-26, 20)):
                self._wire(p, x, top, x + dx, top)
                self._wire(p, x, bottom, x + dx, bottom)
                self._part_down(p, x + dx, top, bottom, part, dx < 0)
            self._wire(p, x, bottom, x, ground)
        else:
            step = (ground - y) / len(parts)
            for i, part in enumerate(parts):
                self._part_down(p, x, y + i * step, y + (i + 1) * step, part, True)
        self._ground(p, x, ground)

    def _part(self, p, x0, y, x1, part, above=True):
        p.save()
        p.translate(x0, y)
        self._symbol(p, x1 - x0, part)
        p.restore()
        self._label(p, QRectF((x0 + x1) / 2 - 60, y - 44 if above else y + 9, 120, 32),
                    Qt.AlignHCenter | (Qt.AlignBottom if above else Qt.AlignTop), part)

    def _part_down(self, p, x, y0, y1, part, label_left):
        p.save()
        p.translate(x, y0)
        p.rotate(90)
        self._symbol(p, y1 - y0, part)
        p.restore()
        rect = QRectF(x - 104, (y0 + y1) / 2 - 16, 90, 32) if label_left else \
            QRectF(x + 14, (y0 + y1) / 2 - 16, 90, 32)
        self._label(p, rect, Qt.AlignVCenter | (Qt.AlignRight if label_left else Qt.AlignLeft), part)

    @staticmethod
    def _label(p, rect, align, part):
        value = si(part.value, analiz.UNITS[part.kind]) if part.value else "?"
        p.setFont(font(8, True))
        p.setPen(QColor("#8b9bb0" if part.known or not part.value else "#56d364"))
        p.drawText(rect, align, f"{part.name}\n{value}")

    @staticmethod
    def _symbol(p, length, part):
        """Elemanı (0,0) ile (length,0) arasına çizer."""
        half = {"R": 17, "C": 3.5, "L": 18}[part.kind]
        half = min(half, length / 2 - 2)
        a, b = length / 2 - half, length / 2 + half
        p.setPen(QPen(QColor("#aebccd"), 1.8))
        p.drawLine(QPointF(0, 0), QPointF(a, 0))
        p.drawLine(QPointF(b, 0), QPointF(length, 0))
        p.setPen(QPen(QColor("#e6edf3"), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if part.kind == "R":
            zig = [QPointF(a + (b - a) * (i + 0.5) / 6, 7 if i % 2 else -7) for i in range(6)]
            p.drawPolyline(QPolygonF([QPointF(a, 0), *zig, QPointF(b, 0)]))
        elif part.kind == "C":
            p.drawLine(QPointF(a, -10), QPointF(a, 10))
            p.drawLine(QPointF(b, -10), QPointF(b, 10))
        else:
            path = QPainterPath(QPointF(a, 0))
            size = (b - a) / 4
            for i in range(4):
                path.arcTo(QRectF(a + i * size, -size / 2 - 2, size, size + 4), 180, -180)
            p.drawPath(path)


# ---- Bilinen eleman ----
def value_combo():
    """Listeden seçilebilen, elle de yazılabilen değer kutusu."""
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.NoInsert)
    combo.setCompleter(None)         # "1" yazınca kendiliğinden "1k" yapmasın
    combo.setAccessibleName("Bilinen elemanın değeri")
    return combo


def fill_values(combo, kind, text):
    combo.clear()
    combo.addItems([si(analiz.parse_value(v, kind), analiz.UNITS[kind]) for v in VALUES[kind]])
    combo.setEnabled(bool(kind))
    combo.setEditText(text)


class KnownDialog(QDialog):
    """Taramadan önce takılan elemanı sorar."""

    def __init__(self, parent, kind, text):
        super().__init__(parent)
        self.setWindowTitle("Ne taktın?")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setFixedWidth(430)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 18)
        box.setSpacing(12)
        self.question = QLabel("")
        self.question.setStyleSheet("font-size: 19px; font-weight: 600;")
        box.addWidget(self.question)
        row = QHBoxLayout()
        self.kind_combo = QComboBox()
        for code, name in KINDS:
            self.kind_combo.addItem(name, code)
        self.kind_combo.setCurrentIndex([k for k, _name in KINDS].index(kind))
        self.value_combo = value_combo()
        for combo in (self.kind_combo, self.value_combo):
            combo.setMinimumHeight(38)
            row.addWidget(combo, 1)
        box.addLayout(row)
        self.info = QLabel("")
        self.info.setObjectName("Muted")
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(34)
        box.addWidget(self.info)
        buttons = QHBoxLayout()
        cancel = QPushButton("Vazgeç")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.ok_btn = QPushButton("Bode'u çiz ve bul")
        self.ok_btn.setObjectName("PrimaryBtn")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self.accept)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok_btn)
        box.addLayout(buttons)
        fill_values(self.value_combo, kind, text)
        self.kind_combo.currentIndexChanged.connect(self._kind_changed)
        self.value_combo.editTextChanged.connect(self._check)
        self._check()
        self.value_combo.setFocus()

    def answer(self):
        return self.kind_combo.currentData(), self.value_combo.currentText().strip()

    def _kind_changed(self):
        kind = self.kind_combo.currentData()
        fill_values(self.value_combo, kind, DEFAULTS[kind])
        self._check()

    def _check(self):
        kind, text = self.answer()
        good = not kind or analiz.parse_value(text, kind) is not None
        self.ok_btn.setEnabled(good)
        self.question.setText(QUESTIONS[kind][0])
        self.info.setText(QUESTIONS[kind][1] if good else
                          "Listeden seç veya 10k, 4k7, 100n, 2,2m gibi yaz.")


# ---- Sekme ----
class DetectivePage(QWidget):
    command = pyqtSignal(str)      # Karta gönderilecek komut

    def __init__(self, settings_path=None):
        super().__init__()
        self.linked = False
        self.visible_tab = False
        self.line_test = False
        self.generator = (CHECK_HZ, False, "SIN")     # Kartın bildirdiği frekans, çıkış, dalga
        self.generator_hold = 0.0    # Bu ana kadar gelen telemetri taramadan kalma olabilir

        self.mode = ""               # "" / "sweep" / "reference"
        self.stage = ""              # Tarama içindeki adım
        self.waiting = ""            # Cevabı beklenen komut türü
        self.todo, self.points = [], []
        self.total = 0
        self.extra_left = 0
        self.freq = CHECK_HZ
        self.ticks = MIN_TICKS * 2
        self.readings = []
        self.restore = None
        self.span = (5.0, 1e5)
        self.fit = None
        self.choices = []
        self.choice = 0

        folder = os.path.dirname(os.path.abspath(__file__))
        self.settings_path = settings_path or os.path.join(folder, "dedektif_ayar.json")
        self.reference = self._load_reference()

        # Aynı anda tek iş beklenir: ya devrenin yerleşmesi ya da görüntünün gelmesi
        self.settle_timer = QTimer(self)
        self.settle_timer.setSingleShot(True)
        self.settle_timer.timeout.connect(self._capture)
        self.frame_timer = QTimer(self)
        self.frame_timer.setSingleShot(True)
        self.frame_timer.timeout.connect(self._frame_missing)

        self._build_ui()
        self._refresh()

    # ---- Ekran ----
    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 12, 0, 0)
        root.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(10)
        self.plot = BodePlot()
        left.addWidget(self.plot, 1)
        left.addWidget(self._build_result())
        root.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(8)
        for box in (self._build_run_box(), self._build_known_box(), self._build_sweep_box(),
                    self._build_help_box()):
            right.addWidget(box)
        right.addStretch()
        root.addLayout(right)

    @staticmethod
    def _box(title=""):
        frame = QFrame()
        frame.setObjectName("Panel")
        frame.setFixedWidth(290)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        if title:
            label = QLabel(title)
            label.setObjectName("RowLabel")
            layout.addWidget(label)
        return frame, layout

    @staticmethod
    def _muted(text=""):
        label = QLabel(text)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        return label

    def _build_run_box(self):
        frame, layout = self._box()
        self.start_btn = QPushButton("Taramayı başlat")
        self.start_btn.setObjectName("PrimaryBtn")
        self.start_btn.setMinimumHeight(44)
        self.start_btn.clicked.connect(self._start_clicked)
        layout.addWidget(self.start_btn)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        layout.addWidget(self.progress)
        self.state_lbl = QLabel("")
        self.state_lbl.setObjectName("FreqState")
        self.state_lbl.setWordWrap(True)
        self.state_lbl.setMinimumHeight(54)
        self.state_lbl.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        layout.addWidget(self.state_lbl)
        return frame

    def _build_known_box(self):
        frame, layout = self._box("Bildiğin eleman")
        row = QHBoxLayout()
        self.kind_combo = QComboBox()
        for kind, text in KINDS:
            self.kind_combo.addItem(text, kind)
        self.kind_combo.currentIndexChanged.connect(self._kind_changed)
        self.known_combo = value_combo()
        self.known_combo.setFixedWidth(108)
        fill_values(self.known_combo, "R", DEFAULTS["R"])
        self.known_edit = self.known_combo.lineEdit()
        self.known_edit.textChanged.connect(self._update_circuits)
        row.addWidget(self.kind_combo, 1)
        row.addWidget(self.known_combo)
        layout.addLayout(row)
        self.known_lbl = self._muted()
        layout.addWidget(self.known_lbl)
        return frame

    def _build_sweep_box(self):
        frame, layout = self._box("Tarama aralığı")
        row = QHBoxLayout()
        self.start_combo, self.stop_combo = QComboBox(), QComboBox()
        for combo, values, default in ((self.start_combo, STARTS, 5.0), (self.stop_combo, STOPS, 1e5)):
            for hz in values:
                combo.addItem(si(hz, "Hz"), hz)
            combo.setCurrentIndex(values.index(default))
        row.addWidget(self.start_combo, 1)
        row.addWidget(QLabel("–"))
        row.addWidget(self.stop_combo, 1)
        layout.addLayout(row)
        self.density_combo = QComboBox()
        for text, count in DENSITY:
            self.density_combo.addItem(f"{text} ({count} nokta / dekat)", count)
        layout.addWidget(self.density_combo)
        self.reference_btn = QPushButton("Kablo ayarı")
        self.reference_btn.setToolTip("İki kanal arasındaki küçük farkı ölçer ve sonraki taramalardan çıkarır.\n"
                                      "Önce J1-1 ve J2-1'i birlikte VOUT'a bağla.")
        self.reference_btn.clicked.connect(self._reference_clicked)
        layout.addWidget(self.reference_btn)
        self.reference_lbl = self._muted()
        layout.addWidget(self.reference_lbl)
        return frame

    def _build_help_box(self):
        frame, layout = self._box("Bağlantı")
        layout.addWidget(self._muted(HELP))
        return frame

    def _build_result(self):
        frame = QFrame()
        frame.setObjectName("Panel")
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(14)
        self.schematic = SchematicView()
        row.addWidget(self.schematic, 5)
        side = QVBoxLayout()
        side.setSpacing(5)
        self.title_lbl = QLabel("")
        self.title_lbl.setStyleSheet("font-size: 19px; font-weight: 600;")
        self.title_lbl.setWordWrap(True)
        self.values_lbl = QLabel("")
        self.values_lbl.setStyleSheet("font-size: 15px; font-weight: 600; color: #56d364;")
        self.values_lbl.setWordWrap(True)
        self.measured_lbl = QLabel("")
        self.measured_lbl.setWordWrap(True)
        self.note_lbl = self._muted()
        for w in (self.title_lbl, self.values_lbl, self.measured_lbl, self.note_lbl):
            side.addWidget(w)
        side.addStretch()
        buttons = QHBoxLayout()
        self.other_btn = QPushButton("Diğer olasılık")
        self.other_btn.setToolTip("Aynı eğriyi veren başka devreyi göster")
        self.other_btn.clicked.connect(self._next_choice)
        self.save_btn = QPushButton("CSV kaydet")
        self.save_btn.clicked.connect(self._save_clicked)
        buttons.addWidget(self.other_btn)
        buttons.addWidget(self.save_btn)
        buttons.addStretch()
        side.addLayout(buttons)
        row.addLayout(side, 6)
        return frame

    def _say(self, text, state="idle"):
        self.state_lbl.setText(text)
        if self.state_lbl.property("state") != state:
            self.state_lbl.setProperty("state", state)
            self.state_lbl.style().unpolish(self.state_lbl)
            self.state_lbl.style().polish(self.state_lbl)

    def _refresh(self):
        busy = bool(self.mode)
        self.start_btn.setText("Durdur" if busy else "Taramayı başlat")
        self.start_btn.setEnabled(self.linked)
        for w in (self.start_combo, self.stop_combo, self.density_combo):
            w.setEnabled(not busy)
        self.reference_btn.setEnabled(self.linked and not busy)
        self.reference_btn.setText("Kablo ayarını sil" if self.reference else "Kablo ayarı")
        self.reference_lbl.setText(
            "Kablo ayarı var: kanal farkı sonuçlardan çıkarılıyor." if self.reference else
            "İsteğe bağlı: J1-1 ve J2-1'i birlikte VOUT'a bağlayıp bas.")
        self.save_btn.setEnabled(bool(self.points) and not busy)
        if not busy:
            self.progress.setRange(0, 1)
            self.progress.setValue(0)
            if not self.linked:
                if "koptu" not in self.state_lbl.text():
                    self._say("Önce karta bağlan.")
            elif not self.state_lbl.text() or self.state_lbl.text() == "Önce karta bağlan." \
                    or "koptu" in self.state_lbl.text():
                self._say("Hazır. Çıkışı ve frekansı tarama kendisi ayarlar; genliği potla 2–4 Vpp yap.")
        self._update_circuits()

    # ---- Panelden gelen bilgiler ----
    def set_linked(self, linked):
        self.linked = linked
        if not linked and self.mode:
            self._finish("Bağlantı koptu, tarama yarım kaldı.", "error", restore=False)
        self._refresh()

    def set_visible_tab(self, visible):
        if not visible and self.mode:
            self._finish("Sekme değişince tarama durduruldu.", "pending")
        self.visible_tab = visible

    def set_generator(self, hz, output_on, wave):
        if not self.mode and time.monotonic() > self.generator_hold:
            self.generator = (hz, output_on, wave)

    def board_restarted(self):
        if self.mode:
            self._finish("Kart yeniden başladı, tarama yarım kaldı.", "error", restore=False)

    @property
    def running(self):
        return bool(self.mode)

    # ---- Tarama akışı ----
    # Her nokta: FREQ -> cevap -> yerleşme -> SCP -> cevap -> görüntüler.
    # Kart cevapları sırayla yolladığı için OK:SCP'den sonra gelen görüntü yeni ayara aittir.
    def _start_clicked(self):
        if self.mode:
            self._finish("Tarama durduruldu.", "pending")
        elif self.line_test or self._ask_known():
            self.start("sweep")

    def _ask_known(self):
        """Takılan elemanı sorar; vazgeçilirse False."""
        dialog = KnownDialog(self, self.kind_combo.currentData(), self.known_edit.text())
        if dialog.exec_() != QDialog.Accepted:
            return False
        kind, text = dialog.answer()
        self.kind_combo.setCurrentIndex([k for k, _name in KINDS].index(kind))
        self.known_edit.setText(text)
        return True

    def _reference_clicked(self):
        if self.reference:
            self.reference = []
            self._save_reference()
            self._refresh()
        else:
            self.start("reference")

    def start(self, mode):
        if not self.linked or self.mode:
            return
        if self.line_test:
            self._say("Önce Jeneratör sekmesindeki multimetre testini bitir.", "error")
            return
        if mode == "sweep":
            low, high = self.start_combo.currentData(), self.stop_combo.currentData()
            density = self.density_combo.currentData()
            self.points, self.fit, self.choices = [], None, []
            self.span = (low, high)
            self.extra_left = MAX_EXTRA
            self.plot.show_data([], None, low, high)
            self.command.emit(f"BODE:B,{low:g},{high:g}")     # Telefon da aynı grafiği çizer
        else:
            low, high, density = REFERENCE_RANGE
            self.extra_left = 0
        self.mode = mode
        self.measured = []
        self.todo = analiz.sweep_points(low, high, density)
        self.total = len(self.todo)
        self.progress.setRange(0, self.total)
        self.progress.setValue(0)
        self.restore = self.generator
        self._refresh()
        self._say("Bağlantı deneniyor…", "pending")
        self.stage = "wave"
        self._request("WAVE:SIN")

    def _request(self, cmd):
        self.waiting = cmd.split(":", 1)[0]
        self.command.emit(cmd)

    def on_command_done(self, key, ok):
        """Panel, gönderilen komutun cevabı gelince (veya gelmeyince) çağırır."""
        if not self.mode or key != self.waiting:
            return
        self.waiting = ""
        if not ok:
            self._finish("Kart komuta cevap vermedi ya da kabul etmedi. Bağlantıyı kontrol et; "
                         "kartta osiloskoplu STM32 kodu yüklü olmalı.", "error")
        elif self.stage == "wave":
            self.stage = "out"
            self._request("OUT:1")
        elif self.stage == "out":
            self.stage = "check"
            self._tune(CHECK_HZ)
        elif key == "FREQ":
            # Çıkış yeni açıldıysa C1 kuplaj kondansatörünün oturması beklenir
            fresh = self.stage == "check" and not self.restore[1]
            self.settle_timer.start(2000 if fresh else int(1000 * max(0.06, min(0.5, 1 / self.freq))))
        elif key == "SCP":
            self.frame_timer.start(int(2 * 1000 * self.ticks / CLOCK_HZ * 1000) + 2000)

    def _tune(self, freq):
        self.freq = freq
        self.readings = []
        self._request(f"FREQ:{freq:.1f}")

    def _capture(self):
        if not self.mode:
            return
        self.ticks = sweep_ticks(self.freq)
        level = round(ZERO_RAW)
        self._request(f"SCP:1,3,{self.ticks},1,0,{level},{SAMPLES // 2}")

    def on_frame_line(self, line):
        if not self.mode or not self.frame_timer.isActive():
            return
        frame = Frame.parse(line)
        if frame is None or frame.mask != 3 or round(frame.dt * CLOCK_HZ) != self.ticks:
            return
        self.frame_timer.start()
        reading = Reading(frame, exact_hz(self.freq))
        if reading.clipped:
            self._finish("Sinyal osiloskobun sınırını aşıyor. Potu kısıp yeniden dene.", "error")
            return
        self.readings.append(reading)
        settled = len(self.readings) > 1 and reading.agrees(self.readings[-2])
        if settled or len(self.readings) >= MAX_FRAMES:
            self.frame_timer.stop()
            self._point_ready(settled)

    def _frame_missing(self):
        if self.mode:
            self._finish("Osiloskoptan görüntü gelmiyor. USB bağlantısını kontrol et.", "error")

    def _point_ready(self, settled):
        a, b = self.readings[-2:]
        v1, v2 = (a.v1 + b.v1) / 2, (a.v2 + b.v2) / 2
        if v1 < analiz.MIN_CH1_V:
            self._finish(f"CH1'de {si(self.freq, 'Hz')} sinyali yok ya da çok küçük. Potu aç; VOUT → J1-1 ve "
                         "X1-8 → A0 kablolarını kontrol et.", "error")
            return
        if b.rest[1] > 0.35 * v1:
            self._finish("CH1'de temiz bir sinüs görünmüyor. GND bağlantısını ve VOUT'u "
                         "Osiloskop sekmesinden kontrol et.", "error")
            return
        if self.stage == "check":
            self.stage = "sweep"
        else:
            self.measured.append(Point(self.freq, (a.ratio + b.ratio) / 2, v1, v2, settled))
            self.measured.sort(key=lambda p: p.freq)
            if self.mode == "sweep":
                self.points = analiz.apply_reference(self.measured, self.reference)
                self.plot.show_data(self.points, None, *self.span)
                h = next(p.h for p in self.points if p.freq == self.freq)
                self.command.emit(f"BODE:P,{self.freq:.1f},{h.real:.6f},{h.imag:.6f},{v1:.4f},{v2:.4f},{settled:d}")
        self._next_point()

    def _next_point(self):
        if not self.todo and self.extra_left > 0:
            self.todo = analiz.refine_points(self.points, min(12, self.extra_left))
            self.extra_left = self.extra_left - len(self.todo) if self.todo else 0
            self.total += len(self.todo)
            self.progress.setRange(0, self.total)
        if not self.todo:
            self._complete()
            return
        self.progress.setValue(self.total - len(self.todo))
        freq = self.todo.pop(0)
        self._say(f"Ölçülüyor: {si(freq, 'Hz')}  ({self.total - len(self.todo)} / {self.total})", "pending")
        self._tune(freq)

    def _complete(self):
        if self.mode == "reference":
            if all(0.8 < abs(p.h) < 1.25 and abs(p.phase) < 25 for p in self.measured):
                self.reference = [(p.freq, p.h) for p in self.measured]
                self._save_reference()
                self._finish("Kablo ayarı kaydedildi. Şimdi devreyi bağlayıp taramayı başlat.", "ok")
            else:
                self._finish("Kablo ayarı yapılamadı: iki kanal aynı sinyali görmüyor. J1-1 ve J2-1'i "
                             "birlikte VOUT'a bağla.", "error")
            return
        if all(p.weak for p in self.points):
            self._finish("CH2'de sinyal yok. Devrenin çıkışı → J2-1 ve X1-9 → A1 kablolarını "
                         "kontrol et; devre GND'ye kısa devre de olabilir.", "error")
            return
        self.fit = analiz.identify(self.points)
        self.choice = 0
        self.plot.show_data(self.points, self.fit, *self.span)
        self._finish("Tarama bitti." if self.fit else
                     "Ölçülebilen nokta çok az. Potu aç veya tarama aralığını değiştir.",
                     "ok" if self.fit else "error")

    def _finish(self, text, state, restore=True):
        """Taramayı bitirir, jeneratörü eski ayarına döndürür."""
        if self.mode == "sweep":
            kind, value = self._known()
            self.command.emit(f"BODE:S,{kind},{value or 0:.6g}" if state == "ok" else "BODE:X")
        previous, self.mode, self.stage, self.waiting = self.restore, "", "", ""
        self.todo = []
        self.settle_timer.stop()
        self.frame_timer.stop()
        self.command.emit("SCP:0")
        if restore and previous:
            hz, output_on, wave = previous
            self.generator_hold = time.monotonic() + 1.5
            if not output_on:
                self.command.emit("OUT:0")
            self.command.emit(f"FREQ:{hz:.1f}")
            # Kareye dönmek potun kısık olmasını gerektirir; güvenli olan sinüste kalır
            if wave == "TRI":
                self.command.emit("WAVE:TRI")
        self._say(text, state)
        self._refresh()

    # ---- Sonuç ----
    def _kind_changed(self):
        kind = self.kind_combo.currentData()
        fill_values(self.known_combo, kind, DEFAULTS[kind])
        self._update_circuits()

    def _known(self):
        kind = self.kind_combo.currentData()
        return kind, analiz.parse_value(self.known_edit.text(), kind) if kind else None

    def _update_circuits(self):
        kind, value = self._known()
        if not kind:
            self.known_lbl.setText("Yalnızca devrenin türü ve frekansları bulunur.")
        elif value is None:
            self.known_lbl.setText("Değeri 10k, 4k7, 100n veya 2,2m gibi yaz.")
        else:
            self.known_lbl.setText(f"{kind} = {si(value, analiz.UNITS[kind])}. Diğer elemanlar buna göre "
                                   "hesaplanır; sonradan değiştirebilirsin.")
        self.choices = analiz.circuits(self.fit, kind, value) if self.fit else []
        self.choice = min(self.choice, max(0, len(self.choices) - 1))
        self._show_choice()

    def _next_choice(self):
        self.choice = (self.choice + 1) % len(self.choices)
        self._show_choice()

    def _show_choice(self):
        self.other_btn.setVisible(len(self.choices) > 1)
        if not self.choices:
            self.schematic.show_circuit(None)
            self.title_lbl.setText("Devre ölçülüyor…" if self.mode == "sweep" else "Henüz bir devre bulunmadı")
            self.values_lbl.setText("")
            self.measured_lbl.setText("")
            self.note_lbl.setText("" if self.mode else "Tarama bitince devrenin türü, şeması ve "
                                                       "eleman değerleri burada görünür.")
            return
        circuit, fit = self.choices[self.choice], self.fit
        self.other_btn.setText(f"Diğer olasılık ({self.choice + 1}/{len(self.choices)})")
        self.schematic.show_circuit(circuit)
        self.title_lbl.setText(circuit.title if fit.sure else f"Emin değilim; en yakını: {circuit.title}")
        lines = []
        for part in circuit.parts():
            if part.value and not part.known:
                standard = analiz.nearest_standard(part.kind, part.value)
                unit = analiz.UNITS[part.kind]
                lines.append(f"{part.name} ≈ {si(part.value, unit)}   (standart: {si(standard, unit)})")
        self.values_lbl.setText("\n".join(lines))
        self.values_lbl.setVisible(bool(lines))
        rows = [f"{name}: {value}" for name, value in analiz.describe(fit)]
        rows.append(f"Eğriyle ortalama fark: {fit.error_db:.2f} dB".replace(".", ","))
        self.measured_lbl.setText("\n".join(rows))
        self.note_lbl.setText(" ".join(self._notes(circuit)))

    def _notes(self, circuit):
        notes = [circuit.note] if circuit.note else []
        if not circuit.plausible():
            notes.append("Bu değerler gerçekçi değil; diğer olasılık daha uygun.")
        elif len(self.choices) > 1 and self.choices[1 - min(1, self.choice)].plausible():
            notes.append("Bu eğriyi başka bir devre de verebilir.")
        if self.fit.outside():
            notes.append("Köşe frekansı ölçülen aralığın dışında; değerler kabaca doğrudur.")
        if any(p.kind == "C" and p.value and p.value < analiz.SMALL_C for p in circuit.parts()):
            notes.append("Bu kadar küçük kapasitede kartın ve breadboard'un kapasitesi sonucu bozar.")
        return notes

    # ---- Dosyalar ----
    def _load_reference(self):
        try:
            with open(self.settings_path, encoding="utf-8") as f:
                rows = json.load(f)["kablo_ayari"]
            data = [(float(f), complex(float(re), float(im))) for f, re, im in rows]
        except (OSError, ValueError, KeyError, TypeError):
            return []
        good = all(0.5 < abs(h) < 2 for _f, h in data) and all(a[0] < b[0] for a, b in zip(data, data[1:]))
        return data if len(data) > 1 and good and data[0][0] > 0 else []

    def _save_reference(self):
        rows = [[f, round(h.real, 6), round(h.imag, 6)] for f, h in self.reference]
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump({"kablo_ayari": rows}, f)
        except OSError as exc:
            self._say(f"Kablo ayarı dosyaya yazılamadı: {exc}", "error")

    def _save_clicked(self):
        path, _filter = QFileDialog.getSaveFileName(self, "Ölçümü kaydet", "bode.csv", "CSV (*.csv)")
        if path:
            self.save_csv(path)

    def save_csv(self, path):
        lines = ["Frekans (Hz);Kazanç;Kazanç (dB);Faz (derece);CH1 tepe (V);CH2 tepe (V)"]
        for p in self.points:
            values = (f"{p.freq:.1f}", f"{abs(p.h):.5f}", f"{p.db:.2f}", f"{p.phase:.2f}",
                      f"{p.v1:.4f}", f"{p.v2:.4f}")
            lines.append(";".join(values).replace(".", ","))
        try:
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write("\n".join(lines) + "\n")
            self._say("Ölçüm kaydedildi.", "ok")
        except OSError as exc:
            self._say(f"Dosya kaydedilemedi: {exc}", "error")
