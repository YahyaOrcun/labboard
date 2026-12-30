"""Hatti iki kartin USB seri cikisindan olcer:  python hat_olc.py [STM_PORT ESP_PORT]"""
import re, sys, time, threading
import serial

def ac(port):
    s = serial.Serial(); s.port = port; s.baudrate = 115200; s.timeout = 0.2
    s.dtr = s.rts = False                      # ESP'yi yeniden baslatmasin
    s.open(); return s

stm, esp = ac(sys.argv[1] if len(sys.argv) > 1 else "COM14"), ac(sys.argv[2] if len(sys.argv) > 2 else "COM16")
kayit, dur = [], False

def oku(ad, s):
    while not dur:
        b = s.readline().decode("ascii", "replace").strip()
        if b: kayit.append((time.time(), ad, b))

for a in (("STM", stm), ("ESP", esp)): threading.Thread(target=oku, args=a, daemon=True).start()

def asama(ad, komutlar, sure):
    for k in komutlar: stm.write((k + "\n").encode()); time.sleep(0.05)
    time.sleep(1.2); t0 = time.time(); time.sleep(sure)
    bu = [(a, s) for t, a, s in kayit if t >= t0]
    print(f"\n== {ad} ({sure} sn)")
    for a in ("STM", "ESP"):
        l = [s for x, s in bu if x == a]
        print(f" {a}: {len(l)} satir"); [print("   ", s) for s in (l[:1] + l[-1:] if len(l) > 1 else l)]
    e = [dict(p.split("=", 1) for p in s[4:].split("  ")[0].split(",") if "=" in p) for a, s in bu if a == "ESP" and s.startswith("ESP:")]
    if len(e) > 1:
        kare = [int(x["KARE"]) for x in e]
        print(f"  goruntu/sn {min(kare)}..{max(kare)}, STM bagli {sum(x['STM']=='1' for x in e)}/{len(e)}, "
              f"yeni bozuk {int(e[-1]['CRC'])-int(e[0]['CRC'])}, yeni kayip {int(e[-1]['KAYIP'])-int(e[0]['KAYIP'])}")
    h = [int(m[1]) for a, s in bu if a == "STM" and (m := re.search(r"HATA=(\d+)", s))]
    if len(h) > 1: print(f"  STM alis hatasi: yeni {h[-1]-h[0]}, toplam {h[-1]}")

asama("Bosta", ["PING", "SCP:0", "DMM:0"], 6)
asama("Osiloskop 2 kanal, oto ayar hizi", ["FREQ:1000", "WAVE:SIN", "OUT:1", "DMM:1", "SCP:1,3,720,1,0,2016,250"], 8)
asama("Osiloskop 2 kanal, en yuksek hiz", ["SCP:1,3,72,1,0,2016,250"], 25)
asama("Durdur", ["SCP:0", "DMM:0", "OUT:0"], 2)
dur = True
print("\nSTM cevaplari:", [s for _, a, s in kayit if a == "STM" and not s.startswith("LINK")])
