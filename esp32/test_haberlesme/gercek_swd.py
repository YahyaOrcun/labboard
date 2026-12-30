"""Panel açıkken de gerçek sinyali ölçer: komut ESP'den gider, örnekler ST-LINK ile bellekten okunur.  python gercek_swd.py ESP_PORT"""
import glob, os, re, subprocess, sys, tempfile, time, serial
K = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(K, '..', '..', 'software')); sys.dont_write_bytecode = True
import osiloskop as O, dedektif_analiz as A, cmath, math
G = glob.glob(r"C:\ST\STM32CubeIDE_*\STM32CubeIDE\plugins\*gnu-tools-for-stm32*win32*\tools\bin\arm-none-eabi-nm.exe")[-1]
P = glob.glob(r"C:\ST\STM32CubeIDE_*\STM32CubeIDE\plugins\*cubeprogrammer.win32*\tools\bin\STM32_Programmer_CLI.exe")[-1]
AD = {s.split()[2]: int(s.split()[0], 16) for s in subprocess.check_output([G, os.path.join(K, "derleme", "process_voll2.elf")], text=True).splitlines() if len(s.split()) == 3}
def bellek(ad, n):
    f = os.path.join(tempfile.gettempdir(), "swd_oku.bin")
    if os.path.exists(f): os.remove(f)
    subprocess.run([P, "-c", "port=SWD", "mode=HOTPLUG", "-r", hex(AD[ad]), hex(n), f], capture_output=True, check=True); return open(f, "rb").read()
e = serial.Serial(); e.port = sys.argv[1]; e.baudrate = 115200; e.timeout = .1; e.dtr = e.rts = False; e.open()
def yolla(*k, sn=2.3): e.reset_input_buffer(); e.write("".join(f"STM:{x}\n" for x in k).encode()); time.sleep(sn); return re.findall(r"STM>(.*)", e.read(e.in_waiting).decode("ascii", "replace"))
print("cevap", yolla("WAVE:SIN", "OUT:1"))
for f in (100, 300, 1000, 3000, 10000, 100000):
    t = max(72, round(4.2 / f / 500 * 72e6)); c = yolla(f"FREQ:{f}", sn=1.6) + yolla(f"SCP:3,3,{t},1,0,2004,250")
    d = bellek("g_scp_adc", 4000); r = [int.from_bytes(d[i:i + 2], "little") for i in range(0, 4000, 2)]; s = []
    for ch in (0, 1):
        x = r[ch::2]; tm = [(i * t + ch * 32) / 72e6 for i in range(1000)]; h, kal = A.fit_sine([q * O.LSB_V for q in x], tm, A.exact_hz(f) if hasattr(A, "exact_hz") else round(f * 2**28 / 25e6) * 25e6 / 2**28); s.append((h, kal, sum(x) / 1000, min(x), max(x)))
    H = s[1][0] / s[0][0]
    print(f"{f:>6} Hz mod={bellek('g_scp_mode', 1)[0]} {c} " + " | ".join(f"CH{i + 1} Vpp {2 * abs(h):.3f} kalan {k * 1000:.0f} mV ham {o:.0f} ({a}-{b})" for i, (h, k, o, a, b) in enumerate(s)) + f" | CH2/CH1 {20 * math.log10(abs(H)):.2f} dB {math.degrees(cmath.phase(H)):.1f} derece")
yolla("FREQ:1000", "SCP:1,3,1440,1,0,2004,250")
