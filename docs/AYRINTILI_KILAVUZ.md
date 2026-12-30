# STM32F303RE Bilgisayar Kontrollü Sinyal Jeneratörü (Aşama 1)

**STM32 NUCLEO-F303RE**, **AD9833** DDS dalga üreteci, **TL074** 4 kanallı analog ön uç ve **ADS1115** 16-bit ADC kullanılarak geliştirilmiş; bilgisayar üzerinden **PyQt5** masaüstü arayüzüyle kontrol edilen ve çıkış genliğini canlı olarak geri bildiren sinyal jeneratörü projesidir.

> **Durum (21.12.2026):** Aşama 1 gerçek donanımda çalışıyor. Frekans ve dalga tipi arayüzden değiştirilebiliyor, ana çıkış (`VOUT`) düzgün.
>
> Osiloskop sekmesi (Bölüm 9) eklendi; derlendi ve benzetimle denendi, gerçek kartta henüz doğrulanmadı.

---

## 1. Sistem Özellikleri (Aşama 1)

* **Frekans Aralığı:** `0.1 Hz` – `12.5 MHz` (AD9833 25 MHz osilatör; TL074 analog katı için temiz bant ~`200 kHz` altı; `0.1 Hz` civarında gerçek frekans `0.093 Hz` adımlarla değişir)
* **Dalga Formları:** Sinüs (`SIN`), Üçgen (`TRI`), Kare (`SQR`)
* **Çıkış Kontrolü:** Yazılımsal açma/kapama (güvenli açılış: `1 kHz`, `SIN`, `OUT = 0` uyku modu)
* **Genlik Ayarı:** 10 kΩ manuel potansiyometre + 11× analog yükseltici (sinüs/üçgende `0 – ~6.6 Vpp`)
* **Canlı Genlik Ölçümü:** TL074 tepe dedektörü + ADS1115 üzerinden 200 ms periyotla `Vpp`, `Vpeak` ve `ADS_IN` telemetrisi (`Vrms` arayüzde dalga tipine göre hesaplanır)
* **Güvenlik:** `ADS_IN >= 3.20 V` aşırı gerilim uyarısı, ADS1115 I2C kopma tespiti ve otomatik yeniden bağlanma, sıfırlanan ADS1115'in ayarını otomatik geri yükleme, kare dalga geçiş uyarısı, "çıkış açık ama sinyal yok" uyarısı
* **Kablo Testleri:** Arayüzden kısa devre denetimi (`DIAG`) ve multimetreyle kopuk kablo testi (`TEST`)
* **Osiloskop:** STM32'nin dahili ADC'siyle iki kanallı canlı dalga ekranı, tetikleme, imleç ve otomatik ölçüm

---

## 2. Kullanılan Bileşenler (BOM)

| Bileşen | Görevi / Not |
| :--- | :--- |
| **STM32 NUCLEO-F303RE** | Ana kontrolcü (`STM32F303RET6`, LQFP64, 72 MHz) + ST-Link Virtual COM Port |
| **AD9833 Modülü** | 25 MHz referans osilatörlü SPI programlanabilir dalga formu üreteci |
| **ADS1115 Modülü** | 16-bit I2C ADC (tepe dedektörü DC çıkışını okur, I2C adresi `0x48`) |
| **TL074 (DIP-14)** | 4 kanallı JFET Op-Amp (tampon, 11× yükseltici, tepe dedektörü, ADC tamponu) |
| **10 kΩ Potansiyometre** | Manuel genlik ayarı (sonraki aşamada dijital potansiyometreye geçişe hazır) |
| **Simetrik Güç Kaynağı** | **±9 V** (2× seri 9 V pil) veya **±12 V** çift kanallı laboratuvar kaynağı |
| **Analog Pasif Elemanlar** | AC kuplaj kondansatörü, 11× kazanç dirençleri, tepe dedektörü diyot/RC ağı, 1/2 gerilim bölücü |

---

## 3. Sinyal Zinciri ve Analog Ön Uç Mimarisi

```text
[AD9833 OUT] ──► [AC Kuplaj] ──► [TL074 Ch1: Buffer] ──► [10 kΩ Pot] ──► [TL074 Ch2: 11x Kazanç] ──► VOUT
                                                                                                       │
[ADS1115 A0] ◄── [TL074 Ch4: ADC Buffer] ◄── [1/2 Gerilim Bölücü] ◄── [TL074 Ch3: Peak Detector] ◄─────┘
```

### TL074 Kanal Görevleri ve Besleme
* **Besleme (DIP-14):** **Pin 4 → `+V`** (`+9 V` / `+12 V`), **Pin 11 → `-V`** (`-9 V` / `-12 V`).
* **Kanal 1 (Giriş Tamponu):** AD9833 çıkışındaki DC ofset AC kuplaj ile kaldırıldıktan sonra sinyali tamponlar ve 10 kΩ potansiyometreyi sürer.
* **Kanal 2 (Çıkış Yükselticisi — 11×):** Pot orta ucundan gelen sinyali 11× yükselterek ana çıkışa (`VOUT`) verir.
* **Kanal 3 (Tepe Dedektörü / Peak Detector):** `VOUT` sinyalinin pozitif tepe değerini (`Vpeak`) DC gerilime dönüştürür.
* **Kanal 4 (ADS1115 Giriş Tamponu):** 1/2 bölücüden geçen DC gerilimi tamponlayarak `ADS1115 A0` pinine güvenli aralıkta (`< 3.3 V`) iletir (`Vpeak = 2 × Vads`, `Vpp = 2 × Vpeak`).

### Topraklama (GND) Kuralı
* Simetrik güç kaynağının orta ucu (**0 V**), **Nucleo `GND`**, **AD9833 `AGND` + `DGND`** ve **ADS1115 `GND`** hatları breadboard üzerinde **tek bir ortak 0 V/GND düğümünde** birleştirilir.

---

## 4. Pin Bağlantı Tabloları

### 4.1 STM32 ↔ AD9833 (yazılımsal SPI, `GPIO`)

| AD9833 Pini | STM32 Pini | Nucleo Etiketi | Açıklama |
| :--- | :--- | :--- | :--- |
| **`SCLK`** | `PA5` | `D13` | Saat hattı, boşta `3.3 V` *(Nucleo `LD2` LED'i bu pine bağlıdır)* |
| **`SDATA`** | `PA7` | `D11` | Veri hattı |
| **`FSYNC`** | `PA4` | `A2` | Çerçeve seçimi, boşta `3.3 V` *(Dikkat: `D4` pini `PB5`'tir, kullanılmaz)* |
| **`VCC`** | `3V3` | `3V3` | 3.3 V besleme |
| **`AGND` / `DGND`** | `GND` | `GND` | Ortak 0 V/GND hattı |

### 4.2 STM32 ↔ ADS1115 (`I2C1`)

| ADS1115 Pini | STM32 Pini | Nucleo Etiketi | Açıklama |
| :--- | :--- | :--- | :--- |
| **`SCL`** | `PB8` | `D15` | `I2C1_SCL` |
| **`SDA`** | `PB9` | `D14` | `I2C1_SDA` |
| **`VDD`** | `3V3` | `3V3` | 3.3 V besleme |
| **`GND`** | `GND` | `GND` | Ortak 0 V/GND hattı |
| **`ADDR`** | `GND` | `GND` | 7-bit I2C adresi `0x48` (HAL 8-bit: `0x90`) |
| **`A0` (`AIN0`)** | — | — | TL074 Kanal 4 çıkışı (`ADS_IN`, maks. `< 3.3 V`) |

### 4.3 STM32 ↔ Osiloskop Girişleri (`ADC1`)

| Kanal | STM32 Pini | Nucleo Etiketi | Kullanım |
| :--- | :--- | :--- | :--- |
| **CH1** | `PA0` | `A0` | `VOUT` (ADS1115'in `A0` piniyle karıştırma) |
| **CH2** | `PA1` | `A1` | İsteğe bağlı, ör. RC devresi çıkışı |

**Pinlere doğrudan sinyal bağlanmaz.** Araya LabBoard osiloskop ön katı (TL072'li kart) girer:

| Kart Ucu | Bağlantı |
| :--- | :--- |
| `X1-1` / `X1-3` | `+V` / `-V` (±9 V veya ±12 V) |
| `X1-2` | Ortak GND |
| `X1-7` | Nucleo `3V3` |
| `X1-8` / `X1-9` | Nucleo `A0` / `A1` |
| `J1-1` / `J2-1` | CH1 / CH2 ölçüm noktası |

* Kart çıkışı: `1.624 V + 0.1477 × giriş`. Ölçüm aralığı yaklaşık `-11 V` – `+11.3 V`, giriş direnci yaklaşık `1 MΩ`.
* Giriş GND'deyken `X1-8` ve `X1-9` yaklaşık `1.62 V` olmalıdır; `A0`/`A1`'i takmadan önce multimetreyle doğrula.
* Eski üç dirençli giriş (10 kΩ + 2 × 2.2 kΩ) sökülmelidir. O girişin panel kodu `yedek/osiloskop_3direnc.py` dosyasındadır.

### 4.4 STM32 ↔ PC (`USART2` & `SWD`)

| Çevre Birimi | STM32 Pini | Açıklama |
| :--- | :--- | :--- |
| **`USART2_TX` / `RX`** | `PA2` / `PA3` | ST-Link dahili Virtual COM Port (`115200 baud`, 8-N-1) |
| **`SWDIO` / `SWCLK`** | `PA13` / `PA14` | Serial Wire Debug (ST-Link programlama) |
| **`HSE_IN` / `OUT`** | `PF0` / `PF1` | ST-Link 8 MHz `HSE BYPASS` saat girişi |

---

## 5. STM32CubeMX Yapılandırması

* **IDE / Araçlar:** STM32CubeMX + STM32CubeIDE `2.3.0` (Toolchain: `STM32CubeIDE`)
* **Saat (Clock Configuration):**
  * `RCC` → HSE: **BYPASS Clock Source** (8 MHz), PLL Source: **HSE**, PLLMUL: **×9**
  * `SYSCLK` / `HCLK` / `AHB` = **72 MHz**
  * `APB1 (PCLK1)` = **36 MHz** (Timer: **72 MHz**)
  * `APB2 (PCLK2)` = **72 MHz** (Timer: **72 MHz**)
  * `I2C1` Clock Source = **HSI** (8 MHz), `USART2` Clock Source = **PCLK1**
* **SYS:** Debug = **Serial Wire**
* **SPI1:** Mode = **Transmit Only Master** (veya 2-Lines Master), Data Size = **16 Bits**, First Bit = **MSB First**, Prescaler = **32** (`2.25 MHz`), `CPOL` = **High**, `CPHA` = **1 Edge**, `NSS` = **Software**
  * Not: Bu ayarlar yalnızca CubeMX'in ürettiği kod içindir. `main.c` açılışta SPI1'i bırakır ve aynı pinleri (`PA4`, `PA5`, `PA7`) yazılımdan, yavaş hızda sürer. Uzun jumper kablolarda daha güvenilirdir; CubeMX ayarını değiştirmek gerekmez.
* **GPIO:** `PA4` → `GPIO_Output`, Output Level = **High**, Push-Pull, No Pull
* **I2C1:** Mode = **I2C** (Standard Mode, `100 kHz`), pinler **`PB8` / `PB9`**
* **USART2:** Mode = **Asynchronous**, `115200` baud, 8-N-1, **NVIC: `USART2 global interrupt` = Enabled**

---

## 6. UART Haberleşme Protokolü

* **Ayarlar:** `115200 baud`, 8 veri biti, parite yok, 1 stop biti (`\n` satır sonu).
* Komutlar büyük/küçük harf duyarsızdır.

### PC → STM32 Komutları

| Komut | Açıklama | Başarılı Cevap | Hata Cevabı |
| :--- | :--- | :--- | :--- |
| `PING` | Bağlantı doğrulama | `PONG:SIGGEN_V1` | — |
| `FREQ:<Hz>` | Frekans ayarla (`0.1` – `12500000.0`) | `OK:FREQ` | `ERR:FREQ_RANGE` |
| `WAVE:<tip>` | Dalga tipi: `SIN`, `TRI`, `SQR` | `OK:WAVE` | `ERR:WAVE_TYPE` |
| `OUT:<0\|1>` | Çıkışı kapat (`0`) / aç (`1`) | `OK:OUT` | `ERR:OUT_VAL` |
| `DIAG` | Kısa devre ve ADS1115 denetimi | `DIAG:FSYNC=OK,SCLK=OK,...` | — |
| `TEST:<0\|1>` | AD9833 pinlerini saniyede bir 0 / 3.3 V yapar (multimetreyle kablo testi, en çok 2 dk) | `OK:TEST` | — |
| `BODE:<B, P, S veya X>,...` | Panelin Bode taramasını telefona aktarır (yalnızca USB'den); tarama sürerken telefondan gelen `FREQ`, `WAVE`, `OUT`, `TEST` komutları `ERR:BUSY` alır | `OK:BODE` | — |
| `SCP:0` | Osiloskopu durdur | `OK:SCP` | — |
| `SCP:<mod>,<maske>,<aralık>,<kaynak>,<kenar>,<seviye>,<ön>` | Osiloskopu başlat (Bölüm 9) | `OK:SCP` | `ERR:SCP_ARG` |
| `AMP:<değer>` | İleri aşama (dijital pot için ayrıldı) | — | `ERR:MANUAL_POT` |
| `MODE:<mod>` | İleri aşama (DMM için ayrıldı) | — | `ERR:ONLY_GEN` |

### STM32 → PC Periyodik Telemetri (`200 ms`)

```text
STAT:F=1000.0,W=SIN,OUT=1,VADS_MV=1650,VPEAK_MV=3300,VPP_MV=6600,WARN=0
```

* **`WARN` Bit Maskesi:**
  * `0`: Normal
  * `Bit 0 (1)`: Aşırı gerilim (`VADS_MV >= 3200 mV`)
  * `Bit 1 (2)`: ADS1115 I2C iletişim hatası

### `DIAG` Cevabı

```text
DIAG:FSYNC=OK,SCLK=OK,SDATA=OK,ADS=1,CFG=4283,RAW=13200,REINIT=0
```

* **`FSYNC` / `SCLK` / `SDATA`:** `OK`, `GND` (GND'ye kısa devre) veya `3V3` (3.3 V'a kısa devre). Kopuk kabloyu göremez.
* **`ADS`:** ADS1115 cevap veriyorsa `1`. **`CFG`:** ayar kaydı; en üst bit dışında `4283` olmalı.
* **`RAW`:** son ham ölçüm (`1` = `0.125 mV`). **`REINIT`:** ADS1115 ayarının kaç kez bozulmuş bulunduğu; artıyorsa besleme kablosu temassız olabilir.
* `TEST:1` süresi dolunca kart kendiliğinden `TEST:END` gönderir.

### Kartın Davranışı
* `OK:FREQ`, `OK:WAVE` ve `OK:OUT`, komutun STM32'de işlendiğini gösterir. AD9833 geri okunamadığı için sinyalin gerçekten değiştiği `VOUT`'tan doğrulanır.
* AD9833 ayarları saniyede bir yeniden yazılır; modül anlık sıfırlansa da ayarlar geri gelir.
* Çıkış açıkken frekans ve dalga tipi, AD9833 sıfırlanmadan değiştirilir.
* Arayüzü kapatmak çıkışı kapatmaz; kart son ayarla çalışmaya devam eder.
* Kart aynı anda tek komut tutar. Arayüz bu yüzden cevabı bekler, cevap gelmezse komutu en fazla 3 kez dener.

---

## 7. Yazılım Kurulumu ve Çalıştırma

### STM32 Firmware
1. Projeyi **STM32CubeIDE** içine aktar ve `Core/Src/main.c` kodunu derle (**Build**).
2. Nucleo kartını USB ile bağlayıp **Run ▶** ile yükle *(Debug ile yüklediysen işlemciyi çalıştırmak için `F8` Resume bas veya Debug'ı kapatıp siyah `RESET` butonuna bas)*.

### Python Masaüstü Arayüzü (`siggen_ui.py`)
1. Gerekli kütüphaneleri kur:
   ```bash
   pip install PyQt5 pyserial
   ```
2. Arayüzü başlat:
   ```bash
   cd python_arayüz
   python siggen_ui.py
   ```
3. Üst menüden **`STMicroelectronics STLink Virtual COM Port (COMx)`** portunu seçip **Bağlan** butonuna tıkla. Durum etiketi **Bağlı** olduğunda sistem hazırdır (ayrıntı için **Seri günlüğü göster**).
4. Frekansı yaz, birimini seç ve **Uygula**'ya (veya Enter'a) bas. Ondalık için nokta da virgül de kullanılabilir (`2.5` = `2,5`); `1.500` değeri `1,5` olarak okunur. Hazır değerler, `−`/`+` ve kaydırıcı hemen uygulanır.
5. **Çıkış KAPALI — aç** düğmesine bas. Kart her açılışta çıkış kapalı başlar.

### Klasör Yapısı

| Yol | İçerik |
| :--- | :--- |
| `Core/Src/main.c` | STM32 uygulama kodu |
| `python_arayüz/siggen_ui.py` | Güncel masaüstü arayüzü |
| `python_arayüz/osiloskop.py` | Osiloskop sekmesi (`siggen_ui.py` ile aynı klasörde durmalı) |
| `python_arayüz/dedektif.py`, `python_arayüz/dedektif_analiz.py` | Devre Dedektifi sekmesi: ekran ve hesaplar (`siggen_ui.py` ile aynı klasörde durmalı) |
| `python_arayüz/siggen_ui_eski.py` | Arayüzün önceki sürümü (yedek) |
| `yedek/main_eski.c.txt` | STM32 kodunun ilk sürümü (yedek) |
| `yedek/main_asama1.c.txt`, `yedek/siggen_ui_asama1.py` | Osiloskop eklenmeden önceki çalışan sürüm (yedek) |

---

## 8. Test Noktaları, Güvenlik ve Kalibrasyon

### Osiloskop Test Noktaları (`1 kHz`, `SIN`, `OUT:1`, Prob `10X`, `DC Coupling`)

| Sıra | Ölçüm Noktası | Beklenen Sinyal |
| :--- | :--- | :--- |
| **1** | AD9833 `OUT` pini | ~`0.6 Vpp` sinüs (~`+0.3 V` DC ofsetli) |
| **2** | 10 kΩ pot orta bacağı | `0 V` merkezli, `0 – 0.6 Vpp` sinüs |
| **3** | Ana Çıkış (`VOUT` — TL074 Ch2) | `0 V` merkezli, pot sondayken ~`6.6 Vpp` sinüs |
| **4** | `ADS_IN` / ADS1115 `A0` (TL074 Ch4) | Düz DC voltaj (pot sondayken ~`1.65 V DC`, daima `< 3.3 V`) |

### Güvenlik Notları
* **Kare Dalga (`SQR`):** AD9833 kare dalgada ~`3.3 Vpp` üretir. `SQR` moduna geçmeden önce 10 kΩ potu **%30'un altına** kıs (`ADS_IN` ≈ `9.1 V × pot oranı`; `3.2 V` sınırına yaklaşık %35'te ulaşılır). Pot yarıdayken `ADS_IN` ucu `3.3 V` sınırını aşar ve ADS1115 zarar görebilir. Yazılım yalnızca uyarır, çıkışı kapatmaz.
* **TL074 Besleme:** Pin 4 (`+V`) ve Pin 11 (`-V`) kutuplarını enerji vermeden önce mutlaka kontrol et.

### Genlik Kalibrasyonu
Osiloskopta ölçülen gerçek `Vpp` ile arayüzdeki `Vpp` arasında sabit bir sapma varsa `Core/Src/main.c` içindeki şu sabiti güncelle:

```c
#define V_CAL_SCALE_PERMILLE  1000  /* Yeni değer = round(1000 * Vpp_gerçek / Vpp_arayüz) */
```

---

## 9. Osiloskop

### Kullanım
1. Arayüzde bağlan, **Osiloskop** sekmesine geç.
2. İlk kullanımda jeneratör çıkışını kapat, **Sıfır ayarı**'na bas. CH2 açıksa girişi de `0 V`'ta olmalıdır. Direnç toleransından gelen kayma düzelir ve `osiloskop_ayar.ini` dosyasında saklanır.
3. Çıkışı aç, **Oto ayar**'a bas.

* **Düğmeler:** Fare tekerleği, yukarı/aşağı sürükleme veya ok tuşlarıyla döner. Konum düğmelerinde çift tık ortalar.
* **Ekran:** Sağdaki turuncu ok tetik seviyesidir, soldaki oklar kanal konumudur; ikisi de sürüklenir. Ekranı yatay sürüklemek dalgayı kaydırır, tekerlek zaman ölçeğini değiştirir.
* **Oto / Normal:** Oto, tetik olmasa da çizer. Normal, yalnızca tetik gelince çizer. **Tek**, bir görüntü yakalayıp durur.
* **İki kanal:** CH2 açılınca CH2/CH1 kazancı ve faz farkı da gösterilir.

### Sınırlar
* Tek kanalda en çok `2 MS/s`, iki kanalda kanal başına `1 MS/s`. Yaklaşık `100 kHz`'e kadar kullan; üstünde dalga biçimi güvenilir değildir.
* Zaman ölçeği `5 µs` – `100 ms` / bölme, gerilim adımı yaklaşık `5.5 mV`. Ekran saniyede en çok 8 kez (iki kanalda 5) yenilenir.
* Zaman ölçeği sinyale göre çok yavaşsa yanlış frekans görünür (örtüşme). Şüphede **Oto ayar**'a bas.
* Giriş katındaki dirençler farklıysa `osiloskop.py` başındaki `R_IN`, `R_UP` ve `R_DOWN` değerlerini değiştir.

### `SCP` Parametreleri
* **mod:** `1` oto, `2` normal, `3` tek. **maske:** `1` CH1, `2` CH2, `3` ikisi. **aralık:** örnekleme aralığı, `1/72 MHz` cinsinden (tek kanalda en az `36`, ikide `72`, en çok `720000`).
* **kaynak:** tetik kanalı `1`/`2`. **kenar:** `0` yükselen, `1` düşen. **seviye:** ham ADC değeri `0`–`4095`. **ön:** tetikten önceki nokta sayısı `1`–`499`.
* Kart `SCOPE:<aralık>,<maske>,<ön>,<tetik>:<veri>` gönderir. Kanal başına 500 örnek vardır; her örnek iki karakterdir: `'0' + üst 6 bit`, `'0' + alt 6 bit`.
* `TIM2`, `ADC1` ve `DMA1 Kanal 1` kullanılır. `main.c` bunları doğrudan kurar; CubeMX'te bir şey açmak gerekmez.

---

## 10. Sorun Giderme

Önce arayüzde **Seri günlüğü göster**'e basıp **Bağlantı testi**'ni çalıştır. Kablolara dokunmadan önce USB'yi ve simetrik beslemeyi kes.

| Belirti | Bakılacak yer |
| :--- | :--- |
| Frekans/dalga tipi osiloskopta değişmiyor | Çıkış açık mı? `FSYNC` → `A2`, `SCLK` → `D13`, `SDATA` → `D11` doğru mu? **Multimetre testi başlat**: üç pin de AD9833 modülünde saniyede bir `0` / `3.3 V` arasında değişmeli |
| Gerilim hep `0.00 V` | Önce AD9833 `OUT`, sonra `VOUT`. İkisi de düzgünse tepe dedektörü, bölücü ve `A0` kablosu |
| "ADS1115 bulunamadı" uyarısı | `PB8` / `PB9`, `VDD`, `GND` ve `ADDR` bağlantıları |
| AD9833 `OUT` düzgün, `VOUT`'ta yalnızca parazit | TL074 pin 4 / pin 11 beslemesi, ortak GND, pot kablosu, Kanal 1 `+` girişinden GND'ye direnç (ör. `100 kΩ`), pin 4–GND ve pin 11–GND arasına `100 nF` |
| Osiloskop sekmesi "yeni STM32 kodunu yükle" diyor | Karttaki kod eski; `main.c`'yi derleyip yükle |
| Osiloskopta dalga yok, voltaj kartları normal | `A0` kablosu ve osiloskop kartı; çıkış kapalıyken `X1-8` yaklaşık `1.62 V` olmalı |
| `VOUT`'ta 50 Hz | GND bağlantısı veya boşta kalan giriş |

`VOUT` sorununda sinyali sırayla izle: TL074 pin 3 → pin 1 → pin 5 → pin 7 (kanallar standart sırayla bağlıysa). Sinyalin kaybolduğu ilk nokta arızanın yeridir.

---

## 11. Yol Haritası (Sonraki Aşamalar)

* [ ] 10 kΩ manuel potansiyometrenin SPI dijital potansiyometre ile değiştirilmesi (`AMP:` komutu)
* [ ] Dijital Multimetre (DMM) ölçüm modu (`MODE:DMM`)
* [x] STM32 dahili hızlı ADC + DMA ile osiloskop (`SCP` komutu, **Osiloskop** sekmesi)
* [x] Frekans taramasıyla otomatik Bode grafiği ve devre tanıma (**Dedektif** sekmesi; gerçek kartta henüz denenmedi)

---

## 12. Devre Dedektifi

Bağlanan pasif devreyi frekans taramasıyla ölçer, Bode grafiğini çizer, devrenin türünü ve eleman değerlerini tahmin eder. STM32 kodunda değişiklik gerekmez; osiloskoplu kod (`SCP` komutu) yüklü olmalıdır.

> Yalnızca sanal kartla denendi, gerçek donanımda henüz doğrulanmadı.

### Bağlantı

| Nereden | Nereye |
| :--- | :--- |
| `VOUT` (TL074 pin 7) | Devrenin girişi **ve** `J1-1` (CH1) |
| Devrenin çıkışı | `J2-1` (CH2) |
| Devrenin GND'si | Ortak GND |

`A0` / `A1`'e doğrudan bağlama. Devrede kendi gerilimi olan eleman (pil vb.) olmamalı; `VOUT`'un gördüğü direnç en az `1 kΩ` olsun.

### Kullanım
1. Potla genliği yaklaşık 2–4 Vpp yap.
2. **Dedektif** sekmesinde **Taramayı başlat**'a bas. Panel ne taktığını sorar: direnci, kondansatörü veya bobini seç; değeri listeden al ya da yaz (`10k`, `4k7`, `100n`, `2,2m`).
3. **Bode'u çiz ve bul**'a bas; Bode diyagramı çizilir, diğer elemanın değeri bulunur. Seçimi tarama bitince de değiştirebilirsin. `5 Hz – 100 kHz` taraması yaklaşık 30 saniye sürer. Rezonans varsa çevresine kendiliğinden ek nokta konur.
4. Aynı eğriyi birden çok devre verebilir; **Diğer olasılık** ötekini gösterir.

* Tarama sinüse geçer ve çıkışı kendisi açar; bitince frekansı ve çıkışı eski haline döndürür. Kare dalgadaysan güvenlik için sinüste kalır.
* **Kablo ayarı** isteğe bağlıdır: `J1-1` ve `J2-1`'i birlikte `VOUT`'a bağlayıp bas. İki kanalın farkı `dedektif_ayar.json` dosyasına yazılır ve sonraki taramalardan çıkarılır.
* **CSV kaydet**, ölçülen noktaları Excel'de açılacak biçimde yazar.

### Tanıdığı devreler
Düz bağlantı, direnç bölücü, RC/RL alçak ve yüksek geçiren, iki katlı RC, RC/RLC bant geçiren, RLC alçak/yüksek geçiren, çentik, öne geçiren (lead) ve geciktiren (lag).

### Sınırlar
* Eleman değerleri için en az bir eleman bilinmelidir; eğri tek başına R ve C'yi ayıramaz.
* CH2'de `4 mV`'un altındaki noktalar hesaba katılmaz.
* `200 pF` altındaki kapasitelerde kartın ve breadboard'un kendi kapasitesi sonucu bozar.
