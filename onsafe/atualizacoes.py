"""
Página Atualizações: funciona igual à do Gestão DP, com o visual J da Kara.

- Ao abrir o programa instalado, procura versão nova sozinho (se a chave estiver ligada) e de novo a cada 4 horas.
- Achou: número amarelo no menu, a janela "Versão nova" uma vez por abertura (Atualizar agora / Depois)
  e o botão "Instalar agora" nesta página. Versão obrigatória instala na hora.
- Instalar: baixa com barra de progresso (continua de onde parou se a internet cair), confere a impressão
  digital, roda o instalador em silêncio e fecha; o instalador abre o programa de novo sozinho.
"""

from __future__ import annotations

import re
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from onsafe import VERSAO
from onsafe import atualizador as A
from onsafe import tema as T
from onsafe.app import NOME_APP, caixa_info
from onsafe.comum import recurso, registrar_erro, salvar_config
from onsafe.telas import Pagina, bloco_direita

INTERVALO_MS = 4 * 60 * 60 * 1000  # procura de novo a cada 4 horas com o programa aberto
def tags() -> dict:
    """Cores das etiquetas (fundo, letra, borda); lidas na hora porque mudam no modo escuro."""
    return {"NOVO": (T.OBRIG, "white", T.OBRIG), "MELHORIA": (T.CHAPA, T.TINTA, T.TINTA),
            "CORREÇÃO": (T.ATEN, T.ESCURO, T.ESCURO)}


def ler_changelog() -> str:
    for p in (recurso("CHANGELOG.md"), Path(__file__).resolve().parents[1] / "CHANGELOG.md"):
        try:
            return p.read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


def versoes_do_changelog(texto: str) -> list[dict]:
    """[{versao, data, notas}] das versões já publicadas no CHANGELOG (a mais nova primeiro)."""
    itens = re.findall(r"^## (\d+\.\d+\.\d+) — (\S+)\s*\n(.*?)(?=^## |\Z)", texto, flags=re.S | re.M)
    return [{"versao": v, "data": d, "notas": n.strip()} for v, d, n in itens]


def itens_das_notas(notas: str) -> list[tuple[str, str, str]]:
    """Transforma as notas (Markdown simples) em [(etiqueta, título, explicação)].
    A etiqueta sai do título da seção: "### Correções" = CORREÇÃO, "### Melhorias" = MELHORIA, o resto = NOVO."""
    tag, saida = "NOVO", []
    for linha in notas.splitlines():
        s = linha.strip()
        if s.startswith("#"):
            t = s.lstrip("# ").lower()
            tag = "CORREÇÃO" if "corre" in t else "MELHORIA" if "melhor" in t else "NOVO"
        elif s.startswith(("- ", "* ")):
            s = s[2:]
            m = re.match(r"\*\*(.+?)\*\*\s*(.*)", s)
            if m:
                titulo, resto = m.group(1).rstrip(":"), m.group(2).lstrip(":—- ").strip()
            else:
                titulo, _, resto = s.partition(": ")
            saida.append((tag, titulo.replace("**", ""), resto.replace("**", "")))
    return saida


def notas_novas(nov: A.Novidade) -> list[tuple[str, str]]:
    """[(versão, notas)] de tudo que saiu depois da versão instalada (quem pulou versões vê todas)."""
    itens = [(v["versao"], v.get("notas", "")) for v in nov.historico if A.comparar(v["versao"]) > A.comparar(VERSAO)]
    return itens or [(nov.versao, nov.notas)]


def etiqueta(mestre, tag: str, largura=96) -> ctk.CTkLabel:
    fundo, letra, borda = tags()[tag]
    return ctk.CTkLabel(mestre, text=tag, width=largura, height=24, corner_radius=4, fg_color=fundo,
                        text_color=letra, font=T.fonte(12, "bold"))


def lista_de_itens(mestre, notas: str, largura_texto=560) -> list:
    """Desenha os itens e devolve os textos, para a página ajustar a largura deles."""
    todos = []
    itens = itens_das_notas(notas)
    for n, (tag, titulo, texto) in enumerate(itens):
        ln = ctk.CTkFrame(mestre, fg_color="transparent")
        ln.pack(fill="x", pady=(8, 8))
        fundo, letra, borda = tags()[tag]
        caixa = ctk.CTkFrame(ln, fg_color=borda, corner_radius=5, width=98, height=26)
        caixa.pack(side="left", anchor="n", padx=(0, 16), pady=(2, 0))
        caixa.pack_propagate(False)
        ctk.CTkLabel(caixa, text=tag, fg_color=fundo, corner_radius=4, text_color=letra,
                     font=T.fonte(12, "bold")).pack(fill="both", expand=True, padx=1.5, pady=1.5)
        txt = ctk.CTkFrame(ln, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True)
        rotulos = [T.rotulo(txt, titulo, T.TINTA, 14, "semi", anchor="w", justify="left", wraplength=largura_texto)]
        if texto:
            rotulos.append(T.rotulo(txt, texto, T.FRACO, 12.5, anchor="w", justify="left", wraplength=largura_texto))
        for r in rotulos:
            r.pack(anchor="w")
        todos += rotulos
        if n < len(itens) - 1:
            ctk.CTkFrame(mestre, fg_color=T.LINHA, height=1).pack(fill="x")
    return todos


class JanelaNovaVersao(ctk.CTkToplevel):
    """Aparece ao abrir o programa quando há versão nova: o que muda + Atualizar agora / Depois."""

    def __init__(self, pagina: "PaginaAtualizacoes", nov: A.Novidade):
        app = pagina.app
        super().__init__(app, fg_color=T.PAREDE)
        self.pagina = pagina
        self.title(f"{NOME_APP} · versão nova")
        self.transient(app)
        self.resizable(False, False)
        self.after(250, app._icone_em(self))
        self.protocol("WM_DELETE_WINDOW", self.depois)
        self.bind("<Escape>", lambda e: self.depois())

        placa = T.Placa(self, "Versão nova disponível", T.SEG, "pronta para instalar")
        placa.pack(fill="both", expand=True, padx=14, pady=14)
        corpo = ctk.CTkFrame(placa, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=22, pady=16)
        topo = ctk.CTkFrame(corpo, fg_color="transparent")
        topo.pack(fill="x")
        selo_versao(topo, nov).pack(side="left", padx=(0, 18))
        txt = ctk.CTkFrame(topo, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True)
        T.rotulo(txt, f"Performance SST {nov.versao}", T.TINTA, 20, "semi").pack(anchor="w")
        T.rotulo(txt, f"Você está usando a {VERSAO}. O programa fecha, instala e abre de novo sozinho, em menos "
                      "de 1 minuto. Não pede administrador e não apaga nenhum dado.", T.FRACO, 12.5,
                 wraplength=380, justify="left").pack(anchor="w")
        ctk.CTkFrame(corpo, fg_color=T.TINTA, height=2).pack(fill="x", pady=(14, 6))
        rolagem = ctk.CTkScrollableFrame(corpo, fg_color="transparent", width=540, height=220)
        rolagem.pack(fill="both", expand=True)
        for versao, notas in notas_novas(nov):
            T.rotulo(rolagem, f"O QUE MUDA NA {versao}", T.TINTA, 11.5, "bold").pack(anchor="w", pady=(6, 0))
            lista_de_itens(rolagem, notas, 400)
        b = ctk.CTkFrame(corpo, fg_color="transparent")
        b.pack(fill="x", pady=(14, 0))
        T.botao(b, "Atualizar agora", self.atualizar, "primario", width=150, height=40).pack(side="right")
        T.botao(b, "Depois", self.depois, width=100, height=40).pack(side="right", padx=(0, 8))
        T.rotulo(b, "Também em Atualizações, no menu.", T.FRACO, 11.5).pack(side="left")
        from onsafe.telas import centralizar
        centralizar(self, app)
        self.after(150, self._focar)

    def _focar(self):
        self.lift()
        self.focus_force()
        try:
            self.grab_set()
        except Exception:  # noqa: BLE001
            pass

    def atualizar(self):
        self.destroy()
        self.pagina.app.mostrar("atualizacoes")  # para ver a barra de progresso do download
        self.pagina.baixar_e_instalar(confirmar=False)

    def depois(self):
        self.pagina.app.status("Atualização adiada. Quando quiser, clique em Atualizações no menu.", T.FRACO)
        self.destroy()


def selo_versao(mestre, nov: A.Novidade | None, versao: str | None = None, data: str = "") -> ctk.CTkFrame:
    v = nov.versao if nov else versao
    d = (nov.data if nov else data) or ""
    caixa = ctk.CTkFrame(mestre, fg_color=T.SEG, corner_radius=6, width=104, height=72, border_width=3,
                         border_color=T.CONTORNO_VERSAO)
    caixa.pack_propagate(False)
    T.rotulo(caixa, v, "white", 26, "bold", height=32).pack(pady=(9, 0))
    T.rotulo(caixa, d, "white", 11.5, "semi", height=14).pack()
    return caixa


class PaginaAtualizacoes(Pagina):
    titulo = "Atualizações"

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        self.cfg = app.cfg
        self.novidade: A.Novidade | None = None
        self.erro = False
        self.quando: datetime | None = None
        self._ocupado = False
        self._janela_mostrada = False
        self._baixando = False
        self.botoes, self._topo_feito = None, None
        self._textos: list[tuple] = []  # (texto, largura máxima, o que fica ao lado dele)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        esq = ctk.CTkFrame(self, fg_color="transparent")
        esq.grid(row=0, column=0, sticky="nsew")
        self.principal = ctk.CTkFrame(esq, fg_color="transparent")
        self.principal.pack(fill="both", expand=True)
        self.anteriores = T.Placa(esq, "Versões anteriores", T.OBRIG)
        self.anteriores.pack(fill="x", pady=(12, 0))
        self.lista_ant = ctk.CTkFrame(self.anteriores, fg_color="transparent")
        self.lista_ant.pack(fill="x", padx=22, pady=(8, 12))

        self.lado = lado = ctk.CTkFrame(self, fg_color="transparent", width=450)
        lado.grid(row=0, column=1, sticky="nsew", padx=(12, 0))
        lado.grid_propagate(False)
        lado.pack_propagate(False)
        como = T.Placa(lado, "Como o programa se atualiza", T.OBRIG)
        como.pack(fill="x")
        c = ctk.CTkFrame(como, fg_color="transparent")
        c.pack(fill="x", padx=20, pady=(8, 10))
        passos = (("Procura sozinho ao abrir", "Toda vez que você abre o Performance SST, ele confere se saiu versão nova, "
                                               "e de novo a cada 4 horas."),
                  ("Avisa no menu", "Aparece um número amarelo em Atualizações. Nada é instalado sem você mandar."),
                  ("Você escolhe a hora", "Clique em Instalar agora quando for melhor. Não precisa de administrador."))
        for n, (t, d) in enumerate(passos, start=1):
            ln = ctk.CTkFrame(c, fg_color="transparent")
            ln.pack(fill="x", pady=8)
            S = T.ESCALA
            cv = tk.Canvas(ln, width=30 * S, height=30 * S, bg=T.CHAPA, highlightthickness=0)
            cv.create_oval(2 * S, 2 * S, 28 * S, 28 * S, outline=T.TINTA, width=1.6 * S)
            cv.create_text(15 * S, 15.5 * S, text=str(n), fill=T.TINTA, font=T.fonte_tk(12, "semi"))
            cv.pack(side="left", anchor="n", padx=(0, 14))
            txt = ctk.CTkFrame(ln, fg_color="transparent")
            txt.pack(side="left", fill="x", expand=True)
            T.rotulo(txt, t, T.TINTA, 14, "semi", anchor="w").pack(anchor="w")
            T.rotulo(txt, d, T.FRACO, 12.5, anchor="w", justify="left", wraplength=340).pack(anchor="w")
            if n < 3:
                ctk.CTkFrame(c, fg_color=T.LINHA, height=1).pack(fill="x")

        pref = T.Placa(lado, "Preferências", T.OBRIG)
        pref.pack(fill="x", pady=(12, 0))
        p = ctk.CTkFrame(pref, fg_color="transparent")
        p.pack(fill="x", padx=20, pady=(6, 10))
        self.sw_auto = self._chave(p, "Procurar versão nova ao abrir", "recomendado deixar ligado", "verificar_auto")
        ctk.CTkFrame(p, fg_color=T.LINHA, height=1).pack(fill="x")
        self.sw_novidades = self._chave(p, "Mostrar o que mudou depois de instalar", "abre esta tela uma vez",
                                        "mostrar_novidades")
        caixa_info(lado, "O instalador também fica no Portal do DP, em Ferramentas › Programas, para instalar "
                         "em outro computador.", 360).pack(fill="x", pady=(12, 0))
        self._montar_principal()
        self.bind("<Configure>", lambda e: self._caber(e.width), add="+")
        self.principal.bind("<Configure>", lambda e: (self._caber_topo(), self._caber_textos()), add="+")

    def _caber(self, largura):
        """Pouco espaço (janela pequena com a IA do SESMT aberta): sai a coluna de explicação, fica a versão nova."""
        cabe = largura >= 800 * T.ESCALA
        if cabe != bool(self.lado.grid_info()):
            self.lado.grid() if cabe else self.lado.grid_remove()

    def _largura(self, maximo: int, fora: int) -> int:
        """Quanto o texto pode ocupar: a largura da coluna menos o que fica ao lado dele (etiqueta, datas, margens).
        Mede a coluna, e não o quadro do texto: esse muda junto com o texto e a conta não pararia."""
        larg = int(self.principal.winfo_width() / T.ESCALA)
        return maximo if larg < 2 else min(maximo, max(150, larg - fora))

    def _itens(self, mestre, notas: str):
        self._textos = [x for x in self._textos if x[0].winfo_exists()]
        self._textos += [(r, 560, 185) for r in lista_de_itens(mestre, notas, self._largura(560, 185))]

    def _caber_textos(self):
        for r, maximo, fora in self._textos:
            larg = self._largura(maximo, fora)
            if r.winfo_exists() and r.cget("wraplength") != larg:
                r.configure(wraplength=larg)

    def _caber_topo(self):
        """O "Instalar agora" nunca some: sem espaço ao lado do texto, os botões descem para a linha de baixo."""
        b = self.botoes
        if b is None or not b.winfo_exists() or self.principal.winfo_width() < 2:
            return
        largura = int(self.principal.winfo_width() / T.ESCALA)
        if self._topo_feito == (b, largura):  # só a largura importa; refazer à toa chamaria este aviso sem parar
            return
        self._topo_feito = (b, largura)
        if largura >= 750:
            b.grid(row=0, column=2, columnspan=1, sticky="e", pady=0)
        else:
            b.grid(row=1, column=0, columnspan=3, sticky="w", pady=(12, 0))
        sobra = 330 if largura >= 750 else max(150, largura - 190)
        self.lb_texto.configure(wraplength=sobra)
        self.lb_titulo_nova.configure(wraplength=0 if largura >= 750 else sobra)

    def _chave(self, mestre, titulo, sub, chave):
        ln = ctk.CTkFrame(mestre, fg_color="transparent")
        ln.pack(fill="x", pady=8)
        txt = ctk.CTkFrame(ln, fg_color="transparent")
        txt.pack(side="left")
        T.rotulo(txt, titulo, T.TINTA, 13.5, anchor="w").pack(anchor="w")
        T.rotulo(txt, sub, T.FRACO, 11.5, anchor="w").pack(anchor="w")
        sw = ctk.CTkSwitch(ln, text="", width=46, switch_width=42, switch_height=22, progress_color=T.SEG,
                           fg_color=T.NA, command=lambda: self._salvar_chave(chave, sw))
        if self.cfg.get(chave, True):
            sw.select()
        sw.pack(side="right")
        return sw

    def _salvar_chave(self, chave, sw):
        self.cfg[chave] = bool(sw.get())
        salvar_config(self.cfg)

    # ── placa de título e legenda ──
    def cabecalho(self, frame):
        self.bt_procurar = T.botao(frame, "Procurar agora", self.verificar, width=140)
        self.bt_procurar.pack(side="right", padx=(18, 0))
        if self._ocupado:
            self.bt_procurar.configure(state="disabled")
        if self.quando:
            dia = "hoje" if self.quando.date() == datetime.now().date() else f"em {self.quando:%d/%m}"
            sub = f"procurou versão nova {dia} às {self.quando:%H:%M}"
        else:
            sub = "ainda não procurou versão nova" + ("" if getattr(sys, "frozen", False) else " (rodando pelo código)")
        bloco_direita(frame, f"Versão instalada {VERSAO}", sub, icone="atualizacoes")

    def legenda(self, frame):
        for tag, t in (("NOVO", "coisa nova"), ("MELHORIA", "ficou melhor"), ("CORREÇÃO", "erro corrigido")):
            fundo, letra, borda = tags()[tag]
            caixa = ctk.CTkFrame(frame, fg_color=borda, corner_radius=5, width=86, height=24)
            caixa.pack(side="left", padx=(0, 8))
            caixa.pack_propagate(False)
            ctk.CTkLabel(caixa, text=tag, fg_color=fundo, corner_radius=4, text_color=letra,
                         font=T.fonte(11.5, "bold")).pack(fill="both", expand=True, padx=1.5, pady=1.5)
            T.rotulo(frame, t, T.TINTA, 12.5).pack(side="left", padx=(0, 24))

    def atualizar(self):
        self._montar_principal()

    # ── miolo ──
    def _montar_principal(self):
        for w in self.principal.winfo_children():
            w.destroy()
        nov = self.novidade
        if nov is not None and nov.mais_nova:
            placa = T.Placa(self.principal, "Versão nova disponível", T.SEG, "pronta para instalar")
        elif self.erro:
            placa = T.Placa(self.principal, "Não deu para procurar agora", T.PERIGO)
        else:
            placa = T.Placa(self.principal, "Versão instalada", T.SEG)
        placa.pack(fill="both", expand=True)
        corpo = ctk.CTkFrame(placa, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=22, pady=16)
        topo = ctk.CTkFrame(corpo, fg_color="transparent")
        topo.pack(fill="x")
        topo.grid_columnconfigure(1, weight=1)
        self.botoes = None
        historico = versoes_do_changelog(ler_changelog())
        if nov is not None and nov.mais_nova:
            selo_versao(topo, nov).grid(row=0, column=0, padx=(0, 22))
            titulo = "Tem uma versão nova do Performance SST"
            texto = ("O programa fecha, instala e abre de novo sozinho, em menos de 1 minuto.\nAs notas, as "
                     "marcações à mão e as configurações ficam guardadas.")
        else:
            data = next((h["data"] for h in historico if h["versao"] == VERSAO), "")
            selo_versao(topo, None, VERSAO, data).grid(row=0, column=0, padx=(0, 22))
            if self.erro:
                titulo = "Sem conexão com a página de versões"
                texto = "Pode ser a internet ou a rede da empresa bloqueando. Tente de novo em Procurar agora."
            elif self._ocupado and not self._baixando:
                titulo, texto = "Procurando versão nova…", "Leva só alguns segundos."
            elif self.quando is None:
                titulo = "Você está com o Performance SST " + VERSAO
                texto = "Clique em Procurar agora para conferir se saiu versão nova."
            elif nov is None:
                titulo = "Nenhuma versão publicada ainda"
                texto = "Assim que sair a primeira versão, ela aparece aqui."
            else:
                titulo = "Você está usando a versão mais recente"
                texto = "Quando sair uma versão nova, o número amarelo aparece no menu."
        txt = ctk.CTkFrame(topo, fg_color="transparent")
        txt.grid(row=0, column=1, sticky="ew")
        self.lb_titulo_nova = T.rotulo(txt, titulo, T.TINTA, 20, "semi", anchor="w", justify="left")
        self.lb_titulo_nova.pack(anchor="w")
        tem_botoes = nov is not None and nov.mais_nova
        self.lb_texto = T.rotulo(txt, texto.replace("\n", " ") if tem_botoes else texto, T.TINTA, 12.5, anchor="w",
                                 justify="left", wraplength=330 if tem_botoes else 520)
        self.lb_texto.pack(anchor="w", pady=(2, 0))
        if nov is not None and nov.mais_nova:
            self.botoes = b = ctk.CTkFrame(topo, fg_color="transparent")
            b.grid(row=0, column=2, sticky="e")
            self.bt_depois = T.botao(b, "Depois", lambda: self.app.mostrar("semana"), width=86, height=42)
            self.bt_depois.pack(side="left", padx=(0, 8))
            self.bt_instalar = T.botao(b, "Instalar agora", self.baixar_e_instalar, "primario", width=134, height=42)
            self.bt_instalar.pack(side="left")
            if self._ocupado:
                self.bt_instalar.configure(state="disabled")
                self.bt_depois.configure(state="disabled")
            self._caber_topo()
        self.barra = ctk.CTkProgressBar(corpo, height=10, progress_color=T.OBRIG, fg_color=T.LINHA)
        self.barra.set(0)
        if self._baixando:
            self.barra.pack(fill="x", pady=(14, 0))
        ctk.CTkFrame(corpo, fg_color=T.TINTA, height=2).pack(fill="x", pady=(16, 4))
        rolagem = ctk.CTkScrollableFrame(corpo, fg_color="transparent")
        rolagem.pack(fill="both", expand=True)
        if nov is not None and nov.mais_nova:
            for versao, notas in notas_novas(nov):
                T.rotulo(rolagem, f"O QUE MUDA NA {versao}", T.TINTA, 11.5, "bold").pack(anchor="w", pady=(8, 0))
                self._itens(rolagem, notas)
        else:
            atual = next((h for h in historico if h["versao"] == VERSAO), None)
            notas = atual["notas"] if atual else self._proxima()
            T.rotulo(rolagem, f"O QUE TEM NA {VERSAO}", T.TINTA, 11.5, "bold").pack(anchor="w", pady=(8, 0))
            if notas:
                self._itens(rolagem, notas)
            else:
                T.rotulo(rolagem, "Sem notas desta versão.", T.FRACO, 12.5).pack(anchor="w", pady=6)
        # versões anteriores
        for w in self.lista_ant.winfo_children():
            w.destroy()
        antigas = [h for h in historico if A.comparar(h["versao"]) <= A.comparar(VERSAO)][:4]
        if not antigas:
            T.rotulo(self.lista_ant, f"Esta é a primeira versão do Performance SST ({VERSAO}).", T.FRACO, 12.5
                     ).pack(anchor="w")
        for h in antigas:
            ln = ctk.CTkFrame(self.lista_ant, fg_color="transparent")
            ln.pack(fill="x", pady=3)
            T.rotulo(ln, h["versao"], T.TINTA, 14, "semi", width=80, anchor="w").pack(side="left", anchor="n")
            T.rotulo(ln, h["data"], T.TINTA, 12.5, width=100, anchor="w").pack(side="left", anchor="n")
            resumo = "; ".join(t for _, t, _ in itens_das_notas(h["notas"]))[:160]
            pre = "instalada · " if h["versao"] == VERSAO else ""
            r = T.rotulo(ln, pre + resumo, T.TINTA, 12.5, anchor="w", justify="left", wraplength=self._largura(520, 230))
            r.pack(side="left", fill="x", expand=True)
            self._textos.append((r, 520, 230))

    def _proxima(self) -> str:
        """Rodando pelo código (antes de publicar): mostra o que está em "Próxima versão"."""
        if getattr(sys, "frozen", False):
            return ""
        m = re.search(r"^## Próxima versão\s*\n(.*?)(?=^## |\Z)", ler_changelog(), flags=re.S | re.M)
        return m.group(1).strip() if m else ""

    def _esta_aberta(self) -> bool:
        return self.app.atual is self

    def _redesenhar(self):
        if self._esta_aberta():
            self.app.mostrar("atualizacoes")

    # ── verificação (em segundo plano, a tela não trava) ──
    def iniciar_automatico(self):
        if self.cfg.get("verificar_auto", True) and getattr(sys, "frozen", False):
            self.verificar(silencioso=True)
        self.agendar()

    def agendar(self):
        """Próxima procura automática daqui a 4 horas (guarda o número para cancelar ao trocar o tema)."""
        self._timer = self.after(INTERVALO_MS, self.iniciar_automatico)

    def cancelar_agenda(self):
        if getattr(self, "_timer", None):
            self.after_cancel(self._timer)
            self._timer = None

    def verificar(self, silencioso=False):
        if self._ocupado:
            return
        self._ocupado = True
        self.erro = False
        self._redesenhar()
        resultado = {}

        def trabalho():
            try:
                resultado["nov"] = A.verificar()
            except Exception as e:  # noqa: BLE001 — sem internet, proxy, GitHub fora…
                resultado["erro"] = e

        t = threading.Thread(target=trabalho, daemon=True)
        t.start()
        self._esperar(t, lambda: self._verificado(resultado, silencioso))

    def mostrar_pendente(self):
        """A janela do programa voltou a aparecer: mostra a versão nova achada enquanto estava escondido."""
        nov = self.novidade
        if nov is not None and nov.mais_nova and not self._janela_mostrada:
            self._janela_mostrada = True
            JanelaNovaVersao(self, nov)

    def _esperar(self, thread, depois):
        if thread.is_alive():
            self.after(150, self._esperar, thread, depois)
        else:
            depois()

    def _verificado(self, resultado, silencioso):
        self._ocupado = False
        self.quando = datetime.now()
        if "erro" in resultado:
            registrar_erro(resultado["erro"], "procurar atualização")
            self.erro = True
            self._redesenhar()
            if not silencioso:
                self.app.status("Não deu para procurar versão nova (sem internet ou bloqueado pela rede).", T.PROIB)
            return
        self.novidade = nov = resultado["nov"]
        if nov is not None and nov.mais_nova:
            self.app.aviso_atualizacao(nov.versao)
            if nov.obrigatoria and silencioso:
                messagebox.showinfo(NOME_APP, f"Tem uma atualização obrigatória (versão {nov.versao}).\n"
                                    "Ela vai ser instalada agora e o programa abre de novo sozinho.", parent=self.app)
                self.app.mostrar("atualizacoes")
                self.baixar_e_instalar(confirmar=False)
                return
            self._redesenhar()
            if silencioso and not self._janela_mostrada and not self.app.escondido():
                self._janela_mostrada = True  # uma vez por abertura: "Depois" não volta a incomodar
                JanelaNovaVersao(self, nov)
            if not silencioso:
                self.app.status(f"Versão nova {nov.versao} disponível.", T.SEG)
        else:
            self.app.aviso_atualizacao(None)
            self._redesenhar()
            if not silencioso:
                self.app.status("Nenhuma versão publicada ainda." if nov is None else
                                "Você está usando a versão mais recente.", T.SEG)

    # ── download e instalação ──
    def baixar_e_instalar(self, confirmar=True):
        nov = self.novidade
        if not nov or self._ocupado:
            return
        if confirmar and not messagebox.askyesno(
                NOME_APP, f"Instalar a versão {nov.versao} agora?\n\nO programa vai fechar, atualizar e abrir de novo "
                          "sozinho em alguns segundos. Seus dados não são apagados.", parent=self.app):
            return
        self._ocupado = True
        self._baixando = True
        self._redesenhar()
        self.app.status(f"Baixando a versão {nov.versao}…", T.OBRIG)
        estado = {"p": 0.0}

        def trabalho():
            try:
                # instala SEMPRE a última versão de uma vez (se saiu outra depois da verificação, pega essa)
                ultima = A.mais_recente(nov)
                estado["nov"] = ultima
                estado["arquivo"] = A.baixar(ultima, lambda p: estado.__setitem__("p", p))
            except Exception as e:  # noqa: BLE001
                estado["erro"] = e

        t = threading.Thread(target=trabalho, daemon=True)
        t.start()
        mostrada = {"versao": nov.versao}

        def acompanhar():
            ultima = estado.get("nov")
            if ultima is not None and ultima.versao != mostrada["versao"]:  # achou uma ainda mais nova
                mostrada["versao"] = ultima.versao
                self.novidade = ultima
                self.app.status(f"Baixando a versão {ultima.versao} (a mais nova)…", T.OBRIG)
            if self.barra.winfo_exists():
                self.barra.set(estado["p"])
                if self.lb_texto.winfo_exists():
                    self.lb_texto.configure(text=f"Baixando… {estado['p']:.0%}")
            if t.is_alive():
                self.after(150, acompanhar)
            else:
                self._baixado(estado)

        acompanhar()

    def _baixado(self, estado):
        self._ocupado = False
        self._baixando = False
        if "erro" in estado:
            registrar_erro(estado["erro"], "baixar atualização")
            self._redesenhar()
            self.app.status("O download não terminou.", T.PROIB)
            messagebox.showwarning(NOME_APP, f"Não consegui baixar a versão nova.\n\n{estado['erro']}", parent=self.app)
            return
        self.app.status("Instalando… o programa abre de novo sozinho.", T.SEG)
        self.update_idletasks()
        A.iniciar_instalador(estado["arquivo"])
        self.app.after(300, self.app.fechar)
