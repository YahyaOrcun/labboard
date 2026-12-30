"""Asil yazilimda USB ve ESP'nin ayni anda, birbirini bozmadan calistigini sinar:  python asil_sina.py [STM_PORT ESP_PORT]"""
import os, sys, time, threading, serial
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'software'))
from osiloskop import Frame
def ac(p):
    s = serial.Serial(); s.port = p; s.baudrate = 115200; s.timeout = 0.2; s.dtr = s.rts = False; s.open(); return s
usb, esp = ac(sys.argv[1] if len(sys.argv) > 1 else "COM14"), ac(sys.argv[2] if len(sys.argv) > 2 else "COM16")
K, dur = [], False
def oku(ad, s):
    b = b""
    while not dur:
        b += s.read(4096 if s.in_waiting > 4096 else max(1, s.in_waiting))
        *l, b = b.split(b"\n")
        K.extend((time.time(), ad, x.decode("ascii", "replace").strip()) for x in l)
for a in (("USB", usb), ("ESP", esp)): threading.Thread(target=oku, args=a, daemon=True).start()
U = lambda k: (usb.write((k + "\n").encode()), time.sleep(.15))
E = lambda k: (esp.write(("STM:" + k + "\n").encode()), time.sleep(1.2))   # ESP saniyede bir okur
hatalar = 0
def olc(ad, sn, usb_kare, esp_kare, usb_dmm=None):
    global hatalar
    t0 = time.time(); time.sleep(sn); d = [(a, s) for t, a, s in K if t >= t0]
    kare = [s for a, s in d if a == "USB" and s.startswith("SCOPE:")]
    bozuk = sum(Frame.parse(s) is None for s in kare[1:])      # Python panelinin kendi cozucusu
    e = [dict(x.split("=", 1) for x in s.split("  ")[0][4:].split(",") if "=" in x) for a, s in d if a == "ESP" and s.startswith("ESP:")]
    es = [int(x["KARE"]) for x in e]; o = sorted(es)[len(es) // 2] if es else -1
    stat = sum(a == "USB" and s.startswith("STAT:") for a, s in d) / sn; dmm = sum(a == "USB" and s.startswith("DMM:") for a, s in d) / sn
    u = len(kare) / sn
    iyi = usb_kare[0] <= u <= usb_kare[1] and esp_kare[0] <= o <= esp_kare[1] and stat > 4 and not bozuk and (usb_dmm is None or (dmm > 3) == usb_dmm)
    hatalar += not iyi
    print(f"{'tamam' if iyi else 'HATA '}  {ad}: USB {u:.1f} goruntu/sn (bozuk {bozuk}), ESP {o}, USB STAT {stat:.1f}/sn, USB DMM {dmm:.1f}/sn, ESP bozuk/kayip {e[-1]['CRC']}/{e[-1]['KAYIP'] if e else '?'}")
time.sleep(1); U("SCP:0"); U("DMM:0"); E("SCP:0"); E("DMM:0"); time.sleep(1)
olc("ikisi de kapali", 3, (0, 0), (0, 0), False)
E("SCP:1,3,72,1,0,2016,250"); olc("yalniz ESP, en hizli", 4, (0, 0), (70, 130), False)
E("SCP:1,3,720,1,0,2016,250"); olc("yalniz ESP, 1 kHz ayari", 4, (0, 0), (40, 110), False)
U("SCP:1,3,720,1,0,2016,250"); olc("ikisi birden", 5, (3, 7), (3, 7), False)
E("SCP:0"); olc("ESP birakti, panel surmeli", 4, (3, 7), (0, 0), False)
E("SCP:1,3,720,1,0,2016,250"); U("SCP:0"); time.sleep(1); olc("panel birakti, ESP hizlanmali", 4, (0, 0), (40, 110), False)
E("DMM:1"); olc("DMM yalniz ESP istedi", 3, (0, 0), (30, 110), False)
U("DMM:1"); olc("DMM panel de istedi", 3, (0, 0), (30, 110), True)
U("DMM:0"); E("SCP:0"); E("DMM:0"); time.sleep(1)
n = len(K); E("PING:777"); E("FREQ:1234.5"); E("WAVE:TRI"); E("FREQ:0"); E("SCP:9"); time.sleep(1.2)
c = [s for _, a, s in K[n:] if a == "ESP" and s.startswith("STM>")]; sizan = [s for _, a, s in K[n:] if a == "USB" and s.startswith(("OK:", "ERR:", "PONG:"))]
st = [s for _, a, s in K if a == "USB" and s.startswith("STAT:")][-1]
iyi = c == ["STM>OK:FREQ", "STM>OK:WAVE", "STM>ERR:FREQ_RANGE", "STM>ERR:SCP_ARG"] and not sizan and "F=1234.5,W=TRI" in st; hatalar += not iyi
print("tamam " if iyi else "HATA  ", "ESP komutlari:", c, "| USB'ye sizan:", sizan, "|", st)
U("FREQ:1000"); U("WAVE:SIN"); dur = True
print("SONUC:", "hepsi tamam" if not hatalar else f"{hatalar} hata")
