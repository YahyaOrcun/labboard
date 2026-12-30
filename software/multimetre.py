"""Sinyal jeneratörü panelinin multimetre sekmesi.

Kart, DMM: satırlarıyla ADS1115 (0x49) ve INA226 (0x40) ölçümlerini gönderir.
Bu dosya onları volt, amper ve ohma çevirir, sıfır ve kalibrasyonu uygular.
"""
import math
import os
import time
from collections import deque

from PyQt5.QtCore import QPointF, QRectF, QSettings, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# ---- Multimetre kartının parçaları ----
R1 = 1_000_000.0          # V jakı -- A1
R2 = 47_000.0             # A1 -- A3 (orta nokta)
R_REF = 10_000.0          # R5: 3V3 -- Ω jakı
R_SHUNT = 0.1             # INA226 modülü, üstünde R100 yazan direnç

V_MAX = 25.0
SHUNT_FULL_V = 0.0819     # INA226 bundan sonrasını ölçemez
R_OPEN = 300_000.0        # Üstü "OL" sayılır
SUPPLY_MIN_V = 2.7
# |A1 - A3| bu kadar küçükse V ucu boştadır. Boştaki uç 0-1.5 mV arasında oynuyor (ölçüldü);
# ikinci sınır, ekranın 0 ile 1.65 V arasında gidip gelmesini önler (1.65 V'un ±47 mV yakını)
OPEN_ENTER_UV, OPEN_STAY_UV = 1500, 2100
STALE_S = 1.5             # Bu süre veri gelmezse değerler silinir
ADS_OK, INA_OK = 1, 2

# tür: (başlık, birim, en büyük sıfır kayması, kalibrasyon için en küçük değer)
KINDS = {
    "V": ("Gerilim (DC)", "V", 1.5, 1.0),
    "I": ("Akım (DC)", "A", 0.02, 0.01),
    "R": ("Direnç", "Ω", 10.0, 500.0),
}
ZERO_HINT = {
    "V": "V ve COM uçlarını birbirine değdir, sonra bas",
    "I": "Akım uçları boştayken bas",
    "R": "Ω ve COM uçlarını birbirine değdir, sonra bas",
}
HINTS = {
    "V": "±25 V'a kadar. Uç boştayken 0 V ve UÇ BOŞTA yazar. 220 V'a bağlama.",
    "I": "Yükle seri bağla, kaynağa paralel bağlama. Sigorta 500 mA.",
    "R": "Direnci devreden çıkararak ölç. Ölçülen devrede enerji olmasın.",
    "C": "Temas varsa ses gelir. Ölçülen devrede enerji olmasın.",
}
# kip: (göstergedeki ad, düğme yazısı, açıklama)
MODES = {
    "V": ("DC gerilim", "V  gerilim", "DC gerilim ölçer"),
    "I": ("DC akım", "A  akım", "DC akım ölçer"),
    "R": ("Direnç", "Ω  direnç", "Direnç ölçer"),
    "C": ("Süreklilik", "Süreklilik", "İki uç arasında temas olup olmadığını sesle bildirir"),
}
RANGES = {"V": (1.0, 10.0, 25.0), "I": (0.01, 0.1, 0.5), "R": (1e3, 1e4, 1e5, 3e5)}
CONTACT_OHM = 30.0        # Süreklilikte bunun altı temas sayılır
TREND_S = 60


def parse_line(line: str):
    """DMM: satırını sözlüğe çevirir; bozuksa None döner."""
    try:
        data = {k: int(v) for k, v in (item.split("=", 1) for item in line[4:].split(","))}
        return {k: data[k] for k in ("D", "M", "O", "R", "S", "B", "OK")}
    except (KeyError, ValueError):
        return None


def convert(data: dict, was_open: bool = False) -> dict:
    """Ham değerlerden kalibrasyonsuz sonuç üretir. None: ölçüm yok, inf: aralık dışı."""
    out = {"V": None, "I": None, "R": None, "BUS": None, "OPEN": False}
    if data["OK"] & ADS_OK:
        diff, middle = data["D"] * 1e-6, data["M"] * 1e-6
        # R2'den geçen akım R1'den de geçer: V = A3 + R2 gerilimi + R1 gerilimi
        out["V"] = middle + diff * (1 + R1 / R2)
        out["OPEN"] = abs(data["D"]) <= (OPEN_STAY_UV if was_open else OPEN_ENTER_UV)
        node, supply = data["O"] * 1e-6, data["R"] * 1e-6
        if supply >= SUPPLY_MIN_V:
            opened = node >= supply * R_OPEN / (R_OPEN + R_REF)
            out["R"] = float("inf") if opened else R_REF * node / (supply - node)
    if data["OK"] & INA_OK:
        shunt = data["S"] * 1e-7
        out["I"] = float("inf") if abs(shunt) >= SHUNT_FULL_V else shunt / R_SHUNT
        out["BUS"] = data["B"] * 1e-6
    return out


def format_value(kind: str, value) -> str:
    if value is None:
        return "—"
    if value == float("inf"):
        return "OL"
    if kind == "V":
        text, unit = (f"{value:.3f}" if abs(value) < 10 else f"{value:.2f}"), "V"
    elif kind == "I":
        ma = value * 1000
        text, unit = (f"{ma:.2f}" if abs(ma) < 100 else f"{ma:.1f}"), "mA"
    elif value < 999.95:
        text, unit = f"{value:.1f}", "Ω"
    else:
        text, unit = (f"{value / 1000:.3f}" if value < 10_000 else f"{value / 1000:.2f}"), "kΩ"
    if float(text) == 0:
        text = text.lstrip("-")
    return f"{text} {unit}"


def split_value(kind: str, value):
    """Göstergede ayrı çizmek için (rakamlar, birim) döner."""
    text = format_value(kind, value)
    if " " in text:
        return tuple(text.split(" ", 1))
    return text, KINDS[kind][1]


# ---- Çizilen parçalar ----
SEGMENTS = {
    "0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd",
    "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g", "O": "abcdef", "L": "def",
}
LCD_ON, LCD_OFF, LCD_DIM = QColor("#7ee7ff"), QColor("#0d2531"), QColor("#7fa6b5")


def range_text(kind: str, limit: float) -> str:
    if kind == "V":
        return f"±{limit:g} V"
    if kind == "I":
        return f"±{limit * 1000:g} mA"
    return f"{limit / 1000:g} kΩ"


class MeterDisplay(QWidget):
    """Yedi parçalı büyük gösterge ve altındaki doluluk çubuğu."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 214)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.digits, self.unit, self.mode, self.tag = "—", "V", "", ""
        self.fill, self.scale, self.alarm = None, "", False

    def show_value(self, digits, unit, mode, tag, fill, scale, alarm):
        state = (digits, unit, mode, tag, fill, scale, alarm)
        self.digits, self.unit, self.mode, self.tag, self.fill, self.scale, self.alarm = state
        self.setAccessibleName(f"{mode} {digits} {unit}")
        self.update()

    @staticmethod
    def _digit(p, x, y, w, h, char, color):
        t = h * 0.105
        half = h / 2
        lit = SEGMENTS.get(char, "")

        def horizontal(top):
            return [(x + t * .7, top), (x + t * 1.2, top - t / 2), (x + w - t * 1.2, top - t / 2),
                    (x + w - t * .7, top), (x + w - t * 1.2, top + t / 2), (x + t * 1.2, top + t / 2)]

        def vertical(left, top):
            low = top + half
            return [(left, top + t * .15), (left + t / 2, top + t * .65), (left + t / 2, low - t * .65),
                    (left, low - t * .15), (left - t / 2, low - t * .65), (left - t / 2, top + t * .65)]

        shapes = {
            "a": horizontal(y), "g": horizontal(y + half), "d": horizontal(y + h),
            "f": vertical(x + t / 2, y), "b": vertical(x + w - t / 2, y),
            "e": vertical(x + t / 2, y + half), "c": vertical(x + w - t / 2, y + half),
        }
        p.setPen(Qt.NoPen)
        for name, points in shapes.items():
            p.setBrush(color if name in lit else LCD_OFF)
            p.drawPolygon(QPolygonF([QPointF(a, b) for a, b in points]))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor("#2b4a5c"), 2))
        p.setBrush(QColor("#07151d"))
        p.drawRoundedRect(area, 10, 10)
        color = QColor("#ff8f8a") if self.alarm else LCD_ON

        font = QFont("Segoe UI")
        font.setPixelSize(16)
        font.setBold(True)
        p.setFont(font)
        p.setPen(LCD_DIM)
        p.drawText(QRectF(22, 12, self.width() - 44, 24), Qt.AlignLeft | Qt.AlignVCenter, self.mode)
        p.setPen(QColor("#f2cc60"))
        p.drawText(QRectF(22, 12, self.width() - 44, 24), Qt.AlignRight | Qt.AlignVCenter, self.tag)

        # Rakamlar sağa yaslı: sayı değişirken basamaklar yerinden oynamaz
        height, width, gap, top = 92, 52, 16, 52
        x = self.width() - 128
        text = self.digits if self.digits != "—" else "----"
        dot = False
        slots = 0
        for char in reversed(text):
            if char == ".":
                dot = True
                continue
            x -= width + gap
            self._digit(p, x, top, width, height, char, color if text != "----" else LCD_DIM)
            if dot:
                p.setBrush(color)
                p.drawEllipse(QPointF(x + width + gap / 2, top + height), 5.5, 5.5)
                dot = False
            slots += 1
        while slots < 6:
            x -= width + gap
            if x < 14:
                break
            self._digit(p, x, top, width, height, " ", color)
            slots += 1
        font.setPixelSize(40)
        p.setFont(font)
        p.setPen(color)
        p.drawText(QRectF(self.width() - 128, top + height - 46, 112, 54),
                   Qt.AlignLeft | Qt.AlignVCenter, self.unit)

        bar = QRectF(22, 178, self.width() - 150, 10)
        p.setPen(Qt.NoPen)
        p.setBrush(LCD_OFF)
        p.drawRoundedRect(bar, 4, 4)
        if self.fill:
            filled = QRectF(bar)
            filled.setWidth(max(4, bar.width() * min(1.0, self.fill)))
            p.setBrush(QColor("#ff8f8a") if self.fill > 1 else color)
            p.drawRoundedRect(filled, 4, 4)
        font.setPixelSize(13)
        p.setFont(font)
        p.setPen(LCD_DIM)
        p.drawText(QRectF(self.width() - 118, 170, 104, 26), Qt.AlignLeft | Qt.AlignVCenter, self.scale)


class TrendGraph(QWidget):
    """Seçili ölçümün son 60 saniyesi."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.points, self.kind, self.now = [], "V", 0.0

    def show_points(self, points, kind, now):
        self.points, self.kind, self.now = points, kind, now
        self.update()

    @staticmethod
    def limits(values, kind):
        """Yuvarlak sayılı eksen sınırları ve adım; düz çizgide gürültüyü büyütmez."""
        low, high = min(values), max(values)
        least = {"V": 0.02, "I": 0.0002, "R": 2.0}[kind]
        span = max(high - low, least, 0.004 * max(abs(low), abs(high)))
        rough = span / 3
        power = 10 ** math.floor(math.log10(rough))
        step = next(m * power for m in (1, 2, 5, 10) if m * power >= rough * 0.999)
        middle = (low + high) / 2
        first = math.floor((middle - span / 2) / step) * step
        last = math.ceil((middle + span / 2) / step) * step
        return first, last, step

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#263140"), 1))
        p.setBrush(QColor("#03080b"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 8, 8)
        plot = QRectF(86, 14, self.width() - 104, self.height() - 42)
        font = QFont("Segoe UI")
        font.setPixelSize(12)
        p.setFont(font)
        for i in range(7):
            x = plot.left() + plot.width() * i / 6
            p.setPen(QPen(QColor("#1d2a33"), 1))
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            p.setPen(QColor("#8b9bb0"))
            label = "şimdi" if i == 6 else f"−{TREND_S * (6 - i) // 6} s"
            p.drawText(QRectF(x - 30, plot.bottom() + 4, 60, 18), Qt.AlignCenter, label)
        values = [v for _t, v in self.points if v is not None]
        if not values:
            p.drawText(plot, Qt.AlignCenter, "Ölçüm gelince grafik burada çizilir")
            return
        low, high, step = self.limits(values, self.kind)
        # Bütün eksende tek birim: büyük değere göre seçilir
        unit, scale = KINDS[self.kind][1], 1.0
        if self.kind == "I":
            unit, scale = "mA", 1000.0
        elif self.kind == "R" and max(abs(low), abs(high)) >= 1000:
            unit, scale = "kΩ", 0.001
        decimals = max(0, -math.floor(math.log10(step * scale) + 1e-9))
        for i in range(int(round((high - low) / step)) + 1):
            value = low + i * step
            y = plot.bottom() - plot.height() * (value - low) / (high - low)
            p.setPen(QPen(QColor("#1d2a33"), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor("#8b9bb0"))
            text = f"{value * scale:.{decimals}f}"
            if float(text) == 0:
                text = text.lstrip("-")
            p.drawText(QRectF(4, y - 9, 76, 18), Qt.AlignRight | Qt.AlignVCenter, f"{text} {unit}")
        p.setPen(QPen(LCD_ON, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        line, previous = QPolygonF(), None
        for at, value in self.points + [(self.now, None)]:
            if value is None or (previous is not None and at - previous > STALE_S):
                if len(line) == 1:
                    p.drawPoint(line[0])
                p.drawPolyline(line)
                line = QPolygonF()
            if value is None:
                previous = None
                continue
            x = plot.right() - plot.width() * (self.now - at) / TREND_S
            line.append(QPointF(x, plot.bottom() - plot.height() * (value - low) / (high - low)))
            previous = at


class JackView(QWidget):
    """Seçili ölçümde probların takılacağı klemensleri gösterir."""

    GROUPS = (("Gerilim", "V", (("V", "red"), ("COM", "black"))),
              ("Akım", "I", (("GİR", "red"), ("ÇIK", "black"))),
              ("Direnç", "R", (("Ω", "red"), ("COM", "black"))))

    def __init__(self):
        super().__init__()
        self.setFixedHeight(104)
        self.kind = "V"

    def show_kind(self, kind):
        self.kind = kind
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = QFont("Segoe UI")
        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        width = self.width() / 3
        for i, (title, kind, jacks) in enumerate(self.GROUPS):
            on = kind == self.kind
            box = QRectF(i * width + 2, 2, width - 4, 98)
            p.setPen(QPen(QColor("#58a6ff" if on else "#263140"), 2 if on else 1))
            p.setBrush(QColor("#14243a" if on else "#121920"))
            p.drawRoundedRect(box, 7, 7)
            p.setPen(QColor("#e6edf3" if on else "#6f7f90"))
            p.drawText(QRectF(box.left(), 7, box.width(), 18), Qt.AlignCenter, title)
            for j, (name, color) in enumerate(jacks):
                center = QPointF(box.left() + box.width() * (.27 + .46 * j), 50)
                ring = {"red": "#e5484d", "black": "#aebccd"}[color] if on else "#3a4654"
                p.setPen(QPen(QColor(ring), 5))
                p.setBrush(QColor("#05080b"))
                p.drawEllipse(center, 11, 11)
                p.setPen(QColor("#e6edf3" if on else "#6f7f90"))
                p.drawText(QRectF(center.x() - 25, 72, 50, 18), Qt.AlignCenter, name)


# ---- Sekme ----
class MultimeterPage(QWidget):
    command = pyqtSignal(str)     # Karta gönderilecek DMM: komutu

    def __init__(self):
        super().__init__()
        self.linked = False
        self.visible_tab = False
        self.running = True
        self.single = False
        self.supported = True
        self.mode = "V"
        self.last_at = 0.0
        self.raw = {}
        self.status = 0
        self.note_until = 0.0
        self.log_file = None
        self.log_name = ""
        self.log_count = 0
        self.log_start = 0.0
        self.ranges = {k: 0 for k in KINDS}       # 0: otomatik
        self.history = {k: deque() for k in KINDS}
        self.stats = {k: None for k in KINDS}     # (en az, en çok, toplam, adet)

        folder = os.path.dirname(os.path.abspath(__file__))
        self.settings = QSettings(os.path.join(folder, "multimetre_ayar.ini"), QSettings.IniFormat)
        self.zero = {k: self._load(f"sifir_{k}", 0.0) for k in KINDS}
        self.gain = {k: self._load(f"carpan_{k}", 1.0) for k in KINDS}

        self.stale_timer = QTimer(self)
        self.stale_timer.setInterval(500)
        self.stale_timer.timeout.connect(self._check_stale)
        self.stale_timer.start()

        self._build_ui()
        self.select_mode("V")

    def _load(self, name: str, default: float) -> float:
        try:
            return float(self.settings.value(name, default))
        except (TypeError, ValueError):
            return default

    @property
    def kind(self) -> str:
        """Süreklilik de direnç kanalını kullanır."""
        return "R" if self.mode == "C" else self.mode

    # ---- Ekran ----
    def _build_ui(self):
        page = QHBoxLayout(self)
        page.setContentsMargins(0, 12, 0, 0)
        page.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(10)
        self.display = MeterDisplay()
        left.addWidget(self.display)

        # Üç ölçüm de her an görünür; seçili olan büyük göstergededir
        row = QHBoxLayout()
        row.setSpacing(10)
        self.small = {}
        for kind, (title, _unit, _zero, _least) in KINDS.items():
            card = QFrame()
            card.setObjectName("Card")
            box = QVBoxLayout(card)
            box.setContentsMargins(14, 8, 14, 8)
            box.setSpacing(0)
            head = QLabel(title)
            head.setObjectName("CardTitle")
            value = QLabel("—")
            value.setObjectName("CardValue")
            box.addWidget(head)
            box.addWidget(value)
            self.small[kind] = value
            row.addWidget(card, 1)
        left.addLayout(row)

        self.graph = TrendGraph()
        left.addWidget(self.graph, 1)
        stats_row = QHBoxLayout()
        self.stats_lbl = QLabel("")
        self.stats_lbl.setObjectName("CardTitle")
        self.reset_btn = QPushButton("Grafiği temizle")
        self.reset_btn.clicked.connect(self.reset_statistics)
        stats_row.addWidget(self.stats_lbl)
        stats_row.addStretch()
        stats_row.addWidget(self.reset_btn)
        left.addLayout(stats_row)
        self.message = QLabel("")
        self.message.setObjectName("StatusStrip")
        self.message.setWordWrap(True)
        left.addWidget(self.message)
        page.addLayout(left, 1)

        side = QVBoxLayout()
        side.setSpacing(10)

        box = self._panel(side, "Ölçüm")
        grid = QGridLayout()
        grid.setSpacing(6)
        self.mode_group = QButtonGroup(self)
        self.mode_buttons = {}
        for i, (mode, (_name, text, tip)) in enumerate(MODES.items()):
            btn = QPushButton(text)
            btn.setObjectName("ChoiceBtn")
            btn.setCheckable(True)
            btn.setMinimumHeight(42)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c, m=mode: self.select_mode(m))
            self.mode_group.addButton(btn)
            self.mode_buttons[mode] = btn
            grid.addWidget(btn, i // 2, i % 2)
        box.addLayout(grid)
        range_row = QHBoxLayout()
        range_lbl = QLabel("Gösterge aralığı")
        range_lbl.setObjectName("RowLabel")
        self.range_combo = QComboBox()
        self.range_combo.activated.connect(self._range_chosen)
        range_row.addWidget(range_lbl)
        range_row.addWidget(self.range_combo, 1)
        box.addLayout(range_row)

        box = self._panel(side, "Probları buraya tak")
        self.jacks = JackView()
        box.addWidget(self.jacks)
        self.hint = QLabel("")
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        self.hint.setMinimumHeight(48)
        self.hint.setAlignment(Qt.AlignTop)
        box.addWidget(self.hint)

        box = self._panel(side, "Çalışma")
        run_row = QHBoxLayout()
        run_row.setSpacing(6)
        self.run_btn = QPushButton("")
        self.run_btn.setObjectName("OutBtn")
        self.run_btn.setMinimumHeight(38)
        self.run_btn.clicked.connect(self.toggle_run)
        self.single_btn = QPushButton("Tek ölçüm")
        self.single_btn.setMinimumHeight(38)
        self.single_btn.clicked.connect(self.run_single)
        run_row.addWidget(self.run_btn, 1)
        run_row.addWidget(self.single_btn, 1)
        box.addLayout(run_row)
        self.log_btn = QPushButton("")
        self.log_btn.setObjectName("ChoiceBtn")
        self.log_btn.setCheckable(True)
        self.log_btn.setToolTip("Üç ölçümü de Excel'de açılan CSV dosyasına yazar")
        self.log_btn.clicked.connect(self._log_clicked)
        box.addWidget(self.log_btn)

        box = self._panel(side, "Ayar")
        cal_row = QHBoxLayout()
        cal_row.setSpacing(6)
        self.zero_btn = QPushButton("Sıfırla")
        self.zero_btn.clicked.connect(lambda _c: self.set_zero(self.kind))
        self.cal_btn = QPushButton("Kalibre et")
        self.cal_btn.setToolTip("Güvendiğin multimetrenin gösterdiği değeri gir")
        self.cal_btn.clicked.connect(lambda _c: self._ask_calibration(self.kind))
        cal_row.addWidget(self.zero_btn, 1)
        cal_row.addWidget(self.cal_btn, 1)
        box.addLayout(cal_row)
        self.default_btn = QPushButton("Bu ölçümün ayarını sil")
        self.default_btn.setObjectName("LinkBtn")
        self.default_btn.clicked.connect(lambda _c: self.clear_calibration(self.kind))
        box.addWidget(self.default_btn)
        side.addStretch()

        holder = QWidget()
        holder.setLayout(side)
        side.setContentsMargins(0, 0, 0, 0)
        holder.setFixedWidth(312)
        page.addWidget(holder)

    @staticmethod
    def _panel(parent, title: str):
        frame = QFrame()
        frame.setObjectName("Panel")
        box = QVBoxLayout(frame)
        box.setContentsMargins(12, 9, 12, 11)
        box.setSpacing(8)
        head = QLabel(title)
        head.setObjectName("CardTitle")
        box.addWidget(head)
        parent.addWidget(frame)
        return box

    # ---- Bağlantı ----
    def set_linked(self, linked: bool):
        self.linked = linked
        self.supported = True
        if not linked:
            self.stop_log()
        self._clear()
        if linked and self.visible_tab:
            self.command.emit("DMM:1")

    def set_visible_tab(self, visible: bool):
        """Sekme görünmüyorken kart ölçüm göndermesin; osiloskop temiz kalsın."""
        if visible == self.visible_tab:
            return
        self.visible_tab = visible
        if not visible:
            self.stop_log()
        self._clear()
        if self.linked:
            self.command.emit("DMM:1" if visible else "DMM:0")

    def board_restarted(self):
        if self.linked and self.visible_tab:
            self.command.emit("DMM:1")

    def command_failed(self):
        self.supported = False
        self._refresh()

    # ---- Kullanıcı seçimleri ----
    def select_mode(self, mode: str):
        self.mode = mode
        self.mode_buttons[mode].setChecked(True)
        self.range_combo.clear()
        self.range_combo.addItem("Otomatik")
        for limit in RANGES[self.kind]:
            self.range_combo.addItem(range_text(self.kind, limit))
        self.range_combo.setCurrentIndex(self.ranges[self.kind])
        self.jacks.show_kind(self.kind)
        self.hint.setText(HINTS[mode])
        self.zero_btn.setToolTip(ZERO_HINT[self.kind])
        self._refresh()

    def _range_chosen(self, index: int):
        self.ranges[self.kind] = index
        self._refresh()

    def toggle_run(self):
        self.running = not self.running
        self.single = False
        self._refresh()

    def run_single(self):
        self.running, self.single = True, True
        self._refresh()

    # ---- Ölçüm ----
    def on_line(self, line: str):
        data = parse_line(line)
        if data is None:
            return
        self.last_at = now = time.monotonic()
        if not self.running:
            return
        self.raw = convert(data, bool(self.raw.get("OPEN")))
        self.status = data["OK"]
        for kind in KINDS:
            value = self.result(kind)
            valid = value is not None and value != float("inf")
            trace = self.history[kind]
            trace.append((now, value if valid else None))
            while trace and now - trace[0][0] > TREND_S:
                trace.popleft()
            if valid:
                low, high, total, count = self.stats[kind] or (value, value, 0.0, 0)
                self.stats[kind] = (min(low, value), max(high, value), total + value, count + 1)
        self._write_log(now)
        if self.mode == "C" and self._contact():
            QApplication.beep()
        if self.single:
            self.running = self.single = False
        self._refresh()

    def _contact(self) -> bool:
        value = self.result("R")
        return value is not None and value < CONTACT_OHM

    def result(self, kind: str):
        raw = self.raw.get(kind)
        if raw is None or raw == float("inf"):
            return raw
        if kind == "V" and self.raw.get("OPEN"):
            return 0.0            # Boştaki uç orta noktayı (1.65 V) gösterir, ölçüm değildir
        value = (raw - self.zero[kind]) * self.gain[kind]
        return max(0.0, value) if kind == "R" else value

    def _clear(self):
        self.raw, self.status, self.last_at = {}, 0, 0.0
        self.running, self.single = True, False
        self.reset_statistics()

    def _check_stale(self):
        """Veri kesilirse eski değer ekranda kalmasın; grafik ve kayıt korunur."""
        if self.raw and self.running and time.monotonic() - self.last_at > STALE_S:
            self.raw, self.status = {}, 0
            self._refresh()

    def reset_statistics(self):
        self.stats = {k: None for k in KINDS}
        for trace in self.history.values():
            trace.clear()
        self._refresh()

    def _reset_kind(self, kind: str):
        """Ayar değişince eski ölçekle alınmış noktalar silinir."""
        self.stats[kind] = None
        self.history[kind].clear()

    # ---- Dosyaya kayıt ----
    def _log_clicked(self):
        if self.log_file:
            self.stop_log()
            self._refresh()
            return
        self.log_btn.setChecked(False)
        name = time.strftime("olcum_%Y%m%d_%H%M%S.csv")
        folder = os.path.join(os.path.expanduser("~"), "Documents")
        path, _filter = QFileDialog.getSaveFileName(
            self, "Ölçümleri kaydet", os.path.join(folder, name), "CSV dosyası (*.csv)")
        if path:
            self.start_log(path)

    def start_log(self, path: str):
        try:
            # Noktalı virgül ve ondalık virgül: Türkçe Excel doğrudan sütunlara ayırır
            self.log_file = open(path, "w", encoding="utf-8-sig", newline="")
            self.log_file.write("Saat;Geçen süre (s);Gerilim (V);Akım (A);Direnç (Ω)\r\n")
            self.log_file.flush()
        except OSError as exc:
            self.log_file = None
            self._note(f"Dosya açılamadı: {exc.strerror}", "danger", 5)
            return
        self.log_name, self.log_count, self.log_start = os.path.basename(path), 0, time.monotonic()
        self._refresh()

    def _write_log(self, now: float):
        if not self.log_file:
            return
        cells = [time.strftime("%H:%M:%S"), f"{now - self.log_start:.2f}"]
        for kind, decimals in (("V", 4), ("I", 6), ("R", 2)):
            value = self.result(kind)
            cells.append("" if value is None else "OL" if value == float("inf")
                         else f"{value:.{decimals}f}")
        try:
            self.log_file.write(";".join(cells).replace(".", ",") + "\r\n")
            self.log_file.flush()
            self.log_count += 1
        except OSError as exc:
            self.stop_log()
            self._note(f"Kayıt durdu: {exc.strerror}", "danger", 5)

    def stop_log(self):
        if not self.log_file:
            return
        try:
            self.log_file.close()
        except OSError:
            pass
        self.log_file = None
        self._note(f"{self.log_name} kaydedildi, {self.log_count} ölçüm.", "ok", 5)

    # ---- Sıfır ve kalibrasyon ----
    def _number(self, kind: str):
        if kind == "V" and self.raw.get("OPEN"):
            return None           # Boştaki uçla sıfırlama ve kalibrasyon yapılmaz
        raw = self.raw.get(kind)
        return None if raw is None or raw == float("inf") else raw

    def set_zero(self, kind: str):
        raw, limit = self._number(kind), KINDS[kind][2]
        if raw is None or abs(raw) > limit:
            self._note(f"{KINDS[kind][0]} sıfırlanmadı: uç boşta ya da ölçülen değer sıfırdan çok uzak. "
                       f"{ZERO_HINT[kind]}.", "danger", 5)
            return
        self.zero[kind] = raw
        self.settings.setValue(f"sifir_{kind}", raw)
        self._reset_kind(kind)
        self._note(f"{KINDS[kind][0]} sıfırlandı.", "ok", 5)
        self._refresh()

    def _ask_calibration(self, kind: str):
        title = KINDS[kind][0]
        unit, scale = {"V": ("V", 1.0), "I": ("mA", 1000.0), "R": ("Ω", 1.0)}[kind]
        if self._number(kind) is None:
            self._note(f"{title}: önce bir değer ölç.", "danger", 5)
            return
        value, ok = QInputDialog.getDouble(
            self, "Kalibre et", f"{title}: diğer multimetre kaç {unit} gösteriyor?",
            self.result(kind) * scale, -1e6, 1e6, 3)
        if ok:
            self.calibrate(kind, value / scale)

    def calibrate(self, kind: str, real: float):
        title, _unit, _limit, smallest = KINDS[kind]
        raw = self._number(kind)
        base = None if raw is None else raw - self.zero[kind]
        if base is None or abs(base) < smallest or abs(real) < smallest:
            self._note(f"{title} kalibre edilmedi: daha büyük bir değerle dene.", "danger", 5)
            return
        gain = real / base
        if not 0.8 <= gain <= 1.25:
            self._note(f"{title} kalibre edilmedi: fark çok büyük. "
                       "Girdiğin değeri ve bağlantıyı kontrol et.", "danger", 5)
            return
        self.gain[kind] = gain
        self.settings.setValue(f"carpan_{kind}", gain)
        self._reset_kind(kind)
        self._note(f"{title} kalibre edildi.", "ok", 5)
        self._refresh()

    def clear_calibration(self, kind: str):
        self.zero[kind], self.gain[kind] = 0.0, 1.0
        self.settings.remove(f"sifir_{kind}")
        self.settings.remove(f"carpan_{kind}")
        self._reset_kind(kind)
        self._note(f"{KINDS[kind][0]}: sıfır ve kalibrasyon ayarı silindi.", "ok", 5)
        self._refresh()

    # ---- Gösterge ----
    @staticmethod
    def _set_state(widget, state: str):
        if widget.property("state") != state:
            widget.setProperty("state", state)
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def _note(self, text: str, state: str, seconds: float = 0.0):
        self.message.setText(text)
        self._set_state(self.message, state)
        self.note_until = time.monotonic() + seconds

    def _full_scale(self, value) -> float:
        limits = RANGES[self.kind]
        chosen = self.ranges[self.kind]
        if chosen:
            return limits[chosen - 1]
        if value is None or value == float("inf"):
            return limits[-1]
        return next((x for x in limits if abs(value) <= x), limits[-1])

    def _refresh(self):
        kind, value = self.kind, self.result(self.kind)
        for name, label in self.small.items():
            label.setText(format_value(name, self.result(name)))

        full = self._full_scale(value)
        over = value is not None and (value == float("inf") or abs(value) > full * 1.0001)
        fill = None if value is None else 2.0 if value == float("inf") else abs(value) / full
        tag = "" if self.running else "DURDU"
        if self.mode == "C" and value is not None:
            tag = "TEMAS VAR" if self._contact() else "TEMAS YOK"
        elif over:
            tag = "ARALIK DIŞI"
        elif self.mode == "V" and self.running and self.raw.get("OPEN"):
            tag = "UÇ BOŞTA"
        # Boştaki ohm ucu hata değildir; gerilim ve akımda taşma kırmızı görünür
        self.display.show_value(*split_value(kind, value), MODES[self.mode][0], tag, fill,
                                range_text(kind, full), over and kind != "R")
        self.graph.show_points(list(self.history[kind]), kind,
                               self.last_at if not self.running or self.raw else time.monotonic())
        stats = self.stats[kind]
        if stats:
            low, high, total, count = stats
            self.stats_lbl.setText(
                f"En az {format_value(kind, low)}   ·   Ortalama {format_value(kind, total / count)}"
                f"   ·   En çok {format_value(kind, high)}   ·   {count} ölçüm")
        else:
            self.stats_lbl.setText("En az —   ·   Ortalama —   ·   En çok —")

        bus, current = self.raw.get("BUS"), self.result("I")
        if self.mode == "I" and bus and bus > 0.1 and current not in (None, float("inf")):
            self.hint.setText(f"Hat {bus:.2f} V, güç {abs(bus * current):.3f} W. {HINTS['I']}")
        elif self.mode == "I":
            self.hint.setText(HINTS["I"])

        self.run_btn.setText("Durdur" if self.running else "Çalıştır")
        self._set_state(self.run_btn, "on" if self.running and self.linked else "off")
        self.log_btn.setChecked(bool(self.log_file))
        self.log_btn.setText(f"Kaydı bitir ({self.log_count})" if self.log_file else "Dosyaya kaydet")
        for btn in (self.run_btn, self.single_btn):
            btn.setEnabled(self.linked and self.supported)
        self.log_btn.setEnabled(bool(self.raw) or bool(self.log_file))
        for btn in (self.zero_btn, self.cal_btn):
            btn.setEnabled(bool(self.raw))
        text, state = self._message()
        if state != "danger" and time.monotonic() < self.note_until:
            return                # Son bildirim görünsün; uyarılar beklemez
        self._note(text, state)

    def _message(self):
        if not self.linked:
            return "Ölçüm için önce karta bağlan.", "idle"
        if not self.supported:
            return "Multimetre için önce yeni STM32 kodunu karta yükle.", "danger"
        if not self.raw:
            return "Multimetre kartından ölçüm bekleniyor…", "idle"
        missing = []
        if not self.status & ADS_OK:
            missing.append("ADS1115 (0x49) bulunamadı: gerilim ve direnç ölçülemiyor.")
        if not self.status & INA_OK:
            missing.append("INA226 (0x40) bulunamadı: akım ölçülemiyor.")
        if missing:
            return " ".join(missing) + " 3V3, GND, D14, D15 ve ADDR kablolarını kontrol et.", "danger"
        volts = self.result("V")
        if volts is not None and abs(volts) > V_MAX:
            return "Gerilim ±25 V sınırını aştı, ucu hemen çek.", "danger"
        if self.result("I") == float("inf"):
            return "Akım ölçüm sınırını (yaklaşık 0.8 A) aştı.", "danger"
        if not self.running:
            return "Ölçüm durdu, son değer gösteriliyor.", "info"
        if self.log_file:
            return f"Kaydediliyor: {self.log_name}", "ok"
        return "Ölçülüyor.", "ok"
