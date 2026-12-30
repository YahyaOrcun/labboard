"""Devre Dedektifi'nin hesap kısmı: ölçüm, model oturtma ve eleman değerleri.

Ekranla ilgisi yoktur; dedektif.py bunu kullanır.
"""
import cmath
import math
import re

from osiloskop import ADC_MAX, LSB_V, R_DOWN, R_IN, R_UP

# Osiloskop kartının test edilen devreye bindirdiği yük
LOAD_R = R_IN + 1 / (1 / R_UP + 1 / R_DOWN)
SMALL_C = 200e-12            # Bunun altında kart ve breadboard kapasitesi sonucu bozar

FLOOR_V = 0.003              # CH2'de bunun altı parazitle karışabilir
LEAK = 0.01                 # CH1'in CH2'ye karışabilen oranı (ölçülen: %0,9); altındaki H ayırt edilemez
WEAK_V = 0.004               # Bundan küçük CH2 genliği hesaba katılmaz
MIN_CH1_V = 0.1              # CH1'de en az bu tepe değeri olmalı
OUTSIDE = 1.0                # Köşe frekansı ölçülen aralığın bu kadar katı dışındaysa uyarılır


# ---- Ölçüm ----
def _solve(a, b):
    """Küçük doğrusal denklem takımı (pivotlu yok etme); tekilse None."""
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-14:
            return None
        m[c], m[p] = m[p], m[c]
        for r in range(c + 1, n):
            k = m[r][c] / m[c][c]
            for j in range(c, n + 1):
                m[r][j] -= k * m[c][j]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        x[r] = (m[r][n] - sum(m[r][j] * x[j] for j in range(r + 1, n))) / m[r][r]
    return x


def fit_sine(volts, times, freq):
    """Bilinen frekansta sinüs + DC + yavaş kayma oturtur: (karmaşık tepe, kalan RMS)."""
    n, span = len(volts), times[-1] - times[0]
    middle = (times[-1] + times[0]) / 2
    w = 2 * math.pi * freq
    rows = [(math.cos(w * t), math.sin(w * t), 1.0, (t - middle) / span) for t in times]
    a = [[sum(r[i] * r[j] for r in rows) for j in range(4)] for i in range(4)]
    b = [sum(r[i] * v for r, v in zip(rows, volts)) for i in range(4)]
    x = _solve(a, b)
    if x is None:
        return 0j, 0.0
    rest = sum((v - sum(k * c for k, c in zip(x, r))) ** 2 for r, v in zip(rows, volts))
    return complex(x[0], -x[1]), math.sqrt(rest / n)


class Reading:
    """Tek görüntüden çıkan CH1 ve CH2 sinüsleri."""

    def __init__(self, frame, freq):
        self.clipped = any(min(r) <= 1 or max(r) >= ADC_MAX - 1 for r in frame.raw.values())
        self.wave, self.rest = {}, {}
        for ch in (1, 2):
            volts = [r * LSB_V for r in frame.raw[ch]]
            times = [frame.time_of(i, ch) for i in range(len(volts))]
            self.wave[ch], self.rest[ch] = fit_sine(volts, times, freq)
        self.v1, self.v2 = abs(self.wave[1]), abs(self.wave[2])
        self.ratio = self.wave[2] / self.wave[1] if self.v1 > 1e-6 else 0j

    def agrees(self, other) -> bool:
        """İki görüntü aynı sonucu veriyorsa devre yerleşmiş demektir."""
        limit = 0.015 * abs(self.ratio) + FLOOR_V / max(self.v1, 1e-6)
        return abs(self.ratio - other.ratio) <= limit


class Point:
    """Taramanın bir noktası: H = CH2 / CH1."""

    def __init__(self, freq, h, v1, v2, settled=True):
        self.freq, self.h, self.v1, self.v2, self.settled = freq, h, v1, v2, settled

    @property
    def weak(self):
        return self.v2 < WEAK_V

    @property
    def db(self):
        return 20 * math.log10(max(abs(self.h), 1e-6))

    @property
    def phase(self):
        return math.degrees(cmath.phase(self.h))


def sweep_points(start, stop, per_decade):
    """Logaritmik aralıklı frekanslar; kart 0.1 Hz adımla ayarlandığı için yuvarlanır."""
    n = max(1, round(math.log10(stop / start) * per_decade))
    out = []
    for i in range(n + 1):
        hz = round(start * (stop / start) ** (i / n), 1)
        if not out or hz > out[-1]:
            out.append(hz)
    return out


def refine_points(points, limit=12):
    """Eğrinin sert kıvrıldığı yerlerde (rezonans) araya eklenecek frekanslar."""
    wanted = []
    for a, b in zip(points, points[1:]):
        if a.weak and b.weak:
            continue
        turn = abs(math.degrees(cmath.phase(b.h / a.h))) if a.h and b.h else 0.0
        score = max(turn / 28, abs(a.db - b.db) / 9)
        middle = round(math.sqrt(a.freq * b.freq), 1)
        if score > 1 and b.freq / a.freq > 1.015 and a.freq < middle < b.freq:
            wanted.append((score, middle))
    wanted.sort(reverse=True)
    return sorted(f for _s, f in wanted[:limit])


def apply_reference(points, reference):
    """Kablo ayarındaki kanal farkını çıkarır. reference: [(frekans, H), ...]"""
    if not reference:
        return points
    out = []
    for p in points:
        out.append(Point(p.freq, p.h / interpolate(reference, p.freq), p.v1, p.v2, p.settled))
    return out


def interpolate(reference, freq):
    if freq <= reference[0][0]:
        return reference[0][1]
    for (f0, h0), (f1, h1) in zip(reference, reference[1:]):
        if freq <= f1:
            k = math.log(freq / f0) / math.log(f1 / f0)
            return h0 + (h1 - h0) * k
    return reference[-1][1]


# ---- Modeller (parametrelerin hepsi doğal logaritma) ----
def _second(p, f):
    s = 1j * f / math.exp(p[1])
    return s, 1 + s / math.exp(p[2]) + s * s


def _lp2(p, f):
    return math.exp(p[0]) / _second(p, f)[1]


def _hp2(p, f):
    s, d = _second(p, f)
    return math.exp(p[0]) * s * s / d


def _bp2(p, f):
    s, d = _second(p, f)
    return math.exp(p[0]) * s / math.exp(p[2]) / d


def _notch(p, f):
    s, d = _second(p, f)
    return math.exp(p[0]) * (1 + math.exp(p[3]) * s / math.exp(p[2]) + s * s) / d


MODELS = {
    "flat": (1, lambda p, f: complex(math.exp(p[0]))),
    "lp1": (2, lambda p, f: math.exp(p[0]) / (1 + 1j * f / math.exp(p[1]))),
    "hp1": (2, lambda p, f: math.exp(p[0]) / (1 - 1j * math.exp(p[1]) / f)),
    "shelf": (3, lambda p, f: math.exp(p[0]) * (1 + 1j * f / math.exp(p[1]))
              / (1 + 1j * f / math.exp(p[2]))),
    "lp2": (3, _lp2),
    "hp2": (3, _hp2),
    "bp2": (3, _bp2),
    "notch": (4, _notch),
}


class Fit:
    def __init__(self, name, params, chi2, error_db, low, high):
        self.name, self.params, self.chi2, self.error_db = name, params, chi2, error_db
        self.low, self.high = low, high          # Ölçülen frekans aralığı
        self.sure = True

    def at(self, freq):
        return MODELS[self.name][1](self.params, freq)

    @property
    def k(self):
        return math.exp(self.params[0])

    @property
    def f0(self):
        return math.exp(self.params[1])

    @property
    def q(self):
        return math.exp(self.params[2])

    def corners(self):
        """Grafikte işaretlenecek köşe frekansları."""
        if self.name == "flat":
            return []
        if self.name == "shelf":
            return [math.exp(self.params[1]), math.exp(self.params[2])]
        if self.name in ("lp1", "hp1", "notch") or self.q > 0.5:
            return [self.f0]
        root = math.sqrt(max(0.0, 1 / (4 * self.q ** 2) - 1))
        return [self.f0 * (1 / (2 * self.q) - root), self.f0 * (1 / (2 * self.q) + root)]

    def outside(self):
        return any(f < self.low / OUTSIDE or f > self.high * OUTSIDE for f in self.corners())


def _residuals(name, params, data):
    out = []
    model = MODELS[name][1]
    for f, h, sigma in data:
        try:
            d = cmath.log(model(params, f) / h)
        except (ValueError, ZeroDivisionError, OverflowError):
            d = 20 + 20j
        out += (d.real / sigma, d.imag / sigma)
    out.append(max(0.0, params[0] - 0.05) / 0.03)       # Pasif devre yükseltmez
    if name == "notch":
        out.append(max(0.0, params[3]) / 0.03 + max(0.0, -5 - params[3]))
    return out


def _improve(name, p, data):
    """Levenberg-Marquardt: verilen başlangıçtan en iyi parametrelere iner."""
    r = _residuals(name, p, data)
    cost, damping, n = sum(x * x for x in r), 1e-2, len(p)
    for _ in range(40):
        jac = []
        for i in range(n):
            q = p[:]
            q[i] += 1e-5
            jac.append([(b - a) / 1e-5 for a, b in zip(r, _residuals(name, q, data))])
        a = [[sum(x * y for x, y in zip(jac[i], jac[j])) for j in range(n)] for i in range(n)]
        g = [-sum(x * y for x, y in zip(jac[i], r)) for i in range(n)]
        moved = False
        for _try in range(8):
            m = [[a[i][j] + (damping * (a[i][i] + 1e-9) if i == j else 0.0)
                  for j in range(n)] for i in range(n)]
            step = _solve(m, g)
            if step is not None and max(abs(s) for s in step) < 4:
                q = [x + s for x, s in zip(p, step)]
                r2 = _residuals(name, q, data)
                cost2 = sum(x * x for x in r2)
                if cost2 < cost:
                    moved = cost - cost2 > 1e-6 * cost + 1e-9
                    p, r, cost = q, r2, cost2
                    damping = max(1e-9, damping / 5)
                    break
            damping *= 6
        if not moved:
            break
    return p, cost


def _starts(name, data):
    top = max(math.log(abs(h)) for _f, h, _s in data)
    lo, hi = math.log(data[0][0]), math.log(data[-1][0])
    grid = [lo - 1 + (hi - lo + 2) * i / 14 for i in range(15)]
    grid += [math.log(max(data, key=lambda d: abs(d[1]))[0]),
             math.log(min(data, key=lambda d: abs(d[1]))[0])]
    if name == "flat":
        return [[top]]
    if name in ("lp1", "hp1"):
        return [[top, x] for x in grid]
    if name == "shelf":
        first = math.log(abs(data[0][1]))
        return [[first, x, y] for x in grid[::2] for y in grid[::2] if x != y]
    # Rezonansta tepe k*Q kadar yükselir; k'yı da dene
    qs = [math.log(q) for q in (0.2, 0.45, 1.0, 3.0, 12.0)]
    out = [[min(k, 0.0), x, q] for k in {top, 0.0} for x in grid for q in qs]
    return [s + [-3.0] for s in out] if name == "notch" else out


def identify(points):
    """Ölçülen eğriye en uygun modeli bulur; yeterli nokta yoksa None."""
    data = []
    for p in points:
        if p.weak or abs(p.h) < 1e-6:
            continue
        # Kanal farkı yüksek frekansta büyür, küçük CH2 parazitten etkilenir
        sigma = math.hypot(0.02 + 0.04 * p.freq / 100e3, FLOOR_V / p.v2, LEAK / abs(p.h))
        data.append((p.freq, p.h, sigma if p.settled else sigma * 3))
    if len(data) < 5:
        return None
    fits = []
    for name, (n, _model) in MODELS.items():
        ranked = sorted(_starts(name, data),
                        key=lambda s: sum(x * x for x in _residuals(name, s, data)))
        params, chi2 = min((_improve(name, s, data) for s in ranked[:4]), key=lambda r: r[1])
        fits.append((name, params, chi2, n))
    count = 2 * len(data)
    scale = max(1.0, min(chi2 / (count - n) for _m, _p, chi2, n in fits))
    name, params, chi2, _n = min(fits, key=lambda f: f[2] / scale + 9 * f[3])
    weights = [1 / s ** 2 for _f, _h, s in data]
    model = MODELS[name][1]
    error = sum(w * (20 * math.log10(abs(model(params, f) / h))) ** 2
                for w, (f, h, _s) in zip(weights, data))
    fit = Fit(name, params, chi2, math.sqrt(error / sum(weights)),
              points[0].freq, points[-1].freq)
    fit.sure = chi2 / count < 6
    return fit


# ---- Değer yazma ve okuma ----
UNITS = {"R": "Ω", "C": "F", "L": "H"}
PLAUSIBLE = {"R": (0.5, 20e6), "C": (5e-12, 5e-2), "L": (5e-7, 20.0)}
E12 = (1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2)
E24 = tuple(sorted(E12 + (1.1, 1.3, 1.6, 2.0, 2.4, 3.0, 3.6, 4.3, 5.1, 6.2, 7.5, 9.1)))


def si(value, unit, digits=3):
    """1.59e-8, 'F' -> '15,9 nF'"""
    if not value:
        return f"0 {unit}"
    power = max(-12, min(6, 3 * math.floor(math.log10(abs(value) * (1 + 10 ** -digits)) / 3)))
    number = value / 10 ** power
    decimals = max(0, digits - 1 - math.floor(math.log10(abs(number)) + 1e-9))
    text = f"{number:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    prefix = {-12: "p", -9: "n", -6: "µ", -3: "m", 0: "", 3: "k", 6: "M"}[power]
    return f"{text.replace('.', ',')} {prefix}{unit}"


def nearest_standard(kind, value):
    decade = 10 ** math.floor(math.log10(value))
    series = E24 if kind == "R" else E12
    return min((s * d for s in series for d in (decade, decade * 10)),
               key=lambda x: abs(math.log(x / value)))


def parse_value(text, kind):
    """'10k', '4k7', '1u', '100 nF', '2,2 mH' -> sayı; anlaşılmazsa None."""
    text = text.strip().replace(",", ".").replace(" ", "")
    text = re.sub(r"(?i)(ohm|Ω|Ω)$", "", text)
    if kind != "R":
        text = re.sub(f"(?i){UNITS[kind]}$", "", text)
    match = re.fullmatch(r"(\d*\.?\d*)([pnuµμmkKMR]?)(\d*)", text)
    if not match or not (match[1] or match[3]) or match[1] == ".":
        return None
    number, prefix, tail = match.groups()
    if tail:
        if not prefix or "." in number:
            return None
        number = f"{number or 0}.{tail}"
    if kind == "R" and prefix == "m":
        prefix = "M"                              # Miliohm değil, megaohm kastedilir
    scale = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3,
             "k": 1e3, "K": 1e3, "M": 1e6}.get(prefix, 1.0)
    value = float(number) * scale
    return value if value > 0 else None


# ---- Devre tahmini ----
class Part:
    def __init__(self, kind, name, value=None, known=False):
        self.kind, self.name, self.value, self.known = kind, name, value, known

    def text(self):
        return f"{self.name} = {si(self.value, UNITS[self.kind])}" if self.value else self.name


class Circuit:
    """Bir olasılık. stages: [(seri elemanlar, paralel mi, GND'ye elemanlar, paralel mi)]"""

    def __init__(self, title, stages, note=""):
        self.title, self.stages, self.note = title, stages, note

    def parts(self):
        return [p for series, _sp, shunt, _pp in self.stages for p in (*series, *shunt)]

    def plausible(self):
        return all(p.value is None or PLAUSIBLE[p.kind][0] <= p.value <= PLAUSIBLE[p.kind][1]
                   for p in self.parts())

    def solved(self):
        return all(p.value is not None for p in self.parts())


def _loaded(r):
    """Kartın giriş direnci paralel gelince kalan direnç."""
    return 1 / (1 / r + 1 / LOAD_R)


def _unloaded(r):
    g = 1 / r - 1 / LOAD_R
    return 1 / g if g > 0 else None


def circuits(fit, kind, known):
    """Modele uyan devreler, en olası önce. known: kind türündeki elemanın bilinen değeri."""
    w = [2 * math.pi * f for f in fit.corners()]
    if not known:
        kind = ""
    make = {"flat": _flat, "lp1": _lp1_circuits, "hp1": _hp1_circuits, "shelf": _shelf_circuits,
            "lp2": _second_circuits, "hp2": _second_circuits, "bp2": _second_circuits,
            "notch": _second_circuits}[fit.name]
    found = make(fit, w, kind, known)
    found.sort(key=lambda c: (not c.plausible(), not c.solved()))
    return found


def _part(kind, name, value, known_kind):
    return Part(kind, name, value, kind == known_kind and value is not None)


def _flat(fit, _w, kind, known):
    if fit.k > 0.97:
        return [Circuit("Düz bağlantı", [([], False, [], False)],
                        "Kablo, küçük bir seri direnç ya da bu aralıkta etkisiz bir devre.")]
    r2 = None
    if kind == "R":
        r2 = _unloaded(known * fit.k / (1 - fit.k))
    top = _part("R", "R1", known if kind == "R" else None, kind)
    return [Circuit("Direnç bölücü", [([top], False, [Part("R", "R2", r2)], False)],
                    f"R1 / R2 = {(1 - fit.k) / fit.k:.2f}".replace(".", ",")
                    + ". Bilinen direnç seri olan R1 sayılır.")]


def _lp1_circuits(fit, w, kind, known):
    w0, r, c, ind, r2 = w[0], None, None, None, None
    expected = LOAD_R / (LOAD_R + known) if kind == "R" else 1.0
    if fit.k / expected < 0.93:
        # Düşük frekansta da zayıflatıyor: kondansatöre paralel bir direnç var
        if kind == "R":
            r = known
            r2 = _unloaded(r * fit.k / (1 - fit.k))
            c = 1 / (w0 * fit.k * r)
        elif kind == "C":
            c = known
            r = 1 / (w0 * c * fit.k)
            r2 = _unloaded(r * fit.k / (1 - fit.k))
        return [Circuit("Bölücülü RC alçak geçiren",
                        [([_part("R", "R1", r, kind)], False,
                          [Part("R", "R2", r2), _part("C", "C", c, kind)], True)],
                        "Bilinen direnç seri olan R1 sayılır.")]
    if kind == "R":
        r, c, ind = known, 1 / (w0 * _loaded(known)), _loaded(known) / w0
    elif kind == "C":
        c = known
        r = _unloaded(1 / (w0 * c))
    elif kind == "L":
        ind = known
        r = _unloaded(w0 * ind)
    rc = Circuit("RC alçak geçiren", [([_part("R", "R", r if kind != "L" else None, kind)], False,
                                        [_part("C", "C", c, kind)], False)])
    rl = Circuit("RL alçak geçiren", [([_part("L", "L", ind, kind)], False,
                                        [_part("R", "R", r if kind != "C" else None, kind)], False)])
    return [rc, rl]


def _hp1_circuits(fit, w, kind, known):
    w0, r, c, ind = w[0], None, None, None
    k = fit.k if fit.k < 0.93 else 1.0
    if kind == "R":
        r, c, ind = known, k / (w0 * _loaded(known)), _loaded(known) / w0
    elif kind == "C":
        c = known
        r = _unloaded(k / (w0 * c))
    elif kind == "L":
        ind = known
        r = _unloaded(w0 * ind)
    if k < 1.0:
        r1 = _loaded(r) * (1 - k) / k if r and kind != "L" else None
        return [Circuit("Bölücülü RC yüksek geçiren",
                        [([_part("C", "C", c, kind), Part("R", "R1", r1)], False,
                          [_part("R", "R2", r if kind != "L" else None, kind)], False)],
                        "Bilinen direnç GND'ye giden R2 sayılır.")]
    rc = Circuit("RC yüksek geçiren", [([_part("C", "C", c, kind)], False,
                                         [_part("R", "R", r if kind != "L" else None, kind)], False)])
    rl = Circuit("RL yüksek geçiren", [([_part("R", "R", r if kind != "C" else None, kind)], False,
                                         [_part("L", "L", ind, kind)], False)])
    return [rc, rl]


def _shelf_circuits(fit, w, kind, known):
    wz, wp = w
    high = fit.k * wp / wz                        # Yüksek frekans kazancı
    if wp > wz:
        r1 = r2 = c = lr = rl = ind = None
        ratio = fit.k / max(1e-9, 1 - fit.k)      # R2 / R1
        if kind == "R":
            r1, lr = known, known
            r2, c = _unloaded(r1 * ratio), 1 / (wz * r1)
            rl = lr * ratio
            ind = rl / wz
        elif kind == "C":
            c = known
            r1 = 1 / (wz * c)
            r2 = _unloaded(r1 * ratio)
        elif kind == "L":
            ind = known
            rl = wz * ind
            lr = rl / ratio
        note = "Bilinen direnç seri olan R1 sayılır."
        if high < 0.8:
            note += " Yüksek frekans kazancı 1'e çıkmıyor; değerler yaklaşıktır."
        return [
            Circuit("RC öne geçiren (lead)",
                    [([_part("R", "R1", r1, kind), _part("C", "C", c, kind)], True,
                      [Part("R", "R2", r2)], False)], note),
            Circuit("RL yüksek geçiren (dirençli bobin)",
                    [([_part("R", "R1", lr, kind)], False,
                      [_part("L", "L", ind, kind), Part("R", "Rbobin", rl)], False)], note),
        ]
    r1 = r2 = c = None
    ratio = high / max(1e-9, fit.k - high)        # R2 / R1
    if kind == "R":
        r1 = known
        r2 = r1 * ratio
        c = 1 / (wz * r2)
    elif kind == "C":
        c = known
        r2 = 1 / (wz * c)
        r1 = r2 / ratio
    return [Circuit("RC geciktiren (lag)",
                    [([_part("R", "R1", r1, kind)], False,
                      [Part("R", "R2", r2), _part("C", "C", c, kind)], False)],
                    "Bilinen direnç seri olan R1 sayılır. R2, kondansatörün iç direnci de olabilir.")]


def _second_circuits(fit, _w, kind, known):
    w0, q, name = 2 * math.pi * fit.f0, fit.q, fit.name

    def series_rlc():
        """Seri RLC: Q = w0 L / R"""
        if kind == "R":
            total = known / fit.k if name == "bp2" else known
            return known, 1 / (w0 * q * total), q * total / w0
        if kind == "C":
            total = 1 / (w0 * q * known)
            return total * (fit.k if name == "bp2" else 1), known, 1 / (w0 ** 2 * known)
        if kind == "L":
            total = w0 * known / q
            return total * (fit.k if name == "bp2" else 1), 1 / (w0 ** 2 * known), known
        return None, None, None

    def parallel_lc():
        """Paralel LC: Q = Rt / (w0 L). Bant geçirende bobin kaybı Rt'yi k kadar küçültür."""
        loss = fit.k if name == "bp2" else 1.0
        if kind == "R":
            total = known * loss
            return known, q / (w0 * total), total / (w0 * q)
        if kind == "C":
            return q / (w0 * known) / loss, known, 1 / (w0 ** 2 * known)
        if kind == "L":
            return w0 * known * q / loss, 1 / (w0 ** 2 * known), known
        return None, None, None

    def parts(values):
        return [_part(k, k, v, kind) for k, v in zip("RCL", values)]

    r, c, ind = parts(series_rlc())
    pr, pc, pl = parts(parallel_lc())
    total_note = "R, bobinin iç direncini de içerir."
    if name == "notch":
        found = [Circuit("RLC çentik (seri LC, GND'ye)", [([r], False, [ind, c], False)]),
                 Circuit("RLC çentik (paralel LC, seri)", [([pl, pc], True, [pr], False)])]
        if abs(q - 0.25) < 0.03:
            found.insert(0, Circuit("Çift T çentik", [], "Tipik çift T süzgeci: f0 = 1 / (2π·R·C)."))
        return found
    if name == "bp2" and q > 0.5:
        return [Circuit("RLC bant geçiren (seri)", [([ind, c], False, [r], False)]),
                Circuit("RLC bant geçiren (paralel LC)", [([pr], False, [pl, pc], True)])]
    if q > 0.5:
        if name == "lp2":
            return [Circuit("RLC alçak geçiren", [([r, ind], False, [c], False)], total_note)]
        return [Circuit("RLC yüksek geçiren", [([r, c], False, [ind], False)], total_note)]

    # Q <= 0.5: bobinsiz, iki RC katı
    rr = cc = None
    equal = abs(q - 1 / 3) < 0.025 and (name != "bp2" or abs(fit.k - 1 / 3) < 0.03)
    if equal and kind == "R":
        rr, cc = known, 1 / (w0 * known)
    elif equal and kind == "C":
        rr, cc = 1 / (w0 * known), known
    rs = [_part("R", f"R{i}", rr, kind) for i in (1, 2)]
    cs = [_part("C", f"C{i}", cc, kind) for i in (1, 2)]
    note = ("Eğri, iki katın elemanları eşitken beklenen eğri; değerler buna göre."
            if equal else "İki katın elemanları eşit değil; değerler tek eğriden ayrılamaz.")
    if name == "lp2":
        stages = [([rs[0]], False, [cs[0]], False), ([rs[1]], False, [cs[1]], False)]
        return [Circuit("İki katlı RC alçak geçiren", stages, note)]
    if name == "hp2":
        stages = [([cs[0]], False, [rs[0]], False), ([cs[1]], False, [rs[1]], False)]
        return [Circuit("İki katlı RC yüksek geçiren", stages, note)]
    if equal:
        return [Circuit("Wien tipi RC bant geçiren", [(rs[:1] + cs[:1], False, [rs[1], cs[1]], True)], note)]
    stages = [([cs[0]], False, [rs[0]], False), ([rs[1]], False, [cs[1]], False)]
    return [Circuit("RC bant geçiren", stages, note)]


def describe(fit):
    """Sonuç kartındaki ölçülen değerler: [(ad, değer)]"""
    def hz(f):
        return si(f, "Hz")

    def gain(k):
        return f"{k:.2f} ({20 * math.log10(k):.1f} dB)".replace(".", ",")

    corner = fit.corners()
    if fit.name == "flat":
        return [("Kazanç", gain(fit.k))]
    if fit.name in ("lp1", "hp1"):
        return [("Kesim frekansı", hz(corner[0])), ("Geçirme kazancı", gain(fit.k))]
    if fit.name == "shelf":
        return [("Sıfır", hz(corner[0])), ("Kutup", hz(corner[1])),
                ("Alçak frekans kazancı", gain(fit.k)),
                ("Yüksek frekans kazancı", gain(fit.k * corner[1] / corner[0]))]
    if fit.name == "notch":
        return [("Çentik frekansı", hz(fit.f0)), ("Q", f"{fit.q:.2f}".replace(".", ","))]
    if fit.q > 0.5:
        label = "Merkez frekansı" if fit.name == "bp2" else "Rezonans frekansı"
        return [(label, hz(fit.f0)), ("Q", f"{fit.q:.2f}".replace(".", ",")),
                ("Geçirme kazancı", gain(fit.k))]
    return [("Köşe frekansları", f"{hz(corner[0])} ve {hz(corner[1])}"),
            ("Geçirme kazancı", gain(fit.k))]
