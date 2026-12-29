"""
A página Agenda por TST e a janela "Equipe e obras" (só administrador). As contas ficam em agenda_tst.py e o
cadastro em gestao.py; aqui é só desenho.
"""

from __future__ import annotations

import sqlite3
import tkinter as tk
from contextlib import closing
from datetime import date
from tkinter import messagebox

import customtkinter as ctk

from onsafe import agenda_tst as A
from onsafe import banco, gestao
from onsafe import tema as T
from onsafe.app import NOME_APP
from onsafe.painel import numero_semana
from onsafe.telas import (
    MESES,
    Pagina,
    _periodo_texto,
    bloco_direita,
    centralizar,
    item_legenda,
)

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
EXPLICA = {"OK": "feita no prazo", "Atraso": "feita depois do prazo", "Outro": "feita por outra pessoa",
           "Pendente": "Farol abaixo de 90% após o prazo",
           "Rever": "sem visita que comprove", "Hoje": "vence hoje", "Futuro": "o prazo ainda não chegou"}
X0, W_NOME, W_TAXA, TOPO, ALTURA = 12, 216, 82, 106, 38


def nome_curto(nome: str) -> str:
    p = nome.split()
    return nome if nome == gestao.SEM_TECNICO or len(p) < 3 else f"{p[0]} {p[-1]}"


class PaginaAgenda(Pagina):
    titulo = "Ranking por TST"

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        self.modo, self.ref = "Semana", date.today()
        self.linhas, self.revisar = [], []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        placa = T.Placa(self)
        placa.grid(row=0, column=0, sticky="nsew")
        barra = ctk.CTkFrame(placa, fg_color="transparent")
        barra.pack(fill="x", padx=16, pady=(10, 2))
        self.periodos = ctk.CTkSegmentedButton(
            barra, values=["Dia", "Semana", "Mês", "Ano"], command=self._periodo, height=32, font=T.fonte(13, "semi"),
            fg_color=T.LINHA, unselected_color=T.LINHA, unselected_hover_color=T.HOVER, selected_color=T.REALCE,
            selected_hover_color=T.REALCE, text_color=T.TINTA)
        self.periodos.set(self.modo)
        self.periodos.pack(side="left")
        for texto, passo in (("<", -1), ("Hoje", 0), (">", 1)):
            T.botao(barra, texto, lambda n=passo: self._andar(n), width=52 if passo == 0 else 32,
                    height=32).pack(side="left", padx=(4, 0))
        self.bt_revisar = T.botao(barra, "Revisão", self._revisao, height=32, width=110)
        self.bt_revisar.pack(side="right")
        self.desde = T.rotulo(barra, "", T.FRACO, 12)
        self.desde.pack(side="left", padx=12)
        self.bt_equipe = T.botao(barra, "Equipe e obras", lambda: DialogoEquipe(self), height=32, width=130)
        self.bt_escala = T.botao(barra, "Colar escala", lambda: _Escala(self), height=32, width=110)
        corpo = ctk.CTkFrame(placa, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.cv = tk.Canvas(corpo, bg=T.CHAPA, highlightthickness=0)
        self.rolar = ctk.CTkScrollbar(corpo, command=self.cv.yview, fg_color=T.CHAPA, button_color=T.BORDA,
                                      button_hover_color=T.NA)
        self.cv.configure(yscrollcommand=self.rolar.set)
        horizontal = ctk.CTkScrollbar(corpo, orientation="horizontal", command=self.cv.xview,
                                      fg_color=T.CHAPA, button_color=T.BORDA, button_hover_color=T.NA)
        horizontal.pack(side="bottom", fill="x")
        self.cv.configure(xscrollcommand=horizontal.set)
        self.rolar.pack(side="right", fill="y")
        self.cv.pack(side="left", fill="both", expand=True)
        self.cv.bind("<Configure>", lambda e: self._desenhar())
        self.cv.bind("<Button-1>", self._clique)
        self.cv.bind("<Motion>", lambda e: self.cv.configure(cursor="hand2" if self._celula(e) else ""))
        self.cv.bind("<MouseWheel>", self._roda)

    def _roda(self, e):
        if self.cv.yview() != (0.0, 1.0):
            self.cv.yview_scroll(-int(e.delta / 120), "units")

    def cabecalho(self, frame):
        self._botao_coletar(frame)
        a, b = A.intervalo(self.ref, self.modo)
        hoje = date.today()
        estado = "fechado" if b < hoje else "aberto" if a <= hoje else "ainda não começou"
        textos = {"Dia": (f"{DIAS[a.weekday()].capitalize()}, {a:%d/%m}", str(a.year)),
                  "Semana": (f"Semana {numero_semana(a)}", _periodo_texto(a, b)),
                  "Mês": (f"{MESES[a.month - 1].capitalize()} {a.year}", estado),
                  "Ano": (str(a.year), estado)}
        bloco_direita(frame, *textos[self.modo])

    def legenda(self, frame):
        for cor, t in ((T.SEG, "no prazo"), (T.ATEN, "atraso"), (T.PROIB, "pendência"),
                       (T.OBRIG, "outro técnico"), (T.LINHA, "sem dados ou em aberto")):
            item_legenda(frame, None, t, cor)
        T.rotulo(frame, "Só entram na taxa os resultados confirmados", T.FRACO, 11).pack(side="right")

    def _periodo(self, modo: str):
        self.modo = modo
        self.app.mostrar("agenda")

    def _andar(self, n: int):
        a, b = A.intervalo(self.ref, self.modo)
        self.ref = date.today() if n == 0 else a - A.UM_DIA if n < 0 else b + A.UM_DIA
        self.app.mostrar("agenda")

    def para_ler(self) -> tuple[date, tuple[date, date], bool]:
        """O que o botão Atualizar busca: (dia que diz a semana e o mês das notas, período, ler de novo?).
        A consulta manual relê o período inteiro, inclusive no modo Ano."""
        a, b = A.intervalo(self.ref, self.modo)
        return a.replace(day=7) if self.modo == "Mês" else self.ref, (a, b), True

    def atualizar(self):
        if self.app.e_admin():
            self.bt_equipe.pack(side="right", padx=(0, 8))
        else:
            self.bt_equipe.pack_forget()
        a, b = A.intervalo(self.ref, self.modo)
        with closing(banco.conectar()) as con:
            if self.app.e_admin() and not gestao.existe(con):
                self.bt_escala.pack(side="right", padx=(0, 8))
            else:
                self.bt_escala.pack_forget()
            inicio = A.comeco(con, a, b)
            self.linhas, self.revisar = A.avaliar(A.ler(con, inicio, b), inicio, b, date.today(), gestao.escala(con))
        self.desde.configure(text=f"conta desde {inicio:%d/%m}, a primeira visita lida" if inicio > a else "")
        n = len(self.app.avisos_leitura) + len(self.revisar)
        self.bt_revisar.configure(text=f"Revisão ({n})" if n else "Revisão")
        self._desenhar()

    # ── desenho ──
    def _largura_coluna(self) -> float:
        larg = max(self.cv.winfo_width() / T.ESCALA, 1120)
        return (larg - X0 * 2 - W_NOME - W_TAXA) / len(A.REGRAS)

    def _desenhar(self):
        cv, S = self.cv, T.ESCALA
        cv.delete("all")
        w = self._largura_coluna()
        fim = X0 + W_NOME + w * len(A.REGRAS) + W_TAXA

        def txt(x, y, s, cor=T.TINTA, tam=12.5, peso="normal", anc="center", **kw):
            cv.create_text(x, y, text=s, fill=cor, font=T.fonte_tk(tam, peso), anchor=anc, justify="center", **kw)

        txt(X0 + 8, 26, "Cumprimento da agenda por TST", tam=22, peso="bold", anc="w")
        txt(fim - 12, 26, f"{NOME_APP}    /    REGIONAL DF", T.letra(T.OBRIG), 15, "bold", "e")
        cv.create_rectangle(X0, 52, fim, TOPO, fill=T.OBRIG, outline="")
        txt(X0 + 12, 79, "TST", "white", 14, "bold", "w")
        txt(X0 + 164, 79, "Obra", "white", 13, "bold")
        for k, t in enumerate(A.TITULOS):
            txt(X0 + W_NOME + w * (k + .5), 79, t, "white", 11, "bold")
        txt(fim - W_TAXA / 2, 79, "No prazo", "white", 11.5, "bold")
        for r, (obra, nome, colunas, taxa) in enumerate(self.linhas):
            y = TOPO + ALTURA * (r + .5)
            if r % 2 == 0:
                cv.create_rectangle(X0, y - ALTURA / 2, fim, y + ALTURA / 2, fill=T.HOVER, outline="")
            curto = nome_curto(nome)
            txt(X0 + 12, y, curto if len(curto) <= 13 else curto[:12] + "…", T.TINTA, 13, "bold", "w")
            txt(X0 + 164, y, obra if len(obra) <= 13 else obra[:10] + "…", T.FRACO, 11)
            for k, itens in enumerate(colunas):
                self._celula_desenho(txt, X0 + W_NOME + w * (k + .5), y, itens, min(68, w - 6))
            txt(fim - W_TAXA / 2, y, "—" if taxa is None else f"{taxa:.0%}", T.NA if taxa is None else T.TINTA, 15,
                "semi")
            cv.create_line(X0, y + ALTURA / 2, fim, y + ALTURA / 2, fill=T.LINHA)
        y = TOPO + ALTURA * len(self.linhas) + 32
        txt(X0 + 10, y, "OK = no prazo     Atraso = após o prazo     Outro = outro executor     "
            "Rever = sem comprovação     Hoje = em aberto     — = sem avaliação", T.FRACO, 12, anc="w")
        y += 40
        txt(X0 + 10, y, "Entregas no prazo por responsável", tam=18, peso="bold", anc="w")
        geral = A.percentual(col for _, _, cols, _ in self.linhas for col in cols)
        txt(fim - 8, y, "Geral —" if geral is None else f"Geral {geral:.1%}".replace(".", ","),
            tam=15, peso="semi", anc="e")
        y += 36
        for obra, nome, _, taxa in self.linhas:
            txt(X0 + 10, y, nome_curto(nome)[:22], tam=13, peso="bold", anc="w")
            ini, larg = X0 + W_NOME, fim - W_TAXA - X0 - W_NOME
            cv.create_rectangle(ini, y - 6, ini + larg, y + 6, fill=T.LINHA, outline="")
            if taxa:
                cv.create_rectangle(ini, y - 6, ini + larg * taxa, y + 6, fill=T.SEG, outline="")
            txt(fim - W_TAXA / 2, y, "—" if taxa is None else f"{taxa:.1%}".replace(".", ","), tam=12, peso="semi")
            y += 27
        txt(X0 + 10, y + 8, "Clique em uma obrigação para conferir as visitas e os executores.",
            T.FRACO, 13, anc="w")
        y += 28
        cv.scale("all", 0, 0, S, S)
        cv.configure(scrollregion=(0, 0, fim * S, (y + 4) * S))

    def _celula_desenho(self, txt, x, y, itens, larg):
        sits = [s for _, s, _ in itens if s != "Futuro"]
        if len(sits) > 1:
            sits = [s for s in sits if s != "Hoje"] or ["Hoje"]
        if not sits:
            return txt(x, y, "—", T.NA)
        confirmadas = [s for s in sits if s not in ("Rever", "Hoje")]
        sits = confirmadas or [sits[0]]
        ok = sits.count("OK")
        texto = sits[0] if len(sits) == 1 else f"{ok}/{len(sits)}"
        if ok == len(sits):
            fundo, letra = T.SEG, "white"
        elif "Pendente" in sits:
            fundo, letra = T.PROIB, "white"
            if texto == "Pendente":
                texto = "<90%"
        elif "Atraso" in sits:
            fundo, letra = T.ATEN, T.ESCURO
        elif "Outro" in sits:
            fundo, letra = T.OBRIG, "white"
        elif texto == "Hoje":
            fundo, letra = T.CHAPA, T.TINTA
        else:
            fundo, letra = T.LINHA, T.TINTA
        T.retangulo_redondo(self.cv, x - larg / 2, y - 13, x + larg / 2, y + 13, 5, fill=fundo,
                            outline=T.NA if texto == "Hoje" else fundo)
        txt(x, y + 1, texto, letra, 12, "semi")

    # ── cliques ──
    def _celula(self, e) -> tuple[int, int] | None:
        S = T.ESCALA
        r = int((self.cv.canvasy(e.y) / S - TOPO) // ALTURA)
        k = int((self.cv.canvasx(e.x) / S - X0 - W_NOME) // self._largura_coluna())
        return (r, k) if 0 <= r < len(self.linhas) and 0 <= k < len(A.REGRAS) else None

    def _clique(self, e):
        c = self._celula(e)
        if c is None:
            return
        obra, nome, colunas, _ = self.linhas[c[0]]
        texto = []
        for prazo, sit, visitas in colunas[c[1]]:
            texto += [f"Prazo {DIAS[prazo.weekday()]}, {prazo:%d/%m/%Y}: {EXPLICA[sit]}",
                      *(f"    {v}" for v in visitas), ""]
        DialogoTexto(self.app, f"Obra {obra} · {A.REGRAS[c[1]][0]}", nome,
                     texto or ["Nenhum prazo desta lista no período."])

    def _revisao(self):
        texto = []
        if self.app.avisos_leitura:
            texto += ["AVISOS DA ÚLTIMA LEITURA", *self.app.avisos_leitura, ""]
        if self.revisar:
            texto += ["VISITAS DE OBRA SEM RESPONSÁVEL NA DATA", *self.revisar]
        DialogoTexto(self.app, "Revisão", "O que ficou de fora da conta neste período",
                     texto or ["Nada para rever neste período."])


class _Dialogo(ctk.CTkToplevel):
    """O começo igual das janelinhas daqui: placa com faixa, Esc fecha, ícone do Prumo."""

    def __init__(self, dono, app, titulo: str, cor=None):
        super().__init__(dono, fg_color=T.PAREDE)
        self.app = app
        self.title(f"{NOME_APP} · {titulo}")
        self.transient(dono.winfo_toplevel())
        self.resizable(False, False)
        self.after(250, app._icone_em(self))
        self.bind("<Escape>", lambda e: self.destroy())
        placa = T.Placa(self, titulo, cor or T.OBRIG)
        placa.pack(fill="both", expand=True, padx=14, pady=14)
        self.corpo = ctk.CTkFrame(placa, fg_color="transparent")
        self.corpo.pack(fill="both", expand=True, padx=20, pady=14)

    def _pronto(self, foco=None):
        centralizar(self, self.app)

        def focar():
            if self.winfo_exists():
                self.lift()
                (foco or self).focus_set()
                self.grab_set()
        self.after(120, focar)


class _Escala(_Dialogo):
    def __init__(self, pagina):
        super().__init__(pagina.app, pagina.app, "Escala inicial")
        self.pagina = pagina
        T.rotulo(self.corpo, "Cole uma obra e um nome por linha, sem cabeçalho. Separe partes com /.",
                 T.TINTA, 13).pack(anchor="w")
        self.lista = ctk.CTkTextbox(self.corpo, height=240, font=T.fonte(14), fg_color=T.CAMPO, text_color=T.TINTA)
        self.lista.pack(fill="x", pady=10)
        T.rotulo(self.corpo, "Início das 12 obrigações neste computador", T.FRACO, 13).pack(anchor="w")
        self.inicio = T.campo(self.corpo, width=130)
        self.inicio.insert(0, "01/12/2026")
        self.inicio.pack(side="left")
        T.botao(self.corpo, "Salvar escala", self._salvar, "primario").pack(side="right")
        self._pronto(self.lista)

    def _salvar(self):
        if not self.app.e_admin():
            return
        try:
            with closing(banco.conectar()) as con:
                if gestao.existe(con):
                    raise ValueError("Já existe uma escala. Use Equipe e obras para ajustar os vínculos.")
                gestao.preparar(con, self.lista.get("1.0", "end"), gestao.ler_data(self.inicio.get()))
        except (ValueError, sqlite3.Error) as erro:
            messagebox.showwarning(NOME_APP, str(erro), parent=self)
            return
        self.destroy()
        self.pagina.atualizar()


class DialogoTexto(_Dialogo):
    def __init__(self, app, titulo: str, sub: str, linhas: list[str]):
        super().__init__(app, app, titulo, T.SEG)
        T.rotulo(self.corpo, sub, T.TINTA, 15, "semi").pack(anchor="w")
        cx = ctk.CTkTextbox(self.corpo, width=600, height=320, font=T.fonte(13), fg_color=T.CAMPO, text_color=T.TINTA,
                            border_width=1, border_color=T.BORDA, wrap="word")
        cx.insert("end", "\n".join(linhas).strip())
        cx.configure(state="disabled")
        cx.pack(fill="both", expand=True, pady=(8, 12))
        T.botao(self.corpo, "Fechar", self.destroy, width=100).pack(anchor="e")
        self._pronto()


class _Pergunta(_Dialogo):
    """Pede um texto. valor fica None se a pessoa desistir."""

    def __init__(self, dono, app, titulo: str, pergunta: str, inicial: str = ""):
        super().__init__(dono, app, titulo)
        self.valor = None
        T.rotulo(self.corpo, pergunta, T.TINTA, 13).pack(anchor="w")
        self.ent = T.campo(self.corpo, width=340, height=36, font=T.fonte(14))
        self.ent.insert(0, inicial)
        self.ent.pack(pady=(4, 14))
        self.ent.bind("<Return>", lambda e: self._salvar())
        T.botao(self.corpo, "Salvar", self._salvar, "primario", width=110).pack(side="right")
        T.botao(self.corpo, "Cancelar", self.destroy, width=100).pack(side="right", padx=(0, 8))
        self._pronto(self.ent)

    def _salvar(self):
        self.valor = self.ent.get()
        self.destroy()


class DialogoEquipe(_Dialogo):
    COLUNAS = (("Obra", 90), ("Técnico", 260), ("Começo", 110), ("Fim", 110), ("Listas", 60))

    def __init__(self, pagina: PaginaAgenda):
        super().__init__(pagina.app, pagina.app, "Equipe e obras")
        self.pagina = pagina
        self.escolhida: int | None = None
        with closing(banco.conectar()) as con:
            gestao.preparar(con)
        c = self.corpo
        T.rotulo(c, "Vale só neste computador. Use o nome do técnico e o código da obra como aparecem na OnSafety.",
                 T.FRACO, 12).pack(anchor="w")
        self.combos, self.ativos = {}, {}
        for tabela, texto in (("tst", "Técnico"), ("obra", "Obra")):
            ln = ctk.CTkFrame(c, fg_color="transparent")
            ln.pack(fill="x", pady=(8, 0))
            T.rotulo(ln, texto, T.TINTA, 13, "semi", width=64, anchor="w").pack(side="left")
            cb = ctk.CTkOptionMenu(ln, width=270, height=32, values=[""], font=T.fonte(13), fg_color=T.CAMPO,
                                   button_color=T.BORDA, button_hover_color=T.NA, text_color=T.TINTA,
                                   dropdown_font=T.fonte(13), dropdown_fg_color=T.CAMPO, dropdown_text_color=T.TINTA,
                                   dropdown_hover_color=T.HOVER, dynamic_resizing=False)
            cb.pack(side="left", padx=(0, 8))
            self.combos[tabela] = cb
            T.botao(ln, "Cadastrar", lambda t=tabela: self._cadastrar(t), height=32, width=90).pack(side="left")
            T.botao(ln, "Ligar / desligar", lambda t=tabela: self._ligar(t), height=32, width=120
                    ).pack(side="left", padx=6)
            if tabela == "tst":
                T.botao(ln, "Corrigir nome", self._corrigir, height=32, width=110).pack(side="left")

        T.rotulo(c, "QUEM RESPONDE POR QUAL OBRA", T.TINTA, 11.5, "bold").pack(anchor="w", pady=(12, 2))
        topo = ctk.CTkFrame(c, fg_color="transparent")
        topo.pack(fill="x", padx=8)
        for t, w in self.COLUNAS:
            T.rotulo(topo, t, T.FRACO, 11.5, width=w, height=18, anchor="w").pack(side="left")
        self.lista = ctk.CTkScrollableFrame(c, height=170, width=660, fg_color=T.CAMPO, border_width=1,
                                            border_color=T.BORDA, corner_radius=6)
        self.lista.pack(fill="x")

        ln = ctk.CTkFrame(c, fg_color="transparent")
        ln.pack(fill="x", pady=(10, 4))
        self.datas = {}
        for chave, texto in (("ini", "Começo"), ("fim", "Fim (pode ficar vazio)")):
            T.rotulo(ln, texto, T.TINTA, 13).pack(side="left", padx=(0, 6))
            self.datas[chave] = T.campo(ln, width=110, height=32, font=T.fonte(13))
            self.datas[chave].pack(side="left", padx=(0, 16))
        T.botao(ln, "Limpar escolha", self._limpar, height=32, width=120).pack(side="right")
        marcas = ctk.CTkFrame(c, fg_color="transparent")
        marcas.pack(fill="x")
        self.listas = []
        for k, t in enumerate(A.TITULOS):
            m = ctk.CTkCheckBox(marcas, text=t.replace("-\n", "").replace("\n", " "), font=T.fonte(12.5), width=165,
                                checkbox_width=18, checkbox_height=18, border_width=2, corner_radius=4,
                                fg_color=T.OBRIG, hover_color=T.OBRIG, border_color=T.NA, text_color=T.TINTA)
            m.grid(row=k // 4, column=k % 4, sticky="w", pady=2)
            self.listas.append(m)
        bt = ctk.CTkFrame(c, fg_color="transparent")
        bt.pack(fill="x", pady=(12, 0))
        T.botao(bt, "Adicionar", lambda: self._alterar("novo"), "primario", width=110).pack(side="left")
        T.botao(bt, "Trocar a partir do começo", lambda: self._alterar("troca"), width=200).pack(side="left", padx=8)
        T.botao(bt, "Encerrar no fim", lambda: self._alterar("fim"), "perigo", width=130).pack(side="left")
        T.botao(bt, "Fechar", self.destroy, width=90).pack(side="right")
        self._mostrar()
        self._pronto()

    # ── dados na tela ──
    def _mostrar(self):
        with closing(banco.conectar()) as con:
            for tabela, sql in (("tst", "SELECT nome, ativo FROM df_tst ORDER BY nome"),
                                ("obra", "SELECT cod, ativo FROM df_obra ORDER BY CAST(cod AS INTEGER), cod")):
                self.ativos[tabela] = {n: a for n, a in con.execute(sql)}
                cb, atual = self.combos[tabela], self._valor(tabela)
                cb.configure(values=[self._rotulo(tabela, n) for n in self.ativos[tabela]])
                self._por(tabela, atual if atual in self.ativos[tabela] else next(iter(self.ativos[tabela]), ""))
            self.vinculos = {i: v for i, *v in con.execute(
                """SELECT v.id, v.obra, t.nome, v.ini, v.fim, v.mask FROM df_vinculo v JOIN df_tst t ON t.id = v.tst
                   ORDER BY CAST(v.obra AS INTEGER), v.obra, v.ini DESC""")}
        for w in self.lista.winfo_children():
            w.destroy()
        self.linhas = {}
        for i, (obra, nome, ini, fim, listas) in self.vinculos.items():
            ln = ctk.CTkFrame(self.lista, fg_color="transparent", corner_radius=4, cursor="hand2")
            ln.pack(fill="x")
            valores = (obra, nome, gestao.data_br(ini) or "sempre", gestao.data_br(fim) or "em aberto",
                       str(listas.bit_count()))
            for v, (_, w) in zip(valores, self.COLUNAS):
                lb = T.rotulo(ln, v, T.TINTA, 13, width=w, height=26, anchor="w")
                lb.pack(side="left")
                lb.bind("<Button-1>", lambda e, i=i: self._escolher(i))
            ln.bind("<Button-1>", lambda e, i=i: self._escolher(i))
            self.linhas[i] = ln
        self._limpar()

    def _rotulo(self, tabela, nome):
        return nome if self.ativos[tabela].get(nome, 1) else f"{nome} (desligado)"

    def _valor(self, tabela) -> str:
        return self.combos[tabela].get().removesuffix(" (desligado)")

    def _por(self, tabela, nome):
        self.combos[tabela].set(self._rotulo(tabela, nome))

    def _campos(self, ini: str, fim: str, listas: int):
        for chave, v in (("ini", ini), ("fim", fim)):
            self.datas[chave].delete(0, "end")
            self.datas[chave].insert(0, v)
        for k, m in enumerate(self.listas):
            m.select() if listas & (1 << k) else m.deselect()

    def _limpar(self):
        self._realcar(None)
        self._campos(f"{date.today():%d/%m/%Y}", "", A.TODAS)

    def _realcar(self, vinculo: int | None):
        self.escolhida = vinculo
        for i, ln in self.linhas.items():
            ln.configure(fg_color=T.REALCE if i == vinculo else "transparent")

    def _escolher(self, vinculo: int):
        obra, nome, ini, fim, listas = self.vinculos[vinculo]
        self._realcar(vinculo)
        self._por("obra", obra)
        self._por("tst", nome)
        hoje = str(date.today())
        self._campos(gestao.data_br(max(ini, hoje) if fim >= hoje else ini), gestao.data_br(fim), listas)

    # ── gravações ──
    def _salvar(self, fazer):
        """Uma mudança inteira ou nada: se fazer(con) der erro, o banco volta como estava."""
        try:
            with closing(banco.conectar()) as con, con:
                con.execute("BEGIN IMMEDIATE")
                saida = fazer(con)
        except ValueError as e:
            messagebox.showwarning(NOME_APP, str(e), parent=self)
            return None
        except sqlite3.Error:
            messagebox.showwarning(NOME_APP, "Não consegui gravar agora. Tente de novo em alguns segundos.", parent=self)
            return None
        self._mostrar()
        self.pagina.atualizar()
        return saida

    def _perguntar(self, *a) -> str | None:
        p = _Pergunta(self, self.app, *a)
        self.wait_window(p)
        if self.winfo_exists():
            self.grab_set()
        return p.valor

    def _cadastrar(self, tabela):
        v = self._perguntar(*(("Novo técnico", "Nome como aparece na OnSafety") if tabela == "tst" else
                              ("Nova obra", "Código da obra ou da parte, por exemplo 812 ou 812CA")))
        if v is not None:
            novo = self._salvar(lambda con: gestao.cadastrar(con, tabela, v))
            if novo:
                self._por(tabela, novo)

    def _corrigir(self):
        atual = self._valor("tst")
        v = self._perguntar("Corrigir nome", "Nome como aparece na OnSafety", atual) if atual else None
        if v is not None:
            novo = self._salvar(lambda con: gestao.corrigir_nome(con, atual, v))
            if novo:
                self._por("tst", novo)

    def _ligar(self, tabela):
        atual = self._valor(tabela)
        if atual:
            self._salvar(lambda con: gestao.ligar_desligar(con, tabela, atual))

    def _alterar(self, acao):
        if acao != "novo" and self.escolhida is None:
            messagebox.showinfo(NOME_APP, "Clique primeiro numa linha da tabela.", parent=self)
            return
        anterior = self.escolhida if acao == "troca" else None
        try:
            fim = gestao.ler_data(self.datas["fim"].get()) if acao == "fim" or self.datas["fim"].get().strip() \
                else date.max
            ini = None if acao == "fim" else gestao.ler_data(self.datas["ini"].get())
        except ValueError as e:
            messagebox.showwarning(NOME_APP, str(e), parent=self)
            return
        obra, nome, vinculo = self._valor("obra"), self._valor("tst"), self.escolhida
        if acao == "fim":
            velha = self.vinculos[vinculo]
            pergunta = f"{velha[1]} deixa de responder pela obra {velha[0]} depois de {fim:%d/%m/%Y}?"
        elif acao == "troca":
            pergunta = (f"A partir de {ini:%d/%m/%Y}, {nome} responde pela obra {obra} com as listas marcadas?\n\n"
                        "Os prazos de antes continuam com quem respondia.")
        else:
            pergunta = f"Colocar {nome} na obra {obra} a partir de {ini:%d/%m/%Y}?"
        if not messagebox.askyesno(NOME_APP, pergunta, parent=self):
            return
        listas = sum(1 << k for k, m in enumerate(self.listas) if m.get())
        self._salvar(lambda con: gestao.encerrar(con, vinculo, fim) if acao == "fim" else
                     gestao.vincular(con, obra, nome, ini, fim, listas, anterior))
