"""Testes unitários para serial_link.py — sem hardware físico."""

import threading
import time

import pytest
import serial

from serial_link import SerialLink
from fake_serial import FakeSerial


def _link_com_fake() -> tuple[SerialLink, FakeSerial]:
    fake = FakeSerial()
    link = SerialLink(_serial_factory=lambda porta, **kw: fake)
    return link, fake


# enviar()

def test_enviar_inclui_terminador_newline():
    link, fake = _link_com_fake()
    link.conectar("FAKE")
    link.enviar("...#---#...#####")
    link.desconectar()
    assert b"...#---#...#####\n" in fake.enviado


def test_enviar_multiplas_mensagens_preserva_ordem():
    link, fake = _link_com_fake()
    link.conectar("FAKE")
    link.enviar("...#####")
    link.enviar("---#####")
    link.desconectar()
    assert fake.enviado == [b"...#####\n", b"---#####\n"]


def test_enviar_sem_conexao_nao_levanta():
    link = SerialLink()
    link.enviar("...#####")  # deve ser silenciosamente ignorado


# Recepção via callback

def test_callback_chamado_por_linha_recebida():
    recebido = []
    pronto = threading.Event()

    def cb(linha: str):
        recebido.append(linha)
        pronto.set()

    link, fake = _link_com_fake()
    link.registrar_callback(cb)
    link.conectar("FAKE")
    fake.alimentar("...#---#...#####")

    assert pronto.wait(timeout=1.0), "callback não foi chamado no tempo esperado"
    assert recebido == ["...#---#...#####"]
    link.desconectar()


def test_callback_chamado_para_cada_linha_em_ordem():
    recebido = []
    todas = threading.Event()
    MENSAGENS = ["...#####", "---#####", ".-.#####"]

    def cb(linha: str):
        recebido.append(linha)
        if len(recebido) == len(MENSAGENS):
            todas.set()

    link, fake = _link_com_fake()
    link.registrar_callback(cb)
    link.conectar("FAKE")

    for msg in MENSAGENS:
        fake.alimentar(msg)

    assert todas.wait(timeout=1.0)
    assert recebido == MENSAGENS
    link.desconectar()


def test_callback_nao_chamado_para_linha_vazia():
    recebido = []

    def cb(linha: str):
        recebido.append(linha)

    link, fake = _link_com_fake()
    link.registrar_callback(cb)
    link.conectar("FAKE")

    fake._fila.put(b"\n")   # readline devolve b'\n' → strip() → '' → deve ser ignorado
    time.sleep(0.2)
    assert recebido == []
    link.desconectar()


def test_sem_callback_registrado_nao_levanta():
    link, fake = _link_com_fake()
    link.conectar("FAKE")
    fake.alimentar("...#####")
    time.sleep(0.2)  # thread deve processar sem explodir
    link.desconectar()


# conectar() / desconectar()

def test_conectar_porta_invalida_levanta_serial_exception():
    def factory_quebrada(porta, **kw):
        raise serial.SerialException(f"porta {porta} não existe")

    link = SerialLink(_serial_factory=factory_quebrada)
    with pytest.raises(serial.SerialException):
        link.conectar("COM_INEXISTENTE")


def test_desconectar_para_thread():
    link, fake = _link_com_fake()
    link.conectar("FAKE")
    thread = link._thread
    assert thread.is_alive()
    link.desconectar()
    assert not thread.is_alive()


def test_desconectar_sem_conexao_nao_levanta():
    link = SerialLink()
    link.desconectar()  # não deve explodir


# Filtro de linhas de debug

def test_linhas_dbg_nao_chegam_ao_callback():
    """Linhas 'DBG ...' do firmware não devem acionar o callback."""
    recebido = []
    pronto = threading.Event()

    def cb(linha: str):
        recebido.append(linha)
        pronto.set()

    link, fake = _link_com_fake()
    link.registrar_callback(cb)
    link.conectar("FAKE")

    fake.alimentar("DBG edge=0 len=42 idle=100 pin=1 noise=0")
    fake.alimentar("DBG edge=1 len=0 idle=200 pin=0 noise=5")
    time.sleep(0.2)  # dá tempo à thread processar as duas linhas DBG

    assert recebido == [], "callback não deve ser chamado para linhas DBG"

    # confirma que linha Morse válida ainda chega normalmente
    fake.alimentar(".-.#####")
    assert pronto.wait(timeout=1.0), "callback deve ser chamado para linha Morse válida"
    assert recebido == [".-.#####"]
    link.desconectar()


def test_reconectar_fecha_conexao_anterior():
    fake1 = FakeSerial("FAKE1")
    fake2 = FakeSerial("FAKE2")

    def factory(porta, **kw):
        return fake1 if porta == "FAKE1" else fake2

    link = SerialLink(_serial_factory=factory)
    link.conectar("FAKE1")
    assert fake1.is_open

    link.conectar("FAKE2")          # deve fechar FAKE1 antes de abrir FAKE2
    assert not fake1.is_open
    assert fake2.is_open
    link.desconectar()
