"""
A grade "demanda × obra" desenhada num Canvas (as três telas de entregas usam a mesma).

A grade não sabe de banco: recebe as linhas prontas e só desenha. Clicar numa célula chama `ao_clicar(linha, obra)`.
Ela se ajusta à largura da placa (as colunas das obras dividem o espaço) e rola com a roda do mouse quando
não cabe na altura.
"""

from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass, field

from onsafe import tema as T


@dataclass
class Linha:
    esquerda: list[tuple[str, str]]               # por coluna da esquerda: (texto, texto pequeno embaixo)
    celulas: dict[str, tuple]                    # obra -> (situação, legenda embaixo, cor da legenda)
    feitas: tuple[str, str] = ("", T.TINTA)      # texto da última coluna e a cor
    grupo: str = ""                              # muda de grupo = linha grossa (fim do dia)
    clicavel: bool = True
    cor_esquerda: str | None = None                 # cor do texto da primeira coluna (prazo que ainda vem = azul)
    dados: dict = field(default_factory=dict)


@dataclass
class Rodape:
    titulo: str
    subtitulo: str = ""
    notas: dict[str, float | None] = field(default_factory=dict)   # selos de nota
    textos: dict[str, tuple[str, str]] = field(default_factory=dict)  # ou texto colorido por obra


class Grade(tk.Canvas):
    def __init__(self, mestre, colunas_esq: list[tuple[str, int]], obras: list[str], tecnicos: dict[str, str],
                 altura_linha=44, ao_clicar=None, titulo_feitas="Feitas", **kw):
        super().__init__(mestre, bg=T.CHAPA, highlightthickness=0, bd=0, **kw)
        self.colunas_esq = colunas_esq
        self.obras = obras
        self.tecnicos = tecnicos
        self.altura_linha = altura_linha
        self.ao_clicar = ao_clicar
        self.titulo_feitas = titulo_feitas
        self.linhas: list[Linha] = []
        self.rodape: Rodape | None = None
        self.vazio = ""
        self._areas: list[tuple[float, float, float, float, int, str]] = []
        self.bind("<Configure>", lambda e: self.desenhar())
        self.bind("<Button-1>", self._clique)
        self.bind("<Motion>", self._mover)
        self.bind("<Enter>", lambda e: self.bind_all("<MouseWheel>", self._roda))
        self.bind("<Leave>", lambda e: self.unbind_all("<MouseWheel>"))

    def mostrar(self, linhas: list[Linha], rodape: Rodape | None = None, tecnicos=None, vazio=""):
        self.linhas, self.rodape, self.vazio = linhas, rodape, vazio
        if tecnicos is not None:
            self.tecnicos = tecnicos
        self.desenhar()

    # ── desenho ──
    def _medidas(self):
        larg = max(self.winfo_width() / T.ESCALA, 600)
        esq = sum(w for _, w in self.colunas_esq)
        feitas = 56
        obra = max(54, (larg - 18 - esq - feitas) / len(self.obras))
        return larg, esq, obra, feitas

    def desenhar(self):
        self.delete("all")
        self._areas = []
        larg, esq, w_obra, w_feitas = self._medidas()
        x0, y = 18, 6
        x_fim = x0 + esq + w_obra * len(self.obras) + w_feitas - 18
        # cabeçalho
        x = x0
        for titulo, w in self.colunas_esq:
            self.create_text(x, y + 34, text=titulo, anchor="w", fill=T.TINTA, font=T.fonte_tk(12.5, "semi"))
            x += w
        for i, obra in enumerate(self.obras):
            cx = x0 + esq + w_obra * i + w_obra / 2
            self.create_text(cx, y + 16, text=obra, fill=T.TINTA, font=T.fonte_tk(19, "bold"))
            self.create_text(cx, y + 36, text=self.tecnicos.get(obra, "") or "—", fill=T.TINTA,
                             font=T.fonte_tk(11.5))
        self.create_text(x_fim, y + 36, text=self.titulo_feitas, anchor="e", fill=T.TINTA, font=T.fonte_tk(12))
        y += 48
        self.create_line(x0, y, x_fim, y, fill=T.TINTA, width=2.5)

        if not self.linhas:
            self.create_text((x0 + x_fim) / 2, y + 90, text=self.vazio or "Nada para mostrar.", fill=T.FRACO,
                             font=T.fonte_tk(14), width=x_fim - x0 - 40, justify="center")
            self._fechar(larg, y + 200)
            return

        h = self.altura_linha
        anterior = None
        for n, ln in enumerate(self.linhas):
            novo_grupo = ln.grupo != anterior
            if n and novo_grupo and ln.grupo:
                self.create_line(x0, y, x_fim, y, fill=T.TINTA, width=2)
            elif n:
                self.create_line(x0 + (self.colunas_esq[0][1] if ln.grupo else 0), y, x_fim, y, fill=T.LINHA)
            # colunas da esquerda
            x = x0
            for k, (w_col, (texto, pequeno)) in enumerate(zip([w for _, w in self.colunas_esq], ln.esquerda)):
                if k == 0 and ln.grupo and not novo_grupo:
                    texto, pequeno = "", ""  # o dia aparece só na primeira demanda dele
                grande = k == 0 and ln.grupo
                cor = (ln.cor_esquerda or T.TINTA) if k == 0 else T.TINTA
                fonte = T.fonte_tk(15, "semi") if grande else T.fonte_tk(13.5 if k else 14.5, "semi" if k == 0 else "normal")
                # a largura da quebra de linha não muda com o scale() do fim; por isso já vai multiplicada
                largura = (w_col - 8) * T.ESCALA
                item = self.create_text(x, y + h / 2, text=texto, anchor="w", fill=T.letra(cor), font=fonte, width=largura)
                y0, y1 = self.bbox(item)[1::2] if texto else (0, 0)
                if pequeno and (y1 - y0) < 26 * T.ESCALA:  # texto de duas linhas: o texto pequeno não cabe
                    self.move(item, 0, -(8 if not grande else 9))
                    self.create_text(x, y + h / 2 + 9, text=pequeno, anchor="w", fill=T.FRACO,
                                     font=T.fonte_tk(11), width=largura)
                x += w_col
            # células
            for i, obra in enumerate(self.obras):
                cx = x0 + esq + w_obra * i + w_obra / 2
                cel = ln.celulas.get(obra)
                situacao, legenda, cor_leg = (cel + ("", T.FRACO))[:3] if cel else (None, "", T.FRACO)
                cy = y + h / 2 - (8 if legenda else 0)
                T.simbolo(self, cx, cy, situacao)
                if legenda:
                    self.create_text(cx, y + h / 2 + 15, text=legenda, fill=T.letra(cor_leg),
                                     font=T.fonte_tk(11, "semi" if cor_leg != T.FRACO else "normal"))
                if ln.clicavel and self.ao_clicar:
                    self._areas.append((cx - w_obra / 2, y, cx + w_obra / 2, y + h, n, obra))
            texto, cor = ln.feitas
            self.create_text(x_fim, y + h / 2, text=texto, anchor="e", fill=T.letra(cor), font=T.fonte_tk(14, "bold"))
            y += h
            anterior = ln.grupo

        if self.rodape:
            self.create_line(x0, y, x_fim, y, fill=T.TINTA, width=2.5)
            self.create_text(x0, y + (22 if self.rodape.subtitulo else 31), text=self.rodape.titulo, anchor="w",
                             fill=T.TINTA, font=T.fonte_tk(15, "semi"), width=esq - 12)
            if self.rodape.subtitulo:
                self.create_text(x0, y + 42, text=self.rodape.subtitulo, anchor="w", fill=T.FRACO,
                                 font=T.fonte_tk(11.5))
            for i, obra in enumerate(self.obras):
                cx = x0 + esq + w_obra * i + w_obra / 2
                if self.rodape.notas:
                    self._selo(cx, y + 31, self.rodape.notas.get(obra))
                elif obra in self.rodape.textos:
                    t, c = self.rodape.textos[obra]
                    self.create_text(cx, y + 31, text=t, fill=c, font=T.fonte_tk(15, "bold"))
            y += 62
        self._fechar(larg, y + 8)

    def _fechar(self, larg, altura):
        S = T.ESCALA
        if S != 1:
            self.scale("all", 0, 0, S, S)
        self.configure(scrollregion=(0, 0, larg * S, altura * S))
        self.altura_total = altura * S

    def _selo(self, cx, cy, nota):
        from onsafe.banco import faixa
        f = faixa(nota)
        cor = T.COR_FAIXA.get(f, T.LINHA)
        T.retangulo_redondo(self, cx - 25, cy - 19, cx + 25, cy + 19, 6, fill=cor, outline=cor)
        texto = "—" if nota is None else f"{nota:.0f}"
        self.create_text(cx, cy, text=texto, fill="white" if f in ("verde", "vermelho") else (T.ESCURO if f else T.TINTA),
                         font=T.fonte_tk(18, "bold"))

    # ── mouse ──
    def _achar(self, ev):
        x, y = self.canvasx(ev.x) / T.ESCALA, self.canvasy(ev.y) / T.ESCALA
        for x1, y1, x2, y2, n, obra in self._areas:
            if x1 <= x < x2 and y1 <= y < y2:
                return n, obra
        return None

    def _clique(self, ev):
        alvo = self._achar(ev)
        if alvo and self.ao_clicar:
            self.ao_clicar(self.linhas[alvo[0]], alvo[1])

    def _mover(self, ev):
        self.configure(cursor="hand2" if self._achar(ev) else "")

    def _roda(self, ev):
        regiao = self.cget("scrollregion").split()
        if regiao and float(regiao[3]) > self.winfo_height():
            self.yview_scroll(int(-ev.delta / 120), "units")
