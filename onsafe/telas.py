"""
As telas do Performance SST: Rotina da semana, Entregas do mês, Entregas do ano, Ranking e Configurações.
(Atualizações fica em atualizacoes.py, igual ao Gestão DP.)

As telas só leem o painel pronto (app.dados -> painel.juntar) e desenham. O que grava no banco deste
computador é pouco e fica aqui embaixo, em "gravações": marcar à mão, data de vencimento e feriado.
"""

from __future__ import annotations

import ctypes
import getpass
import threading
import tkinter as tk
from ctypes import wintypes
from datetime import date, datetime, timedelta
from tkinter import messagebox

import customtkinter as ctk

from onsafe import tema as T
from onsafe.app import NOME_APP, caixa_info, circulo_icone
from onsafe.comum import registrar_erro
from onsafe.grade import Grade, Linha, Rodape
from onsafe.painel import FEITAS, numero_semana

DIAS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]
AVISO_DIAS = 60  # documento anual: avisa quando faltam 60 dias


def _d(iso: str | None) -> date | None:
    return date.fromisoformat(iso[:10]) if iso else None


def _periodo_texto(ini: date, fim: date) -> str:
    if ini.month == fim.month:
        return f"{ini.day} a {fim.day} de {MESES[fim.month - 1]}"
    return f"{ini.day} de {MESES[ini.month - 1]} a {fim.day} de {MESES[fim.month - 1]}"


def bloco_direita(frame, linha1: str, linha2: str, icone="calendario"):
    caixa = ctk.CTkFrame(frame, fg_color="transparent")
    caixa.pack(side="right", padx=(14, 0))
    circulo_icone(caixa, icone).pack(side="left", padx=(0, 12))
    txt = ctk.CTkFrame(caixa, fg_color="transparent")
    txt.pack(side="left")
    T.rotulo(txt, linha1, T.TINTA, 19, "semi", height=24, anchor="w").pack(anchor="w")
    T.rotulo(txt, linha2, T.TINTA, 12.5, height=16, anchor="w").pack(anchor="w")
    return caixa


def item_legenda(frame, situacao: str | None, texto: str, cor_quadro=None):
    S = T.ESCALA
    cv = tk.Canvas(frame, width=28 * S, height=28 * S, bg=T.CHAPA, highlightthickness=0)
    if cor_quadro:
        T.retangulo_redondo(cv, 3 * S, 7 * S, 25 * S, 21 * S, 4 * S, fill=cor_quadro, outline=cor_quadro)
    else:
        T.simbolo(cv, 14 * S, 14 * S, situacao, S)
    cv.pack(side="left", padx=(0, 6))
    T.rotulo(frame, texto, T.TINTA, 12.5).pack(side="left", padx=(0, 26))


def legenda_padrao(frame, ano=False, mes=False):
    if ano:
        itens = [("no_prazo", "em dia"), ("atraso", f"vence em até {AVISO_DIAS} dias"), ("pendente", "vencido"),
                 ("a_fazer", "sem data cadastrada")]
    else:
        itens = [("no_prazo", "no prazo · 100"), ("atraso", "com atraso · 50"), ("pendente", "não fez · 0"),
                 ("a_fazer", "prazo ainda não chegou"), ("nao_se_aplica", "não se aplica")]
    for s, t in itens:
        item_legenda(frame, s, t)
    T.rotulo(frame, "cores da NR-26 · clique na célula para ver ou marcar à mão", T.FRACO, 11).pack(side="right")


def botao_da_leitura(bt, app, parado: str):
    """O mesmo botão busca e cancela: azul parado; vermelho "Cancelar" enquanto lê a OnSafety.
    parado: o texto de quando não está lendo."""
    if bt is None or not bt.winfo_exists():
        return
    fase = app.fase_leitura()
    if fase is None:
        bt.configure(text=parado, state="normal", command=app.coletar, **T.estilo_botao("primario"))
    elif fase in ("lendo", "cancelando"):
        bt.configure(text="Cancelar" if fase == "lendo" else "Cancelando…", command=app.cancelar_leitura,
                     state="normal" if fase == "lendo" else "disabled", **T.estilo_botao("perigo"))
    else:
        bt.configure(text="Lendo…" if fase == "abrindo" else "Terminando…", state="disabled",
                     **T.estilo_botao("primario"))


class Pagina(ctk.CTkFrame):
    titulo = ""

    def __init__(self, mestre, app):
        super().__init__(mestre, fg_color="transparent")
        self.app = app

    def cabecalho(self, frame):
        pass

    def legenda(self, frame):
        legenda_padrao(frame)

    def atualizar(self):
        pass

    def ocupado(self, sim: bool):
        botao_da_leitura(getattr(self, "bt_coletar", None), self.app, "Atualizar da OnSafety")

    def _botao_coletar(self, frame):
        self.bt_coletar = T.botao(frame, "Atualizar da OnSafety", self.app.coletar, "primario", width=170)
        self.bt_coletar.pack(side="right", padx=(18, 0))
        self.ocupado(bool(self.app._coleta))


# ───────────────────────────────────────────────────────────── grade semanal e mensal

def _filtro_origem(placa, pagina):
    """Na faixa da placa: mostra todas as demandas, só as que a OnSafety comprova ou só as marcadas à mão."""
    f = ctk.CTkSegmentedButton(placa.faixa, values=["Todas", "OnSafety", "Manuais"], height=22, font=T.fonte(12, "semi"),
                               command=lambda _: pagina.atualizar(), fg_color="#006b31", unselected_color="#006b31",
                               unselected_hover_color="#005a29", selected_color="#00381a",
                               selected_hover_color="#00381a", text_color="white")
    f.set("Todas")
    f.pack(side="right", padx=(8, 10))
    return f


def _por_origem(j: dict, campo: str, origem: str) -> dict:
    """O painel só com as demandas escolhidas; as notas e o ranking são refeitos com elas."""
    if origem == "Todas":
        return j
    from onsafe import painel, rotina
    semanal = campo == "semanais"
    automaticas = {r.nome for r in (rotina.ROTINA_SEMANAL if semanal else rotina.ROTINA_MENSAL) if r.setores}
    tabela = [ln for ln in j[campo] if (ln["demanda"] in automaticas) == (origem == "OnSafety")]
    notas = painel._notas(tabela)
    periodo = "semana" if semanal else "mes"
    return {**j, campo: tabela, f"nota_{periodo}": notas, f"ranking_{periodo}": painel.ranking(notas)}


def _linhas_da_tabela(tabela: list[dict], hoje: date, coletado: bool, mensal: bool) -> list[Linha]:
    linhas = []
    for ln in tabela:
        prazo = _d(ln["prazo"])
        manual = any(c.get("situacao") == "sem_marcacao" or c.get("fonte") == "manual"
                     for c in ln["celulas"].values())
        celulas = {}
        if coletado:
            for g, c in ln["celulas"].items():
                celulas[g] = (c["situacao"], "", T.FRACO)
        if ln["total"]:
            cor = T.TINTA if ln["feitas"] >= ln["total"] else T.PROIB
            feitas = (f"{ln['feitas']}/{ln['total']}", cor) if coletado else ("—", T.FRACO)
        else:
            feitas = ("—", T.FRACO)
        pequeno = "marcado à mão" if manual else ""
        if mensal:
            esq = [(f"{prazo:%d/%m}", ""), (ln["demanda"], pequeno)]
            cor_esq = T.OBRIG if prazo > hoje else T.TINTA
            grupo = "fut" if prazo > hoje else "ja"
        else:
            esq = [(DIAS[prazo.weekday()], f"{prazo:%d/%m}"), (ln["demanda"], pequeno)]
            cor_esq, grupo = T.TINTA, ln["prazo"]
        linhas.append(Linha(esq, celulas, feitas, grupo=grupo, cor_esquerda=cor_esq,
                            dados={"linha": ln, "mensal": mensal}))
    return linhas


class PaginaSemana(Pagina):
    titulo = "Rotina da semana"

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        placa = T.Placa(self, "Rotina da semana · demanda × obra", T.SEG)
        placa.grid(row=0, column=0, sticky="nsew")
        self.lb_faixa = T.rotulo(placa.faixa, "", "white", 12)
        self.lb_faixa.pack(side="left")
        self.origem = _filtro_origem(placa, self)
        self.grade = Grade(placa, [("", 58), ("Demanda", 214)], [], {}, ao_clicar=self._clique)
        self.grade.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.lado = T.Placa(self, "Ranking · nota da semana", T.OBRIG, width=300)
        self.lado.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        self.lado.grid_propagate(False)
        self.lista = ctk.CTkFrame(self.lado, fg_color="transparent")
        self.lista.pack(fill="both", expand=True, padx=16, pady=10)

    def cabecalho(self, frame):
        self._botao_coletar(frame)
        seg = self.app.semana - timedelta(days=self.app.semana.weekday())
        sex, dom = seg + timedelta(days=4), seg + timedelta(days=6)
        hoje = date.today()
        estado = "fechada" if dom < hoje else "aberta" if seg <= hoje else "ainda não começou"
        nav = ctk.CTkFrame(frame, fg_color="transparent")
        nav.pack(side="right", padx=(12, 0))
        T.botao(nav, "◀", lambda: self._andar(-7), width=36).pack(side="left")
        T.botao(nav, "Hoje", lambda: self._andar(0), width=60).pack(side="left", padx=4)
        T.botao(nav, "▶", lambda: self._andar(7), width=36).pack(side="left")
        bloco_direita(frame, f"Semana {numero_semana(seg)} · {estado}", _periodo_texto(seg, sex))

    def _andar(self, dias: int):
        self.app.semana = date.today() if dias == 0 else self.app.semana + timedelta(days=dias)
        self.app.mostrar("semana")

    def atualizar(self):
        j = _por_origem(self.app.dados(self.app.semana), "semanais", self.origem.get())
        hoje = date.today()
        linhas = _linhas_da_tabela(j["semanais"], hoje, j["coletado"], mensal=False)
        notas = {g: n["nota"] for g, n in j["nota_semana"].items()} if j["coletado"] else {}
        self.grade.obras = j["obras"]
        self.grade.mostrar(linhas, Rodape("Nota da semana", notas=notas or {g: None for g in j["obras"]}),
                           self.app.tecnicos_curto(j), "Nenhuma demanda nesta semana.")
        self.lb_faixa.configure(text="" if j["coletado"] else "ainda sem leitura da OnSafety")
        self._ranking(j["ranking_semana"] if j["coletado"] else [], "semana")

    def _ranking(self, itens: list[dict], quando: str):
        for w in self.lista.winfo_children():
            w.destroy()
        if not itens:
            T.rotulo(self.lista, f"O ranking da {quando} aparece depois da primeira leitura da OnSafety.",
                     T.FRACO, 12.5, wraplength=240, justify="left").pack(anchor="w", pady=10)
            return
        for n, it in enumerate(itens):
            linha_ranking(self.lista, it, primeira=n == 0, ultima=n == len(itens) - 1)

    def _clique(self, linha: Linha, obra: str):
        DialogoCelula(self.app, linha, obra)


def linha_ranking(mestre, it: dict, primeira=False, ultima=False):
    S = T.ESCALA
    ln = ctk.CTkFrame(mestre, fg_color="transparent", height=56)
    ln.pack(fill="x")
    ln.pack_propagate(False)
    cv = tk.Canvas(ln, width=32 * S, height=32 * S, bg=T.CHAPA, highlightthickness=0)
    cor = T.SEG if primeira else T.CHAPA
    cv.create_oval(2 * S, 2 * S, 30 * S, 30 * S, fill=cor, outline=T.SEG if primeira else T.TINTA, width=1.6 * S)
    cv.create_text(16 * S, 16.5 * S, text=str(it["posicao"]), fill="white" if primeira else T.TINTA,
                   font=T.fonte_tk(12.5, "semi"))
    cv.pack(side="left", padx=(0, 12))
    T.selo(ln, it["nota"], 48, 34, 17).pack(side="right")
    txt = ctk.CTkFrame(ln, fg_color="transparent")
    txt.pack(side="left", fill="x", expand=True)
    partes = (it.get("tecnico") or "").split()
    nome = f"{partes[0]} {partes[-1]}" if len(partes) > 1 else (partes[0] if partes else f"Obra {it['obra']}")
    sub = " · ".join(t for n, t in ((it["atraso"], f"{it['atraso']} atraso"), (it["pendente"], f"{it['pendente']} não fez"))
                     if n) or "tudo em dia"
    T.rotulo(txt, nome, T.TINTA, 14, "semi", height=18, anchor="w").pack(anchor="w")
    T.rotulo(txt, (f"{it['obra']} · " if partes else "") + sub, T.FRACO, 11.5,
             height=14, anchor="w").pack(anchor="w")
    if not ultima:
        ctk.CTkFrame(mestre, fg_color=T.LINHA, height=1).pack(fill="x")


class PaginaMes(Pagina):
    titulo = "Entregas do mês"

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        hoje = date.today()
        self.mes = (hoje.year, hoje.month)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        placa = T.Placa(self, "Entregas do mês · entrega × obra", T.SEG, "clique para marcar")
        placa.grid(row=0, column=0, sticky="nsew")
        self.origem = _filtro_origem(placa, self)
        self.grade = Grade(placa, [("Prazo", 62), ("Entrega", 224)], [], {}, altura_linha=46,
                           ao_clicar=lambda ln, o: DialogoCelula(self.app, ln, o))
        self.grade.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        lado = ctk.CTkFrame(self, fg_color="transparent", width=300)
        lado.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        lado.grid_propagate(False)
        lado.pack_propagate(False)
        self.proximos = T.Placa(lado, "Próximos prazos", T.OBRIG)
        self.proximos.pack(fill="x")
        self.lista_prox = ctk.CTkFrame(self.proximos, fg_color="transparent")
        self.lista_prox.pack(fill="x", padx=16, pady=(8, 12))
        self.resumo = T.Placa(lado, "Resumo do mês", T.OBRIG)
        self.resumo.pack(fill="x", pady=(12, 0))
        self.lista_res = ctk.CTkFrame(self.resumo, fg_color="transparent")
        self.lista_res.pack(fill="x", padx=16, pady=(8, 12))
        caixa_info(lado, "Só os dois Farol vêm direto da OnSafety com meta. As entregas marcadas à mão "
                         "são confirmadas por quem confere.").pack(fill="x", pady=(12, 0))

    def _dia_ref(self) -> date:
        return date(self.mes[0], self.mes[1], 7)  # a segunda da semana do dia 7 é sempre do mesmo mês

    def cabecalho(self, frame):
        self._botao_coletar(frame)
        nav = ctk.CTkFrame(frame, fg_color="transparent")
        nav.pack(side="right", padx=(12, 0))
        T.botao(nav, "◀", lambda: self._andar(-1), width=36).pack(side="left")
        T.botao(nav, "Hoje", lambda: self._andar(0), width=60).pack(side="left", padx=4)
        T.botao(nav, "▶", lambda: self._andar(1), width=36).pack(side="left")
        hoje = date.today()
        j = self.app.dados(self._dia_ref())
        passaram = sum(_d(ln["prazo"]) <= hoje for ln in j["mensais"])
        ano, mes = self.mes
        estado = "fechado" if (ano, mes) < (hoje.year, hoje.month) else \
            "aberto" if (ano, mes) == (hoje.year, hoje.month) else "ainda não começou"
        bloco_direita(frame, f"{MESES[mes - 1].capitalize()} {ano} · {estado}",
                      f"hoje {hoje:%d/%m} · {passaram} de {len(j['mensais'])} prazos já passaram")

    def _andar(self, n: int):
        if n == 0:
            self.mes = (date.today().year, date.today().month)
        else:
            a, m = self.mes
            m += n
            self.mes = (a + (m - 1) // 12, (m - 1) % 12 + 1)
        self.app.mostrar("mes")

    def legenda(self, frame):
        legenda_padrao(frame, mes=True)

    def atualizar(self):
        j = _por_origem(self.app.dados(self._dia_ref()), "mensais", self.origem.get())
        hoje = date.today()
        linhas = _linhas_da_tabela(j["mensais"], hoje, j["coletado"], mensal=True)
        notas = {g: n["nota"] for g, n in j["nota_mes"].items()} if j["coletado"] else {}
        self.grade.obras = j["obras"]
        self.grade.mostrar(linhas, Rodape("Nota do mês", "até hoje", notas=notas or {g: None for g in j["obras"]}),
                           self.app.tecnicos_curto(j), "Nenhuma entrega neste mês.")
        # próximos prazos
        for w in self.lista_prox.winfo_children():
            w.destroy()
        futuros = [ln for ln in j["mensais"] if _d(ln["prazo"]) >= hoje][:3]
        if not futuros:
            T.rotulo(self.lista_prox, "Nenhum prazo pela frente neste mês.", T.FRACO, 12.5).pack(anchor="w")
        for n, ln in enumerate(futuros):
            p = _d(ln["prazo"])
            faltam = sum(1 for c in ln["celulas"].values() if c["situacao"] not in FEITAS
                         and c["situacao"] != "nao_se_aplica")
            linha = ctk.CTkFrame(self.lista_prox, fg_color="transparent", height=58)
            linha.pack(fill="x")
            linha.pack_propagate(False)
            data = ctk.CTkFrame(linha, fg_color=T.OBRIG, corner_radius=6, width=52, height=44)
            data.pack(side="left", padx=(0, 14))
            data.pack_propagate(False)
            T.rotulo(data, f"{p:%d}", "white", 13, "bold", height=18).pack(pady=(4, 0))
            T.rotulo(data, MESES[p.month - 1][:3], "white", 10.5, height=14).pack()
            txt = ctk.CTkFrame(linha, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True)
            T.rotulo(txt, ln["demanda"], T.TINTA, 13.5, "semi", height=18, anchor="w", wraplength=200,
                     justify="left").pack(anchor="w")
            dias = (p - hoje).days
            quando = "hoje" if dias == 0 else f"em {dias} dia{'s' if dias > 1 else ''}"
            sub = f"{quando} · faltam {faltam} obras" if j["coletado"] and faltam else quando
            T.rotulo(txt, sub, T.PROIB if j["coletado"] and faltam else T.FRACO, 11.5, height=14,
                     anchor="w").pack(anchor="w")
            if n < len(futuros) - 1:
                ctk.CTkFrame(self.lista_prox, fg_color=T.LINHA, height=1).pack(fill="x")
        # resumo
        for w in self.lista_res.winfo_children():
            w.destroy()
        cont = {"no_prazo": 0, "atraso": 0, "pendente": 0, "a_fazer": 0}
        if j["coletado"]:
            for ln in j["mensais"]:
                for c in ln["celulas"].values():
                    if c["situacao"] in cont:
                        cont[c["situacao"]] += 1
        for s, t in (("no_prazo", "no prazo"), ("atraso", "com atraso"), ("pendente", "não entregou"),
                     ("a_fazer", "ainda no prazo")):
            linha = ctk.CTkFrame(self.lista_res, fg_color="transparent", height=31)
            linha.pack(fill="x")
            item_legenda(linha, s, t)
            T.rotulo(linha, str(cont[s]) if j["coletado"] else "—", T.TINTA, 17, "semi").pack(side="right")


# ───────────────────────────────────────────────────────────── detalhe da célula + marcar à mão

class DialogoCelula(ctk.CTkToplevel):
    """Clique numa célula: mostra o que aconteceu e deixa marcar à mão (feita, não se aplica ou tirar)."""

    def __init__(self, app, linha: Linha, obra: str):
        super().__init__(app, fg_color=T.PAREDE)
        self.app = app
        ln = linha.dados["linha"]
        self.ln, self.obra = ln, obra
        self.cel = ln["celulas"].get(obra) or {}
        self.prazo = _d(ln["prazo"])
        self.title(f"{NOME_APP} · obra {obra}")
        self.transient(app)
        self.resizable(False, False)
        self.after(250, app._icone_em(self))
        self.bind("<Escape>", lambda e: self.destroy())

        placa = T.Placa(self, f"Obra {obra} · {ln['demanda']}", T.SEG)
        placa.pack(fill="both", expand=True, padx=14, pady=14)
        corpo = ctk.CTkFrame(placa, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=22, pady=16)

        situacao = self.cel.get("situacao") if self.app.dados(self.prazo)["coletado"] else None
        topo = ctk.CTkFrame(corpo, fg_color="transparent")
        topo.pack(fill="x")
        S = T.ESCALA
        cv = tk.Canvas(topo, width=34 * S, height=34 * S, bg=T.CHAPA, highlightthickness=0)
        T.simbolo(cv, 17 * S, 17 * S, situacao, S * 1.2)
        cv.pack(side="left", padx=(0, 12))
        T.rotulo(topo, T.ROTULO_SITUACAO.get(situacao, "ainda sem leitura").capitalize(), T.TINTA, 19,
                 "semi").pack(side="left")

        info = [("Prazo", f"{DIAS[self.prazo.weekday()]}, {self.prazo:%d/%m/%Y}")]
        if self.cel.get("feita_em"):
            info.append(("Feita em", f"{_d(self.cel['feita_em']):%d/%m/%Y}"))
        if self.cel.get("executor"):
            info.append(("Quem fez", self.cel["executor"]))
        if self.cel.get("responsavel"):
            info.append(("Técnico da obra", self.cel["responsavel"]))
        fonte = self.cel.get("fonte")
        if fonte:
            info.append(("De onde veio", "marcado à mão" if fonte == "manual" else "inspeção na OnSafety"))
        if self.cel.get("parte"):
            info.append(("Parte na OnSafety", self.cel["parte"]))
        tab = ctk.CTkFrame(corpo, fg_color="transparent")
        tab.pack(fill="x", pady=(12, 4))
        for i, (k, v) in enumerate(info):
            T.rotulo(tab, k, T.FRACO, 12.5, anchor="w").grid(row=i, column=0, sticky="w", padx=(0, 18), pady=1)
            T.rotulo(tab, v, T.TINTA, 13, "semi", anchor="w").grid(row=i, column=1, sticky="w", pady=1)

        ctk.CTkFrame(corpo, fg_color=T.TINTA, height=2).pack(fill="x", pady=(14, 10))
        T.rotulo(corpo, "MARCAR À MÃO", T.TINTA, 11.5, "bold").pack(anchor="w")
        T.rotulo(corpo, "Para o que a OnSafety não mostra (5S, NetResíduos, entregas do mês) ou para dizer que "
                        "esta obra não tem esse risco agora. Vale mais que a OnSafety.", T.FRACO, 12,
                 wraplength=420, justify="left").pack(anchor="w", pady=(2, 10))
        linha_data = ctk.CTkFrame(corpo, fg_color="transparent")
        linha_data.pack(fill="x")
        T.rotulo(linha_data, "Feita em", T.TINTA, 13).pack(side="left", padx=(0, 10))
        sugestao = min(date.today(), self.prazo + timedelta(days=6))
        self.ent_data = ctk.CTkEntry(linha_data, width=120, height=36, font=T.fonte(13.5), fg_color=T.CAMPO,
                                     border_color=T.BORDA, text_color=T.TINTA)
        self.ent_data.insert(0, f"{sugestao:%d/%m/%Y}")
        self.ent_data.pack(side="left")
        T.botao(linha_data, "Marcar como feita", self._feita, "verde").pack(side="left", padx=(10, 0))
        botoes = ctk.CTkFrame(corpo, fg_color="transparent")
        botoes.pack(fill="x", pady=(12, 0))
        T.botao(botoes, "Não se aplica nesta obra", self._nao_se_aplica).pack(side="left")
        if fonte == "manual" or situacao == "nao_se_aplica":
            T.botao(botoes, "Tirar marcação à mão", self._tirar, "perigo").pack(side="left", padx=(10, 0))
        T.botao(botoes, "Fechar", self.destroy).pack(side="right")
        centralizar(self, app)
        self.after(120, self._focar)

    def _focar(self):
        self.lift()
        self.focus_force()
        try:
            self.grab_set()
        except Exception:  # noqa: BLE001
            pass

    def _parte(self, con) -> str | None:
        """O nome da parte na OnSafety onde a marcação fica (a da célula, ou a primeira parte da obra)."""
        parte = self.cel.get("parte")
        r = None
        if parte:
            r = con.execute("SELECT nome FROM obras WHERE codigo = ? AND ativa = 1", (parte,)).fetchone()
        if r is None:
            r = con.execute("SELECT nome FROM obras WHERE grupo = ? AND ativa = 1 ORDER BY codigo LIMIT 1",
                            (self.obra,)).fetchone()
        return r["nome"] if r else None

    def _gravar(self, feita_em: date | None = None, nao_se_aplica=False, tirar=False):
        from onsafe import banco
        con = banco.conectar()
        try:
            nome = self._parte(con)
            if not nome:
                messagebox.showwarning(NOME_APP, "Esta obra ainda não veio da OnSafety. Clique em Atualizar da "
                                                 "OnSafety antes de marcar.", parent=self)
                return
            if tirar:
                with con:
                    con.execute("""DELETE FROM marcacoes_manuais WHERE demanda_id = ? AND prazo = ? AND obra_id IN
                                   (SELECT id FROM obras WHERE grupo = ?)""",
                                (self.ln["demanda_id"], self.prazo.isoformat(), self.obra))
            else:
                quem = self.app.sessao.nome if self.app.sessao else getpass.getuser()
                banco.marcar_manual(con, nome, self.ln["demanda_id"], self.prazo, feita_em=feita_em,
                                    nao_se_aplica=nao_se_aplica, marcado_por=quem)
            ini = date(self.prazo.year, self.prazo.month, 1) - timedelta(days=7)
            fim = date(self.prazo.year + self.prazo.month // 12, self.prazo.month % 12 + 1, 1) + timedelta(days=7)
            banco.recalcular(con, ini, fim, date.today())
        except Exception as e:  # noqa: BLE001
            registrar_erro(e, "marcar à mão")
            messagebox.showerror(NOME_APP, "Não consegui gravar a marcação. O erro foi anotado em erros.log.",
                                 parent=self)
            return
        finally:
            con.close()
        self.destroy()
        self.app.recarregar()

    def _feita(self):
        try:
            d = datetime.strptime(self.ent_data.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            messagebox.showwarning(NOME_APP, "Escreva a data assim: 21/12/2026.", parent=self)
            return
        if d > date.today():
            messagebox.showwarning(NOME_APP, "A data não pode ser depois de hoje.", parent=self)
            return
        self._gravar(feita_em=d)

    def _nao_se_aplica(self):
        self._gravar(nao_se_aplica=True)

    def _tirar(self):
        self._gravar(tirar=True)


# ───────────────────────────────────────────────────────────── entregas do ano

def ler_vencimentos(con) -> dict[tuple[str, str], date]:
    saida = {}
    for r in con.execute("""SELECT o.grupo, v.demanda_id, MIN(v.vence_em) AS vence FROM vencimentos v
                            JOIN obras o ON o.id = v.obra_id WHERE o.ativa = 1 GROUP BY o.grupo, v.demanda_id"""):
        saida[(r["grupo"], r["demanda_id"])] = date.fromisoformat(r["vence"])
    return saida


class PaginaAno(Pagina):
    titulo = "Entregas do ano"

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        placa = T.Placa(self, "Documentos × obra", T.SEG, "data de vencimento embaixo do símbolo · clique para mudar")
        placa.grid(row=0, column=0, sticky="nsew")
        self.grade = Grade(placa, [("Documento", 300)], [], {}, altura_linha=64, ao_clicar=self._clique,
                           titulo_feitas="")
        self.grade.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        lado = ctk.CTkFrame(self, fg_color="transparent", width=300)
        lado.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        lado.grid_propagate(False)
        lado.pack_propagate(False)
        self.placa_venc = T.Placa(lado, "Vencidos e a vencer", T.OBRIG)
        self.placa_venc.pack(fill="both", expand=True)
        self.lista = ctk.CTkFrame(self.placa_venc, fg_color="transparent")
        self.lista.pack(fill="both", expand=True, padx=16, pady=(8, 10))
        caixa_info(lado, "A data de cada documento é cadastrada à mão. Quando um documento é renovado, "
                         "basta clicar nele e trocar a data.").pack(fill="x", pady=(12, 0))

    def cabecalho(self, frame):
        bloco_direita(frame, "Documentos com vencimento",
                      f"hoje {date.today():%d/%m/%Y} · aviso {AVISO_DIAS} dias antes")

    def legenda(self, frame):
        legenda_padrao(frame, ano=True)

    def atualizar(self):
        from onsafe import banco
        from onsafe.painel import OBRAS
        con = banco.conectar()
        try:
            docs = [dict(r) for r in con.execute(
                "SELECT id, nome FROM demandas WHERE frequencia = 'anual' AND ativa = 1 ORDER BY ordem")]
            venc = ler_vencimentos(con)
        finally:
            con.close()
        hoje = date.today()
        descricoes = {"PGR": "gerenciamento de riscos · NR-1", "PCMSO": "controle médico ocupacional · NR-7",
                      "PGRCC": "gerenciamento de resíduos da construção",
                      "PIE": "prontuário das instalações elétricas · NR-10",
                      "Projeto elétrico": "instalações do canteiro",
                      "Laudo de aterramento": "medição da resistência",
                      "Laudo SPDA": "proteção contra descargas atmosféricas"}
        linhas, em_dia, alertas = [], {g: [0, 0] for g in OBRAS}, []
        for doc in docs:
            celulas = {}
            for g in OBRAS:
                d = venc.get((g, doc["id"]))
                if d is None:
                    celulas[g] = ("a_fazer", "sem data", T.NA)
                    continue
                em_dia[g][1] += 1
                if d < hoje:
                    celulas[g] = ("pendente", f"{d:%d/%m/%y}", T.PROIB)
                    alertas.append((d, doc["nome"], g))
                elif (d - hoje).days <= AVISO_DIAS:
                    celulas[g] = ("atraso", f"{d:%d/%m/%y}", T.TINTA)
                    em_dia[g][0] += 1
                    alertas.append((d, doc["nome"], g))
                else:
                    celulas[g] = ("no_prazo", f"{d:%d/%m/%y}", T.FRACO)
                    em_dia[g][0] += 1
            linhas.append(Linha([(doc["nome"], descricoes.get(doc["nome"], ""))], celulas, ("", T.TINTA),
                                dados={"doc": doc, "venc": venc}))
        textos = {g: (f"{a}/{t}" if t else "—", T.TINTA if t and a == t else T.PROIB if t else T.FRACO)
                  for g, (a, t) in em_dia.items()}
        self.grade.obras = OBRAS
        j = self.app.dados(self.app.semana)
        self.grade.mostrar(linhas, Rodape("Em dia", textos=textos), self.app.tecnicos_curto(j))
        for w in self.lista.winfo_children():
            w.destroy()
        if not alertas:
            T.rotulo(self.lista, "Nenhum documento vencido ou vencendo nos próximos 60 dias."
                     + ("" if venc else "\n\nAinda não tem nenhuma data cadastrada: clique numa célula da grade."),
                     T.FRACO, 12.5, wraplength=250, justify="left").pack(anchor="w", pady=6)
        for n, (d, nome, g) in enumerate(sorted(alertas)[:8]):
            vencido = d < hoje
            linha = ctk.CTkFrame(self.lista, fg_color="transparent", height=54)
            linha.pack(fill="x")
            linha.pack_propagate(False)
            sel = ctk.CTkFrame(linha, fg_color=T.PROIB if vencido else T.ATEN, corner_radius=6, width=56, height=42)
            sel.pack(side="left", padx=(0, 14))
            sel.pack_propagate(False)
            cor = "white" if vencido else T.ESCURO
            T.rotulo(sel, f"{d:%d/%m}", cor, 12.5, "bold", height=17).pack(pady=(4, 0))
            T.rotulo(sel, "venceu" if vencido else "vence", cor, 10.5, height=13).pack()
            txt = ctk.CTkFrame(linha, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True)
            T.rotulo(txt, nome, T.TINTA, 13.5, "semi", height=18, anchor="w").pack(anchor="w")
            dias = abs((d - hoje).days)
            sub = f"obra {g} · vencido há {dias} dias" if vencido else f"obra {g} · faltam {dias} dias"
            T.rotulo(txt, sub, T.FRACO, 11.5, height=14, anchor="w").pack(anchor="w")
            if n < min(len(alertas), 8) - 1:
                ctk.CTkFrame(self.lista, fg_color=T.LINHA, height=1).pack(fill="x")
        if len(alertas) > 8:
            T.rotulo(self.lista, f"+ {len(alertas) - 8} documentos vencidos ou a vencer", T.OBRIG, 12,
                     "semi").pack(anchor="w", pady=(6, 0))

    def _clique(self, linha: Linha, obra: str):
        doc = linha.dados["doc"]
        atual = linha.dados["venc"].get((obra, doc["id"]))
        DialogoVencimento(self.app, obra, doc, atual)


class DialogoVencimento(ctk.CTkToplevel):
    def __init__(self, app, obra: str, doc: dict, atual: date | None):
        super().__init__(app, fg_color=T.PAREDE)
        self.app, self.obra, self.doc = app, obra, doc
        self.title(f"{NOME_APP} · {doc['nome']} da obra {obra}")
        self.transient(app)
        self.resizable(False, False)
        self.after(250, app._icone_em(self))
        self.bind("<Escape>", lambda e: self.destroy())
        placa = T.Placa(self, f"{doc['nome']} · obra {obra}", T.SEG)
        placa.pack(fill="both", expand=True, padx=14, pady=14)
        corpo = ctk.CTkFrame(placa, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=22, pady=16)
        T.rotulo(corpo, "Vence em", T.TINTA, 13).pack(anchor="w")
        self.ent = ctk.CTkEntry(corpo, width=160, height=38, font=T.fonte(15), fg_color=T.CAMPO,
                                border_color=T.BORDA, text_color=T.TINTA, placeholder_text="dd/mm/aaaa")
        if atual:
            self.ent.insert(0, f"{atual:%d/%m/%Y}")
        self.ent.pack(anchor="w", pady=(4, 4))
        self.ent.bind("<Return>", lambda e: self._salvar())
        T.rotulo(corpo, "Quando o documento for renovado, troque pela data nova.", T.FRACO, 12).pack(anchor="w")
        b = ctk.CTkFrame(corpo, fg_color="transparent")
        b.pack(fill="x", pady=(16, 0))
        T.botao(b, "Salvar", self._salvar, "primario", width=110).pack(side="right")
        T.botao(b, "Cancelar", self.destroy, width=100).pack(side="right", padx=(0, 8))
        if atual:
            T.botao(b, "Apagar data", self._apagar, "perigo").pack(side="left")
        centralizar(self, app)
        self.after(120, lambda: (self.lift(), self.ent.focus_set(), self.grab_set()))

    def _gravar(self, d: date | None):
        from onsafe import banco
        con = banco.conectar()
        try:
            r = con.execute("SELECT id FROM obras WHERE grupo = ? AND ativa = 1 ORDER BY codigo LIMIT 1",
                            (self.obra,)).fetchone()
            if r is None:
                messagebox.showwarning(NOME_APP, "Esta obra ainda não veio da OnSafety. Clique em Atualizar da "
                                                 "OnSafety antes.", parent=self)
                return
            with con:
                con.execute("""DELETE FROM vencimentos WHERE demanda_id = ? AND obra_id IN
                               (SELECT id FROM obras WHERE grupo = ?)""", (self.doc["id"], self.obra))
                if d:
                    con.execute("INSERT INTO vencimentos (obra_id, demanda_id, vence_em) VALUES (?, ?, ?)",
                                (r["id"], self.doc["id"], d.isoformat()))
        except Exception as e:  # noqa: BLE001
            registrar_erro(e, "data de vencimento")
            messagebox.showerror(NOME_APP, "Não consegui gravar a data.", parent=self)
            return
        finally:
            con.close()
        self.destroy()
        self.app.recarregar()

    def _salvar(self):
        try:
            d = datetime.strptime(self.ent.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            messagebox.showwarning(NOME_APP, "Escreva a data assim: 15/03/2027.", parent=self)
            return
        self._gravar(d)

    def _apagar(self):
        self._gravar(None)


# ───────────────────────────────────────────────────────────── ranking

class PaginaRanking(Pagina):
    titulo = "Ranking de obras"
    SEMANAS = 8

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.placa = T.Placa(self, "Ranking das obras · nota por semana", T.SEG)
        self.placa.grid(row=0, column=0, sticky="nsew")
        self.lb_faixa = T.rotulo(self.placa.faixa, "", "white", 12)
        self.lb_faixa.pack(side="left")
        self.cv = tk.Canvas(self.placa, bg=T.CHAPA, highlightthickness=0)
        self.cv.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.cv.bind("<Configure>", lambda e: self._desenhar())
        lado = T.Placa(self, "Como a nota é calculada", T.OBRIG, width=300)
        lado.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        lado.grid_propagate(False)
        corpo = ctk.CTkFrame(lado, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=16, pady=10)
        for s, t, v in (("no_prazo", "feita no dia certo", "100"), ("atraso", "atrasou, na mesma semana", "50"),
                        ("pendente", "não fez na semana", "0"), ("nao_se_aplica", "não se aplica", "fora")):
            ln = ctk.CTkFrame(corpo, fg_color="transparent", height=44)
            ln.pack(fill="x")
            ln.pack_propagate(False)
            T.rotulo(ln, v, T.TINTA if v != "fora" else T.FRACO, 15 if v != "fora" else 12, "semi").pack(side="right")
            item_legenda(ln, s, t)
            ctk.CTkFrame(corpo, fg_color=T.LINHA, height=1).pack(fill="x")
        T.rotulo(corpo, "A nota da obra é a média das demandas da semana. Feriado passa a demanda para o "
                        "próximo dia útil.", T.TINTA, 12.5, wraplength=260, justify="left").pack(anchor="w", pady=10)
        T.rotulo(corpo, "FAIXAS", T.TINTA, 11.5, "bold").pack(anchor="w", pady=(6, 4))
        for nota, txt, cor, letra in (("85+", "verde · bom", T.SEG, "white"), ("70–84", "amarela · atenção", T.ATEN, T.ESCURO),
                                      ("50–69", "laranja · perigo", T.PERIGO, T.ESCURO),
                                      ("< 50", "vermelha · crítico", T.PROIB, "white")):
            ln = ctk.CTkFrame(corpo, fg_color="transparent", height=46)
            ln.pack(fill="x")
            ctk.CTkLabel(ln, text=nota, width=50, height=32, corner_radius=5, fg_color=cor, text_color=letra,
                         font=T.fonte(12.5, "bold")).pack(side="left", padx=(0, 22))
            T.rotulo(ln, txt, T.TINTA, 13).pack(side="left")
        self.dados = None

    def cabecalho(self, frame):
        seg = self.app.semana - timedelta(days=self.app.semana.weekday())
        j = self.app.dados(seg)
        notas = [n["nota"] for n in j["nota_semana"].values() if n["nota"] is not None] if j["coletado"] else []
        media = f"{sum(notas) / len(notas):.0f}" if notas else "—"
        bloco_direita(frame, f"Nota da regional {media}",
                      f"semana {numero_semana(seg)} · {_periodo_texto(seg, seg + timedelta(days=4))}")
        T.botao(frame, "Ranking por TST", lambda: self.app.mostrar("agenda"), width=130).pack(
            side="right", padx=8)
        if self.app.e_admin():
            T.botao(frame, "Equipe e obras", self._equipe, width=130).pack(side="right")

    def _equipe(self):
        if self.app.e_admin():
            self.app.mostrar("agenda")
            self.app.paginas["agenda"].bt_equipe.invoke()

    def legenda(self, frame):
        for cor, t in ((T.SEG, "85 ou mais"), (T.ATEN, "70 a 84"), (T.PERIGO, "50 a 69"), (T.PROIB, "abaixo de 50")):
            item_legenda(frame, None, t, cor)
        T.rotulo(frame, "tendência = semana atual comparada com a anterior", T.FRACO, 11).pack(side="left")

    def atualizar(self):
        seg = self.app.semana - timedelta(days=self.app.semana.weekday())
        semanas = [seg - timedelta(days=7 * k) for k in range(self.SEMANAS - 1, -1, -1)]
        por_semana = [self.app.dados(s) for s in semanas]
        atual = por_semana[-1]
        coletado = atual["coletado"]
        self.lb_faixa.configure(text=f"ordem pela semana {numero_semana(seg)}")
        # nota do ano: média das notas dos meses do ano até o mês da semana escolhida
        ano_notas: dict[str, list[float]] = {}
        for m in range(1, seg.month + 1):
            jm = self.app.dados(date(seg.year, m, 7))
            for g, n in jm["nota_mes"].items():
                if n["nota"] is not None and jm["coletado"]:
                    ano_notas.setdefault(g, []).append(n["nota"])
        self.dados = {"semanas": semanas, "por_semana": por_semana, "atual": atual, "coletado": coletado,
                      "ano": {g: sum(v) / len(v) for g, v in ano_notas.items()}, "ano_num": seg.year}
        self._desenhar()

    def _desenhar(self):
        cv, d = self.cv, self.dados
        cv.delete("all")
        if not d:
            return
        S = T.ESCALA
        larg = max(cv.winfo_width() / S, 700)
        x0, y = 18, 6
        x_fim = larg - 18
        w_nome = 250
        w_mes, w_ano, w_vs = 80, 80, 56
        w_sem = (x_fim - x0 - w_nome - w_mes - w_ano - w_vs) / len(d["semanas"])
        cv.create_text(x0 + 48, y + 34, text="Técnico", anchor="w", fill=T.TINTA, font=T.fonte_tk(12.5, "semi"))
        xs = [x0 + w_nome + w_sem * i + w_sem / 2 for i in range(len(d["semanas"]))]
        x_mes = x0 + w_nome + w_sem * len(d["semanas"]) + w_mes / 2
        x_ano = x_mes + w_mes / 2 + w_ano / 2
        x_vs = x_fim
        realce = xs[-1]
        for i, s in enumerate(d["semanas"]):
            cv.create_text(xs[i], y + 18, text="sem", fill=T.TINTA, font=T.fonte_tk(10.5, "semi"))
            cv.create_text(xs[i], y + 34, text=str(numero_semana(s)), fill=T.TINTA, font=T.fonte_tk(15, "semi"))
        mes_txt = MESES[d["semanas"][-1].month - 1][:3]
        cv.create_text(x_mes, y + 18, text=mes_txt, fill=T.TINTA, font=T.fonte_tk(10.5, "semi"))
        cv.create_text(x_mes, y + 34, text="Mês", fill=T.TINTA, font=T.fonte_tk(15, "semi"))
        cv.create_text(x_ano, y + 18, text=str(d["ano_num"]), fill=T.TINTA, font=T.fonte_tk(10.5, "semi"))
        cv.create_text(x_ano, y + 34, text="Ano", fill=T.TINTA, font=T.fonte_tk(15, "semi"))
        cv.create_text(x_vs, y + 36, text=f"vs. {numero_semana(d['semanas'][-2])}", anchor="e", fill=T.TINTA,
                       font=T.fonte_tk(11.5))
        y += 48
        if not d["coletado"]:
            cv.create_line(x0, y, x_fim, y, fill=T.TINTA, width=2.5 * S / S)
            cv.create_text((x0 + x_fim) / 2, y + 80, text="O ranking aparece depois da primeira leitura da "
                           "OnSafety.\nClique em Atualizar da OnSafety na Rotina da semana.", fill=T.FRACO,
                           font=T.fonte_tk(14), justify="center")
            cv.scale("all", 0, 0, S, S)
            return
        ranking = d["atual"]["ranking_semana"]
        altura = 60
        topo_realce = y - 48
        for n, it in enumerate(ranking):
            g = it["obra"]
            cy = y + altura / 2
            primeira = n == 0
            cv.create_oval(x0 + 2, cy - 15, x0 + 32, cy + 15, fill=T.SEG if primeira else T.CHAPA,
                           outline=T.SEG if primeira else T.TINTA, width=1.6)
            cv.create_text(x0 + 17, cy + 1, text=str(it["posicao"]), fill="white" if primeira else T.TINTA,
                           font=T.fonte_tk(12.5, "semi"))
            nome = it.get("tecnico") or f"Obra {g}"
            cv.create_text(x0 + 48, cy - 8, text=nome, anchor="w", fill=T.TINTA, font=T.fonte_tk(14.5, "semi"))
            cv.create_text(x0 + 48, cy + 10, text=f"obra {g} · {it['atraso']} atraso · {it['pendente']} não fez",
                           anchor="w", fill=T.FRACO, font=T.fonte_tk(11.5))
            for i, js in enumerate(d["por_semana"]):
                nota = js["nota_semana"].get(g, {}).get("nota") if js["coletado"] else None
                self._selo(xs[i], cy, nota, 40, 26, 13.5)
            nm = d["atual"]["nota_mes"].get(g, {}).get("nota")
            self._selo(x_mes, cy, nm, 50, 36, 18)
            self._selo(x_ano, cy, d["ano"].get(g), 50, 36, 18)
            ant = d["por_semana"][-2]["nota_semana"].get(g, {}).get("nota") if d["por_semana"][-2]["coletado"] else None
            if ant is not None and it["nota"] is not None:
                dif = round(it["nota"] - ant)
                if dif:
                    sobe = dif > 0
                    cor = T.letra(T.SEG if sobe else T.PROIB)
                    tx = x_vs - 18
                    pts = (tx - 9, cy + 4, tx - 1, cy + 4, tx - 5, cy - 4) if sobe else \
                        (tx - 9, cy - 4, tx - 1, cy - 4, tx - 5, cy + 4)
                    cv.create_polygon(pts, fill=cor, outline=cor)
                    cv.create_text(x_vs, cy, text=str(abs(dif)), anchor="e", fill=cor, font=T.fonte_tk(12, "bold"))
                else:
                    cv.create_text(x_vs, cy, text="=", anchor="e", fill=T.FRACO, font=T.fonte_tk(13, "bold"))
            y += altura
            cv.create_line(x0, y, x_fim, y, fill=T.LINHA)
        # realce da semana atual e a linha antes do mês
        cv.create_rectangle(realce - w_sem / 2 + 2, topo_realce, realce + w_sem / 2 - 2, y, fill=T.REALCE,
                            outline="", tags="fundo")
        cv.tag_lower("fundo")
        cv.create_line(x0 + w_nome + w_sem * len(d["semanas"]), topo_realce, x0 + w_nome + w_sem * len(d["semanas"]),
                       y, fill=T.TINTA, width=2)
        cv.create_line(x0, topo_realce + 48, x_fim, topo_realce + 48, fill=T.TINTA, width=2.5)
        cv.scale("all", 0, 0, S, S)

    def _selo(self, cx, cy, nota, w, h, tam):
        from onsafe.banco import faixa
        f = faixa(nota)
        cor = T.COR_FAIXA.get(f)
        if cor is None:
            self.cv.create_text(cx, cy, text="—", fill=T.NA, font=T.fonte_tk(tam))
            return
        T.retangulo_redondo(self.cv, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, 5, fill=cor, outline=cor)
        self.cv.create_text(cx, cy, text=f"{nota:.0f}", fill="white" if f in ("verde", "vermelho") else T.ESCURO,
                            font=T.fonte_tk(tam, "bold"))


# ───────────────────────────────────────────────────────────── configurações

class PaginaConfiguracoes(Pagina):
    titulo = "Configurações"

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        for c in range(3):
            self.grid_columnconfigure(c, weight=1, uniform="col")
        self.grid_rowconfigure(0, weight=1)
        self.col1 = ctk.CTkFrame(self, fg_color="transparent")
        self.col1.grid(row=0, column=0, sticky="nsew")
        self.col2 = ctk.CTkFrame(self, fg_color="transparent")
        self.col2.grid(row=0, column=1, sticky="nsew", padx=12)
        self.col3 = ctk.CTkFrame(self, fg_color="transparent")
        self.col3.grid(row=0, column=2, sticky="nsew")

    def cabecalho(self, frame):
        T.rotulo(frame, "o que muda aqui vale na hora", T.FRACO, 12).pack(side="right")

    def legenda(self, frame):
        T.rotulo(frame, "Tudo o que você marca vai para a nuvem do Performance SST, com o seu nome.", T.FRACO, 12
                 ).pack(side="left")
        texto = ""
        try:
            from onsafe import banco, nuvem
            f = getattr(nuvem, "ultima_sincronia", None)
            if self.app.sem_internet:
                texto = "sem internet: guardado neste computador até voltar"
            elif f is not None:
                con = banco.conectar()
                try:
                    texto = f(con) or ""
                finally:
                    con.close()
        except Exception:  # noqa: BLE001
            texto = ""
        if texto:
            T.rotulo(frame, texto, T.OBRIG if self.app.sem_internet else T.SEG, 12, "semi").pack(side="right")

    def atualizar(self):
        for col in (self.col1, self.col2, self.col3):
            for w in col.winfo_children():
                w.destroy()
        from onsafe import banco
        con = banco.conectar()
        try:
            self._onsafety(con)
            self._obras(con)
            self._segundo_plano()
            self._feriados(con)
        finally:
            con.close()
        self._conta()
        self._regras()

    # OnSafety
    def _onsafety(self, con):
        p = T.Placa(self.col3, "Conexão com a OnSafety", T.OBRIG)
        p.pack(fill="x")
        c = ctk.CTkFrame(p, fg_color="transparent")
        c.pack(fill="x", padx=18, pady=12)
        r = con.execute("SELECT fim, erro, visitas_novas FROM coletas WHERE fim IS NOT NULL ORDER BY id DESC LIMIT 1"
                        ).fetchone()
        linha = ctk.CTkFrame(c, fg_color="transparent")
        linha.pack(anchor="w")
        from onsafe.coleta import CANCELADA
        ok = r is not None and not r["erro"]
        cancelada = r is not None and r["erro"] == CANCELADA
        item_legenda(linha, "no_prazo" if ok else ("pendente" if r and not cancelada else "a_fazer"),
                     "Lendo normalmente" if ok else "A última leitura foi cancelada" if cancelada else
                     "A última leitura falhou" if r else "Ainda não leu")
        if r:
            T.rotulo(c, f"Última busca: {datetime.fromisoformat(r['fim']):%d/%m/%Y às %H:%M}", T.TINTA, 12.5
                     ).pack(anchor="w", pady=(6, 0))
            if r["erro"] and not cancelada:
                T.rotulo(c, r["erro"], T.PROIB, 12, wraplength=330, justify="left").pack(anchor="w")
        from onsafe import coletor
        salvo = coletor.ler_login()
        if salvo:
            T.rotulo(c, f"Conta da OnSafety: {salvo[0]}", T.TINTA, 12.5, "semi", wraplength=330, justify="left"
                     ).pack(anchor="w", pady=(6, 0))
        T.rotulo(c, "O Performance SST entra na OnSafety sozinho, sem abrir janela, com o e-mail e a senha guardados "
                    "neste computador. Só lê: não grava nada na OnSafety." if salvo else
                    "Entre uma vez com o e-mail e a senha da OnSafety. Depois o Performance SST busca sozinho, sem abrir "
                    "janela. Só lê: não grava nada na OnSafety.", T.FRACO, 12,
                 wraplength=330, justify="left").pack(anchor="w", pady=(6, 10))
        b = ctk.CTkFrame(c, fg_color="transparent")
        b.pack(anchor="w")
        self.bt_coletar = self.bt_sair_os = None
        if salvo:
            self.bt_coletar = T.botao(b, "Buscar agora", self.app.coletar, "primario", width=130)
            self.bt_coletar.pack(side="left")
            self.bt_login = T.botao(b, "Trocar login", lambda: DialogoOnSafety(
                self.app, ao_entrar=lambda: self.app.mostrar("configuracoes")), width=120)
            self.bt_login.pack(side="left", padx=(8, 0))
            self.bt_sair_os = T.botao(b, "Sair", self._sair_onsafety, "perigo", width=70)
            self.bt_sair_os.pack(side="left", padx=(8, 0))
        else:
            self.bt_login = T.botao(b, "Entrar na OnSafety", lambda: DialogoOnSafety(
                self.app, ao_entrar=lambda: self.app.mostrar("configuracoes")), "primario", width=170)
            self.bt_login.pack(side="left")
        self.ocupado(bool(self.app._coleta))

    def _sair_onsafety(self):
        if not messagebox.askyesno(NOME_APP, "Esquecer o login da OnSafety neste computador?\n"
                                   "Para buscar de novo, vai precisar entrar outra vez. Os dados lidos continuam "
                                   "salvos.", parent=self):
            return
        from onsafe import coletor
        coletor.apagar_login()
        self.app.mostrar("configuracoes")

    def ocupado(self, sim: bool):
        botao_da_leitura(getattr(self, "bt_coletar", None), self.app, "Buscar agora")
        for nome in ("bt_login", "bt_sair_os"):  # não troca o login no meio de uma busca
            b = getattr(self, nome, None)
            if b is not None and b.winfo_exists():
                b.configure(state="disabled" if sim else "normal")

    # Obras
    def _obras(self, con):
        from onsafe.painel import OBRAS
        p = T.Placa(self.col1, "Obras e técnicos", T.SEG, "a nota da obra vai para o técnico")
        p.pack(fill="both", expand=True)
        c = ctk.CTkFrame(p, fg_color="transparent")
        c.pack(fill="both", expand=True, padx=18, pady=10)
        partes = {r["grupo"]: r["n"] for r in con.execute(
            "SELECT grupo, COUNT(*) AS n FROM obras WHERE ativa = 1 GROUP BY grupo")}
        j = self.app.dados(self.app.semana)
        cab = ctk.CTkFrame(c, fg_color="transparent")
        cab.pack(fill="x")
        cab.grid_columnconfigure(1, weight=1)
        for i, t in enumerate(("Obra", "Técnico (quem mais visitou)", "Partes")):
            T.rotulo(cab, t, T.TINTA, 12, "semi", anchor="w").grid(row=0, column=i, sticky="w", padx=(0, 14))
        ctk.CTkFrame(c, fg_color=T.TINTA, height=2).pack(fill="x", pady=(4, 0))
        for g in OBRAS:
            ln = ctk.CTkFrame(c, fg_color="transparent", height=40)
            ln.pack(fill="x")
            ln.grid_columnconfigure(1, weight=1)
            T.rotulo(ln, g, T.TINTA, 17, "bold", width=50, anchor="w").grid(row=0, column=0, sticky="w", pady=6)
            tec = j["nota_semana"].get(g, {}).get("tecnico") or j["nota_mes"].get(g, {}).get("tecnico") or "—"
            T.rotulo(ln, tec, T.TINTA, 13, anchor="w").grid(row=0, column=1, sticky="w", padx=(12, 0))
            n = partes.get(g, 0)
            T.rotulo(ln, f"{n} parte{'s' if n != 1 else ''}" if n else "—", T.TINTA, 12.5, "semi"
                     ).grid(row=0, column=2, sticky="e")
            ctk.CTkFrame(c, fg_color=T.LINHA, height=1).pack(fill="x")
        T.rotulo(c, "Partes são os locais da obra cadastrados na OnSafety. Tudo que é feito em uma parte conta "
                    "para a obra inteira.", T.FRACO, 12, wraplength=380, justify="left").pack(anchor="w", pady=(10, 0))

    # Segundo plano e avisos (resumo; a página inteira é PaginaSegundoPlano)
    def _segundo_plano(self):
        from onsafe.notificar import valor
        p = T.Placa(self.col2, "Segundo plano e avisos", T.SEG)
        p.pack(fill="x", pady=(0, 12))
        c = ctk.CTkFrame(p, fg_color="transparent")
        c.pack(fill="x", padx=18, pady=12)
        cfg = self.app.cfg
        for chave, texto in (("fechar_esconde", "Ao fechar no X, continua perto do relógio"),
                             ("iniciar_windows", "Abre junto com o Windows"),
                             ("buscar_sozinho", "Busca na OnSafety sozinho"),
                             ("notificacoes", "Mostra avisos do Windows")):
            ln = ctk.CTkFrame(c, fg_color="transparent")
            ln.pack(fill="x", pady=1)
            item_legenda(ln, "no_prazo" if valor(cfg, chave) else "nao_se_aplica", texto)
        T.botao(c, "Abrir Segundo plano e avisos", lambda: self.app.mostrar("segundo_plano"), "primario",
                width=230).pack(anchor="w", pady=(10, 0))

    # Feriados
    def _feriados(self, con):
        p = T.Placa(self.col2, "Feriados", T.OBRIG)
        p.pack(fill="both", expand=True)
        c = ctk.CTkFrame(p, fg_color="transparent")
        c.pack(fill="both", expand=True, padx=18, pady=10)
        hoje = date.today().isoformat()
        itens = con.execute("SELECT data, nome, abrangencia FROM feriados WHERE data >= ? ORDER BY data LIMIT 4",
                            (hoje,)).fetchall()
        for r in itens:
            d = date.fromisoformat(r["data"])
            ln = ctk.CTkFrame(c, fg_color="transparent", height=52)
            ln.pack(fill="x")
            ln.pack_propagate(False)
            sel = ctk.CTkFrame(ln, fg_color=T.OBRIG, corner_radius=5, width=60, height=40)
            sel.pack(side="left", padx=(0, 12))
            sel.pack_propagate(False)
            T.rotulo(sel, f"{d:%d/%m}", "white", 12.5, "bold", height=17).pack(pady=(4, 0))
            T.rotulo(sel, str(d.year), "white", 10, height=12).pack()
            txt = ctk.CTkFrame(ln, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True)
            T.rotulo(txt, r["nome"], T.TINTA, 13.5, "semi", height=18, anchor="w").pack(anchor="w")
            dia = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"][d.weekday()]
            T.rotulo(txt, f"{dia}-feira" if d.weekday() < 5 else dia, T.FRACO, 11.5, height=14, anchor="w"
                     ).pack(anchor="w")
        if not itens:
            T.rotulo(c, "Nenhum feriado cadastrado daqui para a frente.", T.FRACO, 12.5).pack(anchor="w")
        T.botao(c, "+ Adicionar feriado", lambda: DialogoFeriado(self.app)).pack(anchor="w", pady=(12, 10))
        T.rotulo(c, "Demanda que cai em feriado passa para o próximo dia útil.", T.FRACO, 12, wraplength=300,
                 justify="left").pack(anchor="w")

    # Minha conta (a conta do Performance SST é obrigatória; os direitos da LGPD ficam aqui)
    def _conta(self):
        from onsafe import entrada
        p = T.Placa(self.col3, "Minha conta", T.OBRIG)
        p.pack(fill="x", pady=(12, 0))
        c = ctk.CTkFrame(p, fg_color="transparent")
        c.pack(fill="x", padx=18, pady=12)
        s = self.app.sessao
        linha = ctk.CTkFrame(c, fg_color="transparent")
        linha.pack(anchor="w")
        if s is None:
            item_legenda(linha, "atraso", "Sem internet agora")
            T.rotulo(c, "O que você marcar fica neste computador e vai para a nuvem quando a internet voltar.",
                     T.FRACO, 12, wraplength=330, justify="left").pack(anchor="w", pady=(4, 10))
        else:
            item_legenda(linha, "no_prazo", s.nome or s.email)
            funcao = getattr(s, "funcao", "")
            papel = "administrador" if s.papel == "admin" else "equipe"
            T.rotulo(c, " · ".join(x for x in (s.email, funcao, papel) if x), T.FRACO, 12, wraplength=330,
                     justify="left").pack(anchor="w", pady=(4, 10))
        b = ctk.CTkFrame(c, fg_color="transparent")
        b.pack(anchor="w")
        if s is not None:
            T.botao(b, "Trocar senha", lambda: DialogoSenha(self.app), width=120).pack(side="left")
            T.botao(b, "Baixar meus dados", lambda: entrada.baixar_dados(self.app, self), width=150
                    ).pack(side="left", padx=(8, 0))
        T.botao(b, "Sair", self._sair, "perigo", width=70).pack(side="left", padx=(8 if s is not None else 0, 0))
        ln = ctk.CTkFrame(c, fg_color="transparent")
        ln.pack(anchor="w", pady=(10, 0))
        entrada.link(ln, "Termos de uso", lambda: entrada.abrir_termos(self.app, "termos"), 12).pack(side="left")
        T.rotulo(ln, "  ·  ", T.FRACO, 12).pack(side="left")
        entrada.link(ln, "Privacidade", lambda: entrada.abrir_termos(self.app, "privacidade"), 12).pack(side="left")
        if s is not None:
            T.rotulo(ln, "  ·  ", T.FRACO, 12).pack(side="left")
            entrada.link(ln, "Corrigir nome ou função", lambda: entrada.corrigir_dados(self.app, self), 12
                         ).pack(side="left")
            entrada.link(c, "Pedir para apagar minha conta", lambda: entrada.pedir_apagar(self.app, self), 12,
                         T.PROIB).pack(anchor="w", pady=(6, 0))

    def _sair(self):
        if not messagebox.askyesno(NOME_APP, "Sair da conta neste computador?\nPara usar o Performance SST de novo, vai "
                                             "precisar entrar com o e-mail e a senha.", parent=self):
            return
        self.app.sair_da_conta()

    # Regras (só leitura nesta versão)
    def _regras(self):
        p = T.Placa(self.col3, "Regras da nota", T.OBRIG)
        p.pack(fill="x", pady=(12, 0))
        c = ctk.CTkFrame(p, fg_color="transparent")
        c.pack(fill="x", padx=18, pady=12)
        for t in ("No prazo vale 100. Feita depois, na mesma semana, vale 50. Na semana seguinte vale 0.",
                  "Feriado passa o prazo para o próximo dia útil.",
                  "A nota da obra vai para o técnico que mais visitou a obra.",
                  "Obra sem aquele risco agora: marque \"não se aplica\" na célula, e ela fica fora da nota."):
            T.rotulo(c, "•  " + t, T.TINTA, 12.5, wraplength=330, justify="left").pack(anchor="w", pady=2)


class PaginaSegundoPlano(Pagina):
    """Configurações › Segundo plano e avisos (desenho da Kara, guia J seção 11.1 e 11.2). As chaves valem na hora."""
    titulo = "Configurações › Segundo plano e avisos"

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        self.grid_columnconfigure(0, weight=1, uniform="sp")
        self.grid_columnconfigure(1, weight=1, uniform="sp")
        self.grid_rowconfigure(0, weight=1)
        self.esq = ctk.CTkFrame(self, fg_color="transparent")
        self.esq.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        self.dir = ctk.CTkFrame(self, fg_color="transparent")
        self.dir.grid(row=0, column=1, sticky="nsew")
        self.subs: list[ctk.CTkSwitch] = []

    def cabecalho(self, frame):
        T.botao(frame, "Mostrar um aviso de teste", self._teste, "normal", width=210).pack(side="right")
        T.rotulo(frame, "estas chaves valem na hora", T.FRACO, 12).pack(side="right", padx=(0, 14))
        T.botao(frame, "‹ Voltar", lambda: self.app.mostrar("configuracoes"), "normal", width=90
                ).pack(side="right", padx=(0, 14))

    def legenda(self, frame):
        for ligado, texto in ((True, "ligado"), (False, "desligado")):
            sw = ctk.CTkSwitch(frame, text=texto, font=T.fonte(12.5), text_color=T.TINTA, progress_color=T.SEG,
                               fg_color=T.NA, button_color="white", button_hover_color="white", switch_width=40,
                               switch_height=22, command=lambda: None)
            sw.select() if ligado else sw.deselect()
            sw.configure(command=lambda s=sw, v=ligado: s.select() if v else s.deselect())
            sw.pack(side="left", padx=(0, 18))
        T.rotulo(frame, "tudo vem ligado na primeira vez", T.FRACO, 11.5).pack(side="left", padx=(6, 0))

    def atualizar(self):
        from onsafe.notificar import TIPOS, valor
        for col in (self.esq, self.dir):
            for w in col.winfo_children():
                w.destroy()
        self.subs = []
        cfg = self.app.cfg
        p = T.Placa(self.esq, "Segundo plano", T.OBRIG)
        p.pack(fill="x")
        self._linha(p, "fechar_esconde", "Ao fechar no X, continuar perto do relógio",
                    "O Performance SST some da tela, mas segue buscando a OnSafety e avisando. Para fechar de vez: ícone "
                    "perto do relógio › Sair do programa.", padrao=True)
        self._linha(p, "iniciar_windows", "Abrir junto com o Windows",
                    "Começa escondido perto do relógio, sem abrir a janela.", padrao=True)
        self._linha(p, "buscar_sozinho", "Buscar na OnSafety sozinho",
                    "A cada 2 horas, das 07:00 às 19:00, em dia útil.", ultimo=True)

        a = T.Placa(self.esq, "Avisos do Windows", T.SEG)
        a.pack(fill="both", expand=True, pady=(12, 0))
        self._linha(a, "notificacoes", "Mostrar avisos",
                    "Desligando aqui, nenhum aviso aparece. As telas continuam mostrando tudo.",
                    padrao="LIGADO POR PADRÃO")
        for chave, (titulo, desc) in TIPOS.items():
            self.subs.append(self._linha(a, chave, titulo, desc, recuo=True))
        sil = ctk.CTkFrame(a, fg_color="transparent")
        sil.pack(fill="x", padx=18, pady=(12, 14))
        T.rotulo(sil, "Não avisar entre", T.TINTA, 13).pack(side="left")
        self.h_ini = self._hora(sil, "silencio_ini")
        T.rotulo(sil, "e", T.TINTA, 13).pack(side="left")
        self.h_fim = self._hora(sil, "silencio_fim")
        self.fds = tk.BooleanVar(value=bool(valor(cfg, "silencio_fds")))
        ctk.CTkCheckBox(sil, text="nem no fim de semana", variable=self.fds, font=T.fonte(13), text_color=T.TINTA,
                        fg_color=T.OBRIG, hover_color=T.OBRIG, border_color=T.TINTA, checkbox_width=20,
                        checkbox_height=20, border_width=2,
                        command=lambda: self._gravar("silencio_fds", bool(self.fds.get()))).pack(side="left",
                                                                                                padx=(10, 0))
        self._liga_subs()
        self._como_aparece()

    def _linha(self, placa, chave, titulo, desc, padrao=False, recuo=False, ultimo=False):
        from onsafe.notificar import valor
        S = T.ESCALA
        ln = ctk.CTkFrame(placa, fg_color="transparent")
        ln.pack(fill="x", padx=18, pady=(10, 8))
        if recuo:
            cv = tk.Canvas(ln, width=18 * S, height=30 * S, bg=T.CHAPA, highlightthickness=0)
            cv.create_line(5 * S, 0, 5 * S, 22 * S, 16 * S, 22 * S, fill=T.NA, width=1.5 * S)
            cv.pack(side="left", padx=(6, 8), anchor="n")
        var = tk.BooleanVar(value=bool(valor(self.app.cfg, chave)))
        sw = ctk.CTkSwitch(ln, text="", variable=var, width=52, switch_width=46, switch_height=26,
                           progress_color=T.SEG, fg_color=T.NA, button_color="white", button_hover_color="#eeeeee",
                           command=lambda: self._gravar(chave, bool(var.get())))
        sw.pack(side="right")
        tx = ctk.CTkFrame(ln, fg_color="transparent")
        tx.pack(side="left", fill="x", expand=True)
        cab = ctk.CTkFrame(tx, fg_color="transparent")
        cab.pack(anchor="w")
        T.rotulo(cab, titulo, T.TINTA, 13.5 if recuo else 14.5, "normal" if recuo else "semi").pack(side="left")
        if padrao:
            T.rotulo(cab, "PADRÃO" if padrao is True else padrao, T.SEG, 11, "bold").pack(side="left", padx=(8, 0))
        T.rotulo(tx, desc, T.FRACO, 12, wraplength=470, justify="left", anchor="w").pack(anchor="w")
        if not ultimo:
            ctk.CTkFrame(placa, fg_color=T.LINHA, height=1).pack(fill="x", padx=18)
        return sw

    def _hora(self, mestre, chave):
        from onsafe.notificar import hora_valida, valor
        e = T.campo(mestre, width=66, height=34, font=T.fonte(13.5, "semi"), justify="center", border_width=2)
        e.insert(0, valor(self.app.cfg, chave))
        e.pack(side="left", padx=8)

        def gravar(_=None):
            h = hora_valida(e.get())
            if h is None:
                e.configure(border_color=T.PROIB)
                self.app.status("Escreva a hora assim: 19:00.", T.PROIB)
                return
            e.configure(border_color=T.BORDA)
            e.delete(0, "end")
            e.insert(0, h)
            self._gravar(chave, h)

        e.bind("<Return>", gravar)
        e.bind("<FocusOut>", gravar)
        return e

    def _gravar(self, chave, v):
        from onsafe.comum import salvar_config
        if self.app.cfg.get(chave) == v:
            return
        self.app.cfg[chave] = v
        salvar_config(self.app.cfg)
        if chave == "iniciar_windows" and getattr(__import__("sys"), "frozen", False):
            from onsafe.comum import definir_inicia_com_windows
            try:
                definir_inicia_com_windows(bool(v))
            except OSError as e:
                registrar_erro(e, "abrir junto com o Windows")
                self.app.status("Não consegui mudar o \"Abrir junto com o Windows\".", T.PROIB)
                return
        if chave == "notificacoes":
            self._liga_subs()
        self.app.status("Salvo.", T.SEG)

    def _liga_subs(self):
        from onsafe.notificar import valor
        ligado = bool(valor(self.app.cfg, "notificacoes"))
        for sw in self.subs:
            sw.configure(state="normal" if ligado else "disabled")

    def _teste(self):
        if self.app.bandeja is None:
            messagebox.showwarning(NOME_APP, "O ícone perto do relógio não abriu neste computador, então os avisos "
                                             "não aparecem. O erro ficou anotado para o suporte.", parent=self)
            return
        if not self.app._avisar("aviso_demanda", "Aviso de teste do Performance SST",
                                "Se você está vendo isto, os avisos estão funcionando.", teste=True):
            messagebox.showinfo(NOME_APP, "Os avisos estão desligados. Ligue \"Mostrar avisos\" para ver o teste.",
                                parent=self)

    def _como_aparece(self):
        p = T.Placa(self.dir, "Como aparece no Windows", T.OBRIG, "desenho · o formato do aviso é o do próprio Windows")
        p.pack(fill="both", expand=True)
        tela = ctk.CTkFrame(p, fg_color="#3a4a5c", corner_radius=8)
        tela.pack(fill="both", expand=True, padx=14, pady=14)
        barra = ctk.CTkFrame(tela, fg_color="#1f2429", corner_radius=0, height=42)
        barra.pack(side="bottom", fill="x")
        barra.pack_propagate(False)
        agora = datetime.now()
        ctk.CTkLabel(barra, text=f"{agora:%H:%M}\n{agora:%d/%m/%Y}", text_color="white", font=T.fonte(11),
                     justify="right").pack(side="right", padx=14)
        ico = ctk.CTkFrame(barra, fg_color=T.SEG, corner_radius=4, width=26, height=26, border_width=2,
                           border_color=T.ATEN)
        ico.pack(side="right", padx=(0, 10))
        miolo = ctk.CTkFrame(tela, fg_color="transparent")
        miolo.pack(fill="both", expand=True, padx=16, pady=16)
        pontos = ctk.CTkFrame(miolo, fg_color="transparent")
        pontos.pack(side="left", fill="y", anchor="n")
        for i, (forte, resto) in enumerate((
                ("Fechou no X:", "o Performance SST fica no ícone perto do relógio. Clique nele para abrir de novo."),
                ("Botão direito no ícone:", "abrir, buscar agora ou sair de vez."),
                ("Clique no aviso:", "abre o Performance SST já na tela certa (semana, ano...)."),
                ("Avisos juntos num só:", "nunca 9 avisos, um por obra.")), 1):
            card = ctk.CTkFrame(pontos, fg_color="#f4f4f2", corner_radius=6)
            card.pack(fill="x", pady=(0, 10))
            ctk.CTkLabel(card, text=str(i), width=24, height=24, corner_radius=12, fg_color="#f4f4f2",
                         text_color=T.ESCURO, font=T.fonte(12, "bold")).pack(side="left", anchor="n", padx=(10, 6),
                                                                              pady=10)
            ctk.CTkLabel(card, text=f"{forte} {resto}", text_color=T.ESCURO, font=T.fonte(12), wraplength=230,
                         justify="left", anchor="w").pack(side="left", padx=(0, 12), pady=10)
        aviso = ctk.CTkFrame(miolo, fg_color="#ffffff", corner_radius=8)
        aviso.pack(side="right", anchor="s", padx=(14, 0))
        topo = ctk.CTkFrame(aviso, fg_color="transparent")
        topo.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkLabel(topo, text="Performance SST", text_color="#333333", font=T.fonte(11.5)).pack(side="left")
        ctk.CTkLabel(topo, text="exemplo", text_color=T.PROIB, font=T.fonte(11, "semi")).pack(side="right")
        ctk.CTkLabel(aviso, text="Hoje vence: LVS Fiscalização", text_color=T.ESCURO, font=T.fonte(13.5, "semi"),
                     anchor="w").pack(fill="x", padx=12)
        ctk.CTkLabel(aviso, text="Ainda faltam 3 obras: 390, 516 e 597.", text_color="#444444", font=T.fonte(12),
                     anchor="w").pack(fill="x", padx=12, pady=(0, 12))


class DialogoFeriado(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app, fg_color=T.PAREDE)
        self.app = app
        self.title(f"{NOME_APP} · adicionar feriado")
        self.transient(app)
        self.resizable(False, False)
        self.after(250, app._icone_em(self))
        self.bind("<Escape>", lambda e: self.destroy())
        placa = T.Placa(self, "Adicionar feriado", T.OBRIG)
        placa.pack(fill="both", expand=True, padx=14, pady=14)
        c = ctk.CTkFrame(placa, fg_color="transparent")
        c.pack(fill="both", expand=True, padx=22, pady=16)
        T.rotulo(c, "Data", T.TINTA, 13).pack(anchor="w")
        self.ent_data = ctk.CTkEntry(c, width=160, height=36, placeholder_text="dd/mm/aaaa", font=T.fonte(14),
                                     fg_color=T.CAMPO, border_color=T.BORDA, text_color=T.TINTA)
        self.ent_data.pack(anchor="w", pady=(2, 10))
        T.rotulo(c, "Nome", T.TINTA, 13).pack(anchor="w")
        self.ent_nome = ctk.CTkEntry(c, width=320, height=36, placeholder_text="ex.: Aniversário de Brasília",
                                     font=T.fonte(14), fg_color=T.CAMPO, border_color=T.BORDA, text_color=T.TINTA)
        self.ent_nome.pack(anchor="w", pady=(2, 0))
        self.ent_nome.bind("<Return>", lambda e: self._salvar())
        b = ctk.CTkFrame(c, fg_color="transparent")
        b.pack(fill="x", pady=(16, 0))
        T.botao(b, "Salvar", self._salvar, "primario", width=110).pack(side="right")
        T.botao(b, "Cancelar", self.destroy, width=100).pack(side="right", padx=(0, 8))
        centralizar(self, app)
        self.after(120, lambda: (self.lift(), self.ent_data.focus_set(), self.grab_set()))

    def _salvar(self):
        try:
            d = datetime.strptime(self.ent_data.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            messagebox.showwarning(NOME_APP, "Escreva a data assim: 21/04/2027.", parent=self)
            return
        nome = " ".join(self.ent_nome.get().split())
        if not nome:
            messagebox.showwarning(NOME_APP, "Escreva o nome do feriado.", parent=self)
            return
        from onsafe import banco
        con = banco.conectar()
        try:
            with con:
                con.execute("INSERT OR REPLACE INTO feriados (data, nome, abrangencia) VALUES (?, ?, 'local')",
                            (d.isoformat(), nome))
            banco.recalcular(con, d - timedelta(days=40), d + timedelta(days=40), date.today())
        finally:
            con.close()
        self.destroy()
        self.app.recarregar()


class DialogoSenha(ctk.CTkToplevel):
    """Trocar a própria senha. provisoria=True: entrou com a senha que o administrador gerou, então a troca é
    obrigatória (fechar a janela sai da conta)."""

    def __init__(self, app, provisoria: bool = False):
        super().__init__(app, fg_color=T.PAREDE)
        from onsafe.entrada import caixa_senha, regras_senha
        self.app = app
        titulo = "Crie a sua senha" if provisoria else "Trocar senha"
        self.title(f"{NOME_APP} · {titulo.lower()}")
        self.transient(app)
        self.resizable(False, False)
        self.after(250, app._icone_em(self))
        placa = T.Placa(self, titulo, T.OBRIG)
        placa.pack(fill="both", expand=True, padx=14, pady=14)
        c = ctk.CTkFrame(placa, fg_color="transparent")
        c.pack(fill="both", expand=True, padx=22, pady=16)
        if provisoria:
            T.rotulo(c, "Você entrou com uma senha provisória. Para continuar, crie uma senha só sua.", T.TINTA, 13,
                     wraplength=340, justify="left").pack(anchor="w", pady=(0, 10))
        caixas = []
        for texto in ("Senha nova", "Repita a senha nova"):
            T.rotulo(c, texto, T.TINTA, 13).pack(anchor="w")
            cx = caixa_senha(c, width=300)
            cx.pack(fill="x", pady=(2, 8))
            cx.entrada.bind("<Return>", lambda e: self._trocar())
            caixas.append(cx.entrada)
        self.e1, self.e2 = caixas
        T.rotulo(c, "Precisa ter: " + "; ".join(regras_senha()) + ".", T.FRACO, 12, wraplength=340,
                 justify="left").pack(anchor="w")
        self.lb = T.rotulo(c, "", T.PROIB, 12, wraplength=340, justify="left")
        self.lb.pack(anchor="w", pady=(4, 0))
        b = ctk.CTkFrame(c, fg_color="transparent")
        b.pack(fill="x", pady=(10, 0))
        desistir = self._sair if provisoria else self.destroy
        T.botao(b, "Salvar senha" if provisoria else "Trocar", self._trocar, "primario", width=120
                ).pack(side="right")
        T.botao(b, "Sair da conta" if provisoria else "Cancelar", desistir, width=120
                ).pack(side="right", padx=(0, 8))
        self.protocol("WM_DELETE_WINDOW", desistir)
        centralizar(self, app)
        self.after(120, lambda: (self.lift(), self.e1.focus_set(), self.grab_set()))

    def _sair(self):
        self.destroy()
        self.app.sair_da_conta()

    def _trocar(self):
        from onsafe import nuvem
        if self.e1.get() != self.e2.get():
            self.lb.configure(text="As duas senhas estão diferentes.")
            return
        try:
            self.app.sessao.trocar_senha(self.e1.get())
        except nuvem.ErroNuvem as e:
            self.lb.configure(text=str(e))
            return
        except Exception as e:  # noqa: BLE001
            registrar_erro(e, "trocar senha")
            self.lb.configure(text="Não consegui falar com a nuvem. Confira a internet.")
            return
        messagebox.showinfo(NOME_APP, "Senha trocada.", parent=self)
        self.destroy()


def _area_do_monitor(app) -> tuple[int, int, int, int]:
    """Esquerda, topo, direita e baixo do monitor onde o programa está, sem a barra de tarefas."""
    u = ctypes.windll.user32
    u.MonitorFromWindow.restype = ctypes.c_void_p
    u.MonitorFromWindow.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    info = (wintypes.DWORD * 10)(40)  # MONITORINFO: tamanho, monitor (4), área livre (4), tipo
    if not u.GetMonitorInfoW(u.MonitorFromWindow(app.winfo_id(), 2), info):
        return 0, 0, app.winfo_screenwidth(), app.winfo_screenheight()
    return tuple(ctypes.c_int32(v).value for v in info[5:9])  # à esquerda da tela principal o número é negativo


def centralizar(janela, app, tamanho: tuple[int, int] | None = None):
    """Abre a janela no meio do programa, no mesmo monitor e sem passar da borda da tela. Toda janela chama isto no
    fim do __init__: sem isto o Windows escolhe o lugar. tamanho: só para janela de tamanho fixo (pontos da tela)."""
    janela.update_idletasks()
    w, h = tamanho or (janela.winfo_reqwidth(), janela.winfo_reqheight())
    esq, topo, dire, baixo = _area_do_monitor(app)
    lado = barra = 0
    if app.state() in ("normal", "zoomed"):
        lado, barra = app.winfo_rootx() - app.winfo_x(), app.winfo_rooty() - app.winfo_y()  # moldura do Windows
        x0, y0, lw, lh = app.winfo_rootx(), app.winfo_rooty(), app.winfo_width(), app.winfo_height()
    else:  # minimizado ou perto do relógio: o meio da tela
        x0, y0, lw, lh = esq, topo, dire - esq, baixo - topo
    x = x0 + (lw - w) // 2 - lado
    y = y0 + (lh - h - barra) // 2
    x = max(esq, min(x, dire - w - 2 * lado))
    y = max(topo, min(y, baixo - h - barra - lado))
    janela.geometry(f"+{x}+{y}")


class DialogoOnSafety(ctk.CTkToplevel):
    """Pede o e-mail e a senha da OnSafety dentro do próprio Performance SST. Confere entrando escondido na OnSafety
    (coletor.testar_login, da Chloe) e guarda no Gerenciador de Credenciais do Windows.
    ao_entrar: chamado depois que deu certo (ex.: começar a coleta de novo)."""

    def __init__(self, app, aviso: str = "", ao_entrar=None):
        super().__init__(app, fg_color=T.PAREDE)
        self.app, self.ao_entrar = app, ao_entrar
        self._testando = False
        self.title(f"{NOME_APP} · entrar na OnSafety")
        self.transient(app)
        self.resizable(False, False)
        self.after(250, app._icone_em(self))
        self.bind("<Escape>", lambda e: self._cancelar())
        self.protocol("WM_DELETE_WINDOW", self._cancelar)
        placa = T.Placa(self, "Entrar na OnSafety", T.OBRIG)
        placa.pack(fill="both", expand=True, padx=14, pady=14)
        c = ctk.CTkFrame(placa, fg_color="transparent")
        c.pack(fill="both", expand=True, padx=22, pady=16)
        T.rotulo(c, "Use o mesmo e-mail e a mesma senha com que você entra no site da OnSafety. O Performance SST entra "
                    "sozinho, sem abrir janela, e só lê: não grava nada na OnSafety.", T.FRACO, 12,
                 wraplength=330, justify="left").pack(anchor="w", pady=(0, 10))
        from onsafe import coletor
        salvo = coletor.ler_login()
        T.rotulo(c, "E-mail", T.TINTA, 13).pack(anchor="w")
        self.ent_email = T.campo(c, width=340, height=36, placeholder_text="exemplo@direcional.com.br",
                                 font=T.fonte(13.5))
        self.ent_email.pack(anchor="w", pady=(2, 10))
        if salvo:
            self.ent_email.insert(0, salvo[0])
        T.rotulo(c, "Senha", T.TINTA, 13).pack(anchor="w")
        self.ent_senha = T.campo(c, width=340, height=36, show="•", font=T.fonte(13.5))
        self.ent_senha.pack(anchor="w", pady=(2, 0))
        self.ent_senha.bind("<Return>", lambda e: self._entrar())
        self.ent_email.bind("<Return>", lambda e: self.ent_senha.focus_set())
        self.lb = T.rotulo(c, aviso, T.PROIB, 12, wraplength=330, justify="left")
        self.lb.pack(anchor="w", pady=(6, 0))
        T.rotulo(c, "A senha fica guardada só neste computador, no cofre do Windows.", T.FRACO, 11.5,
                 wraplength=330, justify="left").pack(anchor="w", pady=(2, 0))
        b = ctk.CTkFrame(c, fg_color="transparent")
        b.pack(fill="x", pady=(14, 0))
        self.bt_entrar = T.botao(b, "Entrar", self._entrar, "primario", width=120)
        self.bt_entrar.pack(side="right")
        self.bt_cancelar = T.botao(b, "Cancelar", self._cancelar, width=100)
        self.bt_cancelar.pack(side="right", padx=(0, 8))
        centralizar(self, app)
        foco = self.ent_senha if salvo else self.ent_email
        self.after(120, lambda: (self.lift(), foco.focus_set(), self.grab_set()))

    def _cancelar(self):
        if not self._testando:
            self.destroy()

    def _entrar(self):
        if self._testando:
            return
        from onsafe import coletor
        email, senha = self.ent_email.get().strip(), self.ent_senha.get()
        self._testando = True
        self.bt_entrar.configure(state="disabled", text="Entrando…")
        self.bt_cancelar.configure(state="disabled")
        self.lb.configure(text="Conferindo na OnSafety. Leva uns 20 segundos…", text_color=T.letra(T.OBRIG))
        res = {}

        def trabalho():
            try:
                coletor.testar_login(email, senha)
            except coletor.ErroOnSafety as e:
                res["erro"] = str(e)
            except Exception as e:  # noqa: BLE001
                registrar_erro(e, "entrar na OnSafety")
                res["erro"] = "Não consegui falar com a OnSafety. Confira a internet e tente de novo."

        t = threading.Thread(target=trabalho, daemon=True)
        t.start()

        def esperar():
            if t.is_alive():
                self.after(200, esperar)
                return
            if not self.winfo_exists():
                return
            self._testando = False
            if "erro" in res:
                self.bt_entrar.configure(state="normal", text="Entrar")
                self.bt_cancelar.configure(state="normal")
                self.lb.configure(text=res["erro"], text_color=T.letra(T.PROIB))
                self.ent_senha.focus_set()
                return
            self.destroy()
            if self.ao_entrar:
                self.app.after(50, self.ao_entrar)

        esperar()
