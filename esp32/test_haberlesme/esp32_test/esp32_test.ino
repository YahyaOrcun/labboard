/*
 * ESP32-C3 KOPRUSU: STM32 <--(2 Mbaud UART)--> ESP32-C3 <--(Wi-Fi, WebSocket)--> tarayici
 *
 *   GPIO4 (RX) <--- D8 (PA9)   Nucleo
 *   GPIO5 (TX) ---> D2 (PA10)  Nucleo
 *   GND ----------- GND
 *
 * Ek kutuphane gerekmez. Arduino IDE: kart "ESP32C3 Dev Module", USB CDC On Boot "Enabled".
 * Telefon ya da bilgisayari asagidaki aga bagla, http://192.168.4.1 adresini ac.
 */
#include <WiFi.h>
#include <esp_http_server.h>
#include <esp_wifi.h>
#include <lwip/sockets.h>
#include <driver/gpio.h>
#include "arayuz.h"

#define AG_ADI      "WIFI_AG_ADI"       // yer tutucu: yuklemeden once degistir
#define AG_SIFRE    "WIFI_SIFRESI"      // yer tutucu: yuklemeden once degistir, en az 8 karakter
#define RX_PIN      4
#define TX_PIN      5
#define UART_BAUD   2000000
// Bazi C3 Mini/SuperMini kartlar tam gucte telefonu agdan dusurur. Uzak mesafe gerekiyorsa 0 yap.
#define DUSUK_GUC   1

// ---- Paket: A5 5A | tur | sira | uzunluk(2) | veri | CRC16(2) ----
enum { PKT_SCOPE = 1, PKT_TEXT = 2 };
static const size_t BAS = 4, VERI_MAX = 1600;                 // BAS: tur, sira, uzunluk
static uint16_t crcTablo[256];
static uint8_t gelen[BAS + VERI_MAX + 2];

// ---- UART gorevinden sunucuya: en son goruntu + metin kuyrugu ----
static SemaphoreHandle_t kilit;
static uint8_t sonKare[BAS + VERI_MAX];
static size_t sonKareBoy = 0;
static uint32_t sonKareNo = 0;
struct Metin { uint16_t boy; char s[240]; };
struct Alici { uint32_t no; uint32_t ms[2]; uint8_t yolda; };   // ms: onayi beklenen goruntulerin gidis ani
static Metin kuyruk[16];
static uint8_t kBas = 0, kSon = 0;
static volatile bool isVar = false;
static httpd_handle_t sunucu = nullptr;

// ---- Sayaclar (saniyede bir tarayiciya ve USB'ye yazilir) ----
static uint32_t nKare, nBayt, nCrc, nKayip, nAtlanan, nKomut, nGiden;
static volatile uint32_t stmSonMs = 0;
static volatile bool stmGeldi = false;
static char stmAdi[24] = "";

// Fark isaretli: UART gorevi araya girip stmSonMs'i millis() okunduktan sonra yenilerse eksi cikar, bu da "yeni geldi" demektir
static bool stmVar() { return stmGeldi && (int32_t)(millis() - stmSonMs) < 1500; }

/** Telefon agdan cikti mi, yoksa yalnizca sayfa mi koptu: USB'den gorunur. */
static volatile int girenler = 0;                             // Sifreli baglantisini tamamlamis cihazlar
static void wifiOlay(WiFiEvent_t e, WiFiEventInfo_t b) {
  if (e == ARDUINO_EVENT_WIFI_AP_STACONNECTED) girenler = girenler + 1;
  if (e == ARDUINO_EVENT_WIFI_AP_STADISCONNECTED && girenler > 0) girenler = girenler - 1;
  if (!Serial.availableForWrite()) return;
  if (e == ARDUINO_EVENT_WIFI_AP_STACONNECTED) Serial.println("WIFI:cihaz aga girdi");
  else if (e == ARDUINO_EVENT_WIFI_AP_STADISCONNECTED) Serial.printf("WIFI:cihaz agdan cikti, neden %d\n", b.wifi_ap_stadisconnected.reason);
  else if (e == ARDUINO_EVENT_WIFI_AP_STAIPASSIGNED) Serial.println("WIFI:cihaz adres aldi");
  else if (e == ARDUINO_EVENT_WIFI_AP_STOP) Serial.println("WIFI:yayin durdu");
}

/** 1, 6 ve 11'den cevrede en az yayin olani secer (guclu aglar daha cok sayilir). */
static int kanalSec() {
  const int aday[3] = {1, 6, 11};
  int yuk[3] = {0, 0, 0}, n = WiFi.scanNetworks(), iyi = 0;
  for (int i = 0; i < n; i++)
    for (int k = 0; k < 3; k++) if (abs(WiFi.channel(i) - aday[k]) < 4) yuk[k] += max(1, 100 + (int)WiFi.RSSI(i));
  for (int k = 1; k < 3; k++) if (yuk[k] < yuk[iyi]) iyi = k;
  Serial.printf("WIFI:%d ag goruldu, yuk 1/6/11 = %d/%d/%d, secilen kanal %d\n", n, yuk[0], yuk[1], yuk[2], aday[iyi]);
  WiFi.scanDelete();
  return aday[iyi];
}

static void gonderIsi(void *);
static void isIste() {
  if (sunucu && !isVar) {
    isVar = true;
    if (httpd_queue_work(sunucu, gonderIsi, nullptr) != ESP_OK) isVar = false;
  }
}

static void metinEkle(const char *s, size_t n) {
  xSemaphoreTake(kilit, portMAX_DELAY);
  uint8_t sonraki = (kBas + 1) % 16;
  if (sonraki != kSon) {
    n = min(n, sizeof(kuyruk[0].s));
    memcpy(kuyruk[kBas].s, s, n);
    kuyruk[kBas].boy = n;
    kBas = sonraki;
  }
  xSemaphoreGive(kilit);
  isIste();
}

/** Tek satiri tek parca halinde yollar; iki istemcinin komutu birbirine karismaz. */
static void stmYolla(const char *s, size_t n) {
  static SemaphoreHandle_t k = xSemaphoreCreateMutex();
  char b[66];
  if (n == 0 || n > 63) return;
  memcpy(b, s, n);
  b[n] = '\n';
  xSemaphoreTake(k, portMAX_DELAY);
  Serial1.write((uint8_t *)b, n + 1);
  xSemaphoreGive(k);
}

// ---- STM32'den gelen paketler ----
static bool hatAcik = false;                                  // Ilk saglam pakete kadar hata sayilmaz
static void paketGeldi(size_t boy) {
  static int beklenen = -1;
  uint8_t sira = gelen[1];
  hatAcik = true;
  if (gelen[0] == PKT_TEXT && boy > 5 && !memcmp(gelen + BAS, "BOOT:", 5)) beklenen = -1;   // STM32 yeniden basladi: sira sifirdan
  if (beklenen >= 0 && sira != beklenen) nKayip += (uint8_t)(sira - beklenen);
  beklenen = (uint8_t)(sira + 1);
  stmSonMs = millis();
  stmGeldi = true;

  if (gelen[0] == PKT_SCOPE) {
    nKare++;
    xSemaphoreTake(kilit, portMAX_DELAY);
    memcpy(sonKare, gelen, BAS + boy);
    sonKareBoy = BAS + boy;
    sonKareNo++;
    xSemaphoreGive(kilit);
    isIste();
  } else if (gelen[0] == PKT_TEXT) {
    const char *s = (const char *)gelen + BAS;
    // Koprunun kendi yoklamasinin cevabi: kartin adi. Tarayiciya gecmez.
    if (boy > 5 && !memcmp(s, "PONG:", 5) && isalpha((unsigned char)s[5])) {
      snprintf(stmAdi, sizeof stmAdi, "%.*s", (int)(boy - 5), s + 5);
      return;
    }
    if (Serial.availableForWrite() > (int)boy + 8 && memcmp(s, "STAT:", 5) && memcmp(s, "PONG:", 5) && memcmp(s, "DMM:", 4)) Serial.printf("STM>%.*s\n", (int)boy, s);
    metinEkle(s, boy);
  }
}

static uint8_t durum = 0;                                     // 0, 1: baslik araniyor, 2: paket okunuyor
static void baytGeldi(uint8_t b) {
  static size_t i = 0, boy = 0;
  static uint16_t crc = 0;
  if (durum == 0) { if (b == 0xA5) durum = 1; return; }
  if (durum == 1) {
    if (b == 0x5A) { durum = 2; i = 0; crc = 0xFFFF; }
    else if (b != 0xA5) durum = 0;
    return;
  }
  gelen[i++] = b;
  if (i == BAS) {
    boy = gelen[2] | gelen[3] << 8;
    if (boy == 0 || boy > VERI_MAX) { durum = 0; nCrc += hatAcik; return; }
  }
  if (i <= BAS || i <= BAS + boy) crc = (crc << 8) ^ crcTablo[(crc >> 8) ^ b];
  if (i > BAS && i == BAS + boy + 2) {
    durum = 0;
    if (crc == (uint16_t)(gelen[i - 2] | gelen[i - 1] << 8)) paketGeldi(boy); else nCrc += hatAcik;
  }
}

static void uartGorevi(void *) {
  static uint8_t b[1024];
  uint32_t yokla = 0, sonBayt = 0;
  while (Serial1.available()) Serial1.read(b, sizeof b);      // Wi-Fi acilirken birikip tasan veri
  for (;;) {
    int n = Serial1.available();
    if (n <= 0) {
      // Paketler araliksiz gelir. Hat paket ortasinda sustuysa STM32 yeniden baslamistir; yarim paket beklenmez.
      if (durum && millis() - sonBayt > 5) durum = 0;
      vTaskDelay(1);
    } else {
      sonBayt = millis();
      n = Serial1.read(b, min(n, (int)sizeof b));
      if (n > 0) { nBayt += n; for (int i = 0; i < n; i++) baytGeldi(b[i]); }
    }
    if (millis() - yokla >= 500) { yokla = millis(); stmYolla("PING", 4); }
  }
}

// ---- Web sunucusu ----
static int wsIstemciler(int *fd) {
  size_t n = 10; int hepsi[10], k = 0;
  if (httpd_get_client_list(sunucu, &n, hepsi) != ESP_OK) return 0;
  for (size_t i = 0; i < n; i++) if (httpd_ws_get_fd_info(sunucu, hepsi[i]) == HTTPD_WS_CLIENT_WEBSOCKET) fd[k++] = hepsi[i];
  return k;
}
/** Alici tamponunda yer yoksa beklenmez: yavas istemci digerini geciktirmez. */
static bool yazilabilir(int fd) {
  fd_set s; timeval t = {0, 0};
  FD_ZERO(&s); FD_SET(fd, &s);
  return select(fd + 1, nullptr, &s, nullptr, &t) > 0;
}
static void wsYolla(int fd, httpd_ws_type_t tur, const void *v, size_t n) {
  httpd_ws_frame_t f = {};
  f.type = tur; f.final = true; f.payload = (uint8_t *)v; f.len = n;
  if (httpd_ws_send_frame_async(sunucu, fd, &f) != ESP_OK) httpd_sess_trigger_close(sunucu, fd);
}
/**
 * Akis denetimi: tarayici her goruntuyu '#' ile onaylar, onaysiz en cok iki goruntu yolda olur. Wi-Fi yavassa
 * goruntuler tamponda birikmez; onay gelince en yenisi gider ve metin satirlarina hep yer kalir.
 * Yalnizca sunucu gorevi kullanir, kilit gerekmez.
 */
static Alici alici[16];                                       // lwIP'te en cok 16 soket var
static Alici &aliciBul(int fd) { return alici[fd % 16]; }
static uint32_t gToplam = 0, gAdet = 0;                       // Goruntu gidis + onay donus suresi
static void onayGeldi(Alici &a) {
  if (!a.yolda) return;
  gToplam += millis() - a.ms[0]; gAdet++;
  a.ms[0] = a.ms[1]; a.yolda--;
}

static void gonderIsi(void *) {                               // Sunucu gorevinde calisir
  static uint8_t kare[sizeof sonKare];
  static Metin m;
  int fd[10], n = wsIstemciler(fd);
  isVar = false;
  for (;;) {
    bool var = false;
    xSemaphoreTake(kilit, portMAX_DELAY);
    if (kSon != kBas) { m = kuyruk[kSon]; kSon = (kSon + 1) % 16; var = true; }
    xSemaphoreGive(kilit);
    if (!var) break;
    for (int i = 0; i < n; i++) {
      const Alici &a = aliciBul(fd[i]);                       // Iki goruntu yoldayken de metne yer vardir
      if (yazilabilir(fd[i]) || (a.yolda && millis() - a.ms[0] < 500)) wsYolla(fd[i], HTTPD_WS_TYPE_TEXT, m.s, m.boy);
    }
  }
  xSemaphoreTake(kilit, portMAX_DELAY);
  size_t boy = sonKareBoy;
  uint32_t no = sonKareNo;
  memcpy(kare, sonKare, boy);
  xSemaphoreGive(kilit);
  for (int i = 0; i < n && boy; i++) {
    Alici &a = aliciBul(fd[i]);
    if (a.yolda && millis() - a.ms[0] > 3000) a.yolda = 0;    // Onay gelmedi, bastan dene
    if (a.no == no || a.yolda >= 2 || !yazilabilir(fd[i])) continue;
    nAtlanan += no - a.no - 1;
    nGiden++;
    a.no = no;
    a.ms[a.yolda++] = millis();
    wsYolla(fd[i], HTTPD_WS_TYPE_BINARY, kare, boy);
  }
}

static esp_err_t sayfa(httpd_req_t *r) {
  httpd_resp_set_type(r, "text/html; charset=utf-8");
  httpd_resp_set_hdr(r, "Content-Encoding", "gzip");
  httpd_resp_set_hdr(r, "Cache-Control", "no-cache");
  return httpd_resp_send(r, (const char *)ARAYUZ_GZ, sizeof ARAYUZ_GZ);
}
static esp_err_t ws(httpd_req_t *r) {
  if (r->method == HTTP_GET) return ESP_OK;                   // El sikisma
  uint8_t b[64];
  httpd_ws_frame_t f = {};
  esp_err_t e = httpd_ws_recv_frame(r, &f, 0);
  if (e != ESP_OK) return e;
  if (f.len > 63) return ESP_FAIL;                            // Protokolde boyle uzun komut yok
  f.payload = b;
  if (f.len && (e = httpd_ws_recv_frame(r, &f, f.len)) != ESP_OK) return e;
  if (f.type != HTTPD_WS_TYPE_TEXT) return ESP_OK;
  if (f.len == 1 && b[0] == '#') {                            // Goruntu onayi, STM32'ye gitmez
    onayGeldi(aliciBul(httpd_req_to_sockfd(r)));
    gonderIsi(nullptr);
    return ESP_OK;
  }
  for (size_t i = 0; i < f.len; i++) if (b[i] < 32 || b[i] > 126) return ESP_OK;
  nKomut++;
  stmYolla((char *)b, f.len);
  return ESP_OK;
}
static esp_err_t baglandi(httpd_handle_t, int fd) {
  aliciBul(fd) = {sonKareNo, {0, 0}, 0};                       // Soket numarasi yeniden kullanilir, eski kayit kalmasin
  int bir = 1;
  setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &bir, sizeof bir); // Kucuk paketler biriktirilmesin
  return ESP_OK;
}

void setup() {
  Serial.begin(115200);
  kilit = xSemaphoreCreateMutex();
  for (int i = 0; i < 256; i++) {
    uint16_t c = i << 8;
    for (int b = 0; b < 8; b++) c = c & 0x8000 ? (c << 1) ^ 0x1021 : c << 1;
    crcTablo[i] = c;
  }
  Serial1.setRxBufferSize(8192);
  Serial1.begin(UART_BAUD, SERIAL_8N1, RX_PIN, TX_PIN);
  gpio_pullup_en((gpio_num_t)RX_PIN);                         // Kablo cikikken hat gurultu almasin

  WiFi.onEvent(wifiOlay);
  WiFi.mode(WIFI_STA);
  int kanal = kanalSec();
  WiFi.mode(WIFI_AP);
  WiFi.softAP(AG_ADI, AG_SIFRE, kanal);
  WiFi.setSleep(false);                                       // Gecikmeyi dusurur
#if DUSUK_GUC
  WiFi.setTxPower(WIFI_POWER_8_5dBm);
#endif

  httpd_config_t c = HTTPD_DEFAULT_CONFIG();
  c.max_open_sockets = 10;
  c.lru_purge_enable = true;
  c.stack_size = 8192;
  c.open_fn = baglandi;
  if (httpd_start(&sunucu, &c) == ESP_OK) {
    httpd_uri_t kok = {}; kok.uri = "/"; kok.method = HTTP_GET; kok.handler = sayfa;
    httpd_uri_t w = {}; w.uri = "/ws"; w.method = HTTP_GET; w.handler = ws; w.is_websocket = true;
    httpd_register_uri_handler(sunucu, &kok);
    httpd_register_uri_handler(sunucu, &w);
  }
  xTaskCreate(uartGorevi, "uart", 4096, nullptr, 10, nullptr);
}

void loop() {
  static uint32_t eKare, eBayt, eAtlanan, eGiden;
  delay(1000);
  // Deneme icin USB'den: "GUC:8.5" yayin gucunu degistirir (kalici degil), "STM:..." STM32'ye komut iletir
  while (Serial.available()) {
    String k = Serial.readStringUntil('\n');
    k.trim();
    if (k.startsWith("STM:")) stmYolla(k.c_str() + 4, k.length() - 4);
    if (k.startsWith("GUC:")) {
      bool oldu = WiFi.setTxPower((wifi_power_t)(int)(k.substring(4).toFloat() * 4));
      Serial.printf("WIFI:guc %s, simdi %.1f dBm\n", oldu ? "ayarlandi" : "ayarlanamadi", (int)WiFi.getTxPower() / 4.0);
    }
  }
  wifi_sta_list_t l = {};
  esp_wifi_ap_get_sta_list(&l);                               // Sinyal: telefonun ESP'de duyulan gucu
  int fd[10], n = sunucu ? wsIstemciler(fd) : 0;
  if (l.num > girenler) Serial.printf("WIFI:%d cihaz sifre asamasinda bekliyor (gucu %d dBm)\n", l.num - girenler, l.sta[l.num - 1].rssi);
  bool var = stmVar();
  // Son tarayici da gittiyse STM32 bosuna olcmesin; bilgisayardaki panel de yavaslamasin
  static int bosSn = 2;                 // Acilista da bir kez durdurulur: ESP yeniden baslamis olabilir
  if (n) bosSn = 0;
  else if (bosSn < 3 && ++bosSn == 3) { stmYolla("SCP:0", 5); stmYolla("DMM:0", 5); }
  char s[240];
  int k = snprintf(s, sizeof s, "ESP:STM=%d,AD=%s,KARE=%lu,KB=%lu,CRC=%lu,KAYIP=%lu,ATLANAN=%lu,KOMUT=%lu,ISTEMCI=%d,CIHAZ=%d,GIDEN=%lu,GECIKME=%lu,SINYAL=%d,BELLEK=%lu,SURUM=" ARAYUZ_SURUM,
                   var, var ? stmAdi : "", (unsigned long)(nKare - eKare), (unsigned long)((nBayt - eBayt) / 1024),
                   (unsigned long)nCrc, (unsigned long)nKayip, (unsigned long)(nAtlanan - eAtlanan), (unsigned long)nKomut, n,
                   l.num, (unsigned long)(nGiden - eGiden), (unsigned long)(gAdet ? gToplam / gAdet : 0), l.num ? l.sta[0].rssi : 0,
                   (unsigned long)(ESP.getFreeHeap() / 1024));
  eKare = nKare; eBayt = nBayt; eAtlanan = nAtlanan; eGiden = nGiden; gToplam = gAdet = 0;
  metinEkle(s, k);
  if (Serial.availableForWrite() > k + 2) Serial.printf("%s  http://%s\n", s, WiFi.softAPIP().toString().c_str());
}
