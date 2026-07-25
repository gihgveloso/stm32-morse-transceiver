"""GUI principal do sistema de comunicação Morse"""

import sys
import os
import platform
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import customtkinter as ctk
from tkinter import messagebox
import serial

from morse_translator import morse_para_texto, texto_para_morse
from serial_link import SerialLink

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# Paleta: grafite escuro + ciano elétrico + violeta discreto
_BG        = "#0B0E14"   # fundo principal — grafite profundo
_BG2       = "#141821"   # fundo de frames e barra de conexão
_BG3       = "#1C2030"   # fundo de entries e caixas de texto
_CYAN      = "#4CC9F0"   # ciano elétrico — acento principal
_CYAN_DK   = "#1A5F80"   # ciano escuro — hover, bordas secundárias
_CYAN_BG   = "#050A10"   # fundo das caixas Morse — quase preto azulado
_VIOLET    = "#6C63FF"   # violeta acinzentado — status "conectado" apenas
_TEXT      = "#C8DCE8"   # branco frio — texto de entrada
_MUTED     = "#3A4A5C"   # cinza azulado — rótulos e status inativo
_LED_OFF   = "#0A1020"   # LED TX apagado
_LED_RING  = "#1A2A40"   # aro do LED TX

# Timings do protocolo (ms) — usados apenas na animação do LED TX
_T_DOT  = 200
_T_DASH = 600
_T_SIM  = 200   # pausa entre símbolos dentro de uma letra
_T_LET  = 600   # pausa entre letras (#)
_T_PAL  = 1400  # pausa entre palavras (###)

# Fonte monospace — JetBrains Mono / Fira Code / Consolas (fallback disponível)
_FONT = "Consolas"

_F_MONO    = (_FONT, 14)
_F_MONO_SM = (_FONT, 11)
_F_TITLE   = (_FONT, 20, "bold")
_F_SECTION = (_FONT, 14, "bold")
_F_BTN     = (_FONT, 15, "bold")
_F_BTN_SM  = (_FONT, 11)
_F_UI      = (_FONT, 12)


# Utilitário de formatação — apenas para exibição, não altera o protocolo

def formatar_morse_para_exibicao(morse: str) -> str:
    """Converte morse raw para exibição legível, sem alterar o que vai pela serial.

    Regras:
      - Remove o terminador ##### final
      - ### (separador de palavra)  ->  '  /  '
      - #   (separador de letra)    ->  ' '
    """
    morse = morse.removesuffix("#####")
    morse = morse.replace("###", "  /  ")
    morse = morse.replace("#", " ")
    return morse


class App(ctk.CTk):
    """Janela principal — roda igual em PC1 e PC2, só muda a porta COM escolhida."""

    def __init__(self):
        super().__init__()
        self.title("MORSE  ·  SEMB")
        self.configure(fg_color=_BG)
        if platform.system() == "Windows":
            self.state("zoomed")
        else:
            self.geometry("1200x700")

        self._conectado = False
        self._serial = SerialLink()
        self._serial.registrar_callback(self._on_dado_recebido)
        self._led_canvas = None  # criado em _criar_coluna_central

        # Recepção: mensagens já finalizadas (terminam em '#####') ficam
        # guardadas aqui; a última mensagem ainda em andamento (flush
        # parcial, letra a letra) fica em _parcial_* e é *substituída* a
        # cada atualização, em vez de empilhada — ver _atualizar_painel_recepcao.
        self._linhas_morse: list[str] = []
        self._linhas_texto: list[str] = []
        self._parcial_morse: str | None = None
        self._parcial_texto: str | None = None

        self._criar_barra_conexao()
        self._criar_titulo()
        self._criar_paineis()
        self._criar_rodape()

        self.protocol("WM_DELETE_WINDOW", self._on_fechar)
        self.update()
        self.lift()
        self.focus_force()

    # Construtores de layout

    def _criar_barra_conexao(self):
        barra = ctk.CTkFrame(self, fg_color=_BG2, corner_radius=6)
        barra.pack(fill="x", padx=12, pady=(12, 6))

        # LED de status de conexão
        self._status_canvas = tk.Canvas(
            barra, width=14, height=14, bg=_BG2, highlightthickness=0
        )
        self._status_canvas.pack(side="left", padx=(12, 4), pady=10)
        self._status_dot = self._status_canvas.create_oval(
            2, 2, 12, 12, fill=_MUTED, outline=_MUTED
        )

        self._status_label = ctk.CTkLabel(
            barra, text="DESCONECTADO",
            font=_F_UI, text_color=_MUTED,
        )
        self._status_label.pack(side="left", padx=(0, 24))

        ctk.CTkLabel(
            barra, text="PORTA  COM :",
            font=_F_UI, text_color=_CYAN,
        ).pack(side="left", padx=(8, 4))

        self._porta_entry = ctk.CTkEntry(
            barra, width=120,
            font=_F_MONO,
            fg_color=_BG3,
            text_color=_TEXT,
            border_color=_CYAN_DK,
            border_width=1,
        )
        self._porta_entry.insert(0, "COM9")
        self._porta_entry.pack(side="left")

        self._btn_conectar = ctk.CTkButton(
            barra,
            text="CONECTAR",
            width=130,
            font=_F_BTN_SM,
            fg_color=_BG3,
            text_color=_CYAN,
            hover_color=_CYAN_DK,
            border_color=_CYAN_DK,
            border_width=1,
            corner_radius=4,
            command=self._on_conectar,
        )
        self._btn_conectar.pack(side="left", padx=10)

    def _criar_titulo(self):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(pady=(6, 2))

        ctk.CTkLabel(
            frame,
            text="SISTEMA DE COMUNICAÇÃO MORSE",
            font=_F_TITLE,
            text_color=_CYAN,
        ).pack()

        ctk.CTkLabel(
            frame,
            text="-.-. --- -. ...- . .-. ... --- .-.",
            font=(_FONT, 12),
            text_color=_CYAN_DK,
        ).pack()

    def _criar_paineis(self):
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(padx=10, pady=4, fill="both", expand=True)

        self._criar_painel_envio(container)
        self._criar_coluna_central(container)
        self._criar_painel_recepcao(container)

    def _criar_painel_envio(self, parent):
        frame = ctk.CTkFrame(parent, fg_color=_BG2, corner_radius=8)
        frame.pack(side="left", fill="both", expand=True, padx=(4, 2), pady=4)

        ctk.CTkLabel(
            frame, text="[ ENVIO ]",
            font=_F_SECTION, text_color=_CYAN,
        ).pack(pady=(10, 4))

        ctk.CTkLabel(
            frame, text="TEXTO A ENVIAR",
            font=_F_MONO_SM, text_color=_MUTED,
        ).pack(anchor="w", padx=10)

        self._entrada_texto = ctk.CTkTextbox(
            frame,
            font=_F_MONO,
            height=130,
            fg_color=_BG3,
            text_color=_TEXT,
            border_color=_CYAN_DK,
            border_width=1,
        )
        self._entrada_texto.pack(fill="both", expand=True, padx=10, pady=(2, 8))

        ctk.CTkLabel(
            frame, text="MORSE GERADO  ·  enviado ao STM32",
            font=_F_MONO_SM, text_color=_MUTED,
        ).pack(anchor="w", padx=10)

        self._saida_morse = ctk.CTkTextbox(
            frame,
            font=_F_MONO,
            height=130,
            state="disabled",
            fg_color=_CYAN_BG,
            text_color=_CYAN,
            border_color=_CYAN_DK,
            border_width=1,
        )
        self._saida_morse.pack(fill="both", expand=True, padx=10, pady=(2, 10))

    def _criar_coluna_central(self, parent):
        col = ctk.CTkFrame(parent, width=130, fg_color=_BG2, corner_radius=8)
        col.pack(side="left", fill="y", padx=4, pady=4)
        col.pack_propagate(False)

        ctk.CTkLabel(
            col, text="TX",
            font=(_FONT, 10, "bold"), text_color=_MUTED,
        ).pack(pady=(22, 2))

        # LED de transmissão — anima durante o envio
        self._led_canvas = tk.Canvas(
            col, width=34, height=34, bg=_BG2, highlightthickness=0
        )
        self._led_canvas.pack()
        self._tx_led = self._led_canvas.create_oval(
            2, 2, 32, 32, fill=_LED_OFF, outline=_LED_RING, width=2
        )

        ctk.CTkButton(
            col,
            text="— · —\nENVIAR",
            width=110,
            height=80,
            font=_F_BTN,
            fg_color=_BG3,
            text_color=_CYAN,
            hover_color=_CYAN_DK,
            border_color=_CYAN,
            border_width=2,
            corner_radius=6,
            command=self._on_enviar,
        ).pack(pady=(14, 10))

        ctk.CTkButton(
            col,
            text="LIMPAR",
            width=110,
            height=36,
            font=_F_BTN_SM,
            fg_color=_BG3,
            text_color=_MUTED,
            hover_color=_BG3,
            border_color=_MUTED,
            border_width=1,
            corner_radius=4,
            command=self._on_limpar,
        ).pack()


    def _criar_painel_recepcao(self, parent):
        frame = ctk.CTkFrame(parent, fg_color=_BG2, corner_radius=8)
        frame.pack(side="left", fill="both", expand=True, padx=(2, 4), pady=4)

        ctk.CTkLabel(
            frame, text="[ RECEPÇÃO ]",
            font=_F_SECTION, text_color=_CYAN,
        ).pack(pady=(10, 4))

        ctk.CTkLabel(
            frame, text="MORSE RECEBIDO  ·  STM32 → PC",
            font=_F_MONO_SM, text_color=_MUTED,
        ).pack(anchor="w", padx=10)

        self._morse_recebido = ctk.CTkTextbox(
            frame,
            font=_F_MONO,
            height=130,
            state="disabled",
            fg_color=_CYAN_BG,
            text_color=_CYAN,
            border_color=_CYAN_DK,
            border_width=1,
        )
        self._morse_recebido.pack(fill="both", expand=True, padx=10, pady=(2, 8))

        ctk.CTkLabel(
            frame, text="TEXTO DECODIFICADO",
            font=_F_MONO_SM, text_color=_MUTED,
        ).pack(anchor="w", padx=10)

        self._texto_decodificado = ctk.CTkTextbox(
            frame,
            font=_F_MONO,
            height=130,
            state="disabled",
            fg_color=_BG3,
            text_color=_TEXT,
            border_color=_CYAN_DK,
            border_width=1,
        )
        self._texto_decodificado.pack(fill="both", expand=True, padx=10, pady=(2, 10))

    def _criar_rodape(self):
        ctk.CTkLabel(
            self,
            text="SEMB  ·  Sistema de Comunicação Morse",
            font=(_FONT, 11),
            text_color=_MUTED,
        ).pack(pady=(2, 8))

    # LED helpers

    def _set_status_led(self, on: bool):
        cor = _VIOLET if on else _MUTED
        self._status_canvas.itemconfig(self._status_dot, fill=cor, outline=cor)

    def _set_tx_led(self, on: bool):
        cor = _CYAN if on else _LED_OFF
        self._led_canvas.itemconfig(self._tx_led, fill=cor)

    def _animar_tx(self, morse: str):
        """Agenda pulsos no LED TX nos tempos exatos do protocolo."""
        morse_limpo = morse.removesuffix('#####')
        eventos: list[tuple[int, bool]] = []
        t = 0

        for i_pal, palavra in enumerate(morse_limpo.split('###')):
            if i_pal > 0:
                t += _T_PAL
            for i_let, letra in enumerate(palavra.split('#')):
                if i_let > 0:
                    t += _T_LET
                for i_sim, simbolo in enumerate(letra):
                    if i_sim > 0:
                        t += _T_SIM
                    eventos.append((t, True))
                    t += _T_DOT if simbolo == '.' else _T_DASH
                    eventos.append((t, False))

        for delay, estado in eventos:
            self.after(delay, lambda s=estado: self._set_tx_led(s))
        self.after(t + 50, lambda: self._set_tx_led(False))

    # Handlers de eventos

    def _on_conectar(self):
        if self._conectado:
            self._serial.desconectar()
            self._conectado = False
            self._btn_conectar.configure(text="CONECTAR")
            self._status_label.configure(text="DESCONECTADO", text_color=_MUTED)
            self._set_status_led(False)
            self._porta_entry.configure(state="normal")
        else:
            porta = self._porta_entry.get().strip().upper()
            if not porta:
                messagebox.showwarning("Aviso", "Informe a porta COM (ex: COM9).")
                return
            try:
                self._serial.conectar(porta)
            except serial.SerialException as e:
                messagebox.showerror("Erro de conexão", str(e))
                return
            self._conectado = True
            self._btn_conectar.configure(text="DESCONECTAR")
            self._status_label.configure(
                text=f"CONECTADO  ·  {porta}", text_color=_VIOLET
            )
            self._set_status_led(True)
            self._porta_entry.configure(state="disabled")

    def _on_enviar(self):
        texto = self._entrada_texto.get("0.0", "end").strip()
        if not texto:
            messagebox.showwarning("Aviso", "Digite algo para enviar.")
            return

        morse = texto_para_morse(texto)

        self._saida_morse.configure(state="normal")
        self._saida_morse.delete("0.0", "end")
        self._saida_morse.insert("end", formatar_morse_para_exibicao(morse))
        self._saida_morse.configure(state="disabled")

        self._serial.enviar(morse)  # protocolo original intacto
        self._animar_tx(morse)

    def _on_dado_recebido(self, linha: str):
        """Chamado pela thread serial — despacha atualização para a thread principal.

        O firmware agora manda flushes parciais (letra a letra) além do flush
        final de fim de frase; uma linha só é "final" quando termina com o
        terminador do protocolo '#####' (seção 9 do plano).
        """
        final = linha.endswith("#####")
        texto = morse_para_texto(linha)
        self.after(0, self._atualizar_painel_recepcao, linha, texto, final)

    def _atualizar_painel_recepcao(self, morse: str, texto: str, final: bool):
        morse_fmt = formatar_morse_para_exibicao(morse)

        if final:
            self._linhas_morse.append(morse_fmt)
            self._linhas_texto.append(texto)
            self._parcial_morse = None
            self._parcial_texto = None
        else:
            # Mensagem ainda em andamento: substitui o parcial anterior em
            # vez de empilhar — a tela mostra a letra crescendo, não uma
            # linha nova a cada símbolo.
            self._parcial_morse = morse_fmt
            self._parcial_texto = texto

        linhas_morse = self._linhas_morse + (
            [self._parcial_morse] if self._parcial_morse is not None else []
        )
        linhas_texto = self._linhas_texto + (
            [self._parcial_texto] if self._parcial_texto is not None else []
        )

        self._morse_recebido.configure(state="normal")
        self._morse_recebido.delete("0.0", "end")
        self._morse_recebido.insert("end", "\n".join(linhas_morse))
        self._morse_recebido.configure(state="disabled")

        self._texto_decodificado.configure(state="normal")
        self._texto_decodificado.delete("0.0", "end")
        self._texto_decodificado.insert("end", "".join(linhas_texto))
        self._texto_decodificado.configure(state="disabled")

    def _on_limpar(self):
        for widget in (self._morse_recebido, self._texto_decodificado):
            widget.configure(state="normal")
            widget.delete("0.0", "end")
            widget.configure(state="disabled")
        self._linhas_morse.clear()
        self._linhas_texto.clear()
        self._parcial_morse = None
        self._parcial_texto = None

    def _on_fechar(self):
        self._serial.desconectar()
        self.destroy()


if __name__ == "__main__":
    try:
        print("Iniciando Morse SEMB...")
        app = App()
        print("Janela criada. Se não aparecer, verifique se WSLg está ativo.")
        app.mainloop()
    except Exception:
        import traceback
        traceback.print_exc()
        input("Pressione Enter para sair.")