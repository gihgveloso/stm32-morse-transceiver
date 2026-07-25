"""FakeSerial — substituto de serial.Serial para testes sem hardware."""

import queue


class FakeSerial:
    """Simula serial.Serial para uso em testes unitários.

    Uso:
        fake = FakeSerial()
        link = SerialLink(_serial_factory=lambda porta, **kw: fake)
        fake.alimentar("...#---#...#####")  # simula dado chegando do STM32
        assert fake.enviado == [b"...\\n"]  # verifica o que foi escrito
    """

    def __init__(self, porta: str = "FAKE", baudrate: int = 115200, timeout: float = None):
        self.port = porta
        self.baudrate = baudrate
        self.is_open = True
        self.enviado: list[bytes] = []
        self._fila: queue.Queue[bytes] = queue.Queue()

    def write(self, data: bytes) -> None:
        self.enviado.append(data)

    def readline(self) -> bytes:
        try:
            return self._fila.get(timeout=0.05)
        except queue.Empty:
            return b""

    def close(self) -> None:
        self.is_open = False

    def alimentar(self, linha: str) -> None:
        """Enfileira uma linha (sem \\n) para ser lida pelo loop de recepção."""
        self._fila.put(linha.encode("utf-8") + b"\n")
