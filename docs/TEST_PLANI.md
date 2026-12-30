# Rapor için yapılacaklar ve test yöntemleri

"Beklenen" yazan sayılar **hesaptır, ölçüm değildir**. Rapora tablolara yazacağın ölçümler girer; beklenenlerle karşılaştırılır.

## Özet liste (bu sırayla yap)

- [ ] **0.** Osiloskoptaki "Giriş ölçüm sınırını aşıyor" sorununu çöz
- [ ] **1.** Multimetreyi kalibre et: gerilim, akım, direnç
- [ ] **2.** Osiloskobu sıfırla, gerçek osiloskopla karşılaştır
- [ ] **3.** Jeneratörün frekans sınırlarını bul: sinüs, üçgen, kare
- [ ] **4.** Vpp ve ortalama hatasını, temiz ölçüm aralığını bul
- [ ] **5.** Dedektifi bilinen devrelerle test et, kısıtlarını yaz
- [ ] **6.** Tablo, grafik ve ekran görüntülerini rapora aktar

**Gerekenler:** gerçek osiloskop ve 10X prob, güvenilir multimetre, ayarlı DC kaynak, dirençler (100 Ω – 220 kΩ), 47 Ω en az 1 W direnç, kutupsuz kondansatörler (10 nF, 100 nF, 1 µF), varsa 10 mH bobin.

## Ortak kurallar

- Her noktayı **5 kez** ölç, ortalamasını tabloya yaz. En büyük ile en küçük arasındaki fark tekrarlanabilirliği gösterir.
- Hata: `% hata = (bizim ölçüm − referans) / referans × 100`
- Referans sıfıra yakınsa yüzde anlamsızdır; farkı volt olarak yaz: `hata = bizim − referans`
- Referans cihazın kendi hatasını da rapora yaz (kılavuzundan). Birçok osiloskobun gerilim doğruluğu yaklaşık %3'tür; bundan küçük farklar "cihazlar uyumlu" demektir.
- Kablo değiştirmeden önce USB'yi ve ±9 V'u kapat.

---

## 0. Ön koşul: osiloskop uyarısı

Bu çözülmeden 2. ve 5. bölüm yapılamaz.

1. USB ve ±9 V kapalıyken A0 ve A1 kablolarını çıkar. J1-1'i VOUT'tan ayır, J1-1 ve J2-1'i GND'ye bağla.
2. Beslemeleri aç. X1-1 = +9 V, X1-3 = −9 V, X1-7 = 3,3 V olmalı.
3. X1-8 ve X1-9 yaklaşık 1,6 V olmalı. Değilse A0/A1'i takma, TL072 ve lehimlere bak.
4. Doğruysa kapat, A0/A1'i tak, yeniden dene.

| X1-1 | X1-3 | X1-7 | X1-8 | X1-9 | Uyarı gitti mi? |
| :--- | :--- | :--- | :--- | :--- | :--- |
| | | | | | |

---

## 1. Multimetre kalibrasyonu

Her ölçüm türü için sıra: **ayarı sil → ham hatayı ölç → sıfırla → kalibre et → yeniden ölç.** Böylece raporda "kalibrasyon öncesi / sonrası" gösterebilirsin.

> "Bu ölçümün ayarını sil" eski kalibrasyonu geri getirilemez şekilde siler. Önce `python_arayüz/multimetre_ayar.ini` dosyasının kopyasını al.

### 1.1 Voltmetre (sınır ±25 V DC)

**Bağlantı:** DC kaynağın + ucu V, − ucu COM. Referans multimetre aynı iki uca paralel.

1. "V gerilim" kipinde ham değerleri tabloya yaz.
2. V ve COM'u birbirine değdir, **Sıfırla**.
3. Kaynağı 10 V yap, **Kalibre et**, referansın gösterdiği değeri gir.
4. Aynı noktaları yeniden ölç. Eksi değerler için uçları ters çevir.

Kalibrasyon tek noktadan çarpan düzeltir. Sonraki hata her noktada benzerse kalibrasyon iyidir, uçlarda büyüyorsa doğrusallık hatası vardır.

| Uygulanan | Referans (V) | Önce (V) | Önce hata | Sonra (V) | Sonra % hata |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 0 V | | | | | (V olarak) |
| 0,5 V | | | | | |
| 1 V | | | | | |
| 5 V | | | | | |
| 10 V | | | | | |
| 20 V | | | | | |
| −5 V | | | | | |
| −10 V | | | | | |

### 1.2 Ampermetre (sigorta 500 mA)

**Bağlantı (hepsi seri):** kaynak + → yük direnci → referans ampermetre → bizim ampermetre → kaynak −. Ampermetreyi kaynağa **paralel bağlama**.

1. Akım uçları boştayken **Sıfırla**.
2. 47 Ω (en az 1 W) ile kaynağı 5 V yap; yaklaşık 105 mA akar. **Kalibre et**, referansı mA olarak gir.
3. Tabloyu doldur. Önce hesapla: `P = I² × R`, direncin gücünü geçme.

| Yaklaşık akım | Örnek yük | Referans (mA) | Önce (mA) | Sonra (mA) | % hata |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 mA | 5 V, 4,7 kΩ | | | | |
| 10 mA | 4,7 V, 470 Ω | | | | |
| 50 mA | 2,35 V, 47 Ω | | | | |
| 100 mA | 4,7 V, 47 Ω | | | | |
| 200 mA | 9,4 V, 47 Ω / 5 W | | | | |

Beklenen: düşük akımda yüzde hata büyür, çünkü şönt gerilimi çok küçüktür (1 mA'de 0,1 mV).

### 1.3 Ohmmetre (kabaca 100 Ω – 200 kΩ, 300 kΩ üstü "OL")

**Bağlantı:** Direnç devreden çıkarılmış olarak Ω ile COM arasına. Referans multimetreyle **ayrı ayrı** ölç, ikisini aynı anda bağlama; ölçüm akımları birbirini bozar.

1. Ω ve COM'u birbirine değdir, **Sıfırla**.
2. 10 kΩ tak, **Kalibre et**, referansın değerini gir.
3. Tabloyu doldur. Referans olarak direncin üstündeki yazıyı değil, multimetrenin gösterdiğini kullan.

| Direnç | Referans | Önce | Sonra | % hata | Hata büyüme katsayısı (hesap) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 100 Ω | | | | | 102 |
| 1 kΩ | | | | | 12 |
| 10 kΩ | | | | | 4 (en iyi) |
| 100 kΩ | | | | | 12 |
| 200–220 kΩ | | | | | 22 |

Katsayı, bölücü geriliminin okunmasındaki hatanın dirence kaç kat yansıdığıdır: `(1 + R/10k)² / (R/10k)`. Bu yüzden 10 kΩ civarı en temiz bölgedir.

**Süreklilik:** 0, 10, 22, 33, 47 Ω dene. Beklenen: 30 Ω altında ses gelir.

---

## 2. Osiloskobumuz ve gerçek osiloskop

**Bağlantı:** VOUT'a aynı anda J1-1 ve gerçek osiloskobun probu. Prob ve cihaz 10X, DC kuplaj. Probu önce cihazın kalibrasyon ucunda ayarla. Toprak klipsi ortak GND'ye.

### 2.1 Hazırlık
1. Çıkış kapalı, J1-1 ve J2-1 GND'deyken **Sıfır ayarı**.
2. Çıkışı aç, **Oto ayar**. İki cihazda da ekranda 3–5 periyot olsun.

### 2.2 Karşılaştırma ölçümü
Sinüs, yaklaşık 4 Vpp. Potu ölçüm boyunca **elleme**.

| Frekans | Vpp gerçek | Vpp bizim | % hata | Vrms gerçek | Vrms bizim | % hata | f gerçek | f bizim | % hata |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 10 Hz | | | | | | | | | |
| 100 Hz | | | | | | | | | |
| 1 kHz | | | | | | | | | |
| 10 kHz | | | | | | | | | |
| 50 kHz | | | | | | | | | |
| 100 kHz | | | | | | | | | |
| 200 kHz | | | | | | | | | |

Beklenen: giriş katındaki kondansatörlerden dolayı 20 kHz üstünde yaklaşık **%3 fazla** okuma. 100 kHz üstünde periyot başına 20'den az örnek kalır, Vpp güvenilmez olur.

### 2.3 Ortalama (DC) doğruluğu
J1-1'i VOUT'tan ayır, DC kaynağa bağla (±9 V içinde). Referans multimetre paralel. −9, −5, −1, 0, 1, 5, 9 V uygula, "Ortalama" değerini yaz.

| Referans (V) | Ortalama CH1 | Hata (V) | Ortalama CH2 | Hata (V) |
| :--- | :--- | :--- | :--- | :--- |
| | | | | |

### 2.4 Gürültü
Girişler GND'deyken Vpp ne gösteriyor? Beklenen en az birkaç adım; bir adım yaklaşık 5,5 mV. Bundan küçük sinyal ölçülemez.

CH1: ______ mV   CH2: ______ mV

### 2.5 Özellik karşılaştırması

| Özellik | Bizim osiloskop | Gerçek osiloskop (modeli: ______) |
| :--- | :--- | :--- |
| Örnekleme hızı | 2 MS/s tek kanal, 1 MS/s iki kanal | |
| Kullanılabilir frekans | yaklaşık 100 kHz (2.2'de doğrula) | |
| Çözünürlük | 12 bit, yaklaşık 5,5 mV | |
| Kayıt uzunluğu | kanal başına 500 nokta | |
| Giriş aralığı | yaklaşık −11 … +11,3 V | |
| Giriş direnci | yaklaşık 1,17 MΩ | |
| Ekran yenileme | en çok 8 / s, iki kanalda 5 / s | |

Aynı sinyalin iki ekrandaki fotoğrafını 1 kHz sinüs, 1 kHz kare ve 100 kHz sinüste çek.

---

## 3. Jeneratörün frekans sınırları

Bu testte **gerçek osiloskobu** kullan. Kendi osiloskobumuz 100 kHz'te kaldığı için jeneratörün sınırını göremez.

**Bağlantı:** Prob VOUT'ta (TL074 pin 7), 10X. Genlik testleri için sinüsü 1 kHz'te 2 Vpp yap, potu elleme.

### 3.1 Sinüs: −3 dB cutoff
1. 1 kHz'teki Vpp'yi `V0` olarak yaz.
2. Frekansı artır. Vpp'nin `0,707 × V0` olduğu frekans **üst cutoff**'tur.
3. Vpp'nin `0,99 × V0` altına indiği frekansı da bul; "genliğin %1 içinde sabit kaldığı" sınır budur.
4. Büyük sinyali görmek için potu sonuna aç (yaklaşık 6,6 Vpp) ve 100–300 kHz'te tekrarla. Dalga üçgenleşiyorsa TL074 hız (slew rate) sınırındadır.
5. Alt taraf için 0,1–1 Hz'te aynısını yap (osiloskop DC kuplajda).

| Frekans | Vpp | Vpp / V0 | dB = 20·log10(Vpp/V0) |
| :--- | :--- | :--- | :--- |
| 0,2 Hz | | | |
| 1 Hz | | | |
| 10 Hz | | | |
| 1 kHz | | 1,00 | 0 |
| 10 kHz | | | |
| 50 kHz | | | |
| 100 kHz | | | |
| 200 kHz | | | |
| 300 kHz | | | |
| 500 kHz | | | |

Beklenen: üst cutoff yaklaşık **270 kHz** (TL074'ün 3 MHz bant genişliği / 11 kazanç; yeni üretimlerde daha yüksek çıkabilir), alt cutoff yaklaşık **0,16 Hz** (C1 = 10 µF, R1 = 100 kΩ).

### 3.2 Üçgen: şeklin bozulma sınırı
Üçgen birçok harmonikten oluşur, bu yüzden −3 dB'den çok önce bozulur. **Ölçüt:** tepeler yuvarlanıp Vpp, 1 kHz değerinin %95'inin altına düştüğü frekans.

1. 1, 5, 10, 20, 50, 100 kHz'te Vpp'yi yaz, fotoğraf çek.
2. %95 noktasını bul.

Beklenen: %95 sınırı **20–50 kHz** arasında.

### 3.3 Kare: yükselme süresi ve tepe eğimi
**Potu önce %30'un altına kıs.** Yoksa ADS1115 zarar görebilir.

1. 1 kHz'te %10 → %90 **yükselme süresini** ölç (`tr`).
2. **Üst sınır ölçütü:** tr, periyodun %5'ini geçmesin: `f_üst = 0,05 / tr`.
3. 10, 20, 50, 100 Hz'te düz tepenin ne kadar eğildiğini ölç: `eğim = (baş − son) / yükseklik`. **Alt sınır ölçütü:** eğim %5.
4. Taşma (overshoot) varsa yüzdesini yaz.

Beklenen: tr yaklaşık 1,3 µs → üst sınır yaklaşık **40 kHz**. Eğim 10 Hz'te yaklaşık %5, 50 Hz'te %1 → alt sınır yaklaşık **10 Hz**.

### 3.4 Rapora girecek özet

| Dalga | Ölçüt | Alt sınır (beklenen / ölçülen) | Üst sınır (beklenen / ölçülen) |
| :--- | :--- | :--- | :--- |
| Sinüs | −3 dB | 0,16 Hz / ____ | 270 kHz / ____ |
| Üçgen | Vpp ≥ %95 | – | 20–50 kHz / ____ |
| Kare | eğim ≤ %5, tr ≤ %5 | 10 Hz / ____ | 40 kHz / ____ |

---

## 4. Vpp ve ortalama hatası, temiz ölçüm aralığı

Panelde **iki ayrı Vpp** var, ikisini de test et:
- **Jeneratör sekmesi:** tepe dedektörü + ADS1115. Yalnızca artı tepeyi ölçer, 2 ile çarpar.
- **Osiloskop sekmesi:** dalganın kendisinden hesaplar.

Ortalama yalnızca Osiloskop sekmesinde var; DC doğruluğu 2.3'te ölçülüyor. VOUT'un ortalaması ideal olarak 0 V'tur; okunan değer jeneratör ofseti + osiloskop hatasıdır.

### 4.1 Frekansa göre hata
Sinüs, 4 Vpp, pot sabit, referans gerçek osiloskop.

| Frekans | Vpp gerçek | Vpp jeneratör sek. | % hata | Vpp osiloskop sek. | % hata | Ort. gerçek | Ort. bizim | Fark (V) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 10 Hz | | | | | | | | |
| 50 Hz | | | | | | | | |
| 100 Hz | | | | | | | | |
| 250 Hz | | | | | | | | |
| 1 kHz | | | | | | | | |
| 10 kHz | | | | | | | | |
| 20 kHz | | | | | | | | |
| 50 kHz | | | | | | | | |
| 100 kHz | | | | | | | | |

Beklenen (jeneratör sekmesi): düşük frekansta tepe kondansatörü iki tepe arasında boşalır ve **eksik okur**: 10 Hz'te yaklaşık −%21, 50 Hz'te −%5, 100 Hz'te −%2,5, 250 Hz'te −%1. Yüksek frekansta tepe dedektörü yetişemez; başladığı nokta ölçülerek bulunur.

### 4.2 Genliğe göre hata
1 kHz sinüs; potla değiştir.

| Vpp gerçek | Jeneratör sek. | % hata | Osiloskop sek. | % hata |
| :--- | :--- | :--- | :--- | :--- |
| 0,2 V | | | | |
| 0,5 V | | | | |
| 1 V | | | | |
| 2 V | | | | |
| 4 V | | | | |
| 6 V | | | | |

Beklenen: küçük genlikte yüzde hata büyür (op-amp ofseti ve ADC adımı).

### 4.3 Dalga tipine göre
4.1'i 1 kHz ve 10 kHz'te üçgen ve kareyle tekrarla (kare için pot %30 altında).

### 4.4 Sabit hatayı düzelt
Jeneratör Vpp'si 1–10 kHz'te hep aynı oranda sapıyorsa `main.c` içindeki `V_CAL_SCALE_PERMILLE` değerini `1000 × Vpp_gerçek / Vpp_panel` yap, karta yükle, 4.1'i tekrarla.

### 4.5 Sonuç
"Temiz aralık", hatanın **%3'ün altında** kaldığı bölgedir.

| Ölçüm | Beklenen temiz aralık | Ölçülen temiz aralık | Aralık içi en büyük hata |
| :--- | :--- | :--- | :--- |
| Vpp, jeneratör sekmesi | 100 Hz'ten başlar, üstü ölçülecek | | |
| Vpp, osiloskop sekmesi | yaklaşık 20 kHz'e kadar | | |
| Ortalama, osiloskop | ±9 V içinde, 2.3'e göre | | |

---

## 5. Dedektif testi ve kısıtları

**Bağlantı:** VOUT → devre girişi ve J1-1; devre çıkışı → J2-1; devre GND'si → ortak GND. Genlik 2–4 Vpp.

### 5.1 Doğruluk testi
1. Direnci ve kondansatörü takmadan önce **gerçek değerlerini ölç**. Kondansatörü ölçemiyorsan üstündeki değeri ve toleransını yaz.
2. İsteğe bağlı: J1-1 ve J2-1'i birlikte VOUT'a bağlayıp **Kablo ayarı** yap.
3. Devreyi kur, **Taramayı başlat**, ölçtüğün direnci gir.
4. Türü doğru buldu mu, değerin hatası ne, yaz. **CSV kaydet** ve ekran görüntüsü al.
5. Her devreyi 3 kez tara.

| Devre | Beklenen fc | Bulduğu tür | Bulduğu fc | Bulduğu değer | Gerçek değer | % hata |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| RC alçak geçiren, 10 kΩ + 1 µF | 16 Hz | | | | | |
| RC alçak geçiren, 10 kΩ + 100 nF | 160 Hz | | | | | |
| RC alçak geçiren, 1 kΩ + 10 nF | 15,9 kHz | | | | | |
| RC yüksek geçiren, 100 nF + 10 kΩ | 160 Hz | | | | | |
| Direnç bölücü, 10 kΩ + 10 kΩ | – | | | | | |
| İki katlı RC, 10 kΩ + 10 nF (×2) | 0,6 ve 4,2 kHz | | | | | |
| RLC (bobin varsa), 1 kΩ + 10 mH + 100 nF | 5 kHz | | | | | |

### 5.2 Bode doğrulaması
10 kΩ + 100 nF ile 50, 160, 500 Hz ve 2 kHz'te gerçek osiloskopla iki kanalı ölç. `Kazanç = Vçıkış / Vgiriş`, `faz = −360 × Δt × f` (çıkış geri kalıyorsa eksi). Dedektif CSV'siyle karşılaştır.

| Frekans | Kazanç teori | Kazanç gerçek | Kazanç dedektif | Faz teori | Faz gerçek | Faz dedektif |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 50 Hz | 0,95 | | | −17° | | |
| 160 Hz | 0,70 | | | −45° | | |
| 500 Hz | 0,30 | | | −72° | | |
| 2 kHz | 0,08 | | | −85° | | |

### 5.3 Kısıtları bilerek zorla

| Test | Beklenen davranış | Olan |
| :--- | :--- | :--- |
| CH2 kablosu takılı değil | Hata ya da "Emin değilim"; kendinden emin yanlış sonuç vermemeli | |
| Pot en kısıkta | CH1'de sinyal yok uyarısı | |
| 100 kΩ + 1 µF (fc 1,6 Hz) | "Köşe frekansı aralığın dışında" notu | |
| 10 kΩ + 100 pF | Hata büyür; küçük kapasite notu | |
| Aynı devre, genlik 0,5 / 2 / 6 Vpp | Sonuç değişmemeli | |

### 5.4 Rapora yazılacak kısıtlar
- Tarama 1 Hz – 100 kHz arasında; köşe frekansı bunun dışındaysa değer kabadır.
- En az bir elemanın değeri bilinmeli; eğri yalnızca çarpımı (`R × C`) verir.
- Aynı eğriyi veren devreler ayırt edilemez (ör. RC ve RL alçak geçiren).
- Yalnızca pasif ve doğrusal devreler: diyot, transistör, pil olmaz.
- CH2'de 4 mV altı hesaba katılmaz; CH1'de en az 0,2 Vpp gerekir.
- 200 pF altı kapasiteler kart ve breadboard kapasitesinden etkilenir.
- Kart devreyi yaklaşık 1,17 MΩ ile yükler; hesapta düzeltilir, büyük dirençte etkisi artar.
- Tanıdığı devre sayısı sınırlıdır; daha karmaşık devrede en yakın modeli gösterir.
- Bulunan değerin hatası, girilen direncin hatasından küçük olamaz.

---

## 6. Rapora girecekler

- [ ] Sinüs için frekans – kazanç (dB) grafiği, −3 dB çizgisiyle
- [ ] Üç dalganın temiz ve bozulmuş hallerinin fotoğrafları
- [ ] Vpp hatası – frekans grafiği (iki sekme aynı grafikte)
- [ ] Bizim osiloskop ve gerçek osiloskop: aynı sinyalin yan yana görüntüsü
- [ ] Multimetrenin kalibrasyon öncesi / sonrası hata tabloları
- [ ] Dedektifin Bode ekranı ve doğruluk tablosu
- [ ] Referans cihazların marka, model ve doğruluk değerleri
- [ ] Beklenen ile ölçülen farklıysa nedeni (TL074, eleman toleransı, breadboard)
