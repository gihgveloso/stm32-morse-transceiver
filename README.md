# Sistema de Comunicação Morse via STM32

Trabalho final da disciplina de **Sistemas Embarcados (SEMB)**. Sistema de comunicação bidirecional por código Morse entre dois computadores, sem nenhum fio entre as placas — o canal de comunicação é o **som que viaja pelo ar**.

---

## Como funciona

Cada lado é um **transceptor completo**: toca mensagens recebidas do PC no buzzer e, ao mesmo tempo, escuta o som da outra placa pelo sensor acústico.

```
PC 1 ──USB CDC──► STM32 #1 ──buzzer ))) ((( sensor──► STM32 #2 ──USB CDC──► PC 2
PC 1 ◄──USB CDC── STM32 #1 ◄──sensor ))) ((( buzzer── STM32 #2 ◄──USB CDC── PC 2
```

1. O usuário digita um texto na GUI do PC.
2. O texto é convertido em código Morse e enviado ao STM32 via USB CDC.
3. O STM32 toca o Morse no buzzer (pontos e traços em som).
4. O STM32 da outra placa capta o som pelo sensor KY-038, reconstrói a sequência de pontos e traços e envia o código Morse de volta ao PC via USB CDC.
5. A GUI do PC exibe o Morse recebido e o texto decodificado, **letra a letra**, à medida que chegam.

As duas placas têm **hardware e firmware idênticos** — só muda a porta COM configurada na GUI de cada PC.

---

## Hardware

### Componentes (por placa)

| Componente | Especificação | Função |
|---|---|---|
| Microcontrolador | STM32F411CEU6 "Black Pill" (WeAct) | Processamento, USB CDC, controle de GPIO |
| Buzzer | Buzzer ativo 5V (driver embutido) | Emite os sons de ponto e traço |
| Sensor de som | Módulo KY-038 (microfone + comparador + potenciômetro) | Detecta o som do buzzer da outra placa |
| Cabo USB | Micro-USB ou USB-C (conforme variante da placa) | Alimentação + comunicação CDC com o PC |
| Protoboard + jumpers | — | Conexão dos módulos aos pinos do STM32 |

> Não existe nenhum fio entre as duas placas. O único "enlace" é o ar entre o buzzer de uma e o sensor da outra.

### Pinagem (STM32F411CEU)

| Pino | Direção | Periférico | Função |
|---|---|---|---|
| **PA5** | Entrada | EXTI9\_5 (ambas as bordas) | Sensor de som — KY-038 D0 |
| **PA6** | Saída push-pull | GPIO | Buzzer |
| **PA11 / PA12** | — | USB OTG FS | Comunicação CDC com o PC |

### Esquema de ligação (por placa)

```
STM32F411CEU                KY-038
┌──────────┐               ┌──────────┐
│ PA5      │◄──── D0 ──────│ OUT      │
│ 3.3V     │──── VCC ─────►│ VCC      │
│ GND      │──── GND ─────►│ GND      │
└──────────┘               └──────────┘

STM32F411CEU                Buzzer ativo
┌──────────┐               ┌──────────┐
│ PA6      │──── + ────────│ +        │
│ GND      │──── - ────────│ -        │
└──────────┘               └──────────┘
```

> O KY-038 tem um potenciômetro de sensibilidade. Ajuste-o até o sensor ficar estável em silêncio e disparar de forma confiável apenas com o som do buzzer da outra placa.

---

## Protocolo de Comunicação

A string Morse trafega como texto puro pela serial, terminada em `\n`. Os separadores substituem os espaços tradicionais do Morse:

| Elemento | Representação na string | Duração |
|---|---|---|
| Ponto | `.` | 250 ms |
| Traço | `-` | 750 ms |
| Pausa entre símbolos | — | 250 ms |
| Separador de letra | `#` | 750 ms |
| Separador de palavra | `###` | 1750 ms |
| Fim de mensagem | `#####` | 3125 ms |

Exemplo:
```
"SOS"       →  ...#---#...#####
"OI MUNDO"  →  ---#..###--#..-#-..#---#####
```

> Os tempos foram ajustados em ~1,25× acima do padrão ITU para absorver o atraso fixo de detecção acústica do sensor, reduzindo erros de classificação de letra.

### Fluxo no firmware

**Transmissão (PC → buzzer):**
```
CDC_Receive_FS()  →  g_morse_msg[]  →  Morse_PlayMessage()  →  Buzzer ON/OFF
```

**Recepção (sensor → PC):**
```
EXTI borda  →  HAL_GPIO_EXTI_Callback()  →  mede gap  →  classifica . / - / # / ###
loop principal  →  hangover 90 ms  →  fecha símbolo  →  flush parcial letra a letra  →  CDC_Transmit_FS()
```

---

## Software PC

Desenvolvido em Python 3, usando **CustomTkinter** para a GUI.

### Estrutura

```
pc-app/
├── app_gui.py        # GUI principal (janela, painéis de envio e recepção, LED TX)
├── morse_translator.py    # Codec Morse puro — sem dependências de HW ou GUI
├── serial_link.py    # Camada serial USB CDC (pyserial + thread de leitura)
├── requirements.txt
└── tests/
    ├── fake_serial.py       # Stub thread-safe para testes sem hardware
    ├── test_morse_translator.py  # Testes unitários do codec
    └── test_serial_link.py  # Testes unitários da camada serial
```

### GUI

```
┌─ ● CONECTADO · COM9 ─────────────────── [DESCONECTAR] ─┐
│       SISTEMA DE COMUNICAÇÃO MORSE                      │
├──────────────────┬─────────────┬──────────────────────  ┤
│   [ ENVIO ]      │     TX      │    [ RECEPÇÃO ]         │
│                  │    (LED)    │                         │
│  Texto →         │  [ENVIAR]   │  Morse recebido         │
│  Morse gerado    │  [LIMPAR]   │  Texto decodificado     │
└──────────────────┴─────────────┴──────────────────────  ┘
```

- O **LED TX** anima nos tempos exatos do protocolo durante o envio.
- O painel de recepção atualiza **letra a letra** conforme o firmware envia flushes parciais — sem esperar o fim da frase.
- Acentos são removidos automaticamente antes da codificação (`café` → `CAFE`).

---

## Instalação e Execução

### Requisitos

- Python 3.10+
- STM32CubeIDE (para compilar e gravar o firmware)
- Driver USB CDC nativo do Windows 10/11 ou Linux (sem instalação adicional)

### Dependências Python

```bash
pip install -r pc-app/requirements.txt
```

### Gravar o firmware

1. Abrir `firmware/` no **STM32CubeIDE**.
2. Build → Flash via ST-Link (`Debug/semb-morse.elf`).
3. Conectar a placa ao PC pelo **conector USB da própria placa** (não o ST-Link).
4. Verificar a porta COM atribuída (Gerenciador de Dispositivos → Portas COM).

### Executar a aplicação

```bash
cd pc-app
python app_gui.py
```

1. Informar a porta COM no campo da barra de conexão (ex.: `COM9`).
2. Clicar em **CONECTAR**.
3. Digitar no painel de envio e clicar em **ENVIAR**.

Repetir nos dois PCs, cada um com sua porta COM.

### Executar os testes

```bash
cd pc-app
pytest
```

Os testes rodam sem nenhum hardware físico, usando `FakeSerial` como stub.

---

## Testes

| Módulo | Casos testados |
|---|---|
| `morse_translator` | Encode/decode fixo (SOS, HELLO WORLD, números, pontuação), roundtrip com acentos, integridade do dicionário |
| `serial_link` | Envio com terminador `\n`, ordem de mensagens, callback por linha válida, filtro de linhas `DBG`, reconexão, porta inválida |

---

## Calibração do Sensor KY-038

1. Ajustar o potenciômetro do KY-038 até o LED de sinal **apagar completamente** em silêncio.
2. Aproximar o buzzer da mesma placa do sensor — o LED deve acender ao soar. Ajustar a distância até estabilizar.
3. Testar com ruído de fundo real (vozes, ventilador) e refinar a sensibilidade se necessário.
4. Posicionar buzzer e sensor da **mesma placa** em direções opostas para minimizar auto-eco — o firmware também aplica um guard de 80 ms após o buzzer desligar para bloquear reflexos acústicos.

---

## Decisões Técnicas

| Decisão | Motivo |
|---|---|
| Tempos 1,25× acima do padrão ITU | O atraso fixo de onset do sensor representa fração menor em janelas mais largas, reduzindo falsos separadores de letra |
| Hangover de 90 ms antes de fechar símbolo | O buzzer leva ~40 ms para decair acusticamente; margem extra evita cortar um traço ao meio por queda momentânea de sinal |
| Guard de 80 ms após buzzer local desligar | Cobre o decaimento acústico do buzzer local sem bloquear a recepção da placa remota (full-duplex real) |
| Flush parcial letra a letra | Feedback visual imediato na GUI; o flush só ocorre em fronteira real de letra/palavra, nunca no meio de um símbolo |
| Injeção de dependência em `SerialLink` | Testes unitários completos sem hardware físico via `FakeSerial` |
| Firmware idêntico nas duas placas | Elimina divergência de tempos entre transmissor e receptor, reduz manutenção |

---

## Estrutura do Repositório

```
trabalho_final_semb/
├── firmware/                    # Projeto STM32CubeIDE
│   ├── Core/Src/main.c          # Lógica de TX (buzzer) e RX acústico (sensor)
│   ├── Core/Inc/main.h          # Defines de pinos e protótipos
│   ├── USB_DEVICE/              # Middleware USB CDC
│   ├── Drivers/                 # STM32F4xx HAL + CMSIS
│   └── semb-morse.ioc           # Configuração CubeMX
├── pc-app/                      # Aplicação Python
│   ├── app_gui.py
│   ├── morse_translator.py
│   ├── serial_link.py
│   └── tests/
└── Plano Projeto Morse STM32.pdf
```

---

*Disciplina de Sistemas Embarcados (SEMB) — 2026/1*
