# ESP32-C3 kablosuz köprü

## Asıl sistem

Asıl yazılım `firmware/Core/Src/main.c` içindedir. İki kartı derleyip yükleyen komut (`esp32/` klasöründe çalıştırılır):

```powershell
powershell -ExecutionPolicy Bypass -File test_haberlesme\derle.ps1 -Yukle
```

Yalnızca birini yüklemek için sonuna `-Yalniz stm` ya da `-Yalniz esp` ekle. Teller aşağıdaki 1. bölümdekiyle aynıdır.

- Python paneli eskisi gibi çalışır, telefonla aynı anda bağlı kalabilir. Panelin Osiloskop sekmesi açıkken telefon da saniyede yaklaşık 5 görüntü alır; sekme kapanınca hızlanır.
- Web arayüzü ilk açılışta `uygulama.js` içindeki `KART_KAL` değerlerinden gelen osiloskop ve voltmetre kalibrasyonuyla başlar. Devre değişirse Osiloskop sayfasındaki **Sıfır ayarı** ve Multimetre sayfasındaki ayarlarla yenilenir.
- Üstteki rozete dokununca **Jeneratör ve ADS1115'i sına** düğmesi hatları kontrol eder.

Sınama betikleri: `asil_sina.py` (USB ve ESP birlikte), `kurtarma_sina.py` (kart yeniden başlayınca), `komut_sina.py` (komutlar), `sahte_kart.py` (kart olmadan web arayüzü).

---

# Devresiz haberleşme testi

Kartlarda başka hiçbir şey takılı olmasa da çalışır. Dalgaları STM32 hesaplar, ESP32 Wi-Fi'ye aktarır, telefonda deney seti arayüzü açılır. Ana projeye (`firmware/`) dokunmaz.

## 1. Bağlantı (3 tel)

Telleri takarken iki kartın da USB'sini çıkar.

| Nucleo-F303RE | Yön | ESP32-C3 Mini |
| :--- | :---: | :--- |
| D8 (PA9, TX) | → | GPIO4 (RX) |
| D2 (PA10, RX) | ← | GPIO5 (TX) |
| GND | — | GND |

- **GND ortak olmak zorunda.** Sinyal gerilimi GND'ye göre ölçülür; GND teli yoksa hat ya hiç çalışmaz ya da hatalı çalışır.
- ESP kendi USB'sinden beslenirken **3V3 ve 5V pinlerini birbirine bağlama.** ESP'nin USB'si hiç takılmayacaksa Nucleo **5V → ESP 5V** ile besleyebilirsin; ESP'ye yazılım yüklerken bu teli çıkar.
- İki kart da 3,3 V'tur, araya direnç veya seviye çevirici gerekmez.
- Teller kısa olsun (10–15 cm).

## 2. Yükleme

Derlenmiş dosyalar repoda yoktur. Önce `esp32_test.ino` içindeki `AG_ADI` ve `AG_SIFRE` yer tutucularını değiştir. Bu komut ikisini de derler ve yükler (kartlardaki eski yazılım silinir):

```powershell
powershell -ExecutionPolicy Bypass -File test_haberlesme\derle.ps1 -Test -Yukle
```

ESP başka porttaysa sonuna `-EspPort COM5` gibi ekle. Elle yapmak istersen:
- **STM32:** derleme sonrası oluşan `derleme/stm32_test.bin` dosyasını Dosya Gezgini'nde `NOD_F303RE` sürücüsüne sürükle.
- **ESP32:** `esp32_test.ino` dosyasını Arduino IDE'de aç. Kart: ESP32C3 Dev Module, USB CDC On Boot: Enabled.

## 3. Deneme

1. Nucleo'daki yeşil LED (LD2) **hızlı** yanıp sönüyorsa STM32, ESP'yi duyuyor. Yavaşsa duymuyor.
2. Telefonla `WIFI_AG_ADI` ağına bağlan, şifre `WIFI_SIFRESI`.
3. Tarayıcıda `http://192.168.4.1` aç.
4. Üstteki rozet **"Bağlı, test verisi"** olmalı. Rozete dokununca bağlantı testi açılır: hız, gidiş dönüş süresi, bozuk ve kayıp paket sayısı.
5. Çıkışı aç, **Oto ayar**'a bas, frekansı değiştir. CH2, 10 kΩ / 100 nF'lik sanal bir RC'nin çıkışıdır; dedektif yaklaşık 159 Hz bulmalı.

Bilgisayarı bu ağa bağlarsan interneti kesilir, telefonla denemek daha rahattır.

## 4. Sorun giderme

| Belirti | Bakılacak yer |
| :--- | :--- |
| LED yavaş, rozet "STM32 yok" | D8 ve D2 telleri ters olabilir; GND teli |
| LED hızlı, rozet "STM32 yok" | D8 → GPIO4 teli (STM32 duyuyor ama sesi gitmiyor) |
| LED yavaş, ama rozet bağlı | D2 ← GPIO5 teli |
| Bozuk paket sayısı artıyor | Telleri kısalt, GND'yi sıkı tak |
| Ağ görünüyor ama bağlanmıyor | Telefonda ağı "unut", şifreyi (`WIFI_SIFRESI`) yeniden gir |
| Uzakta sinyal zayıf | `esp32_test.ino` içinde `DUSUK_GUC` değerini `0` yapıp yeniden yükle |
| Sayfa açılmıyor | Telefon "internet yok" diye mobil veriye geçmiş olabilir; mobil veriyi kapat |

USB seri ekranlarda da durum yazar: Nucleo portu (115200) saniyede bir `LINK:ESP=1,...`, ESP portu `ESP:STM=1,...`.

## 5. Ölçme betikleri

Kartlar USB'deyken, `test_haberlesme` klasöründe:

- `python dinle.py 60`: komut göndermeden 60 saniye dinler; kopma, yeniden başlama ve telefona giden görüntü hızını yazar.
- `python hat_olc.py`: tel hattını en yüksek hızda ölçer.
- `python komut_sina.py`: STM32'nin komutlarını doğru ve bozuk girdilerle sınar.
