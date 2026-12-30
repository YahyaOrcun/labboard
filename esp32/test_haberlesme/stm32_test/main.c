/*
 * HABERLESME TESTI - NUCLEO-F303RE (kartta baska hicbir sey takili olmasa da calisir)
 *
 *   D8  (PA9,  USART1 TX) ---> ESP32-C3 GPIO4
 *   D2  (PA10, USART1 RX) <--- ESP32-C3 GPIO5
 *   GND ---------------------- GND
 *
 * Olcum devresi yoktur: dalgalari STM32 hesaplar, ama asil projedeki komutlari anlar ve
 * veriyi asil projede kullanilacak hatla (2 Mbaud, DMA, ikili paket) gonderir.
 * CH1 = jenerator, CH2 = 10k / 100n RC alcak geciren cikisi (kesim yaklasik 159 Hz).
 *
 * LD2 (yesil LED): yavas yanip sonme = ESP'den ses yok, hizli = ESP bagli.
 * USB seri (115200) ayni komutlari kabul eder ve saniyede bir LINK: satiri yazar.
 */
#include "stm32f3xx.h"
#include <ctype.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define ESP_BAUD      2000000U
#define USB_BAUD      115200U
#define SAMPLES       500U
#define CAPTURE       1000U
#define HYST          8
#define ZERO_RAW      2015.5f          /* 0 V'un ADC karsiligi (TL072 karti) */
#define LSB_V         0.0054577f       /* 1 ADC adimi kac volt */
#define AMPL_V        2.05f
#define RC_S          0.001f           /* 10k * 100n */

/* ---- ESP paketi: A5 5A | tur | sira | uzunluk(2) | veri | CRC16(2), sayilar kucuk uclu ---- */
#define PKT_SCOPE     1U
#define PKT_TEXT      2U
#define PKT_HEAD      6U
#define TEXT_MAX      160U
#define TEXT_SLOTS    8U

typedef struct { volatile uint16_t head, tail; volatile uint32_t lost; char buf[256]; } Ring;
typedef struct { char line[64]; uint32_t n; } Liner;

static volatile uint32_t g_ms;
static Ring g_rx_esp, g_rx_usb;
static volatile uint32_t g_esp_errors;
static char g_utx[1024];
static volatile uint16_t g_utx_head, g_utx_tail;

static uint8_t  g_scope_pkt[PKT_HEAD + 8U + SAMPLES * 3U + 2U];
static uint16_t g_scope_len;                       /* 0: gonderilecek goruntu yok */
static uint8_t  g_text_pkt[TEXT_SLOTS][PKT_HEAD + TEXT_MAX + 2U];
static uint16_t g_text_len[TEXT_SLOTS];
static uint32_t g_text_head, g_text_tail;
static uint8_t  g_seq;
static enum { TX_IDLE, TX_TEXT, TX_SCOPE } g_tx;
static uint16_t g_crc_table[256];

static double   g_hz = 1000.0;
static char     g_wave[4] = "SIN";
static uint8_t  g_out, g_dmm;
static float    g_sin[1024];
static uint32_t g_rand = 0x1234567U;
static uint32_t g_esp_seen;                        /* ESP'den son satirin zamani */
static uint8_t  g_esp_any;
static uint32_t g_frames;

static struct { uint8_t mode, mask, nch, src, falling, busy; int32_t level; uint32_t pre, ticks, ready_at; } g_scp;
static uint16_t g_adc[CAPTURE * 2U];

/* ---- Kesmeler ---- */
static void Ring_Put(Ring *r, char c)
{
  uint16_t next = (uint16_t)((r->head + 1U) % sizeof(r->buf));
  if (next == r->tail) { r->lost++; return; }
  r->buf[r->head] = c;
  r->head = next;
}

void SysTick_Handler(void) { g_ms++; }

void USART1_IRQHandler(void)
{
  uint32_t isr = USART1->ISR;
  if (isr & (USART_ISR_ORE | USART_ISR_FE | USART_ISR_NE | USART_ISR_PE))
  {
    USART1->ICR = USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NCF | USART_ICR_PECF;
    g_esp_errors++;
  }
  if (isr & USART_ISR_RXNE) { Ring_Put(&g_rx_esp, (char)USART1->RDR); }
}

void USART2_IRQHandler(void)
{
  uint32_t isr = USART2->ISR;
  if (isr & (USART_ISR_ORE | USART_ISR_FE | USART_ISR_NE | USART_ISR_PE))
  {
    USART2->ICR = USART_ICR_ORECF | USART_ICR_FECF | USART_ICR_NCF | USART_ICR_PECF;
  }
  if (isr & USART_ISR_RXNE) { Ring_Put(&g_rx_usb, (char)USART2->RDR); }
  if ((USART2->CR1 & USART_CR1_TXEIE) && (isr & USART_ISR_TXE))
  {
    if (g_utx_tail == g_utx_head) { USART2->CR1 &= ~USART_CR1_TXEIE; }
    else
    {
      USART2->TDR = (uint8_t)g_utx[g_utx_tail];
      g_utx_tail = (uint16_t)((g_utx_tail + 1U) % sizeof(g_utx));
    }
  }
}

/* ---- Donanim ---- */
static void Clock_Init(void)
{
  uint32_t pll = RCC_CFGR_PLLSRC_HSI_PREDIV | RCC_CFGR_PLLMUL8;  /* HSE yoksa 64 MHz */
  SystemCoreClock = 64000000U;
  RCC->CR |= RCC_CR_HSEBYP;
  RCC->CR |= RCC_CR_HSEON;
  for (uint32_t i = 0U; i < 200000U; i++)
  {
    if (RCC->CR & RCC_CR_HSERDY)
    {
      pll = RCC_CFGR_PLLSRC_HSE_PREDIV | RCC_CFGR_PLLMUL9;       /* ST-Link'in 8 MHz'i x 9 */
      SystemCoreClock = 72000000U;
      break;
    }
  }
  FLASH->ACR = FLASH_ACR_PRFTBE | FLASH_ACR_LATENCY_1;
  RCC->CFGR = pll | RCC_CFGR_PPRE1_DIV2;
  RCC->CR |= RCC_CR_PLLON;
  while (!(RCC->CR & RCC_CR_PLLRDY)) { }
  RCC->CFGR |= RCC_CFGR_SW_PLL;
  while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) { }
}

static void Hardware_Init(void)
{
  RCC->AHBENR  |= RCC_AHBENR_GPIOAEN | RCC_AHBENR_DMA1EN;
  RCC->APB2ENR |= RCC_APB2ENR_USART1EN;
  RCC->APB1ENR |= RCC_APB1ENR_USART2EN;
  RCC->CFGR3 = (RCC->CFGR3 & ~(RCC_CFGR3_USART1SW | RCC_CFGR3_USART2SW)) |
               RCC_CFGR3_USART1SW_0 | RCC_CFGR3_USART2SW_0;      /* Ikisi de SYSCLK'tan */

  /* PA2, PA3, PA9, PA10: AF7; PA5: LED. Alis pinleri bostayken gurultu almasin diye pull-up */
  GPIOA->AFR[0] |= (7U << 8) | (7U << 12);
  GPIOA->AFR[1] |= (7U << 4) | (7U << 8);
  GPIOA->PUPDR  |= (1U << 6) | (1U << 20);
  GPIOA->OSPEEDR |= 3U << 18;
  GPIOA->MODER = (GPIOA->MODER & ~((3U << 4) | (3U << 6) | (3U << 10) | (3U << 18) | (3U << 20))) |
                 (2U << 4) | (2U << 6) | (1U << 10) | (2U << 18) | (2U << 20);

  USART1->BRR = SystemCoreClock / ESP_BAUD;                      /* 72 MHz / 36: tam bolunur */
  USART1->CR3 = USART_CR3_DMAT;
  USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_RXNEIE | USART_CR1_UE;
  USART2->BRR = (SystemCoreClock + USB_BAUD / 2U) / USB_BAUD;
  USART2->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_RXNEIE | USART_CR1_UE;
  DMA1_Channel4->CPAR = (uint32_t)&USART1->TDR;

  NVIC_SetPriority(USART1_IRQn, 0U);
  NVIC_SetPriority(USART2_IRQn, 2U);
  NVIC_EnableIRQ(USART1_IRQn);
  NVIC_EnableIRQ(USART2_IRQn);
  SysTick_Config(SystemCoreClock / 1000U);
}

/* ---- Gonderim ---- */
static uint16_t Packet_Close(uint8_t *p, uint8_t type, uint16_t len)
{
  uint16_t crc = 0xFFFFU;
  p[0] = 0xA5U; p[1] = 0x5AU; p[2] = type;
  p[4] = (uint8_t)len; p[5] = (uint8_t)(len >> 8);
  p[3] = g_seq++;
  for (uint32_t i = 2U; i < PKT_HEAD + len; i++) { crc = (uint16_t)((crc << 8) ^ g_crc_table[(crc >> 8) ^ p[i]]); }
  p[PKT_HEAD + len] = (uint8_t)crc;
  p[PKT_HEAD + len + 1U] = (uint8_t)(crc >> 8);
  return (uint16_t)(PKT_HEAD + len + 2U);
}

static void Send_Usb(const char *s)
{
  while (*s != '\0')
  {
    uint16_t next = (uint16_t)((g_utx_head + 1U) % sizeof(g_utx));
    if (next == g_utx_tail) { break; }             /* Dolu: ana donguyu bekletme */
    g_utx[g_utx_head] = *s++;
    g_utx_head = next;
  }
  USART2->CR1 |= USART_CR1_TXEIE;
}

static void Send_Esp(const char *s)
{
  uint32_t next = (g_text_head + 1U) % TEXT_SLOTS;
  size_t len = strlen(s);
  if (next == g_text_tail) { return; }
  while (len > 0U && (s[len - 1U] == '\n' || s[len - 1U] == '\r')) { len--; }
  if (len > TEXT_MAX) { len = TEXT_MAX; }
  memcpy(&g_text_pkt[g_text_head][PKT_HEAD], s, len);
  g_text_len[g_text_head] = (uint16_t)len;         /* Sira no gonderirken verilir */
  g_text_head = next;
}

static void Tx_Start(const uint8_t *p, uint16_t len)
{
  DMA1_Channel4->CCR = 0U;
  DMA1->IFCR = DMA_IFCR_CGIF4;
  DMA1_Channel4->CMAR = (uint32_t)p;
  DMA1_Channel4->CNDTR = len;
  DMA1_Channel4->CCR = DMA_CCR_MINC | DMA_CCR_DIR | DMA_CCR_EN;
}

/* Hat bosalinca once metin (cevaplar), sonra goruntu gider */
static void Tx_Task(void)
{
  if (g_tx != TX_IDLE)
  {
    if (!(DMA1->ISR & DMA_ISR_TCIF4)) { return; }
    if (g_tx == TX_TEXT) { g_text_tail = (g_text_tail + 1U) % TEXT_SLOTS; }
    else                 { g_scope_len = 0U; g_frames++; }
    g_tx = TX_IDLE;
  }
  if (g_text_tail != g_text_head)
  {
    uint8_t *p = g_text_pkt[g_text_tail];
    Tx_Start(p, Packet_Close(p, PKT_TEXT, g_text_len[g_text_tail]));
    g_tx = TX_TEXT;
  }
  else if (g_scope_len != 0U)
  {
    Tx_Start(g_scope_pkt, Packet_Close(g_scope_pkt, PKT_SCOPE, g_scope_len));
    g_tx = TX_SCOPE;
  }
}

/* ---- Sanal sinyal ---- */
static int32_t Noise(int32_t span)
{
  g_rand ^= g_rand << 13; g_rand ^= g_rand >> 17; g_rand ^= g_rand << 5;
  return (int32_t)(g_rand % (uint32_t)(2 * span + 1)) - span;
}

static float Wave_At(uint32_t phase)
{
  if (g_wave[0] == 'S' && g_wave[1] == 'Q') { return (phase < 0x80000000U) ? 1.4f : -1.4f; }
  if (g_wave[0] == 'T')
  {
    float x = (float)(phase + 0x40000000U) * (4.0f / 4294967296.0f);   /* 0..4 */
    return (x < 2.0f) ? x - 1.0f : 3.0f - x;
  }
  return g_sin[phase >> 22];
}

static void Scope_Capture(void)
{
  double turns = (double)g_hz * (double)g_scp.ticks / 72.0e6;          /* Ornek basina tur */
  uint32_t step = (uint32_t)(uint64_t)((turns - floor(turns)) * 4294967296.0);
  float w = 6.2831853f * (float)g_hz * RC_S;
  float amp1 = g_out ? AMPL_V / LSB_V : 0.0f, amp2 = amp1 / sqrtf(1.0f + w * w);
  double shift2 = -(double)atanf(w) / 6.283185307;
  if (g_scp.nch == 2U) { shift2 += (double)g_hz * 32.0 / 72.0e6; }     /* CH2 32 saat sonra orneklenir */
  uint32_t phase = (uint32_t)Noise(0x3FFFFFFF) << 1;
  uint32_t offset2 = (uint32_t)(uint64_t)((shift2 - floor(shift2)) * 4294967296.0);

  for (uint32_t i = 0U; i < CAPTURE; i++, phase += step)
  {
    uint32_t k = i * g_scp.nch;
    if (g_scp.mask & 1U) { g_adc[k++] = (uint16_t)(ZERO_RAW + amp1 * Wave_At(phase) + (float)Noise(1)); }
    if (g_scp.mask & 2U) { g_adc[k]   = (uint16_t)(ZERO_RAW + amp2 * Wave_At(phase + offset2) + (float)Noise(1)); }
  }
}

/* Asil projedeki Scope_FindTrigger ile ayni */
static int32_t Scope_FindTrigger(void)
{
  uint8_t armed = 0U;
  for (uint32_t i = 0U; i <= g_scp.pre + CAPTURE - SAMPLES; i++)
  {
    int32_t v = (int32_t)g_adc[i * g_scp.nch + g_scp.src] - g_scp.level;
    if (g_scp.falling) { v = -v; }
    if (v < -HYST) { armed = 1U; }
    else if (armed && v >= 0)
    {
      if (i >= g_scp.pre) { return (int32_t)i; }
      armed = 0U;
    }
  }
  return -1;
}

static void Scope_Task(void)
{
  if (g_scp.mode == 0U) { return; }
  if (!g_scp.busy)
  {
    g_scp.busy = 1U;
    g_scp.ready_at = g_ms + CAPTURE * g_scp.ticks / 72000U;            /* Gercek ornekleme suresi */
    return;
  }
  if ((int32_t)(g_ms - g_scp.ready_at) < 0 || g_scope_len != 0U) { return; }
  g_scp.busy = 0U;
  Scope_Capture();
  int32_t trig = Scope_FindTrigger();
  if (trig < 0 && g_scp.mode != 1U) { return; }

  uint32_t first = (trig >= 0) ? (uint32_t)trig - g_scp.pre : 0U;
  uint8_t *p = &g_scope_pkt[PKT_HEAD];
  memcpy(p, &g_scp.ticks, 4U);
  p[4] = (uint8_t)g_scp.pre; p[5] = (uint8_t)(g_scp.pre >> 8);
  p[6] = g_scp.mask; p[7] = (trig >= 0) ? 1U : 0U;
  p += 8;
  for (uint32_t ch = 0U; ch < g_scp.nch; ch++)
  {
    for (uint32_t i = 0U; i < SAMPLES; i += 2U)                        /* 2 ornek = 3 bayt */
    {
      uint32_t a = g_adc[(first + i) * g_scp.nch + ch], b = g_adc[(first + i + 1U) * g_scp.nch + ch];
      *p++ = (uint8_t)a; *p++ = (uint8_t)((a >> 8) | (b << 4)); *p++ = (uint8_t)(b >> 4);
    }
  }
  g_scope_len = (uint16_t)(p - &g_scope_pkt[PKT_HEAD]);
  if (g_scp.mode == 3U) { g_scp.mode = 0U; }
}

static uint8_t Scope_Configure(const char *p)
{
  uint32_t v[7] = {0}, n = 0U;
  while (n < 7U)
  {
    char *end;
    if (!isdigit((unsigned char)*p)) { return 0U; }
    v[n++] = strtoul(p, &end, 10);
    p = end;
    if (*p != ',') { break; }
    p++;
  }
  if (*p != '\0') { return 0U; }
  if (n == 1U && v[0] == 0U) { g_scp.mode = 0U; g_scp.busy = 0U; return 1U; }

  uint32_t nch = (v[1] == 3U) ? 2U : 1U;
  if (n != 7U || v[0] < 1U || v[0] > 3U || v[1] < 1U || v[1] > 3U || v[2] < 36U * nch || v[2] > 720000U ||
      v[3] < 1U || v[3] > 2U || v[4] > 1U || v[5] > 4095U || v[6] < 1U || v[6] >= SAMPLES) { return 0U; }
  g_scp.mode = (uint8_t)v[0]; g_scp.mask = (uint8_t)v[1]; g_scp.nch = (uint8_t)nch;
  g_scp.ticks = v[2]; g_scp.src = (nch == 2U && v[3] == 2U) ? 1U : 0U;
  g_scp.falling = (uint8_t)v[4]; g_scp.level = (int32_t)v[5]; g_scp.pre = v[6]; g_scp.busy = 0U;
  return 1U;
}

/* ---- Komutlar ---- */
static const char *Command(char *line)
{
  static char reply[80];
  for (char *c = line; *c != '\0'; c++) { *c = (char)toupper((unsigned char)*c); }
  if (strcmp(line, "PING") == 0) { return "PONG:TEST_V1"; }
  if (strncmp(line, "PING:", 5U) == 0) { snprintf(reply, sizeof(reply), "PONG:%.40s", line + 5); return reply; }
  if (strncmp(line, "FREQ:", 5U) == 0)
  {
    char *end;
    double hz = strtod(line + 5, &end);
    if (end == line + 5 || *end != '\0' || !(hz >= 0.1 && hz <= 12500000.0)) { return "ERR:FREQ_RANGE"; }
    g_hz = hz;
    return "OK:FREQ";
  }
  if (strncmp(line, "WAVE:", 5U) == 0)
  {
    const char *w = line + 5;
    if (strcmp(w, "SIN") != 0 && strcmp(w, "TRI") != 0 && strcmp(w, "SQR") != 0) { return "ERR:WAVE_TYPE"; }
    strcpy(g_wave, w);
    return "OK:WAVE";
  }
  if (strcmp(line, "OUT:1") == 0 || strcmp(line, "OUT:0") == 0) { g_out = (line[4] == '1'); return "OK:OUT"; }
  if (strcmp(line, "DMM:1") == 0 || strcmp(line, "DMM:0") == 0) { g_dmm = (line[4] == '1'); return "OK:DMM"; }
  if (strncmp(line, "SCP:", 4U) == 0) { return Scope_Configure(line + 4) ? "OK:SCP" : "ERR:SCP_ARG"; }
  return "ERR:UNKNOWN_CMD";
}

static void Rx_Task(Ring *r, Liner *l, uint8_t from_esp)
{
  while (r->tail != r->head)
  {
    char c = r->buf[r->tail];
    r->tail = (uint16_t)((r->tail + 1U) % sizeof(r->buf));
    if (c == '\r') { continue; }
    if (c != '\n')
    {
      if (l->n < sizeof(l->line) - 1U) { l->line[l->n] = c; }
      if (l->n < sizeof(l->line)) { l->n++; }
      continue;
    }
    uint32_t n = l->n;
    l->n = 0U;
    if (n == 0U || n >= sizeof(l->line)) { continue; }                  /* Bos ya da cok uzun */
    l->line[n] = '\0';
    const char *reply = Command(l->line);
    if (from_esp)
    {
      if (strncmp(reply, "PONG:", 5U) == 0) { g_esp_seen = g_ms; g_esp_any = 1U; } /* Yalnizca duzgun satir sayilir */
      Send_Esp(reply);
    }
    else { Send_Usb(reply); Send_Usb("\r\n"); }
  }
}

static uint8_t Esp_Alive(void) { return (g_esp_any != 0U && (g_ms - g_esp_seen) < 1500U) ? 1U : 0U; }

static void Reports_Task(void)
{
  static uint32_t stat_at, dmm_at, link_at, last_frames;
  char s[TEXT_MAX];
  if ((g_ms - stat_at) >= 200U)
  {
    stat_at = g_ms;
    uint32_t t = (uint32_t)(g_hz * 10.0 + 0.5);
    int32_t peak = g_out ? (g_wave[1] == 'Q' ? 2870 : 2050) + Noise(4) : 0;
    snprintf(s, sizeof(s), "STAT:F=%lu.%lu,W=%s,OUT=%u,VADS_MV=%ld,VPEAK_MV=%ld,VPP_MV=%ld,WARN=0",
             (unsigned long)(t / 10U), (unsigned long)(t % 10U), g_wave, (unsigned)g_out,
             (long)(peak / 2), (long)peak, (long)(peak * 2));
    Send_Esp(s);
  }
  if (g_dmm && (g_ms - dmm_at) >= 250U)            /* Sanal: 5 V, 5 mA, 10 kohm */
  {
    dmm_at = g_ms;
    snprintf(s, sizeof(s), "DMM:D=%ld,M=%ld,O=%ld,R=%ld,S=%ld,B=%ld,OK=3", (long)(150381 + Noise(30)),
             1650000L, (long)(1650000 + Noise(125)), 3300000L, (long)(5000 + Noise(25)), 5000000L);
    Send_Esp(s);
  }
  if ((g_ms - link_at) >= 1000U)
  {
    link_at = g_ms;
    snprintf(s, sizeof(s), "LINK:ESP=%u,KARE=%lu,HATA=%lu,SAAT=%lu\r\n", (unsigned)Esp_Alive(),
             (unsigned long)(g_frames - last_frames), (unsigned long)(g_esp_errors + g_rx_esp.lost),
             (unsigned long)(SystemCoreClock / 1000000U));
    last_frames = g_frames;
    Send_Usb(s);
  }
}

int main(void)
{
  static Liner esp, usb;
  Clock_Init();
  for (uint32_t i = 0U; i < 1024U; i++) { g_sin[i] = sinf(6.2831853f * (float)i / 1024.0f); }
  for (uint32_t i = 0U; i < 256U; i++)             /* CRC-16/CCITT, 0x1021 */
  {
    uint16_t c = (uint16_t)(i << 8);
    for (uint32_t b = 0U; b < 8U; b++) { c = (uint16_t)((c & 0x8000U) ? ((uint32_t)c << 1) ^ 0x1021U : (uint32_t)c << 1); }
    g_crc_table[i] = c;
  }
  Hardware_Init();
  Send_Usb("BOOT:HABERLESME_TESTI\r\n");
  while (g_ms < 20U) { }                           /* ESP, sifirlamada yarim kalan paketi biraksin */
  Send_Esp("BOOT:TEST_V1");                        /* Arayuz osiloskop ve multimetre istegini yeniler */

  while (1)
  {
    Rx_Task(&g_rx_esp, &esp, 1U);
    Rx_Task(&g_rx_usb, &usb, 0U);
    Reports_Task();
    Scope_Task();
    Tx_Task();
    GPIOA->BSRR = ((g_ms / (Esp_Alive() ? 100U : 700U)) & 1U) ? GPIO_BSRR_BS_5 : GPIO_BSRR_BR_5;
  }
}
