import math
import sys
import threading
import time

import serial
import serial.tools.list_ports
from PyQt5.QtCore import QPointF, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from dedektif import DetectivePage
from multimetre import MultimeterPage
from osiloskop import (
    ADC_MAX,
    CLOCK_HZ,
    LSB_V,
    MAX_ZERO_ERROR_V,
    MIN_TICKS,
    SAMPLES,
    Frame,
    ScopePage,
    measure,
)

MIN_FREQ_HZ = 0.1
MAX_FREQ_HZ = 12_500_000.0
TL074_WARN_HZ = 200_000.0
ADS_LIMIT_MV = 3200
LOG_MIN = math.log10(MIN_FREQ_HZ)
LOG_MAX = math.log10(MAX_FREQ_HZ)
SLIDER_STEPS = 1000

CMD_TIMEOUT_MS = 500      # Karttan cevap bekleme süresi
CMD_MAX_TRIES = 3         # Cevap gelmezse toplam deneme sayısı
NO_SIGNAL_MV = 20         # Bunun altındaki ADS1115 gerilimi "sinyal yok" sayılır
NO_SIGNAL_STATS = 8       # Kaç ölçüm üst üste sinyalsiz gelirse uyarılacağı
STAT_STALE_S = 1.5        # Bu süre boyunca ölçüm gelmezse ekran değerleri silinir

# Vpp osiloskobun CH1 girişinden (VOUT) ölçülür; tepe dedektörü hızlı sinyale yetişemez
SCOPE_MAX_HZ = 500_000.0  # Bunun üstünde periyot başına 4'ten az örnek kalır
SCOPE_MAX_TICKS = 720_000  # Karttaki en yavaş örnekleme aralığı (10 ms)
SCOPE_CAPTURE = 1000      # Kart tetik aramak için panele yolladığının iki katını yakalar
SCOPE_ZERO_V = 0.08       # Bundan küçük Vpp "sinyal yok" sayılır
SCOPE_FREQ_TOL = 0.03     # CH1'deki frekans ayarlanandan en çok bu kadar sapabilir
DETECTOR_MAX_HZ = 5_000.0  # Bunun üstünde tepe dedektörünün değeri gösterilmez

UNITS = [("Hz", 1.0), ("kHz", 1_000.0), ("MHz", 1_000_000.0)]
UNIT_MULT = dict(UNITS)
WAVES = [("SIN", "Sinüs"), ("TRI", "Üçgen"), ("SQR", "Kare")]
# Tepe değerinden etkin (RMS) değere geçiş katsayıları
RMS_FACTOR = {"SIN": 1 / math.sqrt(2), "TRI": 1 / math.sqrt(3), "SQR": 1.0}
PRESETS = [
    ("100 Hz", 100.0),
    ("500 Hz", 500.0),
    ("1 kHz", 1_000.0),
    ("5 kHz", 5_000.0),
    ("10 kHz", 10_000.0),
    ("50 kHz", 50_000.0),
    ("100 kHz", 100_000.0),
    ("1 MHz", 1_000_000.0),
]
ERROR_TEXTS = {
    "ERR:FREQ_RANGE": "Kart bu frekansı kabul etmedi (0.1 Hz – 12.5 MHz).",
    "ERR:WAVE_TYPE": "Kart bu dalga tipini tanımadı.",
    "ERR:OUT_VAL": "Çıkış komutu geçersiz.",
    "ERR:MANUAL_POT": "Genlik şu an yalnızca potansiyometreden ayarlanıyor.",
    "ERR:ONLY_GEN": "Bu mod henüz desteklenmiyor.",
    "ERR:SCP_ARG": "Kart osiloskop ayarını kabul etmedi.",
    "ERR:UNKNOWN_CMD": "Kart komutu tanımadı.",
}


def trim_number(value: float, decimals: int) -> str:
    text = f"{value:.{decimals}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def best_unit(hz: float) -> str:
    if hz >= 1_000_000.0:
        return "MHz"
    if hz >= 1_000.0:
        return "kHz"
    return "Hz"


def freq_number(hz: float, unit: str) -> str:
    """Frekansı seçili birimde, 0.1 Hz çözünürlüğü kaybetmeden yazar."""
    decimals = {"Hz": 1, "kHz": 4, "MHz": 7}[unit]
    return trim_number(hz / UNIT_MULT[unit], decimals)


def format_freq(hz: float) -> str:
    unit = best_unit(hz)
    return f"{freq_number(hz, unit)} {unit}"


def parse_number(text: str):
    """Nokta ve virgülü ondalık ayırıcı kabul eder; geçersizse None döner."""
    text = text.strip().replace(",", ".")
    if text.count(".") > 1 or not text.replace(".", "").isdecimal():
        return None
    return float(text)


def wave_icon(code: str) -> QIcon:
    icon = QIcon()
    for color, mode, state in (
        ("#aebccd", QIcon.Normal, QIcon.Off),
        ("#ffffff", QIcon.Normal, QIcon.On),
        ("#596778", QIcon.Disabled, QIcon.Off),
        ("#8b9bb0", QIcon.Disabled, QIcon.On),
    ):
        pix = QPixmap(72, 40)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(color), 4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if code == "SIN":
            pts = [(4 + i, 20 - 14 * math.sin(i / 64 * 4 * math.pi)) for i in range(65)]
        elif code == "TRI":
            pts = [(4, 20), (12, 6), (28, 34), (44, 6), (60, 34), (68, 20)]
        else:
            pts = [(4, 34), (4, 6), (20, 6), (20, 34), (36, 34), (36, 6),
                   (52, 6), (52, 34), (68, 34), (68, 6)]
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in pts]))
        p.end()
        icon.addPixmap(pix, mode, state)
    return icon


class SerialWorker(QThread):
    line_received = pyqtSignal(str)
    error_occurred = pyqtSignal(str)
    disconnected = pyqtSignal()

    def __init__(self, port: str, baudrate: int = 115200):
        super().__init__()
        self.port = port
        self.baudrate = baudrate
        self._ser = None
        self._running = True
        self._lock = threading.Lock()

    def run(self):
        try:
            self._ser = serial.Serial(
                self.port, self.baudrate, timeout=0.1, write_timeout=0.5
            )
            self._ser.reset_input_buffer()
        except Exception as exc:
            self.error_occurred.emit(f"Port açılamadı: {exc}")
            self.disconnected.emit()
            return

        self.send_line("PING")

        buffer = b""
        try:
            while self._running:
                buffer += self._ser.readline()
                if not buffer.endswith(b"\n"):
                    # Zaman aşımında yarım kalan satırı sonraki okumayla birleştir
                    buffer = buffer[-8192:]
                    continue
                line = buffer.decode("ascii", errors="ignore").strip()
                buffer = b""
                if line:
                    self.line_received.emit(line)
        except Exception as exc:
            if self._running:
                self.error_occurred.emit(f"Bağlantı koptu: {exc}")
        finally:
            with self._lock:
                try:
                    self._ser.close()
                except Exception:
                    pass
                self._ser = None
            self.disconnected.emit()

    def send_line(self, text: str):
        error = None
        with self._lock:
            if self._ser and self._ser.is_open:
                try:
                    self._ser.write((text.strip() + "\n").encode("ascii", errors="ignore"))
                except Exception as exc:
                    error = f"Gönderim hatası: {exc}"
        if error:
            self.error_occurred.emit(error)

    def stop(self):
        self._running = False
        self.wait(1000)


class OutputMonitor:
    """Jeneratör sekmesi açıkken VOUT'u osiloskobun CH1 girişinden ölçer.

    Yalnızca CH1'de ayarlanan frekans (ya da 0 V çevresinde boş çizgi) görülürse
    sonuç verir; böylece CH1 başka bir yere takılıyken yanlış değer gösterilmez.
    """

    def __init__(self):
        self.active = False
        self.unsupported = False     # Karttaki kod osiloskobu tanımıyor
        self.hz = 0.0
        self.wave = ""
        self.out_on = False
        self.ticks = 0
        self.vpp = None              # Son geçerli ölçüm (V)
        self.valid_until = 0.0
        self.deadline = 0.0          # Bu ana kadar ölçüm gelmezse yedek yola geçilir
        self.bad = 0                 # Üst üste kaç görüntü jeneratöre uymadı
        self.problem = ""

    @staticmethod
    def pick_ticks(hz: float) -> int:
        """Örnekleme aralığı (1/72 MHz); çıkış ölçülemeyecek frekanstaysa 0."""
        if hz > SCOPE_MAX_HZ:
            return 0
        periods = 4.2 if hz >= 20 else 2.2
        ticks = round(periods / hz / SAMPLES * CLOCK_HZ)
        if ticks > SCOPE_MAX_TICKS:
            return 0
        if ticks > MIN_TICKS * 2:
            return ticks

        # Hızlı sinyalde örnekler hep aynı noktalara düşerse tepe kaçar; en iyi dağılan aralığı seç
        def widest_gap(t):
            phases = sorted((i * hz * t / CLOCK_HZ) % 1.0 for i in range(SAMPLES))
            return max(b - a for a, b in zip(phases, phases[1:] + [phases[0] + 1.0]))

        return min(range(MIN_TICKS, MIN_TICKS + 13), key=lambda t: round(widest_gap(t), 3))

    def _timeout(self) -> float:
        return 2 * SCOPE_CAPTURE * self.ticks / CLOCK_HZ + 2.0

    def command(self, zero_raw: float) -> str:
        level = max(0, min(ADC_MAX, round(zero_raw)))
        return f"SCP:1,1,{self.ticks},1,0,{level},{SAMPLES // 2}" if self.ticks else "SCP:0"

    def restart(self):
        self.vpp, self.valid_until, self.bad = None, 0.0, 0
        self.problem = ""
        self.deadline = time.monotonic() + self._timeout()

    def set_generator(self, hz: float, wave: str, out_on: bool) -> bool:
        """Jeneratörün son durumunu alır; karta yeni SCP komutu gerekiyorsa True döner."""
        if (hz, wave, out_on) == (self.hz, self.wave, self.out_on):
            return False
        same_shape = (wave, out_on) == (self.wave, self.out_on)
        old_vpp, old_ticks = self.vpp, self.ticks
        self.hz, self.wave, self.out_on = hz, wave, out_on
        self.ticks = self.pick_ticks(hz)
        self.restart()
        if same_shape and self.ticks and old_vpp is not None:
            # Yalnızca frekans değişti: yeni görüntü gelene kadar ekran boşalıp yanıp sönmesin
            self.vpp, self.valid_until = old_vpp, time.monotonic() + 1.0
        return self.ticks != old_ticks

    def on_frame_line(self, line: str, zero_raw: float) -> bool:
        """SCOPE: satırını işler; ekran değişecekse True döner."""
        frame = Frame.parse(line)
        if frame is None or 1 not in frame.raw or round(frame.dt * CLOCK_HZ) != self.ticks:
            return False
        raw = frame.raw[1]
        result = measure([(v - zero_raw) * LSB_V for v in raw], frame.dt)
        if min(raw) <= 1 or max(raw) >= ADC_MAX - 1:
            problem = "CH1 girişi ölçüm sınırını aşıyor"
        elif result["vpp"] < SCOPE_ZERO_V and abs(result["mean"]) < MAX_ZERO_ERROR_V:
            problem = ""
        elif (self.out_on and result["freq"]
              and abs(result["freq"] / self.hz - 1) < SCOPE_FREQ_TOL):
            problem = ""
        else:
            problem = "CH1, VOUT'u görmüyor"
        if problem:
            self.bad += 1
            self.problem = problem
            if self.bad >= 3:
                self.vpp = None
            return True
        self.bad, self.problem = 0, ""
        self.vpp = result["vpp"]
        self.valid_until = time.monotonic() + self._timeout()
        self.deadline = self.valid_until
        return True

    def reading(self):
        """(durum, Vpp): 'ok', 'wait' (ölçüm bekleniyor) ya da 'none' (CH1 kullanılamıyor)."""
        now = time.monotonic()
        if self.active and self.vpp is not None and now < self.valid_until:
            return "ok", self.vpp
        if (self.active and self.ticks and not self.unsupported
                and self.bad < 3 and now < self.deadline):
            return "wait", None
        return "none", None


class FreqEdit(QLineEdit):
    """Yukarı/aşağı ok tuşlarıyla da değiştirilebilen frekans kutusu."""

    step_requested = pyqtSignal(int)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Up, Qt.Key_Down):
            self.step_requested.emit(1 if event.key() == Qt.Key_Up else -1)
            return
        super().keyPressEvent(event)


class FreqSlider(QSlider):
    """Fare tekerleğiyle yanlışlıkla frekans değiştirmeyi engeller."""

    def wheelEvent(self, event):
        event.ignore()


class MetricCard(QFrame):
    def __init__(self, title: str, sub: str = "", main: bool = False):
        super().__init__()
        self.setObjectName("MainCard" if main else "Card")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(18, 14, 18, 14)
        self.box.setSpacing(4)

        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("CardTitle")
        self.value_lbl = QLabel("—")
        self.value_lbl.setObjectName("MainValue" if main else "CardValue")
        self.sub_lbl = QLabel(sub)
        self.sub_lbl.setObjectName("CardSub")

        self.box.addWidget(self.title_lbl)
        self.box.addWidget(self.value_lbl)
        self.box.addStretch()
        self.box.addWidget(self.sub_lbl)

    def set_value(self, value: str):
        self.value_lbl.setText(value)


class SigGenWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("STM32F303RE Sinyal Jeneratörü")
        self.resize(1120, 860)
        self.setMinimumWidth(960)

        self.worker = None
        self.link = "off"            # off / connecting / on
        self.link_error = ""
        self.connect_time = 0.0

        # Kartın bildirdiği gerçek durum
        self.last_stat = 0.0
        self.applied_hz = 1000.0
        self.current_wave = "SIN"
        self.out_enabled = False
        self.warn = 0
        self.no_signal_count = 0
        self.scope_stop_sent = 0.0
        self.meter_stop_sent = 0.0
        self.monitor = OutputMonitor()
        self.vads_mv = 0
        self.detector_vpp_mv = 0

        # Ekrandaki frekans ayarı
        self.target_hz = 1000.0      # Kutuda ve kaydırıcıda gösterilen son geçerli değer
        self.unit = "kHz"
        self.freq_dirty = False      # Yazıldı ama henüz uygulanmadı
        self.freq_note = ""          # Son frekans komutunun hatası
        self._updating_slider = False

        self.queue = {}              # Bekleyen komutlar: tür -> komut (son değer geçerli)
        self.inflight = None         # Cevabı beklenen (tür, komut)
        self.tries = 0

        self.reply_timer = QTimer(self)
        self.reply_timer.setSingleShot(True)
        self.reply_timer.setInterval(CMD_TIMEOUT_MS)
        self.reply_timer.timeout.connect(self._on_reply_timeout)

        # Kaydırıcı sürüklenirken en çok 100 ms'de bir komut gönder
        self.slider_timer = QTimer(self)
        self.slider_timer.setSingleShot(True)
        self.slider_timer.setInterval(100)
        self.slider_timer.timeout.connect(self._send_target_freq)

        self.watch_timer = QTimer(self)
        self.watch_timer.setInterval(500)
        self.watch_timer.timeout.connect(self._check_link)
        self.watch_timer.start()

        self._build_ui()
        self._apply_style()
        self._refresh_ports()
        self._set_link("off")

    # ---- Ekran Kurulumu ----
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(22, 18, 22, 18)
        main.setSpacing(14)

        main.addLayout(self._build_connection_bar())

        self.status_strip = QLabel("")
        self.status_strip.setObjectName("StatusStrip")
        main.addWidget(self.status_strip)

        self.generator_page = generator = QWidget()
        page = QVBoxLayout(generator)
        page.setContentsMargins(0, 12, 0, 0)
        page.setSpacing(14)
        page.addLayout(self._build_voltage_cards())
        page.addWidget(self._build_signal_panel())
        page.addWidget(self._build_log_panel())
        page.addStretch()

        self.scope = ScopePage(self._build_generator_strip())
        self.scope.command.connect(self._send)
        self.meter = MultimeterPage()
        self.meter.command.connect(self._send)
        self.detective = DetectivePage()
        self.detective.command.connect(self._send)

        self.tabs = QTabWidget()
        self.tabs.addTab(generator, "Jeneratör")
        self.tabs.addTab(self.scope, "Osiloskop")
        self.tabs.addTab(self.meter, "Multimetre")
        self.tabs.addTab(self.detective, "Dedektif")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        main.addWidget(self.tabs, 1)

    def _on_tab_changed(self, _index: int):
        page = self.tabs.currentWidget()
        self._stop_monitor()
        # Önce kapanan sekme dursun, sonra açılan başlasın
        for tab in sorted((self.scope, self.meter, self.detective), key=lambda t: t is page):
            tab.set_visible_tab(tab is page)
        self._start_monitor()

    # ---- VOUT'un CH1'den Ölçülmesi ----
    def _start_monitor(self):
        if self.link != "on" or self.tabs.currentWidget() is not self.generator_page:
            return
        self.monitor.active = True
        self.monitor.set_generator(self.applied_hz, self.current_wave, self.out_enabled)
        self.monitor.restart()
        self._send_monitor()

    def _stop_monitor(self):
        if self.monitor.active:
            self.monitor.active = False
            self._send("SCP:0")

    def _send_monitor(self):
        if not self.monitor.unsupported:
            self._send(self.monitor.command(self.scope.zero[1]))

    def _build_connection_bar(self):
        bar = QHBoxLayout()
        bar.setSpacing(10)

        title = QLabel("Sinyal Jeneratörü")
        title.setObjectName("AppTitle")

        self.conn_status = QLabel("")
        self.conn_status.setObjectName("StatusBadge")

        self.port_combo = QComboBox()
        self.port_combo.setFixedWidth(340)
        self.refresh_btn = QPushButton("Yenile")
        self.refresh_btn.clicked.connect(self._refresh_ports)
        self.connect_btn = QPushButton("Bağlan")
        self.connect_btn.setObjectName("PrimaryBtn")
        self.connect_btn.setMinimumWidth(130)
        self.connect_btn.clicked.connect(self._toggle_connection)

        bar.addWidget(title)
        bar.addWidget(self.conn_status)
        bar.addStretch()
        bar.addWidget(self.port_combo)
        bar.addWidget(self.refresh_btn)
        bar.addWidget(self.connect_btn)
        return bar

    def _build_voltage_cards(self):
        row = QHBoxLayout()
        row.setSpacing(12)
        self.card_vpp = MetricCard("Çıkış gerilimi (Vpp)", "Tepeden tepeye", main=True)
        self.card_vpp.sub_lbl.setWordWrap(True)
        self.card_vpeak = MetricCard("Tepe (Vpeak)", "Vpp / 2")
        self.card_vrms = MetricCard("Etkin (Vrms)", "Dalga tipine göre hesaplanır")
        self.card_vads = MetricCard("ADS1115 girişi (A0)", "Üst sınır 3.20 V")

        self.ads_bar = QProgressBar()
        self.ads_bar.setRange(0, ADS_LIMIT_MV)
        self.ads_bar.setTextVisible(False)
        self.ads_bar.setFixedHeight(6)
        self.card_vads.box.insertWidget(2, self.ads_bar)

        row.addWidget(self.card_vpp, 5)
        row.addWidget(self.card_vpeak, 3)
        row.addWidget(self.card_vrms, 3)
        row.addWidget(self.card_vads, 3)
        return row

    def _build_signal_panel(self):
        panel = QFrame()
        panel.setObjectName("Panel")
        box = QVBoxLayout(panel)
        box.setContentsMargins(18, 16, 18, 16)
        box.setSpacing(14)

        # Dalga tipi + çıkış
        row_top = QHBoxLayout()
        row_top.setSpacing(8)
        row_top.addWidget(self._row_label("Dalga tipi"))
        self.wave_group = QButtonGroup(self)
        self.wave_buttons = {}
        for code, label in WAVES:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("ChoiceBtn")
            btn.setCheckable(True)
            btn.setIcon(wave_icon(code))
            btn.setIconSize(QSize(36, 20))
            btn.setMinimumSize(118, 44)
            btn.clicked.connect(lambda _checked, c=code: self._select_wave(c))
            self.wave_group.addButton(btn)
            self.wave_buttons[code] = btn
            row_top.addWidget(btn)
        self.wave_buttons["SIN"].setChecked(True)
        row_top.addStretch()
        self.out_btn = QPushButton("")
        self.out_btn.setObjectName("OutBtn")
        self.out_btn.setMinimumSize(230, 44)
        self.out_btn.clicked.connect(self._toggle_output)
        row_top.addWidget(self.out_btn)
        box.addLayout(row_top)

        # Frekans kutusu + birim + uygula
        row_freq = QHBoxLayout()
        row_freq.setSpacing(8)
        row_freq.addWidget(self._row_label("Frekans"))

        self.minus_btn = QPushButton("−")
        self.plus_btn = QPushButton("+")
        for btn, direction in ((self.minus_btn, -1), (self.plus_btn, 1)):
            btn.setObjectName("StepBtn")
            btn.setFixedSize(44, 44)
            btn.setAutoRepeat(True)
            btn.setAutoRepeatInterval(120)
            btn.clicked.connect(lambda _checked, d=direction: self._step_freq(d))

        self.freq_edit = FreqEdit()
        self.freq_edit.setObjectName("FreqEdit")
        self.freq_edit.setFixedSize(190, 44)
        self.freq_edit.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.freq_edit.textEdited.connect(self._on_freq_typed)
        self.freq_edit.returnPressed.connect(self._apply_typed_freq)
        self.freq_edit.step_requested.connect(self._step_freq)

        row_freq.addWidget(self.minus_btn)
        row_freq.addWidget(self.freq_edit)
        row_freq.addWidget(self.plus_btn)
        row_freq.addSpacing(8)

        self.unit_group = QButtonGroup(self)
        self.unit_buttons = {}
        for unit, _mult in UNITS:
            btn = QPushButton(unit)
            btn.setObjectName("ChoiceBtn")
            btn.setCheckable(True)
            btn.setMinimumSize(60, 44)
            btn.clicked.connect(lambda _checked, u=unit: self._select_unit(u))
            self.unit_group.addButton(btn)
            self.unit_buttons[unit] = btn
            row_freq.addWidget(btn)

        row_freq.addStretch()
        self.apply_btn = QPushButton("Uygula")
        self.apply_btn.setObjectName("PrimaryBtn")
        self.apply_btn.setMinimumSize(230, 44)
        self.apply_btn.clicked.connect(self._apply_typed_freq)
        row_freq.addWidget(self.apply_btn)
        box.addLayout(row_freq)

        row_state = QHBoxLayout()
        row_state.setSpacing(8)
        row_state.addWidget(self._row_label(""))
        self.freq_state = QLabel("")
        self.freq_state.setObjectName("FreqState")
        row_state.addWidget(self.freq_state)
        row_state.addStretch()
        box.addLayout(row_state)

        # Hazır frekanslar
        row_preset = QHBoxLayout()
        row_preset.setSpacing(8)
        row_preset.addWidget(self._row_label("Hazır değerler"))
        self.preset_buttons = []
        for label, hz in PRESETS:
            btn = QPushButton(label)
            btn.setMinimumHeight(34)
            btn.clicked.connect(lambda _checked, f=hz: self._apply_freq(f))
            self.preset_buttons.append(btn)
            row_preset.addWidget(btn, 1)
        box.addLayout(row_preset)

        # Logaritmik kaydırıcı
        row_slider = QHBoxLayout()
        row_slider.setSpacing(8)
        self.freq_slider = FreqSlider(Qt.Horizontal)
        self.freq_slider.setRange(0, SLIDER_STEPS)
        self.freq_slider.valueChanged.connect(self._on_slider_changed)
        row_slider.addWidget(self._row_label("Hızlı tarama"))
        row_slider.addWidget(self._muted_label("0.1 Hz"))
        row_slider.addWidget(self.freq_slider, 1)
        row_slider.addWidget(self._muted_label("12.5 MHz"))
        box.addLayout(row_slider)

        box.addWidget(self._muted_label(
            "Çıkış gerilimini 10 kΩ potansiyometreden ayarla; sonucu yukarıda canlı gör."
        ))
        return panel

    def _build_generator_strip(self):
        """Osiloskop sekmesinde sekme değiştirmeden jeneratörü kullanmak için."""
        strip = QFrame()
        strip.setObjectName("Panel")
        row = QHBoxLayout(strip)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(6)
        self.strip_group = QButtonGroup(self)
        self.strip_waves = {}
        for code, label in WAVES:
            btn = QPushButton()
            btn.setObjectName("ChoiceBtn")
            btn.setCheckable(True)
            btn.setIcon(wave_icon(code))
            btn.setIconSize(QSize(30, 17))
            btn.setFixedSize(52, 32)
            btn.setToolTip(label)
            btn.setAccessibleName(label)
            btn.clicked.connect(lambda _checked, c=code: self._select_wave(c))
            self.strip_group.addButton(btn)
            self.strip_waves[code] = btn
            row.addWidget(btn)
        self.strip_waves["SIN"].setChecked(True)
        row.addSpacing(8)
        self.strip_steps = []
        for text, direction in (("−", -1), ("+", 1)):
            btn = QPushButton(text)
            btn.setObjectName("StepBtn")
            btn.setFixedSize(34, 32)
            btn.setAutoRepeat(True)
            btn.setAutoRepeatInterval(120)
            btn.clicked.connect(lambda _checked, d=direction: self._step_freq(d))
            self.strip_steps.append(btn)
        self.strip_freq = QLabel("—")
        self.strip_freq.setAlignment(Qt.AlignCenter)
        self.strip_freq.setMinimumWidth(110)
        self.strip_freq.setStyleSheet("font-size: 17px; font-weight: 600;")
        row.addWidget(self.strip_steps[0])
        row.addWidget(self.strip_freq)
        row.addWidget(self.strip_steps[1])
        row.addStretch()
        self.strip_out = QPushButton("Çıkış")
        self.strip_out.setObjectName("OutBtn")
        self.strip_out.setMinimumSize(170, 32)
        self.strip_out.clicked.connect(self._toggle_output)
        row.addWidget(self.strip_out)
        return strip

    def _check_wave(self, code: str):
        self.wave_buttons[code].setChecked(True)
        self.strip_waves[code].setChecked(True)

    def _build_log_panel(self):
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)

        self.log_toggle = QPushButton("Seri günlüğü göster")
        self.log_toggle.setObjectName("LinkBtn")
        self.log_toggle.setCheckable(True)
        self.log_toggle.toggled.connect(self._toggle_log)
        box.addWidget(self.log_toggle, 0, Qt.AlignLeft)

        self.log_panel = QFrame()
        self.log_panel.setObjectName("Panel")
        inner = QVBoxLayout(self.log_panel)
        inner.setContentsMargins(14, 12, 14, 12)
        inner.setSpacing(8)
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumBlockCount(300)
        self.log_box.setFixedHeight(120)
        inner.addWidget(self.log_box)

        test_row = QHBoxLayout()
        self.diag_btn = QPushButton("Bağlantı testi")
        self.diag_btn.clicked.connect(lambda: self._send("DIAG"))
        self.line_test_btn = QPushButton("Multimetre testi başlat")
        self.line_test_btn.setCheckable(True)
        self.line_test_btn.clicked.connect(
            lambda checked: self._send(f"TEST:{1 if checked else 0}")
        )
        test_row.addWidget(self.diag_btn)
        test_row.addWidget(self.line_test_btn)
        test_row.addStretch()
        inner.addLayout(test_row)

        self.test_result = self._muted_label(
            "Bağlantı testi kısa devreyi ve ADS1115'i denetler. Multimetre testinde "
            "AD9833 pinleri saniyede bir 0 ve 3.3 V arasında değişir."
        )
        self.test_result.setWordWrap(True)
        self.test_result.setMinimumHeight(40)
        self.test_result.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        inner.addWidget(self.test_result)

        row = QHBoxLayout()
        self.cmd_input = QLineEdit()
        self.cmd_input.setPlaceholderText("Elle komut (ör. PING, FREQ:2500, WAVE:TRI, OUT:1)")
        self.cmd_input.returnPressed.connect(self._send_manual_cmd)
        self.cmd_send_btn = QPushButton("Gönder")
        self.cmd_send_btn.clicked.connect(self._send_manual_cmd)
        row.addWidget(self.cmd_input)
        row.addWidget(self.cmd_send_btn)
        inner.addLayout(row)

        self.log_panel.setVisible(False)
        box.addWidget(self.log_panel)
        return holder

    @staticmethod
    def _row_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("RowLabel")
        label.setFixedWidth(104)
        return label

    @staticmethod
    def _muted_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Muted")
        return label

    def _apply_style(self):
        self.setStyleSheet("""
            QWidget {
                background-color: #0f1419;
                color: #e6edf3;
                font-family: 'Segoe UI';
                font-size: 13px;
            }
            QLabel { background: transparent; }
            QLabel#AppTitle { font-size: 19px; font-weight: 600; }
            QLabel#RowLabel { color: #aebccd; }
            QLabel#Muted, QLabel#CardSub { color: #8b9bb0; font-size: 12px; }

            QFrame#Card, QFrame#MainCard, QFrame#Panel {
                background-color: #161d26;
                border: 1px solid #263140;
                border-radius: 10px;
            }
            QFrame#MainCard { background-color: #14243a; border-color: #2b4a73; }
            QLabel#CardTitle { color: #aebccd; }
            QLabel#CardValue { font-size: 26px; font-weight: 600; }
            QLabel#MainValue { font-size: 44px; font-weight: 600; }

            QLabel#StatusBadge {
                padding: 5px 12px; border-radius: 12px; font-weight: 600;
                background-color: #212b36; color: #aebccd;
            }
            QLabel#StatusBadge[state="on"] { background-color: #162e23; color: #56d364; }
            QLabel#StatusBadge[state="connecting"] { background-color: #332914; color: #f2cc60; }

            QLabel#StatusStrip {
                padding: 8px 12px; border-radius: 8px;
                background-color: #161d26; border: 1px solid #263140; color: #aebccd;
            }
            QLabel#StatusStrip[state="ok"] { color: #56d364; }
            QLabel#StatusStrip[state="info"] {
                background-color: #332914; border-color: #7d5c1a; color: #f2cc60;
            }
            QLabel#StatusStrip[state="danger"] {
                background-color: #5a1a1e; border-color: #da3633; color: #ffffff; font-weight: 600;
            }

            QLabel#FreqState { color: #8b9bb0; }
            QLabel#FreqState[state="ok"] { color: #56d364; }
            QLabel#FreqState[state="pending"] { color: #f2cc60; }
            QLabel#FreqState[state="error"] { color: #ff9492; }

            QPushButton {
                background-color: #212b36;
                border: 1px solid #324152;
                border-radius: 7px;
                padding: 6px 12px;
                font-weight: 600;
            }
            QPushButton:hover { background-color: #2a3745; }
            QPushButton:focus { border-color: #58a6ff; }
            QPushButton:disabled {
                color: #596778; background-color: #181f28; border-color: #263140;
            }
            QPushButton#PrimaryBtn {
                background-color: #1f6feb; border-color: #388bfd; color: #ffffff;
            }
            QPushButton#PrimaryBtn:hover { background-color: #388bfd; }
            QPushButton#PrimaryBtn:disabled {
                background-color: #181f28; border-color: #263140; color: #596778;
            }
            QPushButton#ChoiceBtn:checked {
                background-color: #1f6feb; border-color: #58a6ff; color: #ffffff;
            }
            QPushButton#ChoiceBtn:checked:disabled {
                background-color: #212b36; border-color: #324152; color: #8b9bb0;
            }
            QPushButton#StepBtn { font-size: 20px; padding: 0; }
            QPushButton#OutBtn { font-size: 14px; }
            QPushButton#OutBtn[state="on"] {
                background-color: #1c6b35; border-color: #2ea043; color: #ffffff;
            }
            QPushButton#LinkBtn {
                background: transparent; border: 1px solid transparent;
                color: #79b8ff; padding: 4px 6px;
            }
            QPushButton#LinkBtn:focus { border-color: #58a6ff; }

            QComboBox, QLineEdit, QPlainTextEdit {
                background-color: #0d1117;
                border: 1px solid #303c4a;
                border-radius: 6px;
                padding: 6px 8px;
                selection-background-color: #1f6feb;
            }
            QLineEdit:focus, QComboBox:focus { border-color: #58a6ff; }
            QLineEdit:disabled, QComboBox:disabled { color: #596778; }
            QLineEdit#FreqEdit { font-size: 22px; font-weight: 600; }

            QProgressBar { background-color: #263140; border: none; border-radius: 3px; }
            QProgressBar::chunk { background-color: #2ea043; border-radius: 3px; }
            QProgressBar[state="high"]::chunk { background-color: #d29922; }
            QProgressBar[state="danger"]::chunk { background-color: #da3633; }

            QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
            QScrollBar::handle:vertical {
                background: #3a4654; border-radius: 5px; min-height: 24px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }

            QTabWidget::pane { border: none; }
            QTabBar { background: transparent; }
            QTabBar::tab {
                background: transparent; color: #aebccd; font-size: 14px; font-weight: 600;
                padding: 8px 18px; min-width: 90px; border-bottom: 2px solid #263140;
            }
            QTabBar::tab:hover { color: #ffffff; }
            QTabBar::tab:selected { color: #ffffff; border-bottom-color: #388bfd; }
            QToolTip {
                background-color: #212b36; color: #e6edf3; border: 1px solid #3a4654; padding: 4px;
            }

            QSlider { min-height: 22px; background: transparent; }
            QSlider::groove:horizontal {
                height: 6px; background: #263140; border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #388bfd; width: 18px; margin: -6px 0; border-radius: 9px;
            }
            QSlider::handle:horizontal:disabled { background: #3a4654; }
        """)

    @staticmethod
    def _set_state(widget, state: str):
        if widget.property("state") != state:
            widget.setProperty("state", state)
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    # ---- Bağlantı ----
    def _refresh_ports(self):
        previous = self.port_combo.currentData()
        self.port_combo.clear()
        select = -1
        for p in serial.tools.list_ports.comports():
            label = p.description if p.device in p.description else f"{p.device} — {p.description}"
            self.port_combo.addItem(label, p.device)
            index = self.port_combo.count() - 1
            is_stlink = p.vid == 0x0483 or "stlink" in label.lower().replace("-", "")
            if p.device == previous or (select < 0 and is_stlink):
                select = index
        if self.port_combo.count() == 0:
            self.port_combo.addItem("Port bulunamadı", "")
        elif select >= 0:
            self.port_combo.setCurrentIndex(select)

    def _toggle_connection(self):
        if self.worker and self.worker.isRunning():
            self._stop_worker()
            return

        port = self.port_combo.currentData()
        self.link_error = ""
        if not port:
            self.link_error = "Port bulunamadı. Nucleo kartını USB ile bağlayıp Yenile'ye bas."
            self._update_status_strip()
            return

        self.worker = SerialWorker(port, 115200)
        self.worker.line_received.connect(self._on_line_received)
        self.worker.error_occurred.connect(self._on_serial_error)
        self.worker.disconnected.connect(self._on_disconnected)
        self.connect_time = time.monotonic()
        self._set_link("connecting")
        self._append_log(f"Bağlanılıyor: {port} @ 115200")
        self.worker.start()

    def _stop_worker(self):
        if self.link == "on" and (
                self.scope.visible_tab or self.detective.running or self.monitor.active):
            self.worker.send_line("SCP:0")   # Kart boşuna veri göndermesin
        if self.link == "on" and self.meter.visible_tab:
            self.worker.send_line("DMM:0")
        self.worker.stop()

    def _on_disconnected(self):
        self._set_link("off")

    def _on_serial_error(self, message: str):
        self.link_error = message
        self._append_log(message)
        self._update_status_strip()

    def _set_link(self, state: str):
        self.link = state
        self.monitor.active = False
        self.monitor.unsupported = False
        self.conn_status.setText(
            {"off": "Bağlı değil", "connecting": "Bağlanıyor…", "on": "Bağlı"}[state]
        )
        self._set_state(self.conn_status, state)
        self.connect_btn.setText("Bağlan" if state == "off" else "Bağlantıyı kes")
        self.port_combo.setEnabled(state == "off")
        self.refresh_btn.setEnabled(state == "off")

        if state != "on":
            self.queue.clear()
            self.inflight = None
            self.reply_timer.stop()
            self.slider_timer.stop()
            self.last_stat = 0.0
            self.freq_dirty = False
            self.freq_note = ""
            self._show_target()
            self.no_signal_count = 0
            self._show_line_test(False)
            self._clear_measurements()

        for w in [
            self.out_btn, self.minus_btn, self.plus_btn, self.freq_edit,
            self.freq_slider, self.cmd_input, self.cmd_send_btn,
            self.diag_btn, self.line_test_btn, self.strip_out, *self.strip_steps,
            *self.strip_waves.values(),
            *self.wave_buttons.values(), *self.unit_buttons.values(), *self.preset_buttons,
        ]:
            w.setEnabled(state == "on")
        self.scope.set_linked(state == "on")
        self.meter.set_linked(state == "on")
        self.detective.set_linked(state == "on")
        self._start_monitor()
        self._update_output_button()
        self._update_freq_state()
        self._update_status_strip()

    def _stat_is_fresh(self) -> bool:
        return self.last_stat > 0 and time.monotonic() - self.last_stat < STAT_STALE_S

    def _check_link(self):
        if self.link == "off":
            return
        if not self._stat_is_fresh():
            self._clear_measurements()
        elif self.monitor.active and self.monitor.ticks and not self.monitor.unsupported \
                and time.monotonic() > self.monitor.deadline and not self._is_busy("SCP"):
            # Kart görüntü yollamıyor: ayarı yeniden gönder, bu arada yedek değer ekranda kalır
            self.monitor.deadline = time.monotonic() + 5.0
            self.monitor.bad = 3
            self._send_monitor()
        self._update_status_strip()

    def _clear_measurements(self):
        for card in (self.card_vpp, self.card_vpeak, self.card_vrms, self.card_vads):
            card.set_value("—")
        self.card_vpp.sub_lbl.setText("Tepeden tepeye")
        self.ads_bar.setValue(0)

    def _show_voltage(self):
        """Vpp, Vpeak ve Vrms kartlarını doldurur; değerin nereden geldiğini de yazar."""
        if self.link != "on" or not self._stat_is_fresh():
            return
        state, vpp = self.monitor.reading()
        prefix = ""
        if state == "ok":
            source = "Tepeden tepeye, osiloskop CH1'den ölçülüyor"
        elif state == "wait":
            source = "Osiloskop CH1'den ölçülüyor…"
        else:
            if not self.monitor.ticks:
                why = "Bu frekans osiloskop CH1 ile ölçülemez"
            elif self.monitor.unsupported:
                why = "Karttaki kod osiloskobu tanımıyor"
            else:
                why = self.monitor.problem or "CH1'den ölçüm gelmiyor"
            if self.applied_hz <= DETECTOR_MAX_HZ and not self.warn & 2:
                vpp, prefix = self.detector_vpp_mv / 1000, "≈ "
                source = f"{why}. Tepe dedektöründen, yaklaşık değer."
            else:
                source = f"{why}, gerilim gösterilemiyor."
        if vpp is None:
            texts = ["—"] * 3
        else:
            rms = vpp / 2 * RMS_FACTOR[self.current_wave]
            texts = [f"{prefix}{v:.2f} V" for v in (vpp, vpp / 2, rms)]
        for card, text in zip((self.card_vpp, self.card_vpeak, self.card_vrms), texts):
            card.set_value(text)
        self.card_vpp.sub_lbl.setText(source)

    def _output_is_silent(self) -> bool:
        state, vpp = self.monitor.reading()
        if state == "ok":
            return vpp < SCOPE_ZERO_V
        # Hızlı sinyalde tepe dedektörünün 0 okuması sinyal olmadığını göstermez
        return (state == "none" and self.applied_hz <= DETECTOR_MAX_HZ
                and not self.warn and self.vads_mv < NO_SIGNAL_MV)

    def _update_status_strip(self):
        if self.link == "off":
            text = self.link_error or "Başlamak için portu seçip Bağlan'a bas."
            state = "danger" if self.link_error else "idle"
        elif self.link == "connecting":
            if time.monotonic() - self.connect_time > 2.5:
                text = "Karttan cevap yok. Doğru portu seçtiğinden ve kartın çalıştığından emin ol."
                state = "info"
            else:
                text, state = "Karttan cevap bekleniyor…", "idle"
        elif not self._stat_is_fresh():
            text, state = "Karttan ölçüm gelmiyor. USB bağlantısını kontrol et.", "danger"
        elif self.warn & 1:
            text = "AŞIRI GERİLİM: ADS1115 girişi 3.20 V sınırını aştı. Potansiyometreyi hemen kıs."
            state = "danger"
        elif self.warn & 2:
            text = ("ADS1115 bulunamadı, aşırı gerilim uyarısı çalışmaz. "
                    "PB8/PB9, VDD, GND ve ADDR bağlantılarını kontrol et.")
            state = "danger"
        elif self.link_error:
            text, state = self.link_error, "info"
        elif self.line_test_btn.isChecked():
            text, state = "Multimetre testi sürüyor; bu sırada AD9833 ayarları değişmez.", "info"
        elif self.no_signal_count >= NO_SIGNAL_STATS:
            text = ("Çıkış açık ama ölçülen gerilim 0 V. Pot en kısıkta değilse "
                    "AD9833 ve TL074 bağlantılarını kontrol et.")
            state = "info"
        elif self.applied_hz > TL074_WARN_HZ:
            text = "200 kHz üstünde TL074 yetişemez; çıkış gerilimi düşebilir."
            state = "info"
        else:
            text, state = "Sistem normal çalışıyor.", "ok"
        self.status_strip.setText(text)
        self._set_state(self.status_strip, state)

    # ---- Komut Kuyruğu ----
    # Kart aynı anda tek komut tutabildiği için sıradaki komut, öncekinin cevabı
    # gelmeden gönderilmez. Cevap gelmezse komut tekrarlanır.
    def _send(self, cmd: str):
        if self.link != "on":
            return
        self.queue[cmd.split(":", 1)[0].strip().upper()] = cmd
        self._pump_queue()
        self._update_freq_state()

    def _pump_queue(self):
        if self.inflight or not self.queue:
            return
        key = next(iter(self.queue))
        self.inflight = (key, self.queue.pop(key))
        self.tries = 0
        self._transmit()

    def _transmit(self):
        self.tries += 1
        cmd = self.inflight[1]
        self._append_log(f">> {cmd}")
        self.reply_timer.start()
        self.worker.send_line(cmd)

    def _on_reply_timeout(self):
        if not self.inflight:
            return
        if self.tries < CMD_MAX_TRIES:
            self._transmit()
            return
        key, cmd = self.inflight
        self.link_error = f"Kart şu komuta cevap vermedi: {cmd}"
        if key == "FREQ":
            self.freq_note = "Uygulanamadı: kart cevap vermedi."
        self._finish_command(ok=False)

    def _on_reply(self, line: str):
        if not self.inflight:
            return
        key = self.inflight[0]
        if (line == f"OK:{key}" or (key == "PING" and line.startswith("PONG"))
                or (key == "DIAG" and line.startswith("DIAG:"))):
            self.link_error = ""
            self._finish_command()
        elif line.startswith("ERR:"):
            self.link_error = ERROR_TEXTS.get(line, line)
            if key in ("DIAG", "TEST") and line == "ERR:UNKNOWN_CMD":
                self.link_error = "Bu test için önce yeni STM32 kodunu karta yükle."
                self._show_line_test(False)
            if key == "SCP":
                if line == "ERR:UNKNOWN_CMD":
                    self.link_error = "Osiloskop için önce yeni STM32 kodunu karta yükle."
                if self.scope.visible_tab:
                    self.scope.command_failed()
                elif self.monitor.active:
                    self.monitor.unsupported = True
            if key == "DMM":
                self.link_error = "Multimetre için önce yeni STM32 kodunu karta yükle."
                self.meter.command_failed()
            if key == "FREQ":
                self.freq_note = self.link_error
            self._finish_command(ok=False)

    def _finish_command(self, ok: bool = True):
        key = self.inflight[0]
        self.inflight = None
        self.reply_timer.stop()
        self.detective.on_command_done(key, ok)
        self._pump_queue()
        self._update_status_strip()

    def _is_busy(self, key: str) -> bool:
        return key in self.queue or bool(self.inflight and self.inflight[0] == key)

    # ---- Çıkış ve Dalga Tipi ----
    def _toggle_output(self):
        self._send(f"OUT:{0 if self.out_enabled else 1}")

    def _update_output_button(self):
        on = self.link == "on" and self.out_enabled
        if self.link != "on":
            text = "Çıkış"
        else:
            text = "Çıkış AÇIK — kapat" if on else "Çıkış KAPALI — aç"
        for btn in (self.out_btn, self.strip_out):
            btn.setText(text)
            self._set_state(btn, "on" if on else "off")
        self.scope.set_generator(self.applied_hz, on)
        self.detective.set_generator(self.applied_hz, on, self.current_wave)

    def _select_wave(self, code: str):
        if code == "SQR" and self.current_wave != "SQR":
            reply = QMessageBox.warning(
                self,
                "Kare Dalga Güvenlik Uyarısı",
                "Kare dalgada AD9833 çıkışı ~3.3 Vpp'ye çıkar.\n"
                "ADS1115 girişinin 3.3 V'u aşmaması için önce 10 kΩ potu %30'un altına kıs.\n"
                "Pot yarıdayken bile sınır aşılır ve ADS1115 zarar görebilir.\n\n"
                "Kare dalgaya geçilsin mi?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes or self.link != "on":
                self._check_wave(self.current_wave)
                return
        self._check_wave(code)
        self._send(f"WAVE:{code}")

    # ---- Frekans ----
    def _show_target(self, unit: str = None):
        """Kutu, birim ve kaydırıcıyı target_hz değerine eşitler."""
        self._show_number(unit or best_unit(self.target_hz))
        ratio = (math.log10(self.target_hz) - LOG_MIN) / (LOG_MAX - LOG_MIN)
        self._updating_slider = True
        self.freq_slider.setValue(int(round(ratio * SLIDER_STEPS)))
        self._updating_slider = False

    def _show_number(self, unit: str):
        self.unit = unit
        self.unit_buttons[unit].setChecked(True)
        self.freq_edit.setText(freq_number(self.target_hz, unit))
        self.strip_freq.setText(format_freq(self.target_hz))

    def _typed_hz(self):
        """Kutudaki değeri (Hz, "") olarak, geçersizse (None, sebep) olarak döndürür."""
        value = parse_number(self.freq_edit.text())
        if value is None:
            return None, "Geçerli bir sayı yaz (ör. 2.5 veya 2,5)."
        hz = round(value * UNIT_MULT[self.unit], 1)
        if hz < MIN_FREQ_HZ or hz > MAX_FREQ_HZ:
            return None, "Frekans 0.1 Hz ile 12.5 MHz arasında olmalı."
        return hz, ""

    def _on_freq_typed(self, _text: str):
        self.freq_dirty = True
        self.freq_note = ""
        self._update_freq_state()

    def _select_unit(self, unit: str):
        if self.freq_dirty:
            # Kullanıcı sayı yazdı, şimdi birimini seçiyor: "5" + kHz = 5 kHz
            self.unit = unit
        else:
            # Uygulanmış değer: aynı frekansı yeni birimde göster
            self._show_number(unit)
        self._update_freq_state()

    def _apply_typed_freq(self):
        hz, _error = self._typed_hz()
        if hz is not None:
            self._apply_freq(hz, self.unit)

    def _apply_freq(self, hz: float, unit: str = None):
        self.slider_timer.stop()
        self.target_hz = hz
        self.freq_dirty = False
        self.freq_note = ""
        self._show_target(unit)
        self._send_target_freq()

    def _step_freq(self, direction: int):
        hz = self.target_hz
        if self.freq_dirty:
            hz, _error = self._typed_hz()
            if hz is None:
                return
        # Adım, değerin ikinci basamağı kadar (1 kHz -> 0.1 kHz)
        reference = hz if direction > 0 else hz * 0.999
        step = max(0.1, 10.0 ** (math.floor(math.log10(reference) + 1e-9) - 1))
        new_hz = round(max(MIN_FREQ_HZ, min(MAX_FREQ_HZ, hz + direction * step)), 1)
        self._apply_freq(new_hz, self.unit)

    def _on_slider_changed(self, pos: int):
        if self._updating_slider:
            return
        hz = 10.0 ** (LOG_MIN + pos / SLIDER_STEPS * (LOG_MAX - LOG_MIN))
        hz = round(float(f"{hz:.3g}"), 1)
        self.target_hz = max(MIN_FREQ_HZ, min(MAX_FREQ_HZ, hz))
        self.freq_dirty = False
        self.freq_note = ""
        self._show_number(best_unit(self.target_hz))
        if not self.slider_timer.isActive():
            self.slider_timer.start()
        self._update_freq_state()

    def _send_target_freq(self):
        self._send(f"FREQ:{self.target_hz:.1f}")

    def _update_freq_state(self):
        can_apply = False
        if self.link != "on":
            text, state = "Frekansı değiştirmek için karta bağlan.", "idle"
        elif self.freq_dirty:
            hz, error = self._typed_hz()
            if hz is None:
                text, state = error, "error"
            else:
                text = f"{format_freq(hz)} henüz uygulanmadı. Enter'a veya Uygula'ya bas."
                state = "pending"
                can_apply = True
        elif self.freq_note:
            text, state = self.freq_note, "error"
        elif abs(self.applied_hz - self.target_hz) > 0.05:
            # Karttan gelen ölçüm satırı yeni frekansı doğrulayana kadar bekle
            text, state = f"{format_freq(self.target_hz)} gönderiliyor…", "pending"
        else:
            text, state = f"Kartta ayarlı frekans: {format_freq(self.applied_hz)}", "ok"
        self.apply_btn.setEnabled(can_apply)
        self.freq_state.setText(text)
        self._set_state(self.freq_state, state)

    # ---- Karttan Gelen Satırlar ----
    def _on_line_received(self, line: str):
        if line.startswith("STAT:"):
            self._on_telemetry(line)
            return
        if line.startswith("SCOPE:"):
            self._on_scope_line(line)
            return
        if line.startswith("DMM:"):
            self._on_meter_line(line)
            return
        if line.startswith("BOOT:"):
            self.scope.board_restarted()
            self.meter.board_restarted()
            self.detective.board_restarted()
            if self.monitor.active:
                self.monitor.restart()
                self._send_monitor()
        self._append_log(f"<< {line}")
        if line.startswith("DIAG:"):
            self._show_diag(line)
        elif line == "TEST:END":
            self._show_line_test(False)
        elif line == "OK:TEST" and self.inflight and self.inflight[0] == "TEST":
            self._show_line_test(self.inflight[1].endswith("1"))
        self._on_reply(line)

    def _on_scope_line(self, line: str):
        if self.scope.visible_tab and self.scope.running:
            self.scope.on_frame_line(line)
        elif self.detective.running:
            self.detective.on_frame_line(line)
        elif self.monitor.active:
            if self.monitor.on_frame_line(line, self.scope.zero[1]):
                self._show_voltage()
        elif self.link == "on" and time.monotonic() - self.scope_stop_sent > 1.0:
            # Panel istemediği halde kart hâlâ gönderiyor (ör. panel aniden kapanmıştı)
            self.scope_stop_sent = time.monotonic()
            self._send("SCP:0")

    def _on_meter_line(self, line: str):
        if self.meter.visible_tab:
            self.meter.on_line(line)
        elif self.link == "on" and time.monotonic() - self.meter_stop_sent > 1.0:
            self.meter_stop_sent = time.monotonic()
            self._send("DMM:0")

    def _on_telemetry(self, line: str):
        if self.link == "off":
            return
        data = dict(item.split("=", 1) for item in line[5:].split(",") if "=" in item)
        try:
            freq_hz = float(data["F"])
            wave = data["W"]
            RMS_FACTOR[wave]             # Tanınmayan dalga tipi satırı geçersiz kılar
            out_on = data["OUT"] == "1"
            vads_mv = int(data["VADS_MV"])
            vpp_mv = int(data["VPP_MV"])
            warn = int(data["WARN"])
        except (KeyError, ValueError):
            return
        if not MIN_FREQ_HZ <= freq_hz <= MAX_FREQ_HZ:
            return

        self.last_stat = time.monotonic()
        self.applied_hz = freq_hz
        self.current_wave = wave
        self.out_enabled = out_on
        self.warn = warn
        self.vads_mv = vads_mv
        self.detector_vpp_mv = vpp_mv

        if self.link == "connecting":
            self.link_error = ""
            self.target_hz = freq_hz
            self._show_target()
            self._set_link("on")

        # Kullanıcı bir şey değiştirmiyorsa ekranı karttaki gerçek değere eşitle
        editing = (
            self.freq_dirty or self._is_busy("FREQ")
            or self.slider_timer.isActive() or self.freq_slider.isSliderDown()
        )
        if not editing and abs(freq_hz - self.target_hz) > 0.05:
            self.target_hz = freq_hz
            self._show_target()
        if not self._is_busy("WAVE") and QApplication.activeModalWidget() is None:
            self._check_wave(wave)

        if self.monitor.active and self.monitor.set_generator(freq_hz, wave, out_on):
            self._send_monitor()

        silent = out_on and self._output_is_silent()
        self.no_signal_count = self.no_signal_count + 1 if silent else 0

        self._show_voltage()
        if warn & 2:
            self.card_vads.set_value("—")
            self.ads_bar.setValue(0)
        else:
            # Aşırı gerilim uyarısı ve bu kart hep ham ADS1115 değerini kullanır
            self.card_vads.set_value(f"{vads_mv / 1000:.2f} V")
            self.ads_bar.setValue(max(0, min(ADS_LIMIT_MV, vads_mv)))
            level = "danger" if warn & 1 else "high" if vads_mv >= 0.85 * ADS_LIMIT_MV else "ok"
            self._set_state(self.ads_bar, level)

        self._update_output_button()
        self._update_freq_state()
        self._update_status_strip()

    # ---- Kablo Testleri ----
    def _show_line_test(self, running: bool):
        self.line_test_btn.setChecked(running)
        self.detective.line_test = running
        self.line_test_btn.setText(
            "Multimetre testini bitir" if running else "Multimetre testi başlat"
        )
        if running:
            self.test_result.setText(
                "Multimetreyi DC'ye al, siyah ucu GND'ye tut. AD9833 modülünün FSYNC, SCLK ve "
                "SDATA pinleri tek tek 0 ve 3.3 V arasında gidip gelmeli. Değişmeyen pinin "
                "kablosu kopuk ya da yanlış yerdedir."
            )

    def _show_diag(self, line: str):
        data = dict(item.split("=", 1) for item in line[5:].split(",") if "=" in item)
        try:
            raw = int(data["RAW"])
            cfg = int(data["CFG"], 16)
            shorts = [f"{pin} {data[pin]} hattına kısa devre"
                      for pin in ("FSYNC", "SCLK", "SDATA") if data[pin] != "OK"]
            ads_ok = data["ADS"] == "1"
            reinit = int(data["REINIT"])
        except (KeyError, ValueError):
            return
        parts = [", ".join(shorts) + "." if shorts else
                 "AD9833 hatlarında kısa devre yok (kopuk kabloyu bu test göremez)."]
        if not ads_ok:
            parts.append("ADS1115 cevap vermiyor.")
        elif cfg & 0x7FFF != 0x4283:
            parts.append("ADS1115 ayarı bozuk, kart yeniden yazacak.")
        else:
            parts.append(f"ADS1115 çalışıyor, A0 = {raw * 0.125:.1f} mV.")
        if reinit:
            parts.append(f"ADS1115 {reinit} kez sıfırlandı; besleme kablosu temassız olabilir.")
        self.test_result.setText(" ".join(parts))

    # ---- Seri Günlük ----
    def _toggle_log(self, visible: bool):
        self.log_panel.setVisible(visible)
        self.log_toggle.setText("Seri günlüğü gizle" if visible else "Seri günlüğü göster")

    def _send_manual_cmd(self):
        cmd = self.cmd_input.text().strip()
        if not cmd:
            return
        self.cmd_input.clear()
        if cmd.upper().replace(" ", "") == "WAVE:SQR":
            self._select_wave("SQR")   # Güvenlik uyarısı burada da çıksın
        else:
            self._send(cmd)

    def _append_log(self, msg: str):
        self.log_box.appendPlainText(msg)

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self._stop_worker()
        super().closeEvent(event)


if __name__ == "__main__":
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    win = SigGenWindow()
    win.show()
    sys.exit(app.exec_())
