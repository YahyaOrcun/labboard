"""Gerçek devrede jeneratör, osiloskop, multimetre ve ESP hattını sınar:  python gercek_sina.py [STM_PORT ESP_PORT]"""
import math, os, re, sys, time, serial
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'software')); sys.dont_write_bytecode = True
from osiloskop import Frame
import osiloskop as O, dedektif_analiz as A
def ac(p):
    s = serial.Serial(); s.port = p; s.baudrate = 115200; s.timeout = .1; s.dtr = s.rts = False; s.open(); return s
u, e = ac(sys.argv[1] if len(sys.argv) > 1 else "COM14"), ac(sys.argv[2] if len(sys.argv) > 2 else "COM16")
def oku(sn):
    t, b = time.time(), b""
    while time.time() - t < sn: b += u.read(max(1, u.in_waiting))
    return b.decode("ascii", "replace").split("\r\n")[1:-1]
def yaz(k, sn=.3): u.write((k + "\n").encode()); return [x for x in oku(sn) if x.startswith(("OK", "ERR", "PONG", "DIAG"))]
print(yaz("PING"), yaz("DIAG"))
stat = lambda l: next((x for x in reversed(l) if x.startswith("STAT:")), "?")[5:]
yaz("WAVE:SIN"); yaz("FREQ:1000"); yaz("OUT:0"); oku(2.5); print("cikis kapali", stat(oku(.5)))
yaz("OUT:1"); oku(2.5); print("cikis acik  ", stat(oku(.5)))
for f in (100, 1000, 10000, 100000):
    yaz(f"FREQ:{f}"); ticks = max(72, round(4.2 / f / 500 * 72e6)); u.write(f"SCP:1,3,{ticks},1,0,2004,250\n".encode()); l = [x for x in oku(1.6) if x.startswith("SCOPE:")][2:]
    k = [Frame.parse(x) for x in l]; iyi = [x for x in k if x]
    if not iyi: print(f, "GORUNTU YOK", len(l)); continue
    x = iyi[-1]; dt = x.dt; s = []
    for ch in (1, 2):
        r = x.raw[ch]; v = [a * O.LSB_V for a in r]; a = A.fit_sine(v, [i * dt for i in range(len(r))], f); s.append((abs(a[0]), a[1], sum(r) / len(r)))
    print(f"{f:>6} Hz: {len(iyi)} goruntu, {len(l) - len(iyi)} bozuk | CH1 tepe {s[0][0]:.3f} V kalan {s[0][1] * 1000:.1f} mV ham ort {s[0][2]:.0f} | CH2 tepe {s[1][0]:.3f} V kalan {s[1][1] * 1000:.1f} mV ham ort {s[1][2]:.0f}")
yaz("SCP:0"); yaz("FREQ:1000"); yaz("DMM:1"); d = [x for x in oku(1.5) if x.startswith("DMM:")]; print(d[-1] if d else "DMM YOK"); yaz("DMM:0"); yaz("OUT:0")
e.reset_input_buffer(); e.write(b"STM:SCP:1,3,72,1,0,2004,250\n"); t = time.time(); b = b""
while time.time() - t < 6: b += e.read(max(1, e.in_waiting))
for x in re.findall(r"ESP:STM.*?ATLANAN=\d+", b.decode("ascii", "replace")): print(x)
e.write(b"STM:SCP:0\n"); time.sleep(1.2)
