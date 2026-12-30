"""Gerçek kartın yerine geçen WebSocket sunucusu: aynı komutlar, aynı ikili paketler, hesaplanan bir devre.
Kart olmadan web arayüzünü sınamak için:  python sahte_kart.py [port]   ->  http://localhost:8123/?kart=127.0.0.1:8125
SAHNE:<lp|hp|rlc|bagsiz|kisa|yuksek|sifir>  devreyi değiştirir (yalnızca burada var)."""
import asyncio, base64, hashlib, math, random, struct, sys
R_IN, R_UP, R_DOWN, YUK = 1e6, 3e5, 4.1e5, 1e6 + 1 / (1 / 3e5 + 1 / 4.1e5)
LSB = 3.3 / 4095 * R_IN * (1 / R_IN + 1 / R_UP + 1 / R_DOWN)
SIFIR = {1: 2004.26, 2: 2013.57}
par = lambda a, b: a * b / (a + b)
bol = lambda zs, zp: par(zp, YUK) / (zs + par(zp, YUK))
DEVRE = {"lp": lambda s: bol(1e4, 1 / (s * 1e-7)), "hp": lambda s: bol(1 / (s * 1e-8), 1e4), "rlc": lambda s: bol(100 + s * .01, 1 / (s * 1e-7)),
         "kisa": lambda s: 0, "bagsiz": lambda s: 1, "yuksek": lambda s: 1, "sifir": lambda s: 1}

class Kart:
    def __init__(k, w): k.w, k.hz, k.wave, k.out, k.scp, k.dmm, k.sahne, k.seq, k.n = w, 1000.0, "SIN", 1, None, 0, "lp", 0, 0
    def yolla(k, veri, op):
        n = len(veri); k.w.write(bytes([0x80 | op]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n)) + veri)
    def metin(k, s): k.yolla(s.encode(), 1)
    def tepe(k): return {"bagsiz": 0, "sifir": 0, "yuksek": 13.0}.get(k.sahne, 1.45) * k.out
    def komut(k, s):
        a, _, v = s.partition(":")
        if a == "PING": k.metin("PONG:" + (v or "SIGGEN_V1"))
        elif a == "FREQ": k.hz = round(float(v) * 2 ** 28 / 25e6) * 25e6 / 2 ** 28; k.metin("OK:FREQ")
        elif a == "WAVE": k.wave = v; k.metin("OK:WAVE")
        elif a == "OUT": k.out = int(v); k.metin("OK:OUT")
        elif a == "DMM": k.dmm = int(v); k.metin("OK:DMM")
        elif a == "SAHNE": k.sahne = v
        elif a == "DIAG": k.metin("DIAG:FSYNC=OK,SCLK=OK,SDATA=GND,ADS=1,CFG=4283,RAW=812,REINIT=0")
        elif a == "SCP": p = list(map(int, v.split(","))); k.scp = p if len(p) == 7 else None; k.metin("OK:SCP")
        elif s != "#": k.metin("ERR:UNKNOWN_CMD")
    def goruntu(k):
        mod, mask, ticks, src, _d, _sev, pre = k.scp; dt = ticks / 72e6; w = 2 * math.pi * k.hz; H = DEVRE[k.sahne](1j * w); d = struct.pack("<IHBB", ticks, pre, mask, 1)
        for ch in (1, 2):
            if not mask & ch: continue
            A, faz, kay = k.tepe() * (1 if ch == 1 else abs(H)), 0 if ch == 1 or not H else math.atan2(H.imag, H.real), (194 if ticks >= 400 else 74 if ticks >= 160 else 32) / 72e6 if ch == 2 and mask == 3 else 0
            x = [min(4095, max(0, round(SIFIR[ch] + A * math.sin(w * ((i - pre) * dt + kay) + faz) / LSB + random.gauss(0, 1)))) for i in range(500)]
            d += b"".join(bytes((a & 255, a >> 8 | (b << 4 & 0xF0), b >> 4)) for a, b in zip(x[::2], x[1::2]))
        k.yolla(struct.pack("<BBH", 1, k.seq, len(d)) + d, 2); k.seq = k.seq + 1 & 255; k.n += 1
    async def goruntuler(k):
        while True:
            s = k.scp
            if not s: await asyncio.sleep(.01); continue
            await asyncio.sleep(max(.012, 1000 * s[2] / 72e6))
            if k.scp is s: k.goruntu(); await k.w.drain(); k.scp = None if s[0] == 3 else s
    async def yazilar(k):
        i = 0
        while True:
            vpp = int(k.tepe() * 2000); warn = 1 if k.sahne == "yuksek" else 0
            k.metin(f"STAT:F={k.hz:.1f},W={k.wave},OUT={k.out},VADS_MV={vpp // 4},VPEAK_MV={vpp // 2},VPP_MV={vpp},WARN={warn}")
            if i % 5 == 0: k.metin(f"ESP:STM=1,AD=SIGGEN_V1,KARE={k.n},KB=70,CRC=0,KAYIP=0,ATLANAN=0,KOMUT=0,ISTEMCI=1,CIHAZ=1,GIDEN={k.n},GECIKME=1,SINYAL=-50,BELLEK=150,SURUM=sahte"); k.n = 0
            i += 1; await k.w.drain(); await asyncio.sleep(.2)

async def baglanti(r, w):
    ist = (await r.readuntil(b"\r\n\r\n")).decode(); anahtar = next(s.split(":", 1)[1].strip() for s in ist.split("\r\n") if s.lower().startswith("sec-websocket-key"))
    w.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + base64.b64encode(hashlib.sha1((anahtar + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode() + "\r\n\r\n").encode())
    k = Kart(w); isler = [asyncio.create_task(k.goruntuler()), asyncio.create_task(k.yazilar())]
    try:
        while True:
            a, n = await r.readexactly(2); n &= 127
            if n == 126: n = struct.unpack(">H", await r.readexactly(2))[0]
            m = await r.readexactly(4); d = bytes(x ^ m[i % 4] for i, x in enumerate(await r.readexactly(n)))
            if a & 15 == 8: break
            if a & 15 == 1: k.komut(d.decode().strip())
    except (asyncio.IncompleteReadError, ConnectionError): pass
    finally:
        for i in isler: i.cancel()
        w.close()

async def ana():
    async with await asyncio.start_server(baglanti, "127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8125) as s: await s.serve_forever()
asyncio.run(ana())
