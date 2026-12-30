/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <ctype.h>
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */
typedef enum {
  WAVE_SIN = 0,
  WAVE_TRI = 1,
  WAVE_SQR = 2
} WaveType_t;
/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
/* ---- Pin ve Donanim Sabitleri ---- */
#define AD9833_FSYNC_PORT       GPIOA
#define AD9833_FSYNC_PIN        GPIO_PIN_4      /* PA4 = A2  */
#define AD9833_SCLK_PIN         GPIO_PIN_5      /* PA5 = D13 (LD2 LED'i de bu hatta) */
#define AD9833_SDATA_PIN        GPIO_PIN_7      /* PA7 = D11 */
#define AD9833_PORT             GPIOA

#define AD9833_MCLK_HZ          25000000.0      /* AD9833 modulu 25 MHz osilator */
#define AD9833_MIN_FREQ_HZ      0.1
#define AD9833_MAX_FREQ_HZ      12500000.0

/* AD9833 Kontrol Kaydi Sabitleri */
#define AD9833_CTRL_RESET       0x2100U         /* B28=1, RESET=1 */
#define AD9833_CTRL_SLEEP       0x21C0U         /* B28=1, RESET=1, SLEEP1=1, SLEEP12=1 */
#define AD9833_CTRL_SIN         0x2000U         /* B28=1, Sinus */
#define AD9833_CTRL_TRI         0x2002U         /* B28=1, Ucgen */
#define AD9833_CTRL_SQR         0x2028U         /* B28=1, OPBITEN=1, DIV2=1, Kare */

/* ADS1115 (ADDR -> GND => 0x48, HAL 8-bit adresi 0x90) */
#define ADS1115_I2C_ADDR        (0x48U << 1)
#define ADS1115_REG_CONV        0x00U
#define ADS1115_REG_CFG         0x01U
#define ADS1115_CFG_VALUE       0x4283U         /* AIN0-GND, +-4.096 V, surekli, 128 SPS */

/* Multimetre karti: ikinci ADS1115 (ADDR -> 3V3 => 0x49) ve INA226 (0x40) */
#define DMM_ADS_ADDR            (0x49U << 1)
#define DMM_INA_ADDR            (0x40U << 1)
#define DMM_INA_REG_CFG         0x00U
#define DMM_INA_REG_SHUNT       0x01U           /* 1 LSB = 2.5 uV */
#define DMM_INA_REG_BUS         0x02U           /* 1 LSB = 1.25 mV */
#define DMM_INA_CFG_VALUE       0x4527U         /* 16 ortalama, 1.1 ms, surekli sont + hat */
#define DMM_SLOTS               4U
#define DMM_SLOT_MS             10U             /* 128 SPS'te bir cevrim en cok 8.7 ms */
#define DMM_INA_PERIOD_MS       40U             /* INA226 ortalamasi 35 ms'de yenilenir */
#define DMM_REPORT_MS           250U

/* Kalibrasyon ve Guvenlik */
#define V_CAL_SCALE_PERMILLE    1000            /* 1000 = 1.000x (multimetreyle sonradan ayarlanir) */
#define ADS_OVER_VOLT_MV        3200            /* ADS_IN >= 3.20 V olursa WARN=1 */

/* Zamanlama ve UART Tamponu */
#define ADS_SAMPLE_PERIOD_MS    25U             /* 25 ms'de 1 ornek */
#define TELEMETRY_PERIOD_MS     200U            /* 200 ms'de 1 STAT raporu */
#define ADS_RETRY_PERIOD_MS     1000U           /* I2C koptuysa 1 sn'de bir tekrar dene */
#define AD9833_REFRESH_MS       1000U           /* Ayarlar 1 sn'de bir AD9833'e yeniden yazilir */
#define LINE_TEST_STEP_MS       1000U           /* Hat testinde pinler 1 sn'de bir degisir */
#define LINE_TEST_MAX_MS        120000U         /* Hat testi en gec 2 dk sonra kendiliginden biter */
#define CMD_BUF_SIZE            64U

/* Osiloskop: CH1 = PA0 (A0, ADC1_IN1), CH2 = PA1 (A1, ADC1_IN2) */
#define SCOPE_SAMPLES           500U            /* Panele giden kanal basina nokta */
#define SCOPE_CAPTURE           1000U           /* Tetik aramak icin alinan nokta */
#define SCOPE_HYST              8               /* Tetik histerezisi (ADC adimi) */
#define SCOPE_CONV_TICKS        36U             /* Kanal basina en kisa ornekleme (72 MHz) */
#define SCOPE_MAX_TICKS         720000U         /* En yavas ornekleme: 10 ms */
#define SCOPE_QUIET_MS          50U             /* Bundan kisa yakalamada UART/I2C/AD9833 susar */
#define SCOPE_OFF               0U
#define SCOPE_AUTO              1U
#define SCOPE_NORMAL            2U
#define SCOPE_SINGLE            3U

/* ESP32-C3 koprusu: PA9 (D8) = USART1 TX -> GPIO4, PA10 (D2) = USART1 RX <- GPIO5.
 * Paket: A5 5A | tur | sira | uzunluk(2) | veri | CRC16(2), sayilar kucuk uclu */
#define ESP_BAUD                2000000U        /* 72 MHz / 36: tam bolunur */
#define ESP_PKT_SCOPE           1U
#define ESP_PKT_TEXT            2U
#define ESP_HEAD                6U
#define ESP_TEXT_MAX            160U
#define ESP_TEXT_SLOTS          8U
#define ESP_RX_SIZE             256U
#define ESP_LOST_MS             3000U           /* ESP 500 ms'de bir PING yollar */
#define SRC_USB                 1U              /* Komutun geldigi / cevabin gidecegi yer */
#define SRC_ESP                 2U
#define SRC_ALL                 3U
#define SWEEP_LOST_MS           40000U          /* Tarama bu kadar susarsa bitmis sayilir */

/* Iki kanal art arda cevrilir; kisa orneklemede CH1'in izi CH2'ye karisir. Aralik yettikce
 * ornekleme uzatilir. CH2'nin gecikmesi (12.5 + ornekleme) panelde ve web'de ayni esiklerle hesaplanir. */
#define SCOPE_SMP_MID_TICKS     160U            /* 61.5 cevrim, CH2 74 saat sonra */
#define SCOPE_SMP_LONG_TICKS    400U            /* 181.5 cevrim, CH2 194 saat sonra */
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/
I2C_HandleTypeDef hi2c1;

SPI_HandleTypeDef hspi1;

UART_HandleTypeDef huart2;

/* USER CODE BEGIN PV */
/* Sinyal Jeneratoru Durumu (Guvenli acilis: 1 kHz Sinus, Cikis KAPALI) */
static double     g_freq_hz     = 1000.0;
static WaveType_t g_wave        = WAVE_SIN;
static uint8_t    g_out_enabled = 0U;
static uint8_t    g_dds_running = 0U;   /* AD9833 uykudan cikarildi mi */

/* ADS1115 Durumu ve Ortalama Filtresi */
static uint8_t  g_ads_ok      = 0U;
static int32_t  g_ads_sum     = 0;
static uint16_t g_ads_count   = 0U;
static int32_t  g_last_vads   = 0;
static int32_t  g_last_vpeak  = 0;
static int32_t  g_last_vpp    = 0;
static int16_t  g_last_raw    = 0;      /* Kirpilmamis son ham deger (DIAG icin) */
static uint32_t g_ads_reinit  = 0U;     /* ADS1115 ayarinin kac kez yeniden yazildigi */

/* Hat testi (TEST:1): pinler yavasca 0 / 3.3 V arasinda gidip gelir */
static uint8_t  g_line_test       = 0U;
static uint8_t  g_line_test_level = 0U;
static uint32_t g_line_test_start = 0U;
static uint32_t g_line_test_tick  = 0U;

/* UART Kesmeli Satir Tamponu */
static uint8_t          g_rx_byte = 0U;
static char             g_rx_buf[CMD_BUF_SIZE];
static uint16_t         g_rx_idx = 0U;
static char             g_cmd_buf[CMD_BUF_SIZE];
static volatile uint8_t g_cmd_ready = 0U;

/* Zamanlayici Sayaclari */
static uint32_t g_last_adc_tick   = 0U;
static uint32_t g_last_stat_tick  = 0U;
static uint32_t g_last_retry_tick = 0U;
static uint32_t g_last_dds_tick   = 0U;

/* Osiloskop durumu */
static uint16_t g_scp_adc[SCOPE_CAPTURE * 2U];         /* DMA hedefi, kanallar sirayla */
static char     g_scp_tx[SCOPE_SAMPLES * 4U + 48U];    /* Gonderilen satir */
static uint8_t  g_scp_mode    = SCOPE_OFF;
static uint8_t  g_scp_mask    = 1U;     /* Bit 0: CH1, bit 1: CH2 */
static uint8_t  g_scp_nch     = 1U;
static uint8_t  g_scp_src     = 0U;     /* Tetik kanalinin tampondaki sirasi */
static uint8_t  g_scp_falling = 0U;
static int32_t  g_scp_level   = 2048;
static uint32_t g_scp_pre     = 250U;   /* Tetikten onceki nokta sayisi */
static uint32_t g_scp_ticks   = 144U;   /* Ornekleme araligi (1/72 MHz) */
static uint8_t  g_scp_busy    = 0U;
static uint32_t g_scp_start   = 0U;
static uint32_t g_scp_limit   = 0U;

/* Multimetre: ADS1115 kanallari sirayla tek atis okunur, 250 ms'lik ortalama gider */
static const uint16_t g_dmm_cfg[DMM_SLOTS] = {
  0xA583U,                       /* A1 - A3, +-2.048 V: gerilim bolucusu */
  0xF383U,                       /* A3, +-4.096 V: orta nokta */
  0xE383U,                       /* A2, +-4.096 V: ohmmetre */
  0xC383U                        /* A0, +-4.096 V: 3V3 */
};
static uint8_t  g_dmm_on     = 0U;
static uint8_t  g_dmm_slot   = 0U;
static uint8_t  g_dmm_ads_ok = 0U;
static uint8_t  g_dmm_ina_ok = 0U;
static int32_t  g_dmm_sum[DMM_SLOTS];
static int32_t  g_dmm_cnt[DMM_SLOTS];
static int32_t  g_dmm_shunt_sum = 0;
static int32_t  g_dmm_bus_sum   = 0;
static int32_t  g_dmm_ina_cnt   = 0;
static uint32_t g_dmm_slot_tick   = 0U;
static uint32_t g_dmm_ina_tick    = 0U;
static uint32_t g_dmm_report_tick = 0U;
static uint32_t g_dmm_retry_tick  = 0U;

/* Panel (USB) ve ESP ayni anda bagli olabilir: kim ne istiyor ayri tutulur (SRC_ bitleri) */
static uint8_t  g_dest     = SRC_ALL;   /* UART_SendStr'in yazacagi yer; komut islenirken komutun geldigi yer */
static uint8_t  g_scp_want = 0U;
static uint8_t  g_dmm_want = 0U;
static uint8_t  g_sweep    = 0U;        /* Panel Bode taramasi yapiyor: ESP ayarlari degistiremez */
static uint32_t g_sweep_tick = 0U;

/* ESP hatti: gonderim DMA1 Kanal 4, alis DMA1 Kanal 5 (surekli halka) */
static volatile uint8_t g_esp_rx[ESP_RX_SIZE];
static uint32_t g_esp_rx_pos = 0U;
static char     g_esp_line[CMD_BUF_SIZE];
static uint32_t g_esp_line_len = 0U;
static uint32_t g_esp_seen   = 0U;      /* ESP'den son satirin zamani */
static uint8_t  g_esp_scope[ESP_HEAD + 8U + SCOPE_SAMPLES * 3U + 2U];
static uint32_t g_esp_scope_len = 0U;   /* 0: gonderilecek goruntu yok */
static uint8_t  g_esp_text[ESP_TEXT_SLOTS][ESP_HEAD + ESP_TEXT_MAX + 2U];
static uint32_t g_esp_text_len[ESP_TEXT_SLOTS];
static uint32_t g_esp_text_head = 0U;
static uint32_t g_esp_text_tail = 0U;
static uint8_t  g_esp_sending = 0U;     /* 0: hat bos, yoksa giden paketin turu */
static uint8_t  g_esp_seq     = 0U;
static uint16_t g_esp_crc[256];
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_I2C1_Init(void);
static void MX_SPI1_Init(void);
static void MX_USART2_UART_Init(void);
/* USER CODE BEGIN PFP */
static void    AD9833_BusInit(void);
static void    AD9833_Write16(uint16_t data);
static void    AD9833_Apply(void);
static uint8_t ADS1115_Init(void);
static uint8_t ADS1115_ReadReg(uint8_t reg, uint16_t *value);
static uint8_t ADS1115_ConfigOk(void);
static uint8_t ADS1115_ReadRaw(int16_t *raw_out);
static void    UART_SendStr(const char *s);
static uint8_t Parse_PositiveDouble(const char *str, double *out_val);
static void    Process_Command(char *line);
static void    Send_Telemetry(void);
static const char *Line_Check(uint16_t pin);
static void    Send_Diag(void);
static void    LineTest_Set(uint8_t enable);
static void    LineTest_Task(uint32_t now);
static void    Scope_Init(void);
static void    Scope_Start(uint32_t now);
static void    Scope_Stop(void);
static int32_t Scope_FindTrigger(void);
static uint32_t Scope_Encode(uint32_t pos, uint32_t first);
static void    Scope_Task(uint32_t now);
static uint8_t Scope_Configure(const char *args);
static uint8_t Dmm_Read(uint16_t addr, uint8_t reg, uint16_t *value);
static uint8_t Dmm_Write(uint16_t addr, uint8_t reg, uint16_t value);
static void    Dmm_ClearSums(void);
static void    Dmm_FindDevices(uint32_t now);
static void    Dmm_Set(uint8_t enable);
static void    Dmm_Report(void);
static void    Dmm_Task(void);
static void    Esp_Init(void);
static void    Esp_SendText(const char *s);
static void    Esp_QueueScope(uint32_t first, uint8_t triggered);
static uint8_t Esp_Idle(void);
static void    Esp_Receive(uint32_t now);
static void    Esp_Transmit(uint8_t quiet);
/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{

  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_I2C1_Init();
  MX_SPI1_Init();
  MX_USART2_UART_Init();
  /* USER CODE BEGIN 2 */
  Esp_Init();                    /* USART1: ESP32-C3 koprusu */
  Scope_Init();                  /* PA0 / PA1 hizli ADC */
  AD9833_BusInit();              /* AD9833 hatlarini yazilimsal (yavas) SPI'ya al */
  HAL_Delay(10);

  AD9833_Apply();                /* Guvenli acilis (OUT=0, uyku modu) */
  g_ads_ok = ADS1115_Init();     /* ADS1115 surekli okuma modu (±4.096V, 128 SPS) */

  /* USART2 kesmeli alimi baslat */
  HAL_UART_Receive_IT(&huart2, &g_rx_byte, 1U);

  UART_SendStr("BOOT:SIGGEN_V1\r\n");

  g_last_adc_tick   = HAL_GetTick();
  g_last_stat_tick  = g_last_adc_tick;
  g_last_retry_tick = g_last_adc_tick;
  g_last_dds_tick   = g_last_adc_tick;
  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    uint32_t now = HAL_GetTick();

    /* 1) Gelen UART komutunu isle */
    if (g_cmd_ready)
    {
      g_dest = SRC_USB;          /* Cevap komutun geldigi yere gider */
      Process_Command(g_cmd_buf);
      g_dest = SRC_ALL;
      g_cmd_ready = 0U;
    }
    Esp_Receive(now);

    /* Kisa osiloskop yakalamasi surerken diger hatlar susar: PA2 (UART TX) A1'in
     * hemen yaninda, kenarlari olcume sicriyor. Yakalama en cok 50 ms surer. */
    uint8_t quiet = (g_scp_busy != 0U && g_scp_limit <= SCOPE_QUIET_MS + 100U) ? 1U : 0U;

    /* 2) ADS1115 periyodik okuma (bloklamadan) */
    if (quiet)
    {
      /* Yakalama bitince devam edilir */
    }
    else if (g_ads_ok)
    {
      if ((now - g_last_adc_tick) >= ADS_SAMPLE_PERIOD_MS)
      {
        int16_t raw = 0;
        g_last_adc_tick = now;

        if (ADS1115_ReadRaw(&raw))
        {
          g_last_raw = raw;
          if (raw < 0) { raw = 0; }
          g_ads_sum += raw;
          g_ads_count++;
        }
        else
        {
          g_ads_ok = 0U;
          g_ads_sum = 0;
          g_ads_count = 0U;
        }
      }
    }
    else if ((now - g_last_retry_tick) >= ADS_RETRY_PERIOD_MS)
    {
      g_last_retry_tick = now;
      g_ads_ok = ADS1115_Init();
    }

    /* 3) Periyodik telemetri raporu (200 ms) */
    if (!quiet && (now - g_last_stat_tick) >= TELEMETRY_PERIOD_MS)
    {
      g_last_stat_tick = now;
      Send_Telemetry();
    }

    /* 4) Hat testi veya AD9833 ayar tazeleme.
     * Modulun beslemesi/kablosu anlik kopsa bile ayarlar 1 sn icinde geri gelir. */
    if (g_line_test)
    {
      LineTest_Task(now);
    }
    else if (!quiet && (now - g_last_dds_tick) >= AD9833_REFRESH_MS)
    {
      g_last_dds_tick = now;
      AD9833_Apply();
    }

    /* 5) Multimetre karti (yalnizca paneldeki sekme acikken) */
    if (!quiet) { Dmm_Task(); }

    /* 6) ESP'ye bekleyen paketleri gonder (kisa yakalama sirasinda susar) */
    Esp_Transmit(quiet);

    /* 7) Osiloskop: yakala, tetigi bul, isteyene gonder (bloklamadan) */
    Scope_Task(now);

    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};
  RCC_PeriphCLKInitTypeDef PeriphClkInit = {0};

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSI|RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_BYPASS;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLMUL = RCC_PLL_MUL9;
  RCC_OscInitStruct.PLL.PREDIV = RCC_PREDIV_DIV1;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV2;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_2) != HAL_OK)
  {
    Error_Handler();
  }
  PeriphClkInit.PeriphClockSelection = RCC_PERIPHCLK_USART2|RCC_PERIPHCLK_I2C1;
  PeriphClkInit.Usart2ClockSelection = RCC_USART2CLKSOURCE_PCLK1;
  PeriphClkInit.I2c1ClockSelection = RCC_I2C1CLKSOURCE_HSI;
  if (HAL_RCCEx_PeriphCLKConfig(&PeriphClkInit) != HAL_OK)
  {
    Error_Handler();
  }
}

/**
  * @brief I2C1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_I2C1_Init(void)
{

  /* USER CODE BEGIN I2C1_Init 0 */

  /* USER CODE END I2C1_Init 0 */

  /* USER CODE BEGIN I2C1_Init 1 */

  /* USER CODE END I2C1_Init 1 */
  hi2c1.Instance = I2C1;
  hi2c1.Init.Timing = 0x00201D2B;
  hi2c1.Init.OwnAddress1 = 0;
  hi2c1.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
  hi2c1.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
  hi2c1.Init.OwnAddress2 = 0;
  hi2c1.Init.OwnAddress2Masks = I2C_OA2_NOMASK;
  hi2c1.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
  hi2c1.Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;
  if (HAL_I2C_Init(&hi2c1) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure Analogue filter
  */
  if (HAL_I2CEx_ConfigAnalogFilter(&hi2c1, I2C_ANALOGFILTER_ENABLE) != HAL_OK)
  {
    Error_Handler();
  }

  /** Configure Digital filter
  */
  if (HAL_I2CEx_ConfigDigitalFilter(&hi2c1, 0) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN I2C1_Init 2 */

  /* USER CODE END I2C1_Init 2 */

}

/**
  * @brief SPI1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_SPI1_Init(void)
{

  /* USER CODE BEGIN SPI1_Init 0 */

  /* USER CODE END SPI1_Init 0 */

  /* USER CODE BEGIN SPI1_Init 1 */

  /* USER CODE END SPI1_Init 1 */
  /* SPI1 parameter configuration*/
  hspi1.Instance = SPI1;
  hspi1.Init.Mode = SPI_MODE_MASTER;
  hspi1.Init.Direction = SPI_DIRECTION_2LINES;
  hspi1.Init.DataSize = SPI_DATASIZE_16BIT;
  hspi1.Init.CLKPolarity = SPI_POLARITY_HIGH;
  hspi1.Init.CLKPhase = SPI_PHASE_1EDGE;
  hspi1.Init.NSS = SPI_NSS_SOFT;
  hspi1.Init.BaudRatePrescaler = SPI_BAUDRATEPRESCALER_32;
  hspi1.Init.FirstBit = SPI_FIRSTBIT_MSB;
  hspi1.Init.TIMode = SPI_TIMODE_DISABLE;
  hspi1.Init.CRCCalculation = SPI_CRCCALCULATION_DISABLE;
  hspi1.Init.CRCPolynomial = 7;
  hspi1.Init.CRCLength = SPI_CRC_LENGTH_DATASIZE;
  hspi1.Init.NSSPMode = SPI_NSS_PULSE_ENABLE;
  if (HAL_SPI_Init(&hspi1) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN SPI1_Init 2 */

  /* USER CODE END SPI1_Init 2 */

}

/**
  * @brief USART2 Initialization Function
  * @param None
  * @retval None
  */
static void MX_USART2_UART_Init(void)
{

  /* USER CODE BEGIN USART2_Init 0 */

  /* USER CODE END USART2_Init 0 */

  /* USER CODE BEGIN USART2_Init 1 */

  /* USER CODE END USART2_Init 1 */
  huart2.Instance = USART2;
  huart2.Init.BaudRate = 115200;
  huart2.Init.WordLength = UART_WORDLENGTH_8B;
  huart2.Init.StopBits = UART_STOPBITS_1;
  huart2.Init.Parity = UART_PARITY_NONE;
  huart2.Init.Mode = UART_MODE_TX_RX;
  huart2.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart2.Init.OverSampling = UART_OVERSAMPLING_16;
  huart2.Init.OneBitSampling = UART_ONE_BIT_SAMPLE_DISABLE;
  huart2.AdvancedInit.AdvFeatureInit = UART_ADVFEATURE_NO_INIT;
  if (HAL_UART_Init(&huart2) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN USART2_Init 2 */

  /* USER CODE END USART2_Init 2 */

}

/**
  * @brief GPIO Initialization Function
  * @param None
  * @retval None
  */
static void MX_GPIO_Init(void)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};
  /* USER CODE BEGIN MX_GPIO_Init_1 */

  /* USER CODE END MX_GPIO_Init_1 */

  /* GPIO Ports Clock Enable */
  __HAL_RCC_GPIOF_CLK_ENABLE();
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(GPIOA, GPIO_PIN_4, GPIO_PIN_SET);

  /*Configure GPIO pin : PA4 */
  GPIO_InitStruct.Pin = GPIO_PIN_4;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);

  /* USER CODE BEGIN MX_GPIO_Init_2 */

  /* USER CODE END MX_GPIO_Init_2 */
}

/* USER CODE BEGIN 4 */
/*
 * AD9833 yalnizca yazilan bir cip oldugu icin hiz gerekmez, saglamlik gerekir.
 * Donanim SPI1 (2.25 MHz, hizli kenar) yerine ayni pinler yaklasik 100 kHz ve
 * yavas kenarla yazilimdan surulur: uzun jumper kablolarda bit kaymasini onler.
 */
static void AD9833_BusInit(void)
{
  GPIO_InitTypeDef gpio = {0};

  HAL_SPI_DeInit(&hspi1);        /* PA5 / PA7 pinlerini SPI1'den geri al */

  /* Bosta: FSYNC = 1, SCLK = 1 */
  HAL_GPIO_WritePin(AD9833_PORT, AD9833_FSYNC_PIN | AD9833_SCLK_PIN, GPIO_PIN_SET);
  HAL_GPIO_WritePin(AD9833_PORT, AD9833_SDATA_PIN, GPIO_PIN_RESET);

  gpio.Pin   = AD9833_FSYNC_PIN | AD9833_SCLK_PIN | AD9833_SDATA_PIN;
  gpio.Mode  = GPIO_MODE_OUTPUT_PP;
  gpio.Pull  = GPIO_NOPULL;
  gpio.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(AD9833_PORT, &gpio);
}

static void AD9833_Delay(void)
{
  for (volatile uint32_t i = 0U; i < 25U; i++) { }   /* birkac mikrosaniye */
}

static void AD9833_Write16(uint16_t data)
{
  HAL_GPIO_WritePin(AD9833_FSYNC_PORT, AD9833_FSYNC_PIN, GPIO_PIN_RESET);
  AD9833_Delay();

  for (uint16_t mask = 0x8000U; mask != 0U; mask >>= 1)
  {
    HAL_GPIO_WritePin(AD9833_PORT, AD9833_SDATA_PIN,
                      (data & mask) ? GPIO_PIN_SET : GPIO_PIN_RESET);
    AD9833_Delay();
    HAL_GPIO_WritePin(AD9833_PORT, AD9833_SCLK_PIN, GPIO_PIN_RESET);  /* AD9833 burada okur */
    AD9833_Delay();
    HAL_GPIO_WritePin(AD9833_PORT, AD9833_SCLK_PIN, GPIO_PIN_SET);
  }

  AD9833_Delay();
  HAL_GPIO_WritePin(AD9833_FSYNC_PORT, AD9833_FSYNC_PIN, GPIO_PIN_SET);
  AD9833_Delay();
}

static void AD9833_Apply(void)
{
  if (g_line_test) { return; }   /* Pinler hat testinde; test bitince uygulanir */

  if (!g_out_enabled)
  {
    AD9833_Write16(AD9833_CTRL_SLEEP);
    g_dds_running = 0U;
    return;
  }

  uint32_t freq_reg = (uint32_t)((g_freq_hz * 268435456.0) / AD9833_MCLK_HZ + 0.5);
  freq_reg &= 0x0FFFFFFFU;

  uint16_t lsb = (uint16_t)((freq_reg & 0x3FFFU) | 0x4000U);
  uint16_t msb = (uint16_t)(((freq_reg >> 14) & 0x3FFFU) | 0x4000U);

  uint16_t wave_ctrl = AD9833_CTRL_SIN;
  if (g_wave == WAVE_TRI)      { wave_ctrl = AD9833_CTRL_TRI; }
  else if (g_wave == WAVE_SQR) { wave_ctrl = AD9833_CTRL_SQR; }

  /* Uykudan cikarken cikisi RESET'te tut; calisirken RESET'siz yaz ki sinyal kesilmesin */
  AD9833_Write16(g_dds_running ? wave_ctrl : AD9833_CTRL_RESET);
  AD9833_Write16(lsb);
  AD9833_Write16(msb);
  AD9833_Write16(0xC000U);       /* PHASE0 = 0 derece */
  if (!g_dds_running)
  {
    AD9833_Write16(wave_ctrl);   /* Reset'ten cik ve dalga tipini uygula */
    g_dds_running = 1U;
  }
}

static uint8_t ADS1115_Init(void)
{
  /*
   * Config Register (0x4283):
   * - MUX = 100 (AIN0 vs GND)
   * - PGA = 001 (±4.096 V, 1 LSB = 0.125 mV)
   * - MODE = 0 (Continuous conversion)
   * - DR = 100 (128 SPS)
   * - COMP_QUE = 11 (Comparator disable)
   */
  uint8_t cfg[2] = { (uint8_t)(ADS1115_CFG_VALUE >> 8), (uint8_t)(ADS1115_CFG_VALUE & 0xFFU) };
  if (HAL_I2C_Mem_Write(&hi2c1, ADS1115_I2C_ADDR, ADS1115_REG_CFG,
                        I2C_MEMADD_SIZE_8BIT, cfg, 2U, 20U) != HAL_OK)
  {
    return 0U;
  }
  return ADS1115_ConfigOk();     /* Yazilan ayari geri okuyup dogrula */
}

static uint8_t ADS1115_ReadReg(uint8_t reg, uint16_t *value)
{
  uint8_t buf[2] = { 0, 0 };
  if (HAL_I2C_Mem_Read(&hi2c1, ADS1115_I2C_ADDR, reg,
                       I2C_MEMADD_SIZE_8BIT, buf, 2U, 20U) != HAL_OK)
  {
    return 0U;
  }
  *value = (uint16_t)(((uint16_t)buf[0] << 8) | buf[1]);
  return 1U;
}

/*
 * ADS1115 anlik besleme kaybinda fabrika ayarina (tek atis modu) doner; I2C'ye
 * cevap vermeyi surdurur ama yeni olcum yapmaz ve hep 0 okunur. Ayar geri okunarak
 * bu durum yakalanir. Bit 15 (OS) durum biti oldugu icin karsilastirilmaz.
 */
static uint8_t ADS1115_ConfigOk(void)
{
  uint16_t cfg = 0U;
  if (!ADS1115_ReadReg(ADS1115_REG_CFG, &cfg)) { return 0U; }
  return ((cfg & 0x7FFFU) == ADS1115_CFG_VALUE) ? 1U : 0U;
}

static uint8_t ADS1115_ReadRaw(int16_t *raw_out)
{
  uint16_t value = 0U;
  if (!ADS1115_ReadReg(ADS1115_REG_CONV, &value)) { return 0U; }
  *raw_out = (int16_t)value;
  return 1U;
}

static void UART_SendStr(const char *s)
{
  if (g_dest & SRC_ESP) { Esp_SendText(s); }
  if (!(g_dest & SRC_USB)) { return; }

  /* Arka planda giden osiloskop satiri bitsin (iki kanalda ~180 ms) */
  uint32_t t0 = HAL_GetTick();
  while (huart2.gState != HAL_UART_STATE_READY && (HAL_GetTick() - t0) < 400U) { }

  HAL_UART_Transmit(&huart2, (uint8_t *)s, (uint16_t)strlen(s), 50U);
}

static uint8_t Parse_PositiveDouble(const char *str, double *out_val)
{
  double val = 0.0;
  double frac = 0.1;
  uint8_t has_digit = 0U;
  uint8_t in_frac = 0U;

  while (*str == ' ' || *str == '\t') { str++; }
  if (*str == '\0') { return 0U; }

  while (*str != '\0')
  {
    if (*str >= '0' && *str <= '9')
    {
      has_digit = 1U;
      if (!in_frac)
      {
        val = val * 10.0 + (double)(*str - '0');
      }
      else
      {
        val += (double)(*str - '0') * frac;
        frac *= 0.1;
      }
    }
    else if (*str == '.' && !in_frac)
    {
      in_frac = 1U;
    }
    else if (*str == ' ' || *str == '\t')
    {
      break;
    }
    else
    {
      return 0U;
    }
    str++;
  }

  if (!has_digit) { return 0U; }
  *out_val = val;
  return 1U;
}

static void Process_Command(char *line)
{
  /* Bastaki ve sondaki bosluklari temizle, buyuk harfe cevir */
  while (*line == ' ' || *line == '\t') { line++; }
  size_t len = strlen(line);
  while (len > 0U && (line[len - 1U] == ' ' || line[len - 1U] == '\t'))
  {
    line[--len] = '\0';
  }
  if (len == 0U) { return; }

  for (size_t i = 0U; i < len; i++)
  {
    line[i] = (char)toupper((unsigned char)line[i]);
  }

  /* Panelin taramasi surerken telefon frekansi, dalgayi veya cikisi degistirirse olcum bozulur */
  if (g_sweep != 0U && (HAL_GetTick() - g_sweep_tick) > SWEEP_LOST_MS) { g_sweep = 0U; }
  if (g_sweep != 0U && g_dest == SRC_ESP &&
      (strncmp(line, "FREQ:", 5U) == 0 || strncmp(line, "WAVE:", 5U) == 0 ||
       strncmp(line, "OUT:", 4U) == 0 || strncmp(line, "TEST:", 5U) == 0))
  {
    UART_SendStr("ERR:BUSY\r\n");
    return;
  }

  if (strcmp(line, "PING") == 0)
  {
    UART_SendStr("PONG:SIGGEN_V1\r\n");
  }
  else if (strncmp(line, "PING:", 5U) == 0)      /* Tarayici gidis donus suresini olcer */
  {
    char tx_buf[CMD_BUF_SIZE + 4U];
    snprintf(tx_buf, sizeof(tx_buf), "PONG:%s\r\n", line + 5U);
    UART_SendStr(tx_buf);
  }
  else if (strncmp(line, "BODE:", 5U) == 0 && g_dest == SRC_USB)   /* Panelin taramasi telefonda da cizilir */
  {
    g_sweep = (line[5] == 'B' || line[5] == 'P') ? 1U : 0U;
    g_sweep_tick = HAL_GetTick();
    Esp_SendText(line);
    UART_SendStr("OK:BODE\r\n");
  }
  else if (strncmp(line, "FREQ:", 5U) == 0)
  {
    double new_freq = 0.0;
    if (!Parse_PositiveDouble(line + 5U, &new_freq) ||
        new_freq < AD9833_MIN_FREQ_HZ || new_freq > AD9833_MAX_FREQ_HZ)
    {
      UART_SendStr("ERR:FREQ_RANGE\r\n");
      return;
    }
    g_freq_hz = new_freq;
    AD9833_Apply();
    UART_SendStr("OK:FREQ\r\n");
  }
  else if (strncmp(line, "WAVE:", 5U) == 0)
  {
    const char *w = line + 5U;
    if (strcmp(w, "SIN") == 0)      { g_wave = WAVE_SIN; }
    else if (strcmp(w, "TRI") == 0) { g_wave = WAVE_TRI; }
    else if (strcmp(w, "SQR") == 0) { g_wave = WAVE_SQR; }
    else
    {
      UART_SendStr("ERR:WAVE_TYPE\r\n");
      return;
    }
    AD9833_Apply();
    UART_SendStr("OK:WAVE\r\n");
  }
  else if (strncmp(line, "OUT:", 4U) == 0)
  {
    if (line[4] == '1' && line[5] == '\0')
    {
      g_out_enabled = 1U;
      AD9833_Apply();
      UART_SendStr("OK:OUT\r\n");
    }
    else if (line[4] == '0' && line[5] == '\0')
    {
      g_out_enabled = 0U;
      AD9833_Apply();
      UART_SendStr("OK:OUT\r\n");
    }
    else
    {
      UART_SendStr("ERR:OUT_VAL\r\n");
    }
  }
  else if (strcmp(line, "DIAG") == 0)
  {
    Send_Diag();
  }
  else if (strcmp(line, "TEST:1") == 0)
  {
    LineTest_Set(1U);
    UART_SendStr("OK:TEST\r\n");
  }
  else if (strcmp(line, "TEST:0") == 0)
  {
    LineTest_Set(0U);
    UART_SendStr("OK:TEST\r\n");
  }
  else if (strncmp(line, "SCP:", 4U) == 0)
  {
    UART_SendStr(Scope_Configure(line + 4U) ? "OK:SCP\r\n" : "ERR:SCP_ARG\r\n");
  }
  else if (strcmp(line, "DMM:1") == 0 || strcmp(line, "DMM:0") == 0)
  {
    if (line[4] == '1') { g_dmm_want |= g_dest; }
    else                { g_dmm_want &= (uint8_t)~g_dest; }
    Dmm_Set((g_dmm_want != 0U) ? 1U : 0U);
    UART_SendStr("OK:DMM\r\n");
  }
  else if (strncmp(line, "AMP:", 4U) == 0)
  {
    UART_SendStr("ERR:MANUAL_POT\r\n");
  }
  else if (strncmp(line, "MODE:", 5U) == 0)
  {
    UART_SendStr("ERR:ONLY_GEN\r\n");
  }
  else
  {
    UART_SendStr("ERR:UNKNOWN_CMD\r\n");
  }
}

/*
 * Pini 0 ve 1 yapip gercek seviyesini geri okur. Kisa devreyi yakalar;
 * kopuk kabloyu yakalayamaz (onun icin TEST:1 + multimetre).
 */
static const char *Line_Check(uint16_t pin)
{
  GPIO_PinState old = (AD9833_PORT->ODR & pin) ? GPIO_PIN_SET : GPIO_PIN_RESET;
  uint8_t high_ok, low_ok;

  HAL_GPIO_WritePin(AD9833_PORT, pin, GPIO_PIN_SET);
  AD9833_Delay();
  high_ok = (HAL_GPIO_ReadPin(AD9833_PORT, pin) == GPIO_PIN_SET) ? 1U : 0U;
  HAL_GPIO_WritePin(AD9833_PORT, pin, GPIO_PIN_RESET);
  AD9833_Delay();
  low_ok = (HAL_GPIO_ReadPin(AD9833_PORT, pin) == GPIO_PIN_RESET) ? 1U : 0U;
  HAL_GPIO_WritePin(AD9833_PORT, pin, old);

  if (!high_ok) { return "GND"; }   /* GND'ye kisa devre */
  if (!low_ok)  { return "3V3"; }   /* 3.3 V'a kisa devre */
  return "OK";
}

static void Send_Diag(void)
{
  uint16_t cfg = 0U;
  uint8_t ads_reply = ADS1115_ReadReg(ADS1115_REG_CFG, &cfg);
  const char *sclk  = Line_Check(AD9833_SCLK_PIN);
  const char *sdata = Line_Check(AD9833_SDATA_PIN);
  const char *fsync = Line_Check(AD9833_FSYNC_PIN);
  AD9833_Apply();

  char tx_buf[128];
  snprintf(tx_buf, sizeof(tx_buf),
           "DIAG:FSYNC=%s,SCLK=%s,SDATA=%s,ADS=%u,CFG=%04X,RAW=%d,REINIT=%lu\r\n",
           fsync, sclk, sdata, (unsigned int)ads_reply, (unsigned int)cfg,
           (int)g_last_raw, (unsigned long)g_ads_reinit);
  UART_SendStr(tx_buf);
}

static void LineTest_Set(uint8_t enable)
{
  if (enable)
  {
    g_line_test       = 1U;
    g_line_test_level = 1U;
    g_line_test_start = HAL_GetTick();
    g_line_test_tick  = g_line_test_start;
    HAL_GPIO_WritePin(AD9833_PORT,
                      AD9833_FSYNC_PIN | AD9833_SCLK_PIN | AD9833_SDATA_PIN, GPIO_PIN_SET);
  }
  else if (g_line_test)
  {
    g_line_test = 0U;
    HAL_GPIO_WritePin(AD9833_PORT, AD9833_FSYNC_PIN | AD9833_SCLK_PIN, GPIO_PIN_SET);
    g_dds_running = 0U;          /* AD9833'u bastan kur */
    AD9833_Apply();
  }
}

static void LineTest_Task(uint32_t now)
{
  if ((now - g_line_test_start) >= LINE_TEST_MAX_MS)
  {
    LineTest_Set(0U);
    UART_SendStr("TEST:END\r\n");
    return;
  }
  if ((now - g_line_test_tick) >= LINE_TEST_STEP_MS)
  {
    g_line_test_tick = now;
    g_line_test_level ^= 1U;
    HAL_GPIO_WritePin(AD9833_PORT,
                      AD9833_FSYNC_PIN | AD9833_SCLK_PIN | AD9833_SDATA_PIN,
                      g_line_test_level ? GPIO_PIN_SET : GPIO_PIN_RESET);
  }
}

static void Send_Telemetry(void)
{
  uint8_t warn = 0U;

  /* ADS1115 sifirlanip olcumu birakmissa ayari yeniden yaz; bu turdaki ornekler gecersiz */
  if (g_ads_ok && !ADS1115_ConfigOk())
  {
    g_ads_reinit++;
    g_ads_sum   = 0;
    g_ads_count = 0U;
    g_ads_ok    = ADS1115_Init();
  }

  if (g_ads_ok && g_ads_count > 0U)
  {
    int32_t avg_raw = g_ads_sum / (int32_t)g_ads_count;
    g_ads_sum = 0;
    g_ads_count = 0U;

    /* PGA ±4.096V => 1 LSB = 0.125 mV = 1/8 mV */
    g_last_vads  = (avg_raw + 4) / 8;
    /* 1/2 bolucu => Vpeak = Vads * 2, Vpp = Vpeak * 2 */
    g_last_vpeak = (g_last_vads * 2 * V_CAL_SCALE_PERMILLE) / 1000;
    g_last_vpp   = g_last_vpeak * 2;

    if (g_last_vads >= ADS_OVER_VOLT_MV)
    {
      warn |= 1U;  /* Bit 0: ADS_IN asiri gerilim uyarisi */
    }
  }
  else if (!g_ads_ok)
  {
    g_last_vads  = 0;
    g_last_vpeak = 0;
    g_last_vpp   = 0;
    warn |= 2U;    /* Bit 1: ADS1115 I2C bagli degil / hata */
  }

  const char *w_str = "SIN";
  if (g_wave == WAVE_TRI)      { w_str = "TRI"; }
  else if (g_wave == WAVE_SQR) { w_str = "SQR"; }

  uint32_t f_tenths = (uint32_t)(g_freq_hz * 10.0 + 0.5);
  uint32_t f_int    = f_tenths / 10U;
  uint32_t f_dec    = f_tenths % 10U;

  char tx_buf[128];
  snprintf(tx_buf, sizeof(tx_buf),
           "STAT:F=%lu.%lu,W=%s,OUT=%u,VADS_MV=%ld,VPEAK_MV=%ld,VPP_MV=%ld,WARN=%u\r\n",
           (unsigned long)f_int,
           (unsigned long)f_dec,
           w_str,
           (unsigned int)g_out_enabled,
           (long)g_last_vads,
           (long)g_last_vpeak,
           (long)g_last_vpp,
           (unsigned int)warn);

  UART_SendStr(tx_buf);
}

static uint8_t Dmm_Read(uint16_t addr, uint8_t reg, uint16_t *value)
{
  uint8_t buf[2] = { 0, 0 };
  if (HAL_I2C_Mem_Read(&hi2c1, addr, reg, I2C_MEMADD_SIZE_8BIT, buf, 2U, 20U) != HAL_OK) { return 0U; }
  *value = (uint16_t)(((uint16_t)buf[0] << 8) | buf[1]);
  return 1U;
}

static uint8_t Dmm_Write(uint16_t addr, uint8_t reg, uint16_t value)
{
  uint8_t buf[2] = { (uint8_t)(value >> 8), (uint8_t)(value & 0xFFU) };
  return (HAL_I2C_Mem_Write(&hi2c1, addr, reg, I2C_MEMADD_SIZE_8BIT, buf, 2U, 20U) == HAL_OK) ? 1U : 0U;
}

static void Dmm_ClearSums(void)
{
  for (uint32_t i = 0U; i < DMM_SLOTS; i++) { g_dmm_sum[i] = 0; g_dmm_cnt[i] = 0; }
  g_dmm_shunt_sum = 0;
  g_dmm_bus_sum   = 0;
  g_dmm_ina_cnt   = 0;
}

/* Cevap vermeyen modulleri (yeniden) baslatir */
static void Dmm_FindDevices(uint32_t now)
{
  if (!g_dmm_ads_ok)
  {
    g_dmm_slot      = 0U;
    g_dmm_slot_tick = now;
    g_dmm_ads_ok    = Dmm_Write(DMM_ADS_ADDR, ADS1115_REG_CFG, g_dmm_cfg[0]);
  }
  if (!g_dmm_ina_ok)
  {
    g_dmm_ina_tick = now;
    g_dmm_ina_ok   = Dmm_Write(DMM_INA_ADDR, DMM_INA_REG_CFG, DMM_INA_CFG_VALUE);
  }
  g_dmm_retry_tick = now;
}

static void Dmm_Set(uint8_t enable)
{
  if (enable && !g_dmm_on)
  {
    uint32_t now = HAL_GetTick();
    Dmm_ClearSums();
    g_dmm_ads_ok = 0U;
    g_dmm_ina_ok = 0U;
    Dmm_FindDevices(now);
    g_dmm_report_tick = now;
  }
  g_dmm_on = enable;
}

/* D: A1-A3, M: A3, O: A2, R: A0 (uV); S: sont (0.1 uV); B: hat (uV); OK: bit 0 ADS1115, bit 1 INA226 */
static void Dmm_Report(void)
{
  int32_t v[DMM_SLOTS] = { 0 };
  int32_t shunt = 0;
  int32_t bus   = 0;
  uint16_t cfg  = 0U;
  uint8_t ads   = g_dmm_ads_ok;
  uint8_t ina;

  for (uint32_t i = 0U; i < DMM_SLOTS; i++) { if (g_dmm_cnt[i] == 0) { ads = 0U; } }
  if (ads)
  {
    v[0] = (g_dmm_sum[0] * 125) / (2 * g_dmm_cnt[0]);       /* 1 LSB = 62.5 uV */
    for (uint32_t i = 1U; i < DMM_SLOTS; i++) { v[i] = (g_dmm_sum[i] * 125) / g_dmm_cnt[i]; }
  }

  /* Besleme anlik kesildiyse INA226 fabrika ayarina doner; yeniden kur */
  if (g_dmm_ina_ok && (!Dmm_Read(DMM_INA_ADDR, DMM_INA_REG_CFG, &cfg) || cfg != DMM_INA_CFG_VALUE))
  {
    g_dmm_ina_ok = 0U;
  }
  ina = (g_dmm_ina_ok && g_dmm_ina_cnt > 0) ? 1U : 0U;
  if (ina)
  {
    shunt = (g_dmm_shunt_sum * 25) / g_dmm_ina_cnt;
    bus   = (g_dmm_bus_sum / g_dmm_ina_cnt) * 1250;
  }
  Dmm_ClearSums();

  char tx_buf[128];
  snprintf(tx_buf, sizeof(tx_buf), "DMM:D=%ld,M=%ld,O=%ld,R=%ld,S=%ld,B=%ld,OK=%u\r\n",
           (long)v[0], (long)v[1], (long)v[2], (long)v[3], (long)shunt, (long)bus,
           (unsigned int)(ads | (ina << 1)));
  g_dest = g_dmm_want;           /* Yalnizca isteyene */
  UART_SendStr(tx_buf);
  g_dest = SRC_ALL;
}

static void Dmm_Task(void)
{
  uint32_t now = HAL_GetTick();    /* Komut islenirken gecen sure de sayilsin */
  uint16_t raw = 0U;
  uint16_t bus = 0U;

  if (!g_dmm_on) { return; }

  if (g_dmm_ads_ok && (now - g_dmm_slot_tick) >= DMM_SLOT_MS)
  {
    if (Dmm_Read(DMM_ADS_ADDR, ADS1115_REG_CONV, &raw))
    {
      g_dmm_sum[g_dmm_slot] += (int16_t)raw;
      g_dmm_cnt[g_dmm_slot]++;
      g_dmm_slot   = (uint8_t)((g_dmm_slot + 1U) % DMM_SLOTS);
      g_dmm_ads_ok = Dmm_Write(DMM_ADS_ADDR, ADS1115_REG_CFG, g_dmm_cfg[g_dmm_slot]);
    }
    else
    {
      g_dmm_ads_ok = 0U;
    }
    g_dmm_slot_tick = HAL_GetTick();       /* Sure, yeni cevrim basladiktan sonra sayilir */
  }

  if (g_dmm_ina_ok && (now - g_dmm_ina_tick) >= DMM_INA_PERIOD_MS)
  {
    g_dmm_ina_tick = now;
    if (Dmm_Read(DMM_INA_ADDR, DMM_INA_REG_SHUNT, &raw) && Dmm_Read(DMM_INA_ADDR, DMM_INA_REG_BUS, &bus))
    {
      g_dmm_shunt_sum += (int16_t)raw;
      g_dmm_bus_sum   += (int16_t)bus;
      g_dmm_ina_cnt++;
    }
    else
    {
      g_dmm_ina_ok = 0U;
    }
  }

  if ((!g_dmm_ads_ok || !g_dmm_ina_ok) && (now - g_dmm_retry_tick) >= ADS_RETRY_PERIOD_MS)
  {
    Dmm_FindDevices(now);
  }

  if ((now - g_dmm_report_tick) >= DMM_REPORT_MS)
  {
    g_dmm_report_tick = now;
    Dmm_Report();
  }
}

/*
 * Osiloskop: TIM2 -> ADC1 -> DMA1 Kanal 1. CubeMX ayarina dokunmamak icin
 * cevre birimleri dogrudan kaydedicilerden kurulur.
 */
static void Scope_Init(void)
{
  GPIO_InitTypeDef gpio = {0};
  uint32_t t0;

  gpio.Pin  = GPIO_PIN_0 | GPIO_PIN_1;
  gpio.Mode = GPIO_MODE_ANALOG;
  gpio.Pull = GPIO_NOPULL;
  HAL_GPIO_Init(GPIOA, &gpio);

  __HAL_RCC_DMA1_CLK_ENABLE();
  __HAL_RCC_TIM2_CLK_ENABLE();
  __HAL_RCC_ADC12_CLK_ENABLE();

  ADC12_COMMON->CCR = ADC12_CCR_CKMODE_0;        /* ADC saati = HCLK = 72 MHz */

  ADC1->CR = 0U;                                 /* Regulatoru ac */
  ADC1->CR = ADC_CR_ADVREGEN_0;
  HAL_Delay(1);
  ADC1->CR |= ADC_CR_ADCAL;                      /* Kendi kalibrasyonu */
  t0 = HAL_GetTick();
  while ((ADC1->CR & ADC_CR_ADCAL) && (HAL_GetTick() - t0) < 10U) { }
  HAL_Delay(1);
  ADC1->ISR = ADC_ISR_ADRDY;
  ADC1->CR |= ADC_CR_ADEN;
  t0 = HAL_GetTick();
  while (!(ADC1->ISR & ADC_ISR_ADRDY) && (HAL_GetTick() - t0) < 10U) { }

  TIM2->CR1 = 0U;
  TIM2->PSC = 0U;
  TIM2->CR2 = TIM_CR2_MMS_1;                     /* Her tasmada TRGO */
}

static void Scope_Stop(void)
{
  TIM2->CR1 = 0U;
  if (ADC1->CR & ADC_CR_ADSTART)
  {
    uint32_t t0 = HAL_GetTick();
    ADC1->CR |= ADC_CR_ADSTP;
    while ((ADC1->CR & ADC_CR_ADSTP) && (HAL_GetTick() - t0) < 5U) { }
  }
  ADC1->CFGR = 0U;
  DMA1_Channel1->CCR = 0U;
  DMA1->IFCR = DMA_IFCR_CGIF1;
  g_scp_busy = 0U;
}

static void Scope_Start(uint32_t now)
{
  Scope_Stop();

  DMA1_Channel1->CPAR  = (uint32_t)&ADC1->DR;
  DMA1_Channel1->CMAR  = (uint32_t)g_scp_adc;
  DMA1_Channel1->CNDTR = SCOPE_CAPTURE * g_scp_nch;
  DMA1_Channel1->CCR   = DMA_CCR_MINC | DMA_CCR_MSIZE_0 | DMA_CCR_PSIZE_0 |
                         DMA_CCR_PL_1 | DMA_CCR_EN;

  /* Cevrim sirasi: CH1, CH2 veya ikisi arka arkaya */
  uint32_t smp = 4U;                             /* 19.5 cevrim */
  if (g_scp_mask == 3U)
  {
    if      (g_scp_ticks >= SCOPE_SMP_LONG_TICKS) { smp = 6U; }
    else if (g_scp_ticks >= SCOPE_SMP_MID_TICKS)  { smp = 5U; }
    ADC1->SQR1 = (1UL << ADC_SQR1_L_Pos) | (1UL << ADC_SQR1_SQ1_Pos) | (2UL << ADC_SQR1_SQ2_Pos);
  }
  else
  {
    ADC1->SQR1 = (uint32_t)g_scp_mask << ADC_SQR1_SQ1_Pos;
  }
  ADC1->SMPR1 = (smp << ADC_SMPR1_SMP1_Pos) | (smp << ADC_SMPR1_SMP2_Pos);
  ADC1->ISR  = ADC_ISR_OVR | ADC_ISR_EOC | ADC_ISR_EOS;
  ADC1->CFGR = ADC_CFGR_DMAEN | ADC_CFGR_OVRMOD | ADC_CFGR_EXTEN_0 |
               (11UL << ADC_CFGR_EXTSEL_Pos);    /* Olay 11: TIM2_TRGO, yukselen kenar */

  TIM2->ARR = g_scp_ticks - 1U;
  TIM2->EGR = TIM_EGR_UG;
  ADC1->CR |= ADC_CR_ADSTART;
  TIM2->CR1 = TIM_CR1_CEN;

  g_scp_start = now;
  g_scp_limit = (SCOPE_CAPTURE * g_scp_ticks) / 72000U + 100U;
  g_scp_busy  = 1U;
}

/* Tetik noktasini bulur; ekranda g_scp_pre. noktaya gelecek sekilde secilir. Yoksa -1. */
static int32_t Scope_FindTrigger(void)
{
  uint8_t armed = 0U;
  uint32_t last = g_scp_pre + SCOPE_CAPTURE - SCOPE_SAMPLES;

  for (uint32_t i = 0U; i <= last; i++)
  {
    int32_t v = (int32_t)g_scp_adc[i * g_scp_nch + g_scp_src] - g_scp_level;
    if (g_scp_falling != 0U) { v = -v; }

    if (v < -SCOPE_HYST)
    {
      armed = 1U;
    }
    else if (armed != 0U && v >= 0)
    {
      if (i >= g_scp_pre) { return (int32_t)i; }
      armed = 0U;
    }
  }
  return -1;
}

/* Her 12 bit ornek iki yazdirilabilir karakter olur: '0' + ust 6 bit, '0' + alt 6 bit */
static uint32_t Scope_Encode(uint32_t pos, uint32_t first)
{
  for (uint32_t ch = 0U; ch < g_scp_nch; ch++)
  {
    for (uint32_t i = 0U; i < SCOPE_SAMPLES; i++)
    {
      uint32_t raw = g_scp_adc[(first + i) * g_scp_nch + ch];
      g_scp_tx[pos++] = (char)(48U + ((raw >> 6) & 0x3FU));
      g_scp_tx[pos++] = (char)(48U + (raw & 0x3FU));
    }
  }
  return pos;
}

static void Scope_Task(uint32_t now)
{
  if (g_scp_mode == SCOPE_OFF) { return; }

  if (!g_scp_busy)
  {
    /* Onceki satir tamamen gitmeden olcme: gonderim sirasinda A1'e parazit giriyor */
    if (huart2.gState == HAL_UART_STATE_READY && Esp_Idle()) { Scope_Start(HAL_GetTick()); }
    return;
  }
  if (!(DMA1->ISR & DMA_ISR_TCIF1))
  {
    if ((now - g_scp_start) > g_scp_limit) { Scope_Stop(); }   /* Takildiysa bastan basla */
    return;
  }
  if (huart2.gState != HAL_UART_STATE_READY) { return; }       /* Onceki satir hala gidiyor */

  Scope_Stop();
  /* ADC'nin durustan sonraki ilk cevrimi hatali cikiyor; yerine ikinci ornek konur */
  for (uint32_t ch = 0U; ch < g_scp_nch; ch++) { g_scp_adc[ch] = g_scp_adc[g_scp_nch + ch]; }
  int32_t trig = Scope_FindTrigger();
  if (trig < 0 && g_scp_mode != SCOPE_AUTO)
  {
    return;                      /* Bir sonraki turda yeniden baslar; arada bekleyen isler yapilir */
  }

  uint32_t first = (trig >= 0) ? ((uint32_t)trig - g_scp_pre) : 0U;
  uint8_t want = g_scp_want;
  if (g_scp_mode == SCOPE_SINGLE)                /* Digerlerinde goruntu gidince yeniden yakalar */
  {
    g_scp_mode = SCOPE_OFF;
    g_scp_want = 0U;
  }
  if (want & SRC_ESP) { Esp_QueueScope(first, (trig >= 0) ? 1U : 0U); }
  if (!(want & SRC_USB)) { return; }             /* USB cok yavas: istemiyorsa ESP'yi bekletmesin */

  int head = snprintf(g_scp_tx, 40U, "SCOPE:%lu,%u,%lu,%u:",
                      (unsigned long)g_scp_ticks, (unsigned int)g_scp_mask,
                      (unsigned long)g_scp_pre, (trig >= 0) ? 1U : 0U);
  uint32_t len = Scope_Encode((uint32_t)head, first);
  g_scp_tx[len++] = '\r';
  g_scp_tx[len++] = '\n';
  HAL_UART_Transmit_IT(&huart2, (uint8_t *)g_scp_tx, (uint16_t)len);
}

/* "0" veya "mod,kanal maskesi,aralik,tetik kanali,kenar,seviye,on nokta" */
static uint8_t Scope_Configure(const char *args)
{
  uint32_t v[7] = {0};
  uint32_t n = 0U;
  const char *p = args;

  while (n < 7U)
  {
    char *end;
    if (*p < '0' || *p > '9') { return 0U; }
    v[n++] = strtoul(p, &end, 10);
    p = end;
    if (*p != ',') { break; }
    p++;
  }
  if (*p != '\0') { return 0U; }

  if (n == 1U && v[0] == SCOPE_OFF)
  {
    g_scp_want &= (uint8_t)~g_dest;
    if (g_scp_want == 0U)        /* Baska izleyen varsa surer */
    {
      g_scp_mode = SCOPE_OFF;
      Scope_Stop();
    }
    return 1U;
  }

  uint32_t nch = (v[1] == 3U) ? 2U : 1U;
  if (n != 7U || v[0] < SCOPE_AUTO || v[0] > SCOPE_SINGLE || v[1] < 1U || v[1] > 3U ||
      v[2] < SCOPE_CONV_TICKS * nch || v[2] > SCOPE_MAX_TICKS ||
      v[3] < 1U || v[3] > 2U || v[4] > 1U || v[5] > 4095U ||
      v[6] < 1U || v[6] >= SCOPE_SAMPLES)
  {
    return 0U;
  }

  if (g_sweep != 0U && g_dest == SRC_ESP)        /* Goruntuyu alir ama taramanin ayarini bozmaz */
  {
    g_scp_want |= g_dest;
    return 1U;
  }

  Scope_Stop();
  g_scp_mode    = (uint8_t)v[0];
  g_scp_mask    = (uint8_t)v[1];
  g_scp_nch     = (uint8_t)nch;
  g_scp_ticks   = v[2];
  g_scp_src     = (nch == 2U && v[3] == 2U) ? 1U : 0U;
  g_scp_falling = (uint8_t)v[4];
  g_scp_level   = (int32_t)v[5];
  g_scp_pre     = v[6];
  g_scp_want   |= g_dest;
  return 1U;
}

/*
 * ESP32-C3 koprusu. CubeMX ayarina dokunmamak icin USART1 dogrudan kaydedicilerden
 * kurulur. Iki yon de DMA ile calisir: kesme yoktur, ana dongu ve olcum beklemez.
 */
static void Esp_Init(void)
{
  GPIO_InitTypeDef gpio = {0};

  for (uint32_t i = 0U; i < 256U; i++)           /* CRC-16/CCITT, 0x1021 */
  {
    uint32_t c = i << 8;
    for (uint32_t b = 0U; b < 8U; b++) { c = (c & 0x8000U) ? ((c << 1) ^ 0x1021U) : (c << 1); }
    g_esp_crc[i] = (uint16_t)c;
  }

  __HAL_RCC_DMA1_CLK_ENABLE();
  __HAL_RCC_USART1_CLK_ENABLE();
  __HAL_RCC_USART1_CONFIG(RCC_USART1CLKSOURCE_SYSCLK);

  gpio.Pin       = GPIO_PIN_9 | GPIO_PIN_10;
  gpio.Mode      = GPIO_MODE_AF_PP;
  gpio.Pull      = GPIO_PULLUP;                  /* ESP takili degilken hat gurultu almasin */
  gpio.Speed     = GPIO_SPEED_FREQ_HIGH;
  gpio.Alternate = GPIO_AF7_USART1;
  HAL_GPIO_Init(GPIOA, &gpio);

  USART1->CR1 = 0U;
  USART1->BRR = SystemCoreClock / ESP_BAUD;
  USART1->CR3 = USART_CR3_DMAT | USART_CR3_DMAR | USART_CR3_OVRDIS;
  DMA1_Channel4->CPAR  = (uint32_t)&USART1->TDR;
  DMA1_Channel5->CPAR  = (uint32_t)&USART1->RDR;
  DMA1_Channel5->CMAR  = (uint32_t)g_esp_rx;
  DMA1_Channel5->CNDTR = ESP_RX_SIZE;
  DMA1_Channel5->CCR   = DMA_CCR_MINC | DMA_CCR_CIRC | DMA_CCR_EN;
  USART1->CR1 = USART_CR1_TE | USART_CR1_RE | USART_CR1_UE;
}

/* Satiri kuyruga koyar; ESP yavassa satir atilir, olcum beklemez */
static void Esp_SendText(const char *s)
{
  uint32_t next = (g_esp_text_head + 1U) % ESP_TEXT_SLOTS;
  uint32_t len = strlen(s);

  while (len > 0U && (s[len - 1U] == '\n' || s[len - 1U] == '\r')) { len--; }
  if (len > ESP_TEXT_MAX) { len = ESP_TEXT_MAX; }
  if (len == 0U || next == g_esp_text_tail) { return; }
  memcpy(&g_esp_text[g_esp_text_head][ESP_HEAD], s, len);
  g_esp_text_len[g_esp_text_head] = len;
  g_esp_text_head = next;
}

/* Yakalanan ornekleri sikistirir: 2 ornek (12 bit) = 3 bayt */
static void Esp_QueueScope(uint32_t first, uint8_t triggered)
{
  uint8_t *p = &g_esp_scope[ESP_HEAD];

  memcpy(p, &g_scp_ticks, 4U);
  p[4] = (uint8_t)g_scp_pre;
  p[5] = (uint8_t)(g_scp_pre >> 8);
  p[6] = g_scp_mask;
  p[7] = triggered;
  p += 8;
  for (uint32_t ch = 0U; ch < g_scp_nch; ch++)
  {
    const uint16_t *src = &g_scp_adc[first * g_scp_nch + ch];
    for (uint32_t i = 0U; i < SCOPE_SAMPLES; i += 2U)
    {
      uint32_t a = src[0], b = src[g_scp_nch];
      src += 2U * g_scp_nch;
      *p++ = (uint8_t)a;
      *p++ = (uint8_t)((a >> 8) | (b << 4));
      *p++ = (uint8_t)(b >> 4);
    }
  }
  g_esp_scope_len = (uint32_t)(p - &g_esp_scope[ESP_HEAD]);
}

static uint8_t Esp_Idle(void)
{
  return (g_esp_sending == 0U && g_esp_scope_len == 0U && g_esp_text_head == g_esp_text_tail) ? 1U : 0U;
}

/* Hat bosalinca once metin (cevaplar), sonra goruntu gider */
static void Esp_Transmit(uint8_t quiet)
{
  uint8_t *p;
  uint32_t len;
  uint32_t crc = 0xFFFFU;

  if (g_esp_sending != 0U)
  {
    if (!(DMA1->ISR & DMA_ISR_TCIF4)) { return; }
    if (g_esp_sending == ESP_PKT_TEXT) { g_esp_text_tail = (g_esp_text_tail + 1U) % ESP_TEXT_SLOTS; }
    else                               { g_esp_scope_len = 0U; }
    g_esp_sending = 0U;
  }
  if (quiet) { return; }

  if (g_esp_text_tail != g_esp_text_head)
  {
    g_esp_sending = ESP_PKT_TEXT;
    p   = g_esp_text[g_esp_text_tail];
    len = g_esp_text_len[g_esp_text_tail];
  }
  else if (g_esp_scope_len != 0U)
  {
    g_esp_sending = ESP_PKT_SCOPE;
    p   = g_esp_scope;
    len = g_esp_scope_len;
  }
  else
  {
    return;
  }

  p[0] = 0xA5U;
  p[1] = 0x5AU;
  p[2] = g_esp_sending;
  p[3] = g_esp_seq++;
  p[4] = (uint8_t)len;
  p[5] = (uint8_t)(len >> 8);
  len += ESP_HEAD;
  for (uint32_t i = 2U; i < len; i++) { crc = ((crc << 8) & 0xFFFFU) ^ g_esp_crc[(crc >> 8) ^ p[i]]; }
  p[len++] = (uint8_t)crc;
  p[len++] = (uint8_t)(crc >> 8);

  DMA1_Channel4->CCR   = 0U;
  DMA1->IFCR           = DMA_IFCR_CGIF4;
  DMA1_Channel4->CMAR  = (uint32_t)p;
  DMA1_Channel4->CNDTR = len;
  DMA1_Channel4->CCR   = DMA_CCR_MINC | DMA_CCR_DIR | DMA_CCR_EN;
}

static void Esp_Receive(uint32_t now)
{
  uint32_t end = (ESP_RX_SIZE - DMA1_Channel5->CNDTR) % ESP_RX_SIZE;

  while (g_esp_rx_pos != end)
  {
    char c = (char)g_esp_rx[g_esp_rx_pos];
    g_esp_rx_pos = (g_esp_rx_pos + 1U) % ESP_RX_SIZE;

    if (c == '\n')
    {
      if (g_esp_line_len > 0U && g_esp_line_len < CMD_BUF_SIZE)
      {
        g_esp_line[g_esp_line_len] = '\0';
        g_esp_seen = now;
        g_dest = SRC_ESP;
        Process_Command(g_esp_line);
        g_dest = SRC_ALL;
      }
      g_esp_line_len = 0U;
    }
    else if (c != '\r' && g_esp_line_len < CMD_BUF_SIZE)
    {
      if (g_esp_line_len < CMD_BUF_SIZE - 1U) { g_esp_line[g_esp_line_len] = c; }
      g_esp_line_len++;          /* Cok uzun satir CMD_BUF_SIZE'a ulasir ve atilir */
    }
  }

  /* ESP sustu (kablo, besleme): onun istekleri birakilir, panel yavaslamasin */
  if (((g_scp_want | g_dmm_want) & SRC_ESP) && (now - g_esp_seen) > ESP_LOST_MS)
  {
    g_dest = SRC_ESP;
    Scope_Configure("0");
    g_dest = SRC_ALL;
    g_dmm_want &= (uint8_t)~SRC_ESP;
    if (g_dmm_want == 0U) { Dmm_Set(0U); }
  }
}

void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
  if (huart->Instance == USART2)
  {
    if (g_rx_byte != '\r')
    {
      if (g_rx_byte == '\n')
      {
        if (!g_cmd_ready && g_rx_idx > 0U)
        {
          g_rx_buf[g_rx_idx] = '\0';
          memcpy(g_cmd_buf, g_rx_buf, g_rx_idx + 1U);
          g_cmd_ready = 1U;
        }
        g_rx_idx = 0U;
      }
      else if (g_rx_idx < (CMD_BUF_SIZE - 1U))
      {
        g_rx_buf[g_rx_idx++] = (char)g_rx_byte;
      }
      else
      {
        g_rx_idx = 0U;
      }
    }
    HAL_UART_Receive_IT(&huart2, &g_rx_byte, 1U);
  }
}

void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)
{
  if (huart->Instance == USART2)
  {
    g_rx_idx = 0U;
    HAL_UART_Receive_IT(&huart2, &g_rx_byte, 1U);
  }
}
/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}
#ifdef USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
