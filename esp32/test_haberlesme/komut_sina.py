"""STM32 komutlarini USB'den sinar:  python komut_sina.py [STM_PORT]"""
import sys, time, serial
s = serial.Serial(); s.port = sys.argv[1] if len(sys.argv) > 1 else "COM14"; s.baudrate = 115200; s.timeout = 0.05
s.dtr = s.rts = False; s.open(); time.sleep(0.2); s.reset_input_buffer()

def cevap(ham, adet=1, sure=0.6):
    s.write(ham); t = time.time(); c = []
    while time.time() - t < sure and len(c) < adet:
        b = s.readline().decode("ascii", "replace").strip()
        if b and not b.startswith(("LINK:", "STAT:", "SCOPE:", "DMM:D")): c.append(b)
    return c

AD = (cevap(b"PING\n") or ["?"])[0]; print("yazilim:", AD)
deneme = [("PING", "PONG:"), ("ping", "PONG:"), ("PING:123", "PONG:123"),
  ("FREQ:0.1", "OK:FREQ"), ("FREQ:12500000", "OK:FREQ"), ("FREQ:0.09", "ERR:FREQ_RANGE"), ("FREQ:12500001", "ERR:FREQ_RANGE"),
  ("FREQ:", "ERR:FREQ_RANGE"), ("FREQ:abc", "ERR:FREQ_RANGE"), ("FREQ:nan", "ERR:FREQ_RANGE"), ("FREQ:-5", "ERR:FREQ_RANGE"),
  ("WAVE:TRI", "OK:WAVE"), ("WAVE:SQR", "OK:WAVE"), ("WAVE:SIN", "OK:WAVE"), ("WAVE:XXX", "ERR:WAVE_TYPE"),
  ("OUT:1", "OK:OUT"), ("OUT:2", "ERR:"), ("DMM:1", "OK:DMM"), ("DMM:9", "ERR:"),
  ("SCP:1,3,72,1,0,2016,250", "OK:SCP"), ("SCP:1,3,71,1,0,2016,250", "ERR:SCP_ARG"), ("SCP:1,1,36,1,0,2016,250", "OK:SCP"),
  ("SCP:1,3,720001,1,0,2016,250", "ERR:SCP_ARG"), ("SCP:4,3,72,1,0,2016,250", "ERR:SCP_ARG"), ("SCP:1,3,72,1,0,4096,250", "ERR:SCP_ARG"),
  ("SCP:1,3,72,1,0,2016,500", "ERR:SCP_ARG"), ("SCP:1,3,72,1,0,2016", "ERR:SCP_ARG"), ("SCP:1,3,72,1,0,2016,250,9", "ERR:SCP_ARG"),
  ("SCP:", "ERR:SCP_ARG"), ("SCP:0", "OK:SCP"), ("BILINMEYEN", "ERR:UNKNOWN_CMD")]
kotu = 0
for k, b in deneme:
    c = cevap((k + "\n").encode()); iyi = len(c) == 1 and c[0].startswith(b); kotu += not iyi
    if not iyi: print("HATA", k, "->", c, "beklenen", b)
print(f"{len(deneme)-kotu}/{len(deneme)} komut dogru")
print("bos satir:", cevap(b"\n\r\n", sure=.3), "| 200 karakter:", cevap(b"A" * 200 + b"\n", sure=.3), "| ikili cop:", cevap(bytes(range(128, 256)) + b"\n", sure=.3))
print("sonra PING:", cevap(b"PING\n"))
c = [x for i in range(60) for x in cevap(b"PING:%d\n" % i, 1, .5)]
print("arka arkaya 60 komut:", sum(x == f"PONG:{i}" for i, x in enumerate(c)), "dogru cevap")
cevap(b"FREQ:1000\n"); cevap(b"SCP:1,3,720,1,0,2016,250\n")

s.write(b"SCP:0\nDMM:0\n"); s.flush(); time.sleep(.3)   # USB istegi acik kalirsa ESP yavaslar
