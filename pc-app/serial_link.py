"""
Camada de comunicação serial com a placa STM32 via USB CDC.
115200 bps, terminador '\\n', usa pyserial.
"""

import threading
import serial


class SerialLink:
    """Gerencia a conexão serial e a thread de recepção contínua."""

    def __init__(self, _serial_factory=None):
        # _serial_factory aceita (porta, baudrate, timeout) e devolve um objeto
        # compatível com serial.Serial — usado nos testes para injetar FakeSerial.
        self._serial_factory = _serial_factory or serial.Serial
        self._serial = None
        self._callback = None
        self._thread = None
        self._parar = threading.Event()

    def registrar_callback(self, callback) -> None:
        """Registra callable(linha: str) chamado a cada linha recebida."""
        self._callback = callback

    def conectar(self, porta: str, baudrate: int = 115200) -> None:
        """Abre a porta serial e inicia a thread de leitura em background.

        Raises:
            serial.SerialException: porta inexistente ou ocupada.
        """
        if self._serial and self._serial.is_open:
            self.desconectar()
        self._serial = self._serial_factory(porta, baudrate=baudrate, timeout=0.1)
        self._parar.clear()
        self._thread = threading.Thread(target=self._loop_leitura, daemon=True)
        self._thread.start()

    def desconectar(self) -> None:
        """Para a thread de leitura e fecha a porta serial."""
        self._parar.set()
        if self._thread:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self._serial and self._serial.is_open:
            self._serial.close()
        self._serial = None

    def enviar(self, mensagem: str) -> None:
        """Envia mensagem Morse para o STM32, acrescentando '\\n' como terminador."""
        if self._serial and self._serial.is_open:
            self._serial.write((mensagem + "\n").encode("utf-8"))

    @staticmethod
    def _morse_valido(linha: str) -> bool:
        """Retorna True se a linha for Morse válido (só '.', '-', '#')."""

        return bool(linha) and all(c in ".-#" for c in linha)

    def _loop_leitura(self) -> None:
        while not self._parar.is_set():
            try:
                linha = self._serial.readline().decode("utf-8").strip()
                if self._morse_valido(linha) and self._callback:
                    self._callback(linha)
            except (serial.SerialException, OSError):
                break
