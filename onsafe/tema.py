"""
Visual "J · Sinalização de segurança" (guia da Kara: Shared\\OnSafe\\design\\v3-opcoes\\guia-de-estilo-J.md).
Placas claras sobre a parede cinza, com as formas e as cores da NR-26.
"""

from __future__ import annotations

import tkinter as tk

import customtkinter as ctk

SEG = "#00843d"      # verde segurança: no prazo, nota 85+
ATEN = "#ffd100"     # amarelo atenção: atrasou, nota 70-84
PERIGO = "#f28c00"   # laranja: nota 50-69
PROIB = "#d71920"    # vermelho proibido: não fez, nota abaixo de 50
OBRIG = "#005eb8"    # azul obrigação: menu marcado, faixas de informação
ESCURO = "#141414"   # texto em cima do amarelo e do laranja (igual nos dois modos)

# As cores da placa e da parede mudam no modo escuro; as cores de sinalização (NR-26) ficam iguais.
# Configurações › Aparência grava cfg["tema"] = "claro" | "escuro"; aplicar() troca as cores abaixo.
PALETAS = {
    "claro": dict(TINTA="#141414", CHAPA="#fbfbf8", PAREDE="#d9dcd5", LINHA="#d6d8d1", BORDA="#c3c7be",
                  FRACO="#666666", NA="#b9bcb4", PARAFUSO="#8d928a", ARO="#c9ccc4", CAMPO="#ffffff",
                  HOVER="#eceee8", HOVER_PERIGO="#fbe9e9", REALCE="#e6edf5", LISTRA="#d3d5ce",
                  CONTORNO_LOGO="#e9efe7", CONTORNO_VERSAO="#d7e9dc"),
    "escuro": dict(TINTA="#ecece6", CHAPA="#24272a", PAREDE="#16181a", LINHA="#383c40", BORDA="#454a4f",
                   FRACO="#a4a8ad", NA="#6d7277", PARAFUSO="#7b8086", ARO="#454a4f", CAMPO="#1b1d20",
                   HOVER="#30343a", HOVER_PERIGO="#3b2224", REALCE="#23344a", LISTRA="#3d4146",
                   CONTORNO_LOGO="#2f6b45", CONTORNO_VERSAO="#2f6b45"),
}
MODO = "claro"
TINTA = CHAPA = PAREDE = LINHA = BORDA = FRACO = NA = PARAFUSO = ARO = CAMPO = ""
HOVER = HOVER_PERIGO = REALCE = LISTRA = CONTORNO_LOGO = CONTORNO_VERSAO = ""


def aplicar(modo: str):
    """Troca as cores (claro ou escuro). As telas leem T.CHAPA etc. na hora de desenhar."""
    global MODO
    MODO = modo if modo in PALETAS else "claro"
    globals().update(PALETAS[MODO])
    ctk.set_appearance_mode("dark" if MODO == "escuro" else "light")


def _modo_salvo() -> str:
    try:
        from onsafe.comum import carregar_config
        return carregar_config().get("tema", "claro")
    except Exception:  # noqa: BLE001
        return "claro"


MODO = _modo_salvo() if _modo_salvo() in PALETAS else "claro"
globals().update(PALETAS[MODO])  # já abre no modo que a pessoa escolheu

COR_FAIXA = {"verde": SEG, "amarelo": ATEN, "laranja": PERIGO, "vermelho": PROIB}
FAMILIA = "Bahnschrift"


def fonte(tamanho: float, peso: str = "normal") -> ctk.CTkFont:
    familia = "Bahnschrift SemiBold" if peso == "semi" else FAMILIA
    return ctk.CTkFont(family=familia, size=int(round(tamanho)), weight="bold" if peso == "bold" else "normal")


# Escala do Windows (100%, 125%, 150%...). Os Canvas desenham em "pontos de 100%" e multiplicam por ela;
# o app.py preenche com a escala do CustomTkinter ao abrir.
ESCALA = 1.0


def fonte_tk(tamanho: float, peso: str = "normal") -> tuple:
    px = -int(round(tamanho * ESCALA))
    if peso == "semi":
        return ("Bahnschrift SemiBold", px)
    return (FAMILIA, px, "bold") if peso == "bold" else (FAMILIA, px)


# No modo escuro, letra verde, vermelha ou azul em cima da placa escura fica apagada: usa um tom mais claro.
# (Só a letra; os símbolos, faixas e selos continuam com as cores da NR-26.)
_LETRA_ESCURO = {SEG: "#3ccf7a", PROIB: "#ff6b6b", OBRIG: "#5aa9ff"}


def letra(cor):
    return _LETRA_ESCURO.get(cor, cor) if MODO == "escuro" else cor


def rotulo(mestre, texto, cor=None, tamanho=13, peso="normal", **kw) -> ctk.CTkLabel:
    return ctk.CTkLabel(mestre, text=texto, text_color=letra(cor or TINTA), font=fonte(tamanho, peso), **kw)


def campo(mestre, **kw) -> ctk.CTkEntry:
    """Caixa de texto no padrão das placas (fundo, borda e letra do modo claro/escuro)."""
    kw.setdefault("fg_color", CAMPO)
    kw.setdefault("border_color", BORDA)
    kw.setdefault("text_color", TINTA)
    return ctk.CTkEntry(mestre, **kw)


def estilo_botao(tipo: str) -> dict:
    """As cores de cada tipo. Serve também para trocar o tipo de um botão pronto: bt.configure(**estilo_botao(x))."""
    return {
        "primario": dict(fg_color=OBRIG, hover_color="#004a92", text_color="white", border_width=0),
        "verde": dict(fg_color=SEG, hover_color="#006b31", text_color="white", border_width=0),
        "normal": dict(fg_color=CHAPA, hover_color=HOVER, text_color=TINTA, border_width=2,
                       border_color=TINTA),
        "perigo": dict(fg_color=CHAPA, hover_color=HOVER_PERIGO, text_color=letra(PROIB),
                       border_width=2, border_color=PROIB),
    }[tipo]


def botao(mestre, texto, comando, tipo="normal", **kw) -> ctk.CTkButton:
    """primario = azul cheio; normal = contorno escuro em cima da chapa; perigo = vermelho."""
    kw.setdefault("height", 36)
    kw.setdefault("corner_radius", 6)
    return ctk.CTkButton(mestre, text=texto, command=comando, font=fonte(13.5, "semi"), **estilo_botao(tipo), **kw)


class Placa(ctk.CTkFrame):
    """Placa de chapa: fundo claro, canto 12, borda fina e, se tiver título, a faixa colorida no topo."""

    def __init__(self, mestre, titulo: str | None = None, cor=SEG, subtitulo: str = "", **kw):
        super().__init__(mestre, fg_color=CHAPA, corner_radius=12, border_width=1, border_color=BORDA, **kw)
        self.corpo = self
        if titulo:
            faixa = ctk.CTkFrame(self, fg_color=cor, corner_radius=8, height=30)
            faixa.pack(fill="x", padx=4, pady=(4, 0))
            faixa.pack_propagate(False)
            rotulo(faixa, titulo, "white", 15, "bold").pack(side="left", padx=(16, 8))
            if subtitulo:
                rotulo(faixa, subtitulo, "white", 12).pack(side="left")
            self.faixa = faixa


def selo(mestre, nota, largura=50, altura=38, tamanho=18) -> ctk.CTkLabel:
    """Selo de nota com a cor da faixa (texto escuro em cima do amarelo e do laranja)."""
    from onsafe.banco import faixa
    f = faixa(nota)
    cor = COR_FAIXA.get(f, NA)
    texto = "—" if nota is None else f"{nota:.0f}"
    return ctk.CTkLabel(mestre, text=texto, width=largura, height=altura, corner_radius=6, fg_color=cor,
                        text_color="white" if f in ("verde", "vermelho") or f is None else ESCURO,
                        font=fonte(tamanho, "bold"))


# ── os símbolos da célula, desenhados num Canvas ──

def simbolo(cv: tk.Canvas, x: float, y: float, situacao: str | None, escala: float = 1.0):
    """Desenha no centro (x, y) o símbolo da situação: quadrado verde, triângulo amarelo, círculo de proibido,
    traço cinza (não se aplica), quadrado listrado (prazo ainda não chegou) ou o traço curto "marcar à mão"."""
    s = escala
    if situacao == "no_prazo":
        _retangulo_redondo(cv, x - 10 * s, y - 10 * s, x + 10 * s, y + 10 * s, 4 * s, fill=SEG, outline=SEG)
    elif situacao == "atraso":
        pts = [x, y - 12 * s, x + 13 * s, y + 11 * s, x - 13 * s, y + 11 * s]
        cv.create_polygon(pts, fill=ATEN, outline=ESCURO, width=max(1.5, 1.8 * s), joinstyle="round")
        cv.create_line(x, y - 4 * s, x, y + 3 * s, fill=ESCURO, width=2.2 * s, capstyle="round")
        cv.create_oval(x - 1.3 * s, y + 5.5 * s, x + 1.3 * s, y + 8.1 * s, fill=ESCURO, outline=ESCURO)
    elif situacao == "pendente":
        r = 11 * s
        cv.create_oval(x - r, y - r, x + r, y + r, fill="white", outline=PROIB, width=3.2 * s)
        d = r * 0.68
        cv.create_line(x - d, y - d, x + d, y + d, fill=PROIB, width=3.2 * s)
    elif situacao == "agora":  # o passo de agora, no painel da IA do SESMT: quadrado azul vazado com o miolo cheio
        azul = letra(OBRIG)
        _retangulo_redondo(cv, x - 10 * s, y - 10 * s, x + 10 * s, y + 10 * s, 4 * s, fill=azul, outline=azul)
        _retangulo_redondo(cv, x - 7 * s, y - 7 * s, x + 7 * s, y + 7 * s, 2 * s, fill=CHAPA, outline=CHAPA)
        cv.create_rectangle(x - 4 * s, y - 4 * s, x + 4 * s, y + 4 * s, fill=azul, outline=azul)
    elif situacao == "nao_se_aplica":
        cv.create_line(x - 8 * s, y, x + 8 * s, y, fill=NA, width=3 * s)
    elif situacao == "a_fazer":
        cv.create_rectangle(x - 10 * s, y - 10 * s, x + 10 * s, y + 10 * s, outline=NA, width=1.6 * s)
        for k in range(-2, 3):
            cv.create_line(x - 9 * s + max(0, k) * 6 * s, y + 9 * s - max(0, -k) * 6 * s,
                           x + 9 * s - max(0, -k) * 6 * s, y - 9 * s + max(0, k) * 6 * s, fill=LISTRA, width=1)
    elif situacao == "sem_marcacao":
        cv.create_text(x, y, text="à mão", fill=FRACO, font=fonte_tk(10.5))
    else:  # obra sem dados ainda
        cv.create_text(x, y, text="·", fill=NA, font=fonte_tk(16, "bold"))


def _retangulo_redondo(cv: tk.Canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2, x1, y2,
           x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def retangulo_redondo(cv, *a, **kw):
    return _retangulo_redondo(cv, *a, **kw)


ROTULO_SITUACAO = {"no_prazo": "no prazo", "atraso": "com atraso", "pendente": "não fez",
                   "a_fazer": "prazo ainda não chegou", "sem_marcacao": "marcar à mão",
                   "nao_se_aplica": "não se aplica"}
