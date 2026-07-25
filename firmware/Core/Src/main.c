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
#include "usb_device.h"
#include "gpio.h"
#include "usbd_cdc_if.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include <stdio.h>
#include <string.h>
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */
#define MORSE_RX_BUFFER_SIZE 256
volatile uint8_t  g_morse_msg[MORSE_RX_BUFFER_SIZE];
volatile uint16_t g_morse_msg_len = 0;
volatile uint8_t  g_morse_msg_ready = 0;

/* Tabela de tempos do protocolo (secao 9 do plano) -- valores em 1,25x em
   relacao ao original (200/600/600/1400/2500) mantendo as mesmas proporcoes
   (1 : 3 : 3 : 7). O atraso de deteccao acustica (buzzer levando um tempo
   pra soar alto o bastante, sensor levando um tempo pra reagir) e' um valor
   praticamente FIXO em ms -- nao escala com o protocolo. Com o protocolo
   um pouco mais lento, esse atraso fixo vira uma fatia menor de cada janela
   de tempo, entao fica mais dificil uma pausa real de "dentro da letra" ser
   medida como se fosse "fim de letra". Custo: mensagens demoram ~25% a mais
   pra transmitir. IMPORTANTE: atualizar a tabela da secao 9 do relatorio
   final com estes valores. */
#define T_DOT         250
#define T_DASH        750
#define T_LETTER_GAP  750
#define T_WORD_GAP    1750
#define T_END_GAP     3125

/* --- Recepcao acustica (sensor de som -> PA5 -> EXTI, ambas as bordas) --- */
#define MORSE_ACOUSTIC_BUF_SIZE 256

/* Limiares de classificacao: ponto medio entre os valores fixados no
   protocolo (secao 9 do plano), para tolerar jitter da medicao por HAL_GetTick(). */
#define TONE_CLASSIFY_MS  ((T_DOT + T_DASH) / 2)          /* 500 ms: <=ponto, >=traco */

/* GAP_LETTER_MS decide se uma pausa e' "dentro da mesma letra" (200ms
   nominal, buzzer so respira entre simbolos) ou "fim de letra" (600ms
   nominal). O ponto medio exato (400ms) nao sobra folga: o sensor de som
   demora um pouco pra detectar o INICIO do proximo tom (o buzzer leva tempo
   pra soar alto o bastante, o comparador do sensor leva tempo pra cruzar o
   limiar) -- esse atraso e' praticamente fixo, nao escala com o protocolo,
   entao ele come a folga dos dois lados igual. Na pratica isso faz uma
   pausa real de 200ms (dentro da letra) as vezes medir mais que 400ms e
   virar um separador de letra por engano, quebrando a letra ao meio (ex.:
   'O' = "---" sendo lido como 'T'+'M' = "-" + "--"). ACOUSTIC_ONSET_MARGIN_MS
   empurra o limiar pra cima (mais perto de T_LETTER_GAP, mais longe de
   T_DOT) pra absorver esse atraso, sem mudar nenhum tempo que o buzzer
   realmente usa pra transmitir (protocolo da secao 9 continua o mesmo). */
#define ACOUSTIC_ONSET_MARGIN_MS 100
#define GAP_LETTER_MS     (((T_DOT + T_LETTER_GAP) / 2) + ACOUSTIC_ONSET_MARGIN_MS)  /* 600 ms */
#define GAP_WORD_MS       ((T_LETTER_GAP + T_WORD_GAP) / 2)/* 1250 ms: <=letra, >=palavra */

/* Filtro de ruido: qualquer borda que chegue com duracao menor que isso
   desde a borda anterior e' descartada como bounce eletrico/vibracao,
   nao como sinal de Morse (nenhum ponto real dura menos que T_DOT=200ms). */
#define NOISE_FILTER_MS   60

volatile uint8_t  g_rx_morse_buf[MORSE_ACOUSTIC_BUF_SIZE];
volatile uint16_t g_rx_morse_len = 0;
volatile uint8_t  g_rx_msg_ready = 0;   /* mensagem completa, pronta para enviar ao PC */

/* --- Flush parcial (letra a letra), independente do timeout de fim de frase ---
   RX_PARTIAL_FLUSH=1: sempre que uma LETRA fica completa, o buffer acumulado
   ate agora e' reenviado ao PC (com um '\n' emprestado so na transmissao, sem
   alterar g_rx_morse_buf). O flush de fim de frase (T_END_GAP) continua
   existindo do jeito que estava, so que agora fecha algo que o usuario ja viu
   aparecer aos poucos. Trocar para 0 restaura o comportamento antigo
   (so envia no fim da frase) sem remover nada.

   Importante: o flush parcial so acontece em fronteira de letra/palavra (ou,
   no caso da ULTIMA letra da frase, apos GAP_LETTER_MS de silencio -- ver
   comentario mais abaixo no loop principal), nunca no meio de uma letra.
   Se disparasse a cada simbolo (ponto/traco) individual, o PC decodificaria
   codigos incompletos como se fossem letras diferentes -- ex.: 'S' e' "...",
   e um flush apos o 1o ponto mostraria 'E', apos o 2o mostraria 'I', so
   virando 'S' de verdade no 3o. Isso pareceria erro de decodificacao numa
   demonstracao, entao o flush so roda quando a letra realmente fechou. */
#define RX_PARTIAL_FLUSH 1
#if RX_PARTIAL_FLUSH
volatile uint8_t  g_rx_dirty = 0;            /* 1 = ha conteudo novo (letra fechada) desde o ultimo flush parcial */
volatile uint16_t g_rx_last_flush_len = 0;   /* ate onde o buffer ja foi enviado (parcial ou final) */
static uint8_t    s_partial_tx[MORSE_ACOUSTIC_BUF_SIZE + 1];  /* buffer local p/ nao mexer no g_rx_morse_buf */
#endif

#define HANGOVER_MS       90    /* silencio sustentado p/ considerar o tom realmente encerrado
                                    (~40ms de decaimento acustico medidos no osciloscopio +
                                    folga extra pra tolerar uma queda breve de sinal NO MEIO
                                    de um toco continuo -- reflexo/ruido momentaneo -- sem
                                    cortar o traco ao meio) */
#define EDGE_DEBOUNCE_MS   2   /* debounce eletrico minimo, so p/ bounce genuino de contato --
                                    NAO e mais usado p/ filtrar o tom em si */

volatile uint8_t  g_tone_active       = 0;  /* 1 enquanto entendemos que ha som chegando agora */
volatile uint32_t g_tone_start_tick   = 0;  /* quando o tom atual comecou */
volatile uint32_t g_silence_start_tick = 0; /* quando o ultimo tom terminou de verdade */
volatile uint32_t g_last_edge_tick    = 0;  /* ultima borda valida vista, qualquer direcao */
volatile uint8_t  g_edge_seen         = 0;   /* 0 = ainda nao vimos nenhuma borda (ou acabamos de fechar msg) */
volatile uint32_t g_noise_count = 0;    /* quantas bordas foram descartadas pelo filtro de ruido */

/* --- Auto-mute do sensor durante a propria transmissao (evita auto-eco) ---
   O sensor de som desta placa capta o proprio buzzer dela, nao so o da
   placa remota -- nao ha como o EXTI distinguir "isso sou eu" de "isso e' a
   outra placa". SELF_ECHO_GUARD_MS cobre a mesma decaimento acustico usado
   em HANGOVER_MS (~40ms medidos no osciloscopio) para o som nao ficar
   "reverberando" logo apos o buzzer desligar. Isso NAO bloqueia a recepcao
   da placa remota -- so ignora bordas enquanto ESTA placa esta tocando o
   proprio buzzer, mantendo o full-duplex descrito na secao 3 do plano. */
#define SELF_ECHO_GUARD_MS 80
volatile uint8_t  g_buzzer_on       = 0;  /* 1 enquanto o buzzer desta placa esta ligado */
volatile uint32_t g_buzzer_off_tick = 0;  /* quando o buzzer desta placa desligou pela ultima vez */

/* --- Log de diagnostico temporario: manda o estado interno pro terminal a
   cada 500ms, independente de fechar mensagem. Ajuda a ver ONDE trava sem
   depender do timeout de 2500ms. Depois que a recepcao estiver validada,
   e' so trocar DEBUG_RX para 0. --- */
#define DEBUG_RX 1
#if DEBUG_RX
static uint32_t s_dbg_last_print = 0;
static char     s_dbg_line[80];
#endif
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */
void Morse_PlayMessage(const uint8_t *msg, uint16_t len);
static void Morse_Rx_AppendGap(char c, uint16_t count);
static void Morse_Rx_AppendSymbol(char c);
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
  MX_USB_DEVICE_Init();
  /* USER CODE BEGIN 2 */

  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
    {
      /* USER CODE END WHILE */

      /* USER CODE BEGIN 3 */
      if (g_morse_msg_ready)
      {
        Morse_PlayMessage((const uint8_t *)g_morse_msg, g_morse_msg_len);
        g_morse_msg_ready = 0;
      }

      /* <<< ADICIONAR AQUI: fecha o tom quando o hangover vence */
      if (g_tone_active)
      {
        uint32_t idle = HAL_GetTick() - g_last_edge_tick;
        if (idle >= HANGOVER_MS)
        {
          uint32_t tone_len = g_last_edge_tick - g_tone_start_tick;
          Morse_Rx_AppendSymbol(tone_len < TONE_CLASSIFY_MS ? '.' : '-');
          g_tone_active = 0;
          g_silence_start_tick = g_last_edge_tick;
        }
      }

      /* Fim de mensagem recebida por som: silencio prolongado sem nova borda.
         Isso nao pode ser detectado dentro da EXTI (nao ha borda nenhuma), por
         isso o timeout e' verificado aqui, por polling. */
      if (g_edge_seen && !g_rx_msg_ready && g_rx_morse_len > 0)
      {
        uint32_t idle_ms = HAL_GetTick() - g_last_edge_tick;
        if (idle_ms >= T_END_GAP)
        {
          Morse_Rx_AppendGap('#', 5);
          Morse_Rx_AppendGap('\n', 1);
          g_rx_msg_ready = 1;
        }
      }

#if RX_PARTIAL_FLUSH
      /* Fallback para a ULTIMA letra da frase: diferente das letras do meio,
         ela nao tem um "proximo tom" que feche o gap dela no EXTI, entao sem
         isso ela so apareceria no flush final (T_END_GAP, 2,5s depois).
         Usamos o mesmo limiar ja usado pra CLASSIFICAR fim de letra
         (GAP_LETTER_MS): se o silencio atual ja e' longo o bastante pra
         valer como fim de letra/palavra/frase, o conteudo ainda nao
         enviado e' um codigo de letra completo (nunca um simbolo pela
         metade) e pode ser mostrado. */
      if (!g_tone_active && g_edge_seen && !g_rx_msg_ready
          && g_rx_morse_len > 0 && g_rx_morse_len != g_rx_last_flush_len)
      {
        uint32_t idle_ms = HAL_GetTick() - g_last_edge_tick;
        if (idle_ms >= GAP_LETTER_MS)
        {
          g_rx_dirty = 1;
        }
      }
#endif

      if (g_rx_msg_ready)
      {
      /* CDC_Transmit_FS pode devolver USBD_BUSY se o endpoint IN ainda
         estiver ocupado; nesse caso tentamos de novo na proxima volta do
         loop em vez de descartar a mensagem. */
      if (CDC_Transmit_FS((uint8_t *)g_rx_morse_buf, g_rx_morse_len) == USBD_OK)
      {
        g_rx_morse_len = 0;
        g_edge_seen = 0;
        g_rx_msg_ready = 0;
#if RX_PARTIAL_FLUSH
        g_rx_dirty = 0;          /* o flush final ja mandou tudo, nao ha parcial pendente */
        g_rx_last_flush_len = 0; /* proxima mensagem comeca do zero */
#endif
      }
    }

#if RX_PARTIAL_FLUSH
    /* Flush parcial: manda o que ja foi decodificado ate agora (letra a
       letra), sem esperar o timeout de fim de frase. So roda quando o flush
       final (acima) nao estiver em andamento, pra nao competir pelo mesmo
       endpoint USB nem mandar conteudo duplicado/inconsistente. O '\n' aqui
       e' so pro pyserial (readline) conseguir fechar a linha -- NAO e'
       gravado em g_rx_morse_buf, entao nao interfere no flush final nem na
       proxima letra. g_rx_dirty so fica 1 em fronteira de letra/palavra
       (ver HAL_GPIO_EXTI_Callback e o fallback logo acima), entao o que sai
       aqui e' sempre um conjunto de letras completas, nunca simbolo cortado. */
    if (g_rx_dirty && !g_rx_msg_ready && g_rx_morse_len > 0)
    {
      uint16_t snap_len = g_rx_morse_len;   /* snapshot: uma ISR pode crescer o buffer no meio da copia */
      if (snap_len > MORSE_ACOUSTIC_BUF_SIZE) snap_len = MORSE_ACOUSTIC_BUF_SIZE;
      memcpy(s_partial_tx, (const void *)g_rx_morse_buf, snap_len);
      s_partial_tx[snap_len] = '\n';
      if (CDC_Transmit_FS(s_partial_tx, (uint16_t)(snap_len + 1)) == USBD_OK)
      {
        g_rx_dirty = 0;
        g_rx_last_flush_len = snap_len;
      }
    }
#endif

#if DEBUG_RX
    /* Log periodico: edge=viu alguma borda ainda nao fechada / len=tamanho
       atual do buffer / idle=ha quanto tempo sem borda nova / pin=nivel
       atual lido em PA5 (0 ou 1). Nao interfere no protocolo normal, so
       ajuda a enxergar o estado interno em tempo real no terminal. */
    {
      uint32_t now = HAL_GetTick();
      if (now - s_dbg_last_print >= 500)
      {
        s_dbg_last_print = now;
        int n = snprintf(s_dbg_line, sizeof(s_dbg_line),
                          "DBG edge=%u len=%u idle=%lu pin=%d noise=%lu\r\n",
                          (unsigned)g_edge_seen,
                          (unsigned)g_rx_morse_len,
                          (unsigned long)(g_edge_seen ? (now - g_last_edge_tick) : 0UL),
                          (int)HAL_GPIO_ReadPin(SOUND_SENSOR_IN_GPIO_Port, SOUND_SENSOR_IN_Pin),
                          (unsigned long)g_noise_count);
        if (n > 0)
        {
          CDC_Transmit_FS((uint8_t *)s_dbg_line, (uint16_t)n);
        }
      }
    }
#endif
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

  /** Configure the main internal regulator output voltage
  */
  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLM = 25;
  RCC_OscInitStruct.PLL.PLLN = 192;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = 4;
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

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_3) != HAL_OK)
  {
    Error_Handler();
  }
}

/* USER CODE BEGIN 4 */
static void Buzzer_On(void)
{
  HAL_GPIO_WritePin(BUZZER_OUT_GPIO_Port, BUZZER_OUT_Pin, GPIO_PIN_SET);
  g_buzzer_on = 1;
}

static void Buzzer_Off(void)
{
  HAL_GPIO_WritePin(BUZZER_OUT_GPIO_Port, BUZZER_OUT_Pin, GPIO_PIN_RESET);
  g_buzzer_on = 0;
  g_buzzer_off_tick = HAL_GetTick();
}

void Morse_PlayMessage(const uint8_t *msg, uint16_t len)
{
  uint16_t i = 0;
  while (i < len)
  {
    uint8_t c = msg[i];

    if (c == '.' || c == '-')
    {
      Buzzer_On();
      HAL_Delay(c == '.' ? T_DOT : T_DASH);
      Buzzer_Off();
      i++;

      /* pausa entre simbolos da MESMA letra so acontece se o proximo
         caractere ainda for ponto/traco (sem '#' no meio) */
      if (i < len && (msg[i] == '.' || msg[i] == '-'))
      {
        HAL_Delay(T_DOT);
      }
    }
    else if (c == '#')
    {
      uint16_t count = 0;
      while (i < len && msg[i] == '#')
      {
        count++;
        i++;
      }
      if (count == 1)
      {
        HAL_Delay(T_LETTER_GAP);
      }
      else if (count == 3)
      {
        HAL_Delay(T_WORD_GAP);
      }
      else if (count >= 5)
      {
        HAL_Delay(T_END_GAP);
        break;
      }
    }
    else
    {
      i++; /* ignora '\n', '\r' ou qualquer lixo */
    }
  }
}

/* --- Recepcao acustica (sensor de som -> PA5 -> EXTI) --- */

/* Acrescenta 'count' copias de 'c' ao buffer de recepcao, respeitando o
   limite do buffer. Usada tanto para separadores ('#') quanto, no fim, para
   o terminador '\n' esperado pelo lado Python (serial_link.py le por linha). */
static void Morse_Rx_AppendGap(char c, uint16_t count)
{
  for (uint16_t i = 0; i < count; i++)
  {
    if (g_rx_morse_len < MORSE_ACOUSTIC_BUF_SIZE - 1)
    {
      g_rx_morse_buf[g_rx_morse_len++] = (uint8_t)c;
    }
  }
  /* Nao marca g_rx_dirty aqui: esta funcao tambem e' usada por
     Morse_Rx_AppendSymbol (ponto/traco individual), e um flush parcial no
     meio de uma letra mostraria codigo incompleto no PC. Quem marca dirty
     e' o chamador, so nas fronteiras reais de letra/palavra -- ver
     HAL_GPIO_EXTI_Callback e o fallback de ultima-letra no loop principal. */
}

static void Morse_Rx_AppendSymbol(char c)
{
  Morse_Rx_AppendGap(c, 1);
}

/**
  * @brief  Callback padrao da HAL, chamada pelo EXTI9_5_IRQHandler a cada
  *         borda (subida ou descida) detectada em PA5 (SOUND_SENSOR_IN).
  *         Mede o tempo desde a borda anterior para reconstruir a sequencia
  *         de pontos/tracos/separadores, seguindo os mesmos limiares do
  *         protocolo (secao 9 do plano de projeto).
  */
void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin)
{
  if (GPIO_Pin != SOUND_SENSOR_IN_Pin) return;

  uint32_t now = HAL_GetTick();

  /* Auto-mute: ignora qualquer borda enquanto O PROPRIO buzzer desta placa
     esta ligado, e por mais SELF_ECHO_GUARD_MS depois de desligar (cobre o
     decaimento acustico). Isso e' auto-eco, nao a placa remota -- nao entra
     nem no filtro de ruido nem na maquina de estados de recepcao. A placa
     remota continua sendo recebida normalmente a qualquer momento em que
     ESTA placa nao estiver tocando (full-duplex real, so sem se ouvir). */
  if (g_buzzer_on) return;
  if ((now - g_buzzer_off_tick) < SELF_ECHO_GUARD_MS) return;

  if (g_edge_seen && (now - g_last_edge_tick) < EDGE_DEBOUNCE_MS)
  {
    return;  /* bounce eletrico genuino, nao o tom */
  }

  g_last_edge_tick = now;
  g_edge_seen = 1;

  if (!g_tone_active)
  {
    /* Primeira borda depois de um silencio -- o tom comeca agora.
       Antes de marcar o inicio, fecha o GAP que acabou de terminar. */
    if (g_silence_start_tick != 0)
    {
      uint32_t gap_len = now - g_silence_start_tick;
      if (gap_len < GAP_LETTER_MS)
      {
        /* pausa curta dentro da mesma letra: nada a fazer */
      }
      else if (gap_len < GAP_WORD_MS)
      {
        Morse_Rx_AppendGap('#', 1);
#if RX_PARTIAL_FLUSH
        g_rx_dirty = 1;  /* letra anterior fechou de verdade -- pode mandar ja */
#endif
      }
      else
      {
        Morse_Rx_AppendGap('#', 3);
#if RX_PARTIAL_FLUSH
        g_rx_dirty = 1;  /* palavra anterior fechou de verdade -- pode mandar ja */
#endif
      }
    }
    g_tone_active = 1;
    g_tone_start_tick = now;
  }
  /* Enquanto o tom continua (bordas a cada ~240us), so atualizamos
     g_last_edge_tick. A duracao so e fechada no loop principal, quando
     um periodo sem nenhuma borda nova (HANGOVER_MS) confirma que
     realmente parou de soar. */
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
