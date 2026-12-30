# LabBoard

NUCLEO-F303RE tabanlı, bilgisayardan ve telefondan yönetilen taşınabilir ölçüm seti: sinyal jeneratörü, iki kanallı osiloskop, multimetre ve devre tanıyan "Dedektif".

*[English summary below](#english)*

![LabBoard](images/labboard-kapali-kutu.jpg)

## Modüller

| Modül | Donanım | Özellikler |
| :--- | :--- | :--- |
| Osiloskop | 2 kanallı TL072 ön kat, STM32 dahili ADC'si (TIM2 + ADC1 + DMA) | Tek kanalda 2 MS/s, iki kanalda kanal başına 1 MS/s; 12 bit; yaklaşık −11 … +11,3 V; yaklaşık 100 kHz'e kadar kullanılır |
| Fonksiyon jeneratörü | AD9833 (25 MHz), TL074 çıkış katı, genlik için ADS1115 | Sinüs, üçgen, kare; ayar aralığı 0,1 Hz – 12,5 MHz, çıkış katı için yaklaşık 200 kHz altı uygundur; genlik pottan ayarlanır |
| Multimetre | ADS1115 + INA226 (0,1 Ω şönt) | ±25 V DC, 500 mA (sigorta), yaklaşık 100 Ω – 200 kΩ, süreklilik (30 Ω altı) |
| Dedektif | Jeneratör + osiloskop | 1 Hz – 100 kHz tarama, Bode diyagramı, devre türü ve eleman değeri tahmini, CSV kaydı |
| Telefon arayüzü | ESP32-C3 Mini | Kendi Wi-Fi ağını yayar; tarayıcıda osiloskop, jeneratör, multimetre, Dedektif ve deney föyleri. Bilgisayar paneliyle aynı anda çalışabilir |

## Pinler ve adresler

Değerler `firmware/Core/Src/main.c` ve `stm32f3xx_hal_msp.c` dosyalarından alınmıştır.

| İşlev | STM32 pini | Nucleo |
| :--- | :--- | :--- |
| Osiloskop CH1 (ADC1_IN1) | PA0 | A0 |
| Osiloskop CH2 (ADC1_IN2) | PA1 | A1 |
| AD9833 FSYNC | PA4 | A2 |
| AD9833 SCLK | PA5 | D13 |
| AD9833 SDATA | PA7 | D11 |
| I2C1 SCL | PB8 | D15 |
| I2C1 SDA | PB9 | D14 |
| USART2 TX / RX (ST-Link sanal COM, 115200 baud) | PA2 / PA3 | – |
| USART1 TX → ESP32-C3 GPIO4 (2 Mbaud) | PA9 | D8 |
| USART1 RX ← ESP32-C3 GPIO5 (2 Mbaud) | PA10 | D2 |

AD9833 hattı donanım SPI'ı ile değil, aynı pinlerden yazılımla sürülür. ESP32-C3 ile Nucleo'nun GND'si ortak olmalıdır; ikisi de kendi USB'sinden beslenirken 3V3 ve 5V uçlarını birbirine bağlama.

| I2C cihazı | Adres | ADDR bağlantısı |
| :--- | :--- | :--- |
| ADS1115, jeneratör genliği | `0x48` | GND |
| ADS1115, multimetre | `0x49` | 3V3 |
| INA226, multimetre akımı | `0x40` | – |

## Klasörler

| Klasör | İçerik |
| :--- | :--- |
| `firmware/` | STM32CubeIDE projesi |
| `software/` | Python (PyQt5) kontrol paneli |
| `esp32/esp_arayuz/` | Telefon arayüzünün kaynağı (HTML, CSS, JavaScript) |
| `esp32/test_haberlesme/` | ESP32-C3 kodu, derleme betiği, haberleşme testleri |
| `hardware/` | Delikli plaket yerleşim ve bağlantı çizimleri (HTML, tarayıcıda açılır) |
| `enclosure/` | Kutu için STL dosyaları |
| `docs/` | Ayrıntılı kılavuz, proje özeti, test planı |
| `images/` | Fotoğraflar |

## Kurulum

**Firmware:** STM32CubeIDE'de *File > Import > Existing Projects into Workspace* ile `firmware/` klasörünü seç, derle ve karta yükle.

**Panel:** Python 3 gerekir.

```bash
cd software
pip install -r requirements.txt
python siggen_ui.py
```

Listeden "STLink Virtual COM Port"u seçip **Bağlan**'a bas.

**Telefon arayüzü (ESP32-C3):** Depoda gerçek ağ adı ve şifre yoktur; yüklemeden önce şu yer tutucuları değiştir:

| Dosya | Yer tutucu |
| :--- | :--- |
| `esp32/test_haberlesme/esp32_test/esp32_test.ino` | `WIFI_AG_ADI`, `WIFI_SIFRESI` (en az 8 karakter) |
| `esp32/esp_arayuz/uygulama.js` | `WIFI_AG_ADI` (iki yerde), `HOCA_SIFRESI` |

`arayuz.h`, `esp_arayuz/` klasöründen üretilir. `uygulama.js` değişince `derle.ps1` ile yeniden üret:

```powershell
powershell -ExecutionPolicy Bypass -File esp32\test_haberlesme\derle.ps1 -Yukle
```

Sonra telefonu kartın ağına bağla ve `http://192.168.4.1` adresini aç. Ayrıntılar: `esp32/test_haberlesme/BENI_OKU.md`. Hoca şifresi tarayıcıda denetlenir ve sayfa kaynağında görünür; gerçek bir güvenlik önlemi değildir. Değiştirdiğin şifreleri GitHub'a gönderme.

## Güvenlik

- Nucleo A0 ve A1'e doğrudan sinyal bağlama; araya osiloskop kartı girmeli.
- Multimetreyi 220 V'a bağlama. Sınırlar ±25 V DC ve 500 mA'dir.
- Kare dalgaya geçmeden önce potu %30'un altına kıs; yoksa ADS1115 zarar görebilir.
- Kablo değiştirmeden önce hem USB'yi hem ±9 V beslemeyi kapat.

## Durum

![Sinüs karşılaştırması](images/karsilastirma-sinus-1khz.jpg)

*1 kHz sinüs: solda UNI-T UTD2102CEL, sağda LabBoard paneli.*

- Her kartın sıfır ayarı ve kalibrasyonu kendi üzerinde yapılmalıdır. Firmware'deki `V_CAL_SCALE_PERMILLE` varsayılan değerdedir (1000). Telefon arayüzü de `uygulama.js` içindeki `KART_KAL` değerleriyle, yani geliştirilen kartın kalibrasyonuyla başlar.
- `docs/TEST_PLANI.md` bir ölçüm planıdır; tabloları henüz doldurulmamıştır.
- `docs/` içindeki kılavuz ve özet proje ilerlerken yazıldı. `yedek/` klasörü, `python_arayüz/` yolu (burada `software/`) ve multimetrenin "ileri aşama" sayılması gibi bölümleri eskidir. Çelişki olursa bu README geçerlidir.

## Lisans

- **Yazılım:** [MIT](LICENSE). `firmware/Drivers/` altındaki STMicroelectronics ve Arm dosyaları ile CubeMX'in ürettiği dosyalar kendi lisanslarına tabidir.
- **Donanım, kutu, belgeler ve fotoğraflar:** [CC BY 4.0](LICENSE-HARDWARE.md).

---

## English

LabBoard is a portable, PC-controlled measurement set built around the NUCLEO-F303RE.

- **Oscilloscope:** 2-channel TL072 front end, 12-bit, 2 MS/s on one channel or 1 MS/s per channel on two, about −11 to +11.3 V, usable to roughly 100 kHz.
- **Function generator:** AD9833 with a TL074 output stage; sine, triangle and square. Use below about 200 kHz.
- **Multimeter:** ADS1115 (`0x49`) and INA226 (`0x40`); ±25 V DC, 500 mA, resistance and continuity.
- **Detective:** sweeps an unknown passive circuit, draws its Bode plot and estimates the circuit type and component values.
- **Phone interface:** an ESP32-C3 hosts its own Wi-Fi network and a web UI, linked to the STM32 over a 2 Mbaud UART. Replace the `WIFI_AG_ADI`, `WIFI_SIFRESI` and `HOCA_SIFRESI` placeholders before flashing.

**Quick start:** import `firmware/` into STM32CubeIDE and flash the board. Then run `pip install -r requirements.txt` and `python siggen_ui.py` in `software/`. The panel and documentation are in Turkish.

**Safety:** never connect mains voltage, and never feed signals directly into A0 or A1.

**License:** software under [MIT](LICENSE); hardware, enclosure, documentation and photos under [CC BY 4.0](LICENSE-HARDWARE.md). Third-party files in `firmware/Drivers/` and CubeMX-generated files keep their own licenses.
