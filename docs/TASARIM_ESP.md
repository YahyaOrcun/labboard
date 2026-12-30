# Kablosuz arayüz tasarımı (ESP32-C3 Mini)

Durum (27.12.2026): Arayüz tasarımı hazır ve **benzetim verisiyle** çalışıyor. STM32 ve ESP kodu henüz yazılmadı. Aşağıdaki süreler hesaptır, ölçüm değildir.

## 1. Verilen kararlar

| Konu | Karar |
| :--- | :--- |
| Hoca ekranı | Tek set. Hoca şifreyle girer, canlı izler, föy ekler, raporu inceler |
| Kontrol | Öğrenci ve hoca aynı anda. Son işlem geçerli, kimin yaptığı listede görünür |
| Net | Devredeki düğüm adı (VOUT, VC, N1...). Her kanalın ve multimetrenin bir neti vardır |
| Rapor | PDF |
| Föyler | 5 hazır föy; hoca ekranından düzenlenir, kopyalanır, yenisi eklenir |
| Wi-Fi | ESP kendi ağını hep yayar, istenirse var olan ağa da katılır |
| Cihaz | Bilgisayar ve telefon eşit |
| Besleme | ESP kendi USB'sinden |

## 2. Bağlantı

| Nucleo | STM32 | ESP32-C3 |
| :--- | :--- | :--- |
| D8 | PA9, USART1 TX | GPIO4 (RX) |
| D2 | PA10, USART1 RX | GPIO5 (TX) |
| GND | GND | GND |

- D8 ve D2 projede boştadır. USB hattı (USART2) aynen kalır, **Python paneli çalışmaya devam eder**.
- ESP kendi USB'sinden beslenirken Nucleo'nun 3V3 veya 5V pinini ESP'ye bağlama. Yalnızca GND ortak olsun. ESP'nin USB'si takılı değilse Nucleo 5V → ESP 5V ile beslenebilir.
- Telleri kısa tut (10–15 cm) ve osiloskop girişlerinden uzak geçir.

## 3. Veri yolu

```text
STM32 ADC ─DMA─► tampon ─USART1 2 Mbaud, DMA─► ESP32-C3 ─Wi-Fi, WebSocket─► tarayıcı (çizim ve hesap)
```

ESP veriyi çözmez, olduğu gibi geçirir. Ölçüm, çizim ve rapor işini tarayıcı yapar.

### Neden hızlanır

| | Şimdi (USB) | ESP hattı |
| :--- | :--- | :--- |
| Hız | 115200 baud | 2 000 000 baud |
| Örnek biçimi | 12 bit = 2 karakter | 2 örnek = 3 bayt |
| İki kanallı görüntü | yaklaşık 2030 bayt, 176 ms | yaklaşık 1520 bayt, 7,6 ms |

2 Mbaud seçildi, çünkü iki tarafta da tam bölünür (72 MHz / 36 ve 80 MHz / 40), baud hatası oluşmaz.

### Hiçbir sınır düşürülmez
- Örnekleme hızı (tek kanalda 2 MS/s, ikide 1 MS/s), kanal başına 500 nokta ve 12 bit aynı kalır.
- Hedef: hızlı zaman tabanında saniyede 25 veya daha çok görüntü, düğmeden ekrana 100 ms altı gecikme. Kart bağlanınca ölçülecek.
- Yavaş zaman tabanında sınır haberleşme değil, sinyalin kendisidir. 100 ms/böl ekranı doldurmak 1 saniye sürer. Bu bölgede dalga geldikçe akan bir ekran eklenecek.

### Gecikmeyi önleyen kurallar
1. USART1 gönderimi DMA ile yapılır; ana döngü beklemez.
2. Yavaş kalan istemciye eski görüntü biriktirilmez, atlanır. Hocanın zayıf bağlantısı öğrenciyi yavaşlatmaz.
3. USB ve ESP ayrı kuyruk kullanır. Yavaş USB hattı ESP'yi bekletmez.
4. Komutlar görüntülerden önce gider.

### Ölçülecek risk
Şu anki kod, UART gönderirken ölçüm yapmıyor; çünkü PA2 (UART TX) A1'e parazit sıçratıyor. PA9 daha uzakta, ama hattı daha hızlı. İlk sürümde aynı kural korunur (önce gönder, sonra ölç). Girişler GND'deyken gürültü iki durumda ölçülür, fark yoksa ikisi aynı anda yapılır.

## 4. Protokol
- **Komutlar değişmez:** `FREQ`, `WAVE`, `OUT`, `SCP`, `DMM`, `DIAG`, `TEST`. Python ile aynı.
- **Akış denetimi:** tarayıcı her görüntüyü `#` ile onaylar, onaysız en çok iki görüntü yolda olur. Wi-Fi yavaşlarsa eskiler birikmez, en yenisi gider; durum satırlarına hep yer kalır.
- **Yeniden başlama:** STM32 açılınca `BOOT:` satırı yollar, arayüz osiloskop ve multimetre isteğini yeniler.
- **`STAT`, `DMM` ve cevaplar** metin olarak kalır; USART1'de aynı paket çerçevesiyle (tür 2) gider, böylece onlar da CRC ile korunur.
- **Osiloskop görüntüsü** yalnızca USART1'de ikili gider: `A5 5A`, tür, uzunluk, sıra no, başlık (aralık, maske, ön nokta, tetik), paketlenmiş örnekler, CRC16. CRC tutmazsa görüntü atılır.

## 5. Saklama
- Föyler ve raporlar ESP'nin belleğinde durur; öğrenci ve hoca aynı kayıtları görür.
- Ekran görüntüsü resim olarak değil, ham örnek olarak saklanır: PNG yerine yaklaşık 1,5 KB. PNG ve rapor resmi tarayıcıda çizilir.
- Arayüz dosyaları sıkıştırılınca yaklaşık 39 KB. İnternet gerektirmez.

## 6. Arayüz (`esp_arayuz/`)

| Dosya | İçerik |
| :--- | :--- |
| `index.html`, `stil.css` | Kabuk ve görünüm |
| `cekirdek.js` | Osiloskop matematiği (`osiloskop.py`'den), çizimler, formül hesabı |
| `foyler.js` | Hazır föyler ve devre çizimleri |
| `uygulama.js` | Ekranlar, ölçüm defteri, rapor, hoca ekranı |
| `benzetim.js` | Kart yerine geçen benzetim. Dosya bilgisayardan açılınca kullanılır |
| `baglanti.js` | Gerçek kart: ESP'ye WebSocket bağlantısı |

`index.html` dosyasına çift tıklayınca açılır. Hoca şifresi `uygulama.js` içindeki `HOCA_SIFRESI` yer tutucusudur.

## 7. Sonraki aşamalar
0. **Haberleşme testi** (`test_haberlesme/`): boş Nucleo ve ESP32-C3 ile yalnızca hattın denenmesi.
1. **STM32:** USART1, DMA ve ikili görüntü. Python panelinin bozulmadığı doğrulanır.
2. **ESP32-C3 (Arduino IDE):** Wi-Fi, dosya sunumu, WebSocket köprüsü. Hız ve gürültü ölçülür.
3. **Arayüz:** `benzetim.js` yerine gerçek bağlantı, iki cihaz arasında ortak defter, föy ve rapor kaydı, Wi-Fi ayarı.
4. **Dedektif:** `dedektif_analiz.py`'nin tamamı aktarılır. Yapıldı: `esp_arayuz/dedektif.js`, 27 devrede Python paneliyle aynı sonucu veriyor.
