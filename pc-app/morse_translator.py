"""
Módulo de codificação e decodificação Morse.
Sem dependência de serial ou GUI — testável isoladamente.
"""

import unicodedata

MORSE: dict[str, str] = {
    # Letras
    'A': '.-',    'B': '-...',  'C': '-.-.',  'D': '-..',
    'E': '.',     'F': '..-.',  'G': '--.',   'H': '....',
    'I': '..',    'J': '.---',  'K': '-.-',   'L': '.-..',
    'M': '--',    'N': '-.',    'O': '---',   'P': '.--.',
    'Q': '--.-',  'R': '.-.',   'S': '...',   'T': '-',
    'U': '..-',   'V': '...-',  'W': '.--',   'X': '-..-',
    'Y': '-.--',  'Z': '--..',
    # Números
    '0': '-----', '1': '.----', '2': '..---', '3': '...--',
    '4': '....-', '5': '.....', '6': '-....', '7': '--...',
    '8': '---..',  '9': '----.',
    # Pontuação
    '.': '.-.-.-', ',': '--..--', '?': '..--..', '!': '-.-.--',
    '/': '-..-.', '(': '-.--.',  ')': '-.--.-', '&': '.-...',
    ':': '---...', ';': '-.-.-.', '=': '-...-', '+': '.-.-.',
    '-': '-....-', '_': '..--.-', '"': '.-..-.', '$': '...-..-',
    '@': '.--.-.',
}

_MORSE_INVERSO: dict[str, str] = {v: k for k, v in MORSE.items()}


def _remover_acentos(texto: str) -> str:
    return ''.join(
        c for c in unicodedata.normalize('NFD', texto)
        if unicodedata.category(c) != 'Mn'
    )


def texto_para_morse(texto: str) -> str:
    """
    Converte texto plano em string Morse com os separadores do protocolo.

    Separadores: '#' entre letras, '###' entre palavras, '#####' no fim.
    Remove acentos e converte para maiúsculas antes de codificar.
    Caracteres sem representação Morse são silenciosamente ignorados.

    Exemplo:
        texto_para_morse("SOS") == "...#---#...#####"
    """
    texto = _remover_acentos(texto).upper()
    palavras_morse = []
    for palavra in texto.split():
        codigos = [MORSE[c] for c in palavra if c in MORSE]
        if codigos:
            palavras_morse.append('#'.join(codigos))
    return '###'.join(palavras_morse) + '#####'


def morse_para_texto(codigo: str) -> str:
    """
    Converte string Morse (no formato do protocolo) de volta para texto plano.

    Espera '#' entre letras, '###' entre palavras, '#####' ao final.
    Códigos desconhecidos são silenciosamente ignorados.

    Exemplo:
        morse_para_texto("...#---#...#####") == "SOS"
    """
    sem_fim = codigo.removesuffix('#####')
    palavras = []
    for bloco in sem_fim.split('###'):
        letras = [_MORSE_INVERSO[s] for s in bloco.split('#') if s in _MORSE_INVERSO]
        if letras:
            palavras.append(''.join(letras))
    return ' '.join(palavras)
