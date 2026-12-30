"""Kartlardan biri ölçüm sürerken yeniden başlarsa ne olur?  python kurtarma_sina.py [STM_PORT ESP_PORT]"""
import glob, re, subprocess, sys, time, serial
P = (sys.argv[1:3] + ["COM14", "COM16"])[:2] if len(sys.argv) > 2 else ["COM14", "COM16"]
def esp_ac():
    s = serial.Serial(); s.port = P[1]; s.baudrate = 115200; s.timeout = .2; s.dtr = s.rts = False; s.open(); return s
def oku(s, sn):
    t, b = time.time(), b""
    while time.time() - t < sn: b += s.read(max(1, s.in_waiting))
    return b.decode("ascii", "replace")
kare = lambda m: [int(x) for x in re.findall(r"KARE=(\d+)", m)]
def yaz(ad, iyi, ek): print("tamam " if iyi else "HATA  ", ad, ek)
e = esp_ac(); time.sleep(.5); e.write(b"STM:SCP:1,3,720,1,0,2016,250\n"); m = oku(e, 4); yaz("goruntu akiyor", kare(m)[-1] > 30, kare(m))
prog = glob.glob(r"C:\ST\STM32CubeIDE_*\STM32CubeIDE\plugins\*cubeprogrammer.win32*\tools\bin\STM32_Programmer_CLI.exe")[-1]
subprocess.run([prog, "-c", "port=SWD", "mode=UR", "-rst"], capture_output=True); m = oku(e, 4)
son = re.findall(r"STM=(\d).*?CRC=(\d+),KAYIP=(\d+)", m); yaz("STM32 yeniden basladi", "BOOT:SIGGEN_V1" in m and son[-1] == ("1", "0", "0") and kare(m)[-1] == 0, [kare(m), son[-1]])
e.write(b"STM:SCP:1,3,720,1,0,2016,250\n"); m = oku(e, 3); yaz("yeniden istenince akiyor", kare(m)[-1] > 30, kare(m))
e.rts = True; e.dtr = False; time.sleep(.2); e.rts = False; e.dtr = False; e.close(); time.sleep(1)   # Windows RTS degisikligini DTR yazilinca iletir
for _ in range(20):
    try: e = esp_ac(); break
    except serial.SerialException: time.sleep(.3)
m = oku(e, 7); yaz("ESP yeniden basladi, bosuna olcum durdu", len(kare(m)) > 2 and kare(m)[-1] == 0 and re.findall(r"STM=(\d)", m)[-1] == "1" and "SCP" in m, [kare(m), re.findall(r"STM>.*", m)])
