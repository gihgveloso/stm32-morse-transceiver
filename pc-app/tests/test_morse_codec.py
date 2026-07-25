"""Testes unitários para morse_translator.py."""

import pytest
from morse_translator import MORSE, _remover_acentos, morse_para_texto, texto_para_morse


# Encode — valores de saída fixos

def test_encode_sos():
    assert texto_para_morse("SOS") == "...#---#...#####"


def test_encode_sos_minusculo():
    assert texto_para_morse("sos") == "...#---#...#####"


def test_encode_hello_world():
    assert texto_para_morse("HELLO WORLD") == "....#.#.-..#.-..#---###.--#---#.-.#.-..#-..#####"


def test_encode_numeros():
    assert texto_para_morse("123") == ".----#..---#...--#####"


def test_encode_zero():
    assert texto_para_morse("0") == "-----#####"


def test_encode_pontuacao_junto_a_palavra():
    # Vírgula faz parte do token "OI," (sem espaço antes), logo é codificada na mesma palavra
    assert texto_para_morse("OI,") == "---#..#--..--#####"


def test_encode_acento_equivale_a_sem_acento():
    assert texto_para_morse("OLÁ") == texto_para_morse("OLA")
    assert texto_para_morse("café") == texto_para_morse("CAFE")
    assert texto_para_morse("AÇÃO") == texto_para_morse("ACAO")


def test_encode_entrada_vazia():
    assert texto_para_morse("") == "#####"


def test_encode_apenas_espacos():
    assert texto_para_morse("   ") == "#####"


def test_encode_caractere_invalido_ignorado():
    # '\t' não tem código Morse; deve ser ignorado sem erro
    resultado = texto_para_morse("S\tS")
    # '\t' é separador de "palavras" para str.split(), então "S" e "S" viram duas palavras
    assert resultado == "...###...#####"


# Decode — valores de saída fixos

def test_decode_sos():
    assert morse_para_texto("...#---#...#####") == "SOS"


def test_decode_hello_world():
    assert morse_para_texto("....#.#.-..#.-..#---###.--#---#.-.#.-..#-..#####") == "HELLO WORLD"


def test_decode_numeros():
    assert morse_para_texto(".----#..---#...--#####") == "123"


def test_decode_codigo_desconhecido_ignorado():
    # "???" não é código Morse válido; letra ignorada, resto decodificado
    assert morse_para_texto("...#???#...#####") == "SS"


# Roundtrip: encode → decode deve recuperar o texto normalizado

def _normalizar(texto: str) -> str:
    return _remover_acentos(texto).upper()


@pytest.mark.parametrize("texto", [
    "SOS",
    "HELLO WORLD",
    "SOS 123",
    "ABC 456 XYZ",
    "TESTE COM NUMEROS 007",
    "THE QUICK BROWN FOX",
    "HELLO, WORLD!",
    "PRECO 3.50",
    "FREQUENCIA 145 MHZ",
])
def test_roundtrip_textos(texto):
    assert morse_para_texto(texto_para_morse(texto)) == _normalizar(texto)


@pytest.mark.parametrize("texto,esperado", [
    ("hello world",  "HELLO WORLD"),
    ("sos",          "SOS"),
    ("Olá Mundo",    "OLA MUNDO"),
    ("AÇÃO",         "ACAO"),
    ("São Paulo",    "SAO PAULO"),
    ("café com leite", "CAFE COM LEITE"),
    ("coração",      "CORACAO"),
])
def test_roundtrip_acentos(texto, esperado):
    assert morse_para_texto(texto_para_morse(texto)) == esperado


# Integridade do dicionário

def test_dicionario_tem_todas_letras():
    for letra in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        assert letra in MORSE, f"Letra '{letra}' ausente no dicionário"


def test_dicionario_tem_todos_digitos():
    for digito in "0123456789":
        assert digito in MORSE, f"Dígito '{digito}' ausente no dicionário"


def test_dicionario_sem_codigos_duplicados():
    codigos = list(MORSE.values())
    assert len(codigos) == len(set(codigos)), "Há códigos Morse duplicados no dicionário"


def test_dicionario_apenas_ponto_e_traco():
    for char, codigo in MORSE.items():
        assert set(codigo) <= {'.', '-'}, f"Código de '{char}' contém caractere inválido: '{codigo}'"
