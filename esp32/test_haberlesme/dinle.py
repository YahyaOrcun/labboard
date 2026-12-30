"""Kartlara komut gondermeden dinler, yalnizca degisenleri yazar:  python dinle.py [saniye] [STM_PORT ESP_PORT]"""
import sys, time, threading, serial
sure = float(sys.argv[1]) if len(sys.argv) > 1 else 45
port = sys.argv[2:4] if len(sys.argv) > 3 else ["COM14", "COM16"]
t0, son, sayi, kilit, olcum = time.time(), {}, {}, threading.Lock(), []

def oku(ad, p):
    s = serial.Serial(); s.port = p; s.baudrate = 115200; s.timeout = 0.3; s.dtr = s.rts = False
    s.open()
    onceki = time.time()
    while time.time() - t0 < sure:
        b = s.readline().decode("ascii", "replace").strip()
        if not b: continue
        ara, onceki = time.time() - onceki, time.time()
        with kilit:
            sayi[ad] = sayi.get(ad, 0) + 1
            if not b.startswith(("LINK:", "ESP:")): print(f"{time.time()-t0:6.1f} {ad} {b[:150]}"); continue
            d = dict(x.split("=", 1) for x in b.split("  ")[0].split(":", 1)[1].split(",") if "=" in x)
            o = son.get(ad, {}); son[ad] = d
            fark = [f"{k} {o.get(k)}->{v}" for k, v in d.items() if k not in ("KARE", "KB", "KOMUT", "BELLEK", "ATLANAN", "GIDEN", "SINYAL") and o.get(k) != v]
            if "KARE" in o and abs(int(o["KARE"]) - int(d["KARE"])) > 15: fark.append(f"KARE {o['KARE']}->{d['KARE']}")
            if ara > 1.6: fark.append(f"{ara:.1f} sn sustu")
            if ad == 'ESP' and d.get('ISTEMCI', '0') != '0': olcum.append((int(d['KARE']), int(d.get('GIDEN', 0)), int(d.get('SINYAL', 0))))
            if fark: print(f"{time.time()-t0:6.1f} {ad} " + ", ".join(fark))

l = [threading.Thread(target=oku, args=a) for a in zip(("STM", "ESP"), port)]
[x.start() for x in l]; [x.join() for x in l]
print("satir:", sayi); print("son:", son)
if olcum:
    g = sorted(o[1] for o in olcum); r = [o[2] for o in olcum if o[2]]
    print(f"tarayici bagli {len(olcum)} sn: gelen {sum(o[0] for o in olcum)/len(olcum):.0f}, telefona giden ortanca {g[len(g)//2]} (en az {g[0]}, en cok {g[-1]}) goruntu/sn, sinyal {min(r or [0])}..{max(r or [0])} dBm")
    print("saniye saniye giden:", [o[1] for o in olcum])
