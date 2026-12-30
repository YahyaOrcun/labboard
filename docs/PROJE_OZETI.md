# Bilgisayar Kontrollü Sinyal Jeneratörü ve Osiloskop

STM32 NUCLEO-F303RE ile yapılmış, bilgisayardaki Python panelinden yönetilen bir sinyal jeneratörü ve iki kanallı osiloskop. Bu dosya neler yaptığımızı ve her şeyin nereye bağlandığını anlatır.

| Bölüm | Durum |
| :--- | :--- |
| Sinyal jeneratörü | Gerçek donanımda çalıştı |
| Genlik ölçümü (ADS1115) | Gerçek donanımda çalıştı |
| Paneldeki osiloskop | İlk (dirençli) giriş devresiyle, gerçek sinyalde çalıştı |
| Osiloskop ön kat kartı (TL072) | Kuruldu, hataları giderildi, DC çalışma noktaları ölçüldü. Sinyalle ve panelle denenmedi |

---

## 1. Genel yapı

```text
                        ┌────────────── Bilgisayar (Python paneli) ──────────────┐
                        │            USB, 115200 baud seri haberleşme            │
                        └───────────────────────────┬────────────────────────────┘
                                                    │
                                          STM32 NUCLEO-F303RE
                      SPI │                     I2C │                  ADC │ A0, A1
                          ▼                         ▲                      ▲
                       AD9833                    ADS1115          Osiloskop kartı (TL072)
                          │                         ▲                      ▲
                          ▼                         │                      │
             TL074: tampon ► pot ► 11x ──► VOUT ──► tepe dedektörü         │
                                            └──────────────────────────────┘
```

- **AD9833** dalgayı üretir: sinüs, üçgen, kare.
- **TL074** sinyali tamponlar, 11 kat büyütür ve tepe değerini DC gerilime çevirir.
- **ADS1115** bu DC gerilimi okur, panelde Vpp olarak görünür.
- **Osiloskop kartı** ölçülen sinyali STM32'nin okuyabileceği 0–3,3 V aralığına taşır.

---

## 2. Yaptıklarımız

1. **Jeneratörü çalıştırdık.** Panelden frekans ve dalga tipi değişmiyordu. STM32 kodunda AD9833 haberleşmesini yazılımdan ve yavaş hızda sürülen SPI'a çevirdik. Artık frekans, dalga tipi ve çıkış panelden değişiyor.
2. **Paneli yeniledik.** Daha düzenli bir ekran, canlı gerilim değerleri, seri günlük, bağlantı testi ve multimetreyle kablo testi ekledik.
3. **Panele osiloskop ekledik.** STM32'nin dahili ADC'si sinyali örnekler, panel çizer. İlk denemede giriş devresi kanal başına üç dirençti (10 kΩ + 2 × 2,2 kΩ). Bu haliyle 500 Hz'lik, yaklaşık 2,15 Vpp sinyali panelde gördük.
4. **Osiloskop ön kat kartını kurduk.** Dirençli girişin yerine 1 MΩ girişli, TL072 tamponlu LabBoard osiloskop katını lehimledik.
5. **Kodu yeni karta uyarladık.** Paneldeki giriş dirençlerini kartın değerlerine göre değiştirdik ve benzetimle test ettik. STM32 kodunda değişiklik gerekmedi.
6. **Kartı aşama aşama test ettik.** Bulduğumuz hataları düzelttik (Bölüm 6).

---

## 3. Sinyal jeneratörü bağlantıları

### 3.1 Besleme ve GND

| Hat | Nereye |
| :--- | :--- |
| +9 V | TL074 pin 4 |
| −9 V | TL074 pin 11 |
| 0 V | Ortak GND |
| Nucleo 3V3 | AD9833 VCC, ADS1115 VDD |

Güç kaynağının 0 V'u, Nucleo GND, AD9833 (AGND + DGND) ve ADS1115 GND **tek bir ortak noktada** birleşir.

Besleme kondansatörleri:

| Eleman | Değer | Bağlantı |
| :--- | :--- | :--- |
| C3 | 100 nF | TL074 pin 4 – GND |
| C4 | 100 nF | TL074 pin 11 – GND |
| C5 | 10 µF / 25 V | artı bacak +9 V, eksi bacak GND |
| C6 | 10 µF / 25 V | artı bacak GND, eksi bacak −9 V |

### 3.2 Nucleo – AD9833

| AD9833 | Nucleo | STM32 pini |
| :--- | :--- | :--- |
| SCLK | D13 | PA5 |
| SDATA | D11 | PA7 |
| FSYNC | A2 | PA4 |
| VCC | 3V3 | – |
| AGND, DGND | GND | – |
| OUT | C1 üzerinden TL074 pin 3 | – |

### 3.3 Nucleo – ADS1115

| ADS1115 | Nucleo | STM32 pini |
| :--- | :--- | :--- |
| SCL | D15 | PB8 |
| SDA | D14 | PB9 |
| VDD | 3V3 | – |
| GND | GND | – |
| ADDR | GND (adres 0x48) | – |
| A0 | R6 üzerinden TL074 pin 14 | – |

> ADS1115'in A0 ucu ile Nucleo'nun A0 pini farklı şeylerdir. Nucleo A0 osiloskop girişidir.

### 3.4 TL074 devresi

| Kanal | Bacaklar | Görev | Elemanlar |
| :--- | :--- | :--- | :--- |
| 1 | 3 (+), 2 (−), 1 (çıkış) | Giriş tamponu | C1 = 10 µF AD9833 OUT ile pin 3 arasında seri; R1 = 100 kΩ pin 3 – GND; pin 2, pin 1'e bağlı |
| 2 | 5 (+), 6 (−), 7 (çıkış) | 11 kat yükseltici | RV1 = 10 kΩ pot: üst uç pin 1, alt uç GND, orta uç pin 5; R2 = 1 kΩ pin 6 – GND; R3 = 10 kΩ pin 7 – pin 6 |
| 3 | 10 (+), 9 (−), 8 (çıkış) | Tepe dedektörü | pin 10 VOUT'a; D1 (1N4148) anot pin 8, katot V_PEAK; pin 9 V_PEAK'e; C2 = 1 µF V_PEAK – GND |
| 4 | 12 (+), 13 (−), 14 (çıkış) | ADC tamponu | R4 = 100 kΩ V_PEAK – pin 12; R5 = 100 kΩ pin 12 – GND; pin 13, pin 14'e bağlı; R6 = 1 kΩ pin 14 – ADS1115 A0 |

- **VOUT = TL074 pin 7.** Ana çıkış budur.
- Kazanç: `1 + R3/R2 = 11`
- ADS1115 tepe değerinin yarısını okur: `Vpeak = 2 × Vads`, `Vpp = 4 × Vads`
- İsteğe bağlı parçalar: çıkışa seri 47 Ω; ADS1115 A0 – GND arasına 3,3 V Zener (D2, katot A0 tarafında).

---

## 4. Osiloskop ön kat kartı

STM32'nin ADC girişi yalnızca 0–3,3 V okuyabilir. Kart, giriş sinyalini küçültür ve ortasını yaklaşık 1,62 V'a kaydırır:

```text
V_ADC = 1,624 V + 0,1477 × V_giriş
```

| Girişteki gerilim | Nucleo'ya giden gerilim |
| :--- | :--- |
| −9 V | 0,30 V |
| 0 V | 1,62 V |
| +9 V | 2,95 V |

Giriş direnci yaklaşık 1 MΩ, ölçüm aralığı yaklaşık −11 V ile +11,3 V arasıdır.

### 4.1 X1 soketi

| X1 pini | Hat | Bağlanacağı yer |
| :--- | :--- | :--- |
| 1 | +V | +9 V |
| 2, 4, 6 | GND | Ortak GND |
| 3 | −V | −9 V |
| 5 | +5 V | Boş (kullanılmıyor) |
| 7 | 3V3 | Nucleo 3V3 |
| 8 | SCOPE_CH1 | Nucleo A0 (PA0) |
| 9 | SCOPE_CH2 | Nucleo A1 (PA1) |
| 10–14 | – | Boş |

Sokete üstten bakınca tek numaralar sol, çift numaralar sağ sütundadır.

### 4.2 Giriş klemensleri

| Uç | Görev |
| :--- | :--- |
| J1-1 | CH1 girişi |
| J1-2 | GND |
| J2-1 | CH2 girişi |
| J2-2 | GND |

Kullanılmayan kanalın girişi GND'ye bağlanır.

### 4.3 Kart içi devre

İki kanal aynıdır.

```text
J1-1 ──[R1 1M ∥ C1 22p]──┬── TL072 (+) ─► tampon ──[R6 1k]──┬── X1-8
                         │                                  │
         3V3 ──[R2+R3]───┤                        D1a ► 3V3 │ D1b ◄ GND
         GND ──[R4 ∥ R5]─┤
         GND ──[C2 ∥ C3]─┘
```

| Görev | CH1 | CH2 | Değer |
| :--- | :--- | :--- | :--- |
| Giriş direnci | R1 | R21 | 1 MΩ |
| 3V3'e (seri) | R2 + R3 | R22 + R23 | 150 kΩ + 150 kΩ |
| GND'ye (paralel) | R4, R5 | R24, R25 | 820 kΩ, 820 kΩ |
| Çıkış direnci | R6 | R26 | 1 kΩ |
| Girişe paralel | C1 | C21 | 22 pF |
| GND'ye | C2, C3 | C22, C23 | 100 pF, 22 pF |
| Koruma diyotları | D1a, D1b | D2a, D2b | 3V3'e ve GND'ye |

Besleme kondansatörleri: C41, C42 = 100 nF; C43, C44 = 10 µF / 25 V.

### 4.4 TL072 bacakları

| Bacak | Hat |
| :--- | :--- |
| 1, 2 | CH1 tampon çıkışı |
| 3 | CH1 girişi (bölücüden sonra) |
| 4 | −V |
| 5 | CH2 girişi (bölücüden sonra) |
| 6, 7 | CH2 tampon çıkışı |
| 8 | +V |

### 4.5 T1–T4 bağlantıları

Çizimde köprü teli olan bu dört hattı biz lehim yolu olarak çektik.

| Köprü | Hat | Nereden – nereye |
| :--- | :--- | :--- |
| T1 | +V | K19·S9 – K30·S9 |
| T2 | SCOPE_CH2 | K26·S11 – K26·S15 |
| T3 | CH2 bölücü çıkışı | K12·S13 – K20·S13 |
| T4 | −V | K15·S13 – K28·S13 |

---

## 5. RC devresi ölçümü için planlanan bağlantı

R = 10 kΩ, C = 1 µF. Kesim frekansı yaklaşık 16 Hz.

```text
VOUT ──┬──[10 kΩ]──┬──[1 µF]── GND
       │           │
     J1-1        J2-1
     (CH1)       (CH2)
```

Kartla beklenen değerler (hesap, henüz ölçülmedi):

| Frekans | Çıkış / giriş | Faz farkı |
| :--- | :--- | :--- |
| 10 Hz | 0,84 | −32° |
| 16 Hz | 0,70 | −45° |
| 100 Hz | 0,16 | −81° |

---

## 6. Osiloskop kartında yaptığımız testler

### Bulup düzelttiğimiz hatalar

| Belirti | Neden |
| :--- | :--- |
| Güç kaynağının bir tarafı yükselmiyordu | Kontrolde eksi besleme hattında lehimlenmemiş bir nokta bulundu |
| J2-1 ile TL072 pin 5 arası açık devre | T3 bağlantısı eksikti |
| X1-8 ile X1-9 ötüyordu | İki çıkış arasında kısa devre |
| Pin 3 ve pin 5 önce 0 V okundu, sonra düzeldi | Kesinleşmedi; büyük olasılıkla soğuk lehim |

### Son ölçümler (girişler GND'de)

| Nokta | Beklenen | Ölçülen |
| :--- | :--- | :--- |
| X1-7 | 3,3 V | 3,3 V |
| TL072 pin 8 / pin 4 | +V / −V | Normal |
| R2 (CH1_A tarafı) | 1,62 V | 1,6 V |
| TL072 pin 3 | 1,62 V | 1,56 V |
| TL072 pin 5 | 1,62 V | 1,6 V |
| TL072 pin 1 / pin 7 | 1,62 V | 1,6 V |

Küçük farklar direnç toleransından ve multimetrenin devreyi yüklemesinden gelebilir.

---

## 7. Yazılım

| Dosya | Görev |
| :--- | :--- |
| `Core/Src/main.c` | STM32 kodu: AD9833, ADS1115, osiloskop, seri haberleşme |
| `python_arayüz/siggen_ui.py` | Ana panel |
| `python_arayüz/osiloskop.py` | Osiloskop sekmesi |
| `yedek/` | Önceki çalışan sürümler |
| `README.txt` | Seri komutlar, CubeMX ayarları ve sorun giderme |

### Paneli çalıştırma

```powershell
pip install PyQt5 pyserial
```

```powershell
python "python_arayüz\siggen_ui.py"
```

1. STLink Virtual COM Port'u seçip **Bağlan**'a bas.
2. Frekansı ve dalga tipini seç, **Çıkış KAPALI — aç** düğmesine bas.
3. **Osiloskop** sekmesinde, çıkış kapalı ve girişler 0 V'tayken bir kez **Sıfır ayarı** yap.
4. Çıkışı açıp **Oto ayar**'a bas.

### Özellikler

**Jeneratör**
- AD9833 ayar aralığı 0,1 Hz – 12,5 MHz. TL074 katı için yaklaşık 200 kHz altı uygundur.
- Sinüs, üçgen, kare. Sinüs ve üçgende çıkış yaklaşık 0 – 6,6 Vpp, genlik potla ayarlanır.
- Canlı Vpp, Vpeak ve Vrms.

**Osiloskop**
- İki kanal; tek kanalda en çok 2 MS/s, iki kanalda kanal başına 1 MS/s.
- Yaklaşık 100 kHz'e kadar kullanılabilir.
- Tetikleme (Oto, Normal, Tek), imleç, otomatik ölçüm, iki kanal arasında kazanç ve faz farkı.

---

## 8. Dikkat edilecekler

- Bağlantı değiştirmeden önce hem USB'yi hem ±9 V'u kapat.
- Nucleo A0 ve A1'e doğrudan sinyal bağlama; araya osiloskop kartı girmeli.
- A0 ve A1'i takmadan önce X1-8 ve X1-9'un yaklaşık 1,62 V olduğunu ölç.
- Kare dalgaya geçmeden önce potu %30'un altına kıs. Kare dalga çok daha yüksek genlikli gelir ve ADS1115 girişini zorlayabilir.
