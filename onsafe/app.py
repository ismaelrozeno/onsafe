"""
Janela principal do Performance SST: barra lateral (placa verde com o nome + menu), placa de título em cima,
a página no meio e a legenda embaixo. Visual "J · Sinalização de segurança" da Kara.

Cada página (telas.py e atualizacoes.py) monta o próprio miolo e diz o que vai no lado direito da placa de
título (`cabecalho`) e na legenda (`legenda`). Os dados vêm do banco deste computador (banco.py) e a coleta
da OnSafety (coleta.py, da Chloe) roda numa thread para a tela não travar.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
import tkinter as tk
from datetime import date, datetime
from tkinter import messagebox

import customtkinter as ctk

from onsafe import VERSAO
from onsafe import tema as T
from onsafe.comum import carregar_config, recurso, registrar_erro, salvar_config

NOME_APP = "Performance SST"


def desenhar_icone(cv: tk.Canvas, nome: str, cor: str):
    """Ícones de traço do menu (18 x 18), no lugar de emoji."""
    S = T.ESCALA
    w = 1.6 * S
    p = lambda *xs: [v * S for v in xs]
    if nome in ("semana", "mes"):
        cv.create_rectangle(*p(2, 4, 16, 16), outline=cor, width=w)
        cv.create_line(*p(2, 7.5, 16, 7.5), fill=cor, width=w)
        cv.create_line(*p(6, 2, 6, 5), fill=cor, width=w)
        cv.create_line(*p(12, 2, 12, 5), fill=cor, width=w)
        if nome == "mes":
            for x in (5.5, 9, 12.5):
                cv.create_rectangle(*p(x - .6, 10.5, x + .6, 11.7), fill=cor, outline=cor)
    elif nome == "ano":
        cv.create_polygon(*p(4, 2, 11.5, 2, 15, 5.5, 15, 16, 4, 16), outline=cor, fill="", width=w)
        cv.create_line(*p(6.5, 9, 12.5, 9), fill=cor, width=w)
        cv.create_line(*p(6.5, 12, 12.5, 12), fill=cor, width=w)
    elif nome == "ranking":
        for x, h in ((4, 7), (9, 11), (14, 4)):
            cv.create_rectangle(*p(x - 1.8, 16 - h, x + 1.8, 16), outline=cor, width=w)
        cv.create_line(*p(1.5, 16.5, 16.5, 16.5), fill=cor, width=w)
    elif nome == "agenda":  # prancheta com um visto
        cv.create_rectangle(*p(3, 3.5, 15, 16.5), outline=cor, width=w)
        cv.create_line(*p(6.5, 3, 11.5, 3), fill=cor, width=2.4 * w)
        cv.create_line(*p(6, 10.5, 8.2, 12.8, 12.2, 8), fill=cor, width=w)
    elif nome == "usuarios":
        cv.create_oval(*p(4, 3, 10, 9), outline=cor, width=w)
        cv.create_arc(*p(1.5, 11, 12.5, 22), start=0, extent=180, style="arc", outline=cor, width=w)
        cv.create_arc(*p(9, 3, 15, 9), start=-100, extent=200, style="arc", outline=cor, width=w)
        cv.create_arc(*p(6, 11, 17, 22), start=0, extent=65, style="arc", outline=cor, width=w)
    elif nome == "robo":
        cv.create_rectangle(*p(2.5, 6, 15.5, 15.5), outline=cor, width=w)
        cv.create_line(*p(9, 2, 9, 6), fill=cor, width=w)
        for x in (6.5, 11.5):
            cv.create_oval(*p(x - 1.1, 9.4, x + 1.1, 11.6), fill=cor, outline=cor)
    elif nome == "atualizacoes":
        cv.create_arc(*p(3, 3, 15, 15), start=20, extent=150, style="arc", outline=cor, width=w)
        cv.create_arc(*p(3, 3, 15, 15), start=200, extent=150, style="arc", outline=cor, width=w)
        cv.create_line(*p(14.5, 2.5, 14.8, 7, 10.5, 6.5), fill=cor, width=w)
        cv.create_line(*p(3.5, 15.5, 3.2, 11, 7.5, 11.5), fill=cor, width=w)
    elif nome == "configuracoes":
        cv.create_oval(*p(6, 6, 12, 12), outline=cor, width=w)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (.7, .7), (-.7, -.7), (.7, -.7), (-.7, .7)):
            cv.create_line(*p(9 + dx * 5, 9 + dy * 5, 9 + dx * 7.5, 9 + dy * 7.5), fill=cor, width=w)
    elif nome == "calendario":  # o ícone grande do círculo azul (22 x 22)
        cv.create_rectangle(*p(3, 5, 19, 19), outline=cor, width=2 * S)
        cv.create_line(*p(3, 9.5, 19, 9.5), fill=cor, width=2 * S)
        cv.create_line(*p(7.5, 2.5, 7.5, 6.5), fill=cor, width=2 * S)
        cv.create_line(*p(14.5, 2.5, 14.5, 6.5), fill=cor, width=2 * S)
    elif nome == "info":
        cv.create_text(*p(9, 9.5), text="i", fill=cor, font=T.fonte_tk(13, "bold"))


def circulo_icone(mestre, nome="calendario", tamanho=46, cor=None, fundo=None) -> tk.Canvas:
    S = T.ESCALA
    cor, fundo = cor or T.OBRIG, fundo or T.CHAPA
    cv = tk.Canvas(mestre, width=tamanho * S, height=tamanho * S, bg=fundo, highlightthickness=0, bd=0)
    cv.create_oval(0, 0, tamanho * S - 1, tamanho * S - 1, fill=cor, outline=cor)
    sub = tk.Canvas(cv, width=22 * S, height=22 * S, bg=cor, highlightthickness=0, bd=0)
    if nome == "info":
        sub.configure(width=18 * S, height=18 * S)
    desenhar_icone(sub, nome, "white")
    cv.create_window(tamanho * S / 2, tamanho * S / 2, window=sub)
    return cv


def caixa_info(mestre, texto: str, largura: int = 220) -> ctk.CTkFrame:
    """A plaquinha "i" azul com um texto curto (dica da tela)."""
    p = T.Placa(mestre)
    linha = ctk.CTkFrame(p, fg_color="transparent")
    linha.pack(fill="x", padx=18, pady=14)
    c = tk.Canvas(linha, width=26 * T.ESCALA, height=26 * T.ESCALA, bg=T.CHAPA, highlightthickness=0)
    c.create_oval(1, 1, 25 * T.ESCALA, 25 * T.ESCALA, fill=T.OBRIG, outline=T.OBRIG)
    c.create_text(13 * T.ESCALA, 13.5 * T.ESCALA, text="i", fill="white", font=T.fonte_tk(14, "bold"))
    c.pack(side="left", anchor="n", padx=(0, 12))
    T.rotulo(linha, texto, T.TINTA, 12.5, justify="left", wraplength=largura, anchor="w").pack(side="left", fill="x")
    return p


class ItemMenu(ctk.CTkFrame):
    def __init__(self, mestre, chave, texto, ao_clicar):
        super().__init__(mestre, fg_color="transparent", corner_radius=7, height=40, cursor="hand2")
        self.chave = chave
        self.pack_propagate(False)
        S = T.ESCALA
        self.cv = tk.Canvas(self, width=18 * S, height=18 * S, highlightthickness=0, bd=0, bg=T.CHAPA)
        self.cv.pack(side="left", padx=(10, 9))
        self.lb = T.rotulo(self, texto, T.TINTA, 13.5, "semi", anchor="w")
        self.lb.pack(side="left", fill="x", expand=True, padx=(0, 4))  # 4: não cobrir o contorno
        self.selo = ctk.CTkLabel(self, text="", width=22, height=22, corner_radius=11, fg_color=T.ATEN,
                                 text_color=T.ESCURO, font=T.fonte(11.5, "bold"))
        for w in (self, self.cv, self.lb, self.selo):
            w.bind("<Button-1>", lambda e: ao_clicar(chave))
        self.marcar(False)

    def marcar(self, ligado: bool):
        fundo = T.OBRIG if ligado else T.CHAPA
        texto = "white" if ligado else T.TINTA
        self.configure(fg_color=fundo if ligado else "transparent")
        self.lb.configure(text_color=texto, fg_color=fundo)
        self.cv.configure(bg=fundo)
        self.cv.delete("all")
        desenhar_icone(self.cv, self.chave, texto)

    def contornar(self, ligado: bool):
        """Contorno azul: o painel deste item está aberto (o azul cheio é da tela que está à vista)."""
        self.configure(border_width=2 if ligado else 0, border_color=T.letra(T.OBRIG))

    def numero(self, n: str | None):
        if n:
            self.selo.configure(text=n)
            self.selo.pack(side="right", padx=(0, 10))
        else:
            self.selo.pack_forget()


class App(ctk.CTk):
    def __init__(self, minimizado: bool = False):
        T.aplicar(T.MODO)  # claro ou escuro, como ficou salvo
        super().__init__(fg_color=T.PAREDE)
        if minimizado:  # abriu junto com o Windows: fica só perto do relógio
            self.withdraw()
        from customtkinter.windows.widgets.scaling import ScalingTracker
        T.ESCALA = ScalingTracker.get_widget_scaling(self)  # 1.25 com o Windows em 125 %
        self.cfg = carregar_config()
        self.title(NOME_APP)
        self.protocol("WM_DELETE_WINDOW", self.clicou_fechar)
        self._icone()
        larg, alt = self.winfo_screenwidth() / T.ESCALA, self.winfo_screenheight() / T.ESCALA
        w, h = min(1516, int(larg - 40)), min(860, int(alt - 80))
        self.geometry(f"{w}x{h}+{int((larg - w) / 2)}+{max(0, int((alt - h) / 2) - 20)}")
        self.minsize(1180, 640)
        self._maximizar = larg < 1400 or alt < 820
        if self._maximizar and not minimizado:
            self._maximizar = False
            self.after(50, lambda: self.state("zoomed"))

        self.semana = date.today()
        self.sessao = None      # conta do Performance SST (obrigatória): a tela de conta preenche ao entrar
        self.entrou = False     # já passou pela tela de conta
        self.sem_internet = False  # entrou com a conta guardada, mas sem internet
        self._cache: dict = {}
        self._coleta: dict | None = None
        self._coleta_auto = False
        self.avisos_leitura: list[str] = []       # o que a última leitura não conseguiu ler (Agenda por TST)
        self._tela_aviso: str | None = None       # tela que abre ao clicar no último aviso
        self._pede_login_onsafety: str | None = None  # a OnSafety pediu login com a janela escondida
        self._texto_ultima = ""
        self._ultimo_ciclo = 0.0
        self._ciclo_ligado = False
        self._sincronizando = False
        self.tela_conta = None
        self._dialogo_senha = None
        self.robo = None            # a conversa com a IA do SESMT (robo.Conversa): vive fora da tela
        self.painel_robo = None     # o painel aberto (robo_tela.PainelRobo)
        self._cresceu = 0           # quanto a janela cresceu para caber o painel
        from onsafe.comum import criar_evento_mostrar
        self._evento = criar_evento_mostrar()
        self.bandeja = self._ligar_bandeja()
        self._registrar_inicio()

        primeira = "semana"
        if getattr(sys, "frozen", False) and self.cfg.get("versao_vista") != VERSAO:
            # acabou de instalar uma versão nova: mostra o que mudou (se a pessoa não desligou isso)
            if self.cfg.get("versao_vista") and self.cfg.get("mostrar_novidades", True):
                primeira = "atualizacoes"
            self.cfg["versao_vista"] = VERSAO
            salvar_config(self.cfg)
        self._construir(primeira)
        self.bind("<Configure>", lambda e: self._lugar_painel() if e.widget is self else None, add="+")
        self.after(800, self.paginas["atualizacoes"].iniciar_automatico)
        self.after(300, self._atender_pedidos)
        self.abrir_conta()

    def _construir(self, primeira: str):
        """Monta o menu, as placas e as telas com as cores do modo atual (claro ou escuro)."""
        self._montar()
        from onsafe.agenda_tela import PaginaAgenda
        from onsafe.atualizacoes import PaginaAtualizacoes
        from onsafe.telas import (PaginaAno, PaginaConfiguracoes, PaginaMes, PaginaRanking,
                                  PaginaSegundoPlano, PaginaSemana)
        from onsafe.usuarios import PaginaUsuarios
        self.paginas = {
            "semana": PaginaSemana(self.miolo, self), "mes": PaginaMes(self.miolo, self),
            "ano": PaginaAno(self.miolo, self), "ranking": PaginaRanking(self.miolo, self),
            "agenda": PaginaAgenda(self.miolo, self),
            "atualizacoes": PaginaAtualizacoes(self.miolo, self),
            "configuracoes": PaginaConfiguracoes(self.miolo, self),
            "segundo_plano": PaginaSegundoPlano(self.miolo, self),
            "usuarios": PaginaUsuarios(self.miolo, self),
        }
        self.atual = None
        self._menu_usuarios()
        self.mostrar(primeira)
        if self.painel_robo is not None:  # trocou claro/escuro com o painel aberto
            self._por_painel()

    def trocar_tema(self, modo: str):
        """Aparência (pé do menu): troca claro/escuro na hora, sem fechar o programa."""
        if modo == T.MODO:
            return
        velha = self.paginas["atualizacoes"]
        if self._coleta or velha._ocupado or velha._baixando:
            messagebox.showinfo(NOME_APP, "Espere terminar a leitura ou a atualização para trocar a aparência.",
                                parent=self)
            return
        aberta = next((k for k, p in self.paginas.items() if p is self.atual), "semana")
        self.cfg["tema"] = modo
        salvar_config(self.cfg)
        # tira o foco de qualquer campo: a troca refaz as telas e o CustomTkinter tentaria voltar o foco
        # para um campo que já não existe
        self.focus_set()
        T.aplicar(modo)
        guardar = {k: getattr(velha, k) for k in ("novidade", "erro", "quando", "_janela_mostrada")}
        velha.cancelar_agenda()
        for w in self.winfo_children():
            w.destroy()
        self.configure(fg_color=T.PAREDE)
        self._construir(aberta)
        nova = self.paginas["atualizacoes"]
        for k, v in guardar.items():
            setattr(nova, k, v)
        if nova.novidade is not None and nova.novidade.mais_nova:
            self.aviso_atualizacao(nova.novidade.versao)
        nova.agendar()  # a procura automática continua a cada 4 horas

    def _icone(self):
        try:
            self.iconbitmap(str(recurso("icone.ico")))
        except Exception:  # noqa: BLE001
            pass

    def _icone_em(self, janela):
        """Para as janelinhas: o CustomTkinter troca o ícone logo depois de abrir, então põe o nosso depois."""
        def por():
            try:
                if janela.winfo_exists():
                    janela.iconbitmap(str(recurso("icone.ico")))
            except Exception:  # noqa: BLE001
                pass
        return por

    # ── estrutura ──
    def _montar(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)
        lado = ctk.CTkFrame(self, fg_color="transparent", width=178)
        lado.grid(row=0, column=0, rowspan=3, sticky="ns", padx=(18, 0), pady=14)
        lado.grid_propagate(False)

        nome = ctk.CTkFrame(lado, fg_color=T.SEG, corner_radius=12, height=76, border_width=3,
                            border_color=T.CONTORNO_LOGO)
        nome.pack(fill="x")
        nome.pack_propagate(False)
        try:
            from PIL import Image
            img = ctk.CTkImage(Image.open(recurso("marca.png")), size=(38, 38))
            ctk.CTkLabel(nome, image=img, text="").pack(side="left", padx=(14, 10))
        except Exception:  # noqa: BLE001
            pass
        txt = ctk.CTkFrame(nome, fg_color="transparent")
        txt.pack(side="left")
        T.rotulo(txt, "Performance\nSST", "white", 15, "bold", height=38, justify="left").pack(anchor="w")
        T.rotulo(txt, "Rotina SSMA · DF", "white", 11.5, height=14).pack(anchor="w")

        menu = T.Placa(lado)
        menu.pack(fill="both", expand=True, pady=(12, 0))
        self.itens = {}
        for chave, texto in (("semana", "Rotina da semana"), ("mes", "Entregas do mês"),
                             ("ano", "Entregas do ano"), ("agenda", "Ranking"),
                             ("ranking", "Ranking de obras")):
            self.itens[chave] = ItemMenu(menu, chave, texto, self.mostrar)
            self.itens[chave].pack(fill="x", padx=9, pady=(10 if chave == "semana" else 6, 0))
        # Aparência no pé do menu (desenho aprovado do modo escuro): Claro | Escuro
        apar = ctk.CTkFrame(menu, fg_color="transparent")
        apar.pack(side="bottom", fill="x", padx=11, pady=(0, 10))
        ctk.CTkFrame(apar, fg_color=T.LINHA, height=1).pack(fill="x", pady=(0, 8))
        T.rotulo(apar, "APARÊNCIA", T.FRACO, 10.5, "semi", height=14).pack(anchor="w", padx=2)
        chave_modo = ctk.CTkFrame(apar, fg_color=T.CHAPA, corner_radius=7, border_width=1, border_color=T.BORDA)
        chave_modo.pack(fill="x", pady=(4, 0))
        for modo, nome in (("claro", "☀ Claro"), ("escuro", "☾ Escuro")):
            ligado = T.MODO == modo
            ctk.CTkButton(chave_modo, text=nome, height=28, width=70, corner_radius=5, font=T.fonte(12, "semi"),
                          fg_color=T.TINTA if ligado else T.CHAPA, hover_color=T.TINTA if ligado else T.HOVER,
                          text_color=T.CHAPA if ligado else T.TINTA,
                          command=lambda m=modo: self.after(10, self.trocar_tema, m)
                          ).pack(side="left", expand=True, fill="x", padx=3, pady=3)
        for chave, texto in (("configuracoes", "Configurações"), ("atualizacoes", "Atualizações")):
            self.itens[chave] = ItemMenu(menu, chave, texto, self.mostrar)
            self.itens[chave].pack(side="bottom", fill="x", padx=9, pady=(0, 10 if chave == "configuracoes" else 6))
        # só o administrador vê (o _menu_usuarios põe e tira); fica logo acima de Atualizações
        self.itens["usuarios"] = ItemMenu(menu, "usuarios", "Usuários", self.mostrar)
        self.itens["robo"] = ItemMenu(menu, "robo", "IA do SESMT", lambda _: self.alternar_robo())
        T.rotulo(menu, f"versão {VERSAO}", T.FRACO, 10.5).pack(side="bottom", pady=(0, 6))

        # placa de título
        topo = T.Placa(self, height=76)
        topo.grid(row=0, column=1, sticky="ew", padx=18, pady=(14, 0))
        topo.pack_propagate(False)
        esq = ctk.CTkFrame(topo, fg_color="transparent")
        esq.pack(side="left", padx=(26, 10), pady=3, fill="y")  # pady: não cobrir a borda da placa
        self.lb_titulo = T.rotulo(esq, "", T.TINTA, 25, "semi", height=34, anchor="w")
        self.lb_titulo.pack(anchor="w", pady=(7, 0))
        linha = ctk.CTkFrame(esq, fg_color="transparent")
        linha.pack(anchor="w", fill="x")
        self.lb_status = T.rotulo(linha, "", T.FRACO, 11.5, height=16, anchor="w")
        self.lb_status.pack(side="left")
        self.barra = ctk.CTkProgressBar(linha, width=180, height=8, progress_color=T.OBRIG, fg_color=T.LINHA)
        self.cab_dir = ctk.CTkFrame(topo, fg_color="transparent")
        self.cab_dir.pack(side="right", padx=(10, 22), pady=3, fill="y")

        self.miolo = ctk.CTkFrame(self, fg_color="transparent")
        self.miolo.grid(row=1, column=1, sticky="nsew", padx=18, pady=12)
        self.miolo.grid_columnconfigure(0, weight=1)
        self.miolo.grid_rowconfigure(0, weight=1)

        leg = T.Placa(self, height=38)
        leg.grid(row=2, column=1, sticky="ew", padx=18, pady=(0, 14))
        leg.pack_propagate(False)
        self.leg = ctk.CTkFrame(leg, fg_color="transparent")
        self.leg.pack(fill="both", expand=True, padx=(20, 22), pady=3)

    def e_admin(self) -> bool:
        return getattr(self.sessao, "papel", "") == "admin"

    def _menu_usuarios(self):
        """Põe ou tira o item Usuários do menu, conforme quem entrou, e conta os pedidos esperando."""
        item = self.itens["usuarios"]
        if not self.e_admin():
            item.pack_forget()
            self.itens["robo"].pack_forget()
            self.fechar_robo()
            return
        item.pack(side="bottom", fill="x", padx=9, pady=(0, 6), after=self.itens["atualizacoes"])
        self.itens["robo"].pack(side="bottom", fill="x", padx=9, pady=(0, 6), after=item)
        # a sincronia guarda neste computador quem espera liberação
        from onsafe import banco
        try:
            con = banco.conectar()
            try:
                r = con.execute("SELECT valor FROM nuvem_estado WHERE nome = 'cadastros_pendentes'").fetchone()
            finally:
                con.close()
            self.selo_usuarios(len(json.loads(r[0])) if r and r[0] else 0)
        except (sqlite3.Error, ValueError):
            self.selo_usuarios(0)  # a sincronia ainda não rodou neste computador

    def selo_usuarios(self, n: int):
        self.itens["usuarios"].numero(str(n) if n else None)

    # ── IA do SESMT (só administrador): a coluna de conversa à direita ──
    def alternar_robo(self):
        if self.painel_robo is None:
            self.abrir_robo()
        else:
            self.fechar_robo()

    def abrir_robo(self):
        if not self.e_admin() or self.painel_robo is not None:
            return
        if self.robo is None:
            from onsafe.robo import Conversa
            self.robo = Conversa()
            self._olhar_robo(self.robo)
        self._por_painel()

    def _por_painel(self):
        from onsafe.robo_tela import PainelRobo
        self.painel_robo = PainelRobo(self, self.robo)
        self.itens["robo"].contornar(True)
        self._ajustar_janela()
        self.update_idletasks()
        self._lugar_painel()

    def _olhar_robo(self, conversa):
        """Com o painel fechado, o número no menu lembra que há uma mudança pronta esperando a pessoa decidir."""
        if self.robo is not conversa:  # saiu da conta
            return
        self.itens["robo"].numero("1" if conversa.fase == "pronto" else None)
        self.after(500, self._olhar_robo, conversa)

    def fechar_robo(self):
        """Só esconde o painel: o que a IA estiver fazendo continua, e o item do menu traz a conversa de volta."""
        if self.painel_robo is not None:
            self.painel_robo.destroy()
            self.painel_robo = None
            self.itens["robo"].contornar(False)
            self._ajustar_janela()

    def _lugar_painel(self, _=None):
        """Ao lado das telas; se sobrar menos de 1180 para elas, por cima, encostado na direita, sem apertar nada."""
        p = self.painel_robo
        if p is None:
            return
        from onsafe import robo_tela as RT
        cima = self.winfo_width() / T.ESCALA - 18 - RT.LARGURA < 1180
        if cima:
            p.configure(width=RT.LARGURA + 2 * RT.MARGEM, height=self.winfo_height() / T.ESCALA - 28 + 2 * RT.MARGEM)
        if cima == p.por_cima:
            return
        p.por_cima = cima
        p.contorno(RT.MARGEM if cima else 0)
        if cima:
            p.grid_forget()
            p.place(relx=1, x=RT.MARGEM - 18, y=14 - RT.MARGEM, anchor="ne")
            p.lift()
        else:
            p.place_forget()
            p.configure(width=RT.LARGURA)
            p.grid(row=0, column=2, rowspan=3, sticky="ns", padx=(0, 18), pady=14)

    def _ajustar_janela(self):
        """O painel entra do lado de fora: a janela cresce o tanto dele, até onde couber na tela."""
        if self.state() != "normal":
            return
        from onsafe import robo_tela as RT
        quer = 0 if self.painel_robo is None else 18 + RT.LARGURA
        tam, x, y = self.geometry().replace("+-", "+").split("+")
        w, h = (int(v) for v in tam.split("x"))
        w0, x = w - self._cresceu, int(x)
        tela = self.winfo_screenwidth() / T.ESCALA
        cresce = max(0, min(quer, int(tela) - w0 - 8))
        if cresce != self._cresceu:
            self._cresceu = cresce
            # x e y são pontos da tela, sem a escala do Windows
            x = max(0, min(x, int((tela - w0 - cresce - 8) * T.ESCALA)))
            self.geometry(f"{w0 + cresce}x{h}+{x}+{y}")

    def mostrar(self, chave: str):
        if chave == "usuarios" and not self.e_admin():
            chave = "semana"
        pagina = self.paginas[chave]
        if self.atual is not None:
            self.atual.grid_forget()
        self.atual = pagina
        marcado = "configuracoes" if chave == "segundo_plano" else chave
        for k, item in self.itens.items():
            item.marcar(k == marcado)
        pagina.grid(row=0, column=0, sticky="nsew")
        self.lb_titulo.configure(text=pagina.titulo)
        # Usuários não tem a linha de baixo do título: ele fica no meio da placa
        self.lb_titulo.pack_configure(pady=(17 if chave == "usuarios" else 7, 0))
        for w in (*self.cab_dir.winfo_children(), *self.leg.winfo_children()):
            w.destroy()
        pagina.cabecalho(self.cab_dir)
        pagina.legenda(self.leg)
        self._status_padrao()
        try:
            pagina.atualizar()
        except Exception as e:  # noqa: BLE001
            registrar_erro(e, f"abrir {chave}")
            self.status("Não consegui montar esta tela. O erro foi anotado em erros.log.", T.PROIB)

    def recarregar(self, sincronizar: bool = True):
        """Depois de coletar ou marcar à mão: limpa o que estava guardado e redesenha a tela aberta.
        sincronizar: manda o que mudou para a nuvem (a coleta já manda sozinha, então ela passa False)."""
        self._cache.clear()
        if self.atual is not None:
            self.mostrar(next(k for k, p in self.paginas.items() if p is self.atual))
        if sincronizar:
            self.sincronizar()

    # ── dados ──
    def dados(self, dia: date) -> dict:
        """O painel juntado por obra (painel.juntar) da semana desse dia. Guarda até a próxima coleta."""
        from onsafe import banco, painel
        from onsafe.rotina import segunda_da_semana
        seg = segunda_da_semana(dia)
        if seg not in self._cache:
            con = banco.conectar()
            try:
                bruto = banco.exportar_painel(con, seg, date.today())
                j = painel.juntar(bruto)
                j["coletado"] = con.execute(
                    "SELECT COUNT(*) FROM coletas WHERE fim IS NOT NULL AND erro IS NULL").fetchone()[0] > 0 \
                    or con.execute("SELECT COUNT(*) FROM visitas").fetchone()[0] > 0
            finally:
                con.close()
            self._cache[seg] = j
        return self._cache[seg]

    def tecnicos_curto(self, j: dict) -> dict[str, str]:
        """Primeiro nome do técnico de cada obra, para o cabeçalho da grade."""
        saida = {}
        for g in j["obras"]:
            nome = (j["nota_semana"].get(g, {}).get("tecnico") or j["nota_mes"].get(g, {}).get("tecnico") or "")
            saida[g] = nome.split()[0] if nome else ""
        return saida

    # ── barra de status da placa de título ──
    def status(self, texto: str, cor=None):
        self.lb_status.configure(text=texto, text_color=T.letra(cor or T.FRACO))

    def _status_padrao(self):
        if self._coleta:
            return
        if self.atual is self.paginas.get("usuarios"):  # esta página não vem da OnSafety
            self.status("")
            return
        from onsafe.coleta import CANCELADA
        try:
            from onsafe import banco
            con = banco.conectar()
            r = con.execute("SELECT fim, erro FROM coletas WHERE fim IS NOT NULL ORDER BY id DESC LIMIT 1"
                            ).fetchone()
            ultima = con.execute("SELECT MAX(coletada_em) FROM visitas").fetchone()[0]
            con.close()
        except Exception:  # noqa: BLE001
            r, ultima = None, None
        quando = _quando(r["fim"] if r and r["erro"] != CANCELADA else ultima)  # cancelada não conta como busca
        self._texto_ultima = f"Última busca: {quando}" if quando else ""
        if self.bandeja is not None:
            self.bandeja.atualizar_menu()
        if r and r["erro"] == CANCELADA:
            self.status(f"Leitura cancelada {_quando(r['fim'])}. O que já foi lido ficou guardado.", T.OBRIG)
        elif r and r["erro"]:
            self.status(f"A última leitura da OnSafety falhou ({_quando(r['fim'])}). "
                        + (f"Os números são de {_quando(ultima)}." if ultima else "Clique em Atualizar."),
                        T.PROIB)
        elif r or ultima:
            self.status(f"Dados lidos da OnSafety {_quando(r['fim'] if r else ultima)}")
        else:
            self.status("Ainda não leu a OnSafety neste computador. Clique em Atualizar da OnSafety.", T.OBRIG)

    # ── coleta da OnSafety (thread) ──
    def coletar(self, auto: bool = False):
        """auto=True: a busca sozinha do segundo plano. Com a janela escondida (ou auto), os problemas viram
        aviso do Windows em vez de janelinha."""
        if self._coleta or not self.entrou:
            return
        from onsafe import coleta, coletor
        if not coletor.PORTA_TESTE and coletor.ler_login() is None:
            if auto:
                return  # ainda não entrou na OnSafety: a busca sozinha espera
            if self.escondido():
                self._pede_login_onsafety = ""
                self._avisar("aviso_leitura", "Falta entrar na OnSafety",
                             "Abra o Performance SST para entrar com o e-mail e a senha da OnSafety.", tela="configuracoes")
                return
            # ainda não entrou na OnSafety neste computador: pede o login aqui dentro e depois busca
            from onsafe.telas import DialogoOnSafety
            DialogoOnSafety(self, ao_entrar=self.coletar)
            return
        estado = {"texto": "Abrindo a OnSafety", "p": 0.0, "parar": threading.Event(), "comeco": time.monotonic()}
        self._coleta = estado
        self._coleta_auto = auto
        self.barra.set(0)
        self.barra.pack(side="left", padx=(12, 0))
        # busca o período que a pessoa está vendo; a busca sozinha é sempre a de hoje
        semana, sessao = date.today() if auto else self.semana, self.sessao
        janela, renovar = None, False
        if not auto and self.atual is self.paginas["agenda"]:
            semana, janela, renovar = self.atual.para_ler()
        elif not auto and self.atual is self.paginas["mes"]:
            semana = self.atual._dia_ref()
        self._mostrar_fase()

        def progresso(texto, fracao):
            estado["texto"], estado["p"] = texto, fracao

        def trabalho():
            try:
                estado["painel"] = coleta.atualizar(semana, progresso, sessao=sessao, parar=estado["parar"],
                                                    janela=janela, renovar=renovar)
            except Exception as e:  # noqa: BLE001
                estado["erro"] = e

        t = threading.Thread(target=trabalho, daemon=True)
        t.start()

        def acompanhar():
            self.status("Cancelando a leitura…" if self.fase_leitura() == "cancelando" else estado["texto"] + "…",
                        T.OBRIG)
            if estado["fase"] != self.fase_leitura():
                self._mostrar_fase()
            self.barra.set(estado["p"])
            if t.is_alive():
                self.after(200, acompanhar)
            else:
                self._coletado(estado)

        acompanhar()

    def fase_leitura(self) -> str | None:
        """None = parado. "abrindo": o 1º segundo, para um clique duplo em Atualizar não cancelar na hora.
        "terminando": já leu tudo, só falta calcular e mandar para a nuvem."""
        from onsafe.coleta import FIM_LEITURA
        e = self._coleta
        if not e:
            return None
        if e["p"] >= FIM_LEITURA:
            return "terminando"
        if e["parar"].is_set():
            return "cancelando"
        return "lendo" if time.monotonic() - e["comeco"] >= 1 else "abrindo"

    def _mostrar_fase(self):
        if self._coleta:
            self._coleta["fase"] = self.fase_leitura()
        for p in self.paginas.values():
            getattr(p, "ocupado", lambda _: None)(bool(self._coleta))

    def cancelar_leitura(self):
        """Botão Cancelar: a leitura sai sozinha no próximo passo, em alguns segundos."""
        if self.fase_leitura() != "lendo":
            return
        self._coleta["parar"].set()
        self.status("Cancelando a leitura…", T.OBRIG)
        self._mostrar_fase()

    def _coletado(self, estado):
        from onsafe.coletor import ErroOnSafety, LeituraCancelada, PrecisaLogin, TelaMudou
        self._coleta = None
        silencioso = self._coleta_auto or self.escondido()
        self.barra.pack_forget()
        self._mostrar_fase()
        if "erro" in estado:
            e = estado["erro"]
            if isinstance(e, LeituraCancelada):
                self.recarregar(sincronizar=False)  # a frase "Leitura cancelada…" vem do _status_padrao
                return
            if isinstance(e, PrecisaLogin):
                # senha trocada ou login esquecido: pede de novo aqui dentro e, se der certo, busca de novo
                self.recarregar(sincronizar=False)
                self.status("A OnSafety pediu o login de novo.", T.OBRIG)
                if silencioso:
                    self._pede_login_onsafety = str(e)
                    self._avisar("aviso_leitura", "A OnSafety pediu o login de novo", "Abra o Performance SST para entrar.",
                                 tela="configuracoes")
                    return
                from onsafe.telas import DialogoOnSafety
                DialogoOnSafety(self, aviso=str(e), ao_entrar=self.coletar)
                return
            if isinstance(e, ErroOnSafety):
                msg = str(e)
                if isinstance(e, TelaMudou):
                    registrar_erro(e, f"a tela da OnSafety mudou: {e.falta}")
            else:
                registrar_erro(e, "coleta da OnSafety")
                msg = ("Não consegui ler a OnSafety. Confira a internet e tente de novo.\n\n"
                       "O detalhe do erro ficou anotado para o suporte.")
            self.recarregar(sincronizar=False)
            self.status("A leitura da OnSafety não terminou.", T.PROIB)
            if silencioso:
                self._avisar("aviso_leitura", "A leitura da OnSafety falhou", msg.split("\n")[0][:180],
                             tela="configuracoes")
            else:
                messagebox.showwarning(NOME_APP, msg, parent=self)
            return
        p = estado["painel"]
        self.avisos_leitura = p.get("avisos", [])
        self.recarregar(sincronizar=False)
        partes = [f"Pronto: {p.get('visitas_novas', 0)} visita(s) nova(s)"]
        if p.get("avisos"):
            partes.append(f"{len(p['avisos'])} aviso(s)")
        if p.get("aviso_nuvem"):
            partes.append("a nuvem não recebeu")
        self.status(" · ".join(partes) + f" · {datetime.now():%H:%M}", T.SEG)
        if not silencioso and (p.get("avisos") or p.get("aviso_nuvem")):
            texto = "\n".join(f"• {a}" for a in p.get("avisos", [])[:8])
            if p.get("aviso_nuvem"):
                texto += ("\n\n" if texto else "") + p["aviso_nuvem"]
            messagebox.showinfo(NOME_APP, "A leitura terminou, com estes avisos:\n\n" + texto, parent=self)

    # ── conta do Performance SST (obrigatória) ──
    def abrir_conta(self, modo: str = "conferir", aviso: str = ""):
        """Cobre a janela inteira com a tela de conta (entrar / criar conta). Some quando a pessoa entra."""
        from onsafe.entrada import TelaConta
        if self.tela_conta is not None and self.tela_conta.winfo_exists():
            self.tela_conta.destroy()
        self.entrou = False
        self.tela_conta = TelaConta(self, ao_entrar=self._entrou_na_conta)
        self.tela_conta.place(x=0, y=0, relwidth=1, relheight=1)
        self.tela_conta.lift()
        if modo == "conferir":
            self.tela_conta.conferir()
        else:
            self.tela_conta.entrar(aviso)

    def _entrou_na_conta(self, sessao, sem_internet: bool = False):
        self.sessao, self.sem_internet, self.entrou = sessao, sem_internet, True
        if self.tela_conta is not None:
            self.tela_conta.destroy()
            self.tela_conta = None
        self._menu_usuarios()
        self.recarregar(sincronizar=False)
        self.after(300, self._pedir_senha_nova)
        if sem_internet:
            self.status("Sem internet: o que mudar fica neste computador e vai para a nuvem quando a internet "
                        "voltar.", T.OBRIG)
        if not self._ciclo_ligado:
            self._ciclo_ligado = True
            self.after(4000, self._ciclo)

    def _pedir_senha_nova(self):
        """Entrou com a senha provisória que o administrador gerou: cria a sua antes de usar."""
        if not getattr(self.sessao, "senha_provisoria", False) or self.escondido():
            return  # escondido: pede quando a janela abrir (mostrar_janela)
        if self._dialogo_senha is not None and self._dialogo_senha.winfo_exists():
            return
        from onsafe.telas import DialogoSenha
        self._dialogo_senha = DialogoSenha(self, provisoria=True)

    def sair_da_conta(self):
        """Configurações › Minha conta › Sair: esquece a conta neste computador e volta para a tela de entrar."""
        from onsafe import nuvem
        s, self.sessao = self.sessao, None
        if self.robo is not None:
            self.robo.parar()
        self._menu_usuarios()
        self.paginas["usuarios"].esquecer()
        threading.Thread(target=lambda: nuvem.sair(s), daemon=True).start()
        self.abrir_conta("entrar")

    def sincronizar(self):
        """Manda o banco deste computador para o Supabase (nuvem.sincronizar, da Chloe), numa thread."""
        from onsafe import nuvem
        fazer = getattr(nuvem, "sincronizar", None)
        if fazer is None or self.sessao is None or self._sincronizando:
            return
        self._sincronizando = True
        sessao = self.sessao

        def trabalho():
            from onsafe import banco
            try:
                con = banco.conectar()
                try:
                    fazer(sessao, con)
                finally:
                    con.close()
            except nuvem.ErroNuvem:
                pass  # sem internet: vai na próxima volta (a cada 5 minutos)
            except Exception as e:  # noqa: BLE001
                registrar_erro(e, "salvar na nuvem")
            finally:
                self._sincronizando = False

        threading.Thread(target=trabalho, daemon=True).start()

    # ── segundo plano: ícone perto do relógio, avisos e busca sozinha ──
    def _ligar_bandeja(self):
        try:
            from onsafe.bandeja import Bandeja
            return Bandeja(ultima_busca=lambda: self._texto_ultima)
        except Exception as e:  # noqa: BLE001 — sem o ícone, o X fecha o programa como antes
            registrar_erro(e, "ícone perto do relógio")
            return None

    def _registrar_inicio(self):
        """Programa instalado: deixa o "Abrir junto com o Windows" do jeito que está nas Configurações."""
        if not getattr(sys, "frozen", False):
            return
        from onsafe.comum import definir_inicia_com_windows
        from onsafe.notificar import valor
        try:
            definir_inicia_com_windows(bool(valor(self.cfg, "iniciar_windows")))
        except OSError as e:
            registrar_erro(e, "abrir junto com o Windows")

    def escondido(self) -> bool:
        try:
            return self.state() in ("withdrawn", "iconic")
        except tk.TclError:
            return True

    def _avisar(self, tipo: str, titulo: str, texto: str, tela: str | None = None, teste=False) -> bool:
        """Mostra um aviso do Windows se as Configurações deixam (tipo ligado, fora do horário de silêncio)."""
        from onsafe.notificar import pode_avisar
        if self.bandeja is None or not pode_avisar(self.cfg, tipo, teste=teste):
            return False
        self._tela_aviso = tela
        self.bandeja.avisar(titulo, texto)
        return True

    def _atender_pedidos(self):
        """A cada 300 ms: cliques no ícone perto do relógio e o "abrir de novo" do atalho do Windows."""
        from onsafe.comum import pediram_para_mostrar
        try:
            if self._evento and pediram_para_mostrar(self._evento):
                self.mostrar_janela()
            while self.bandeja is not None and not self.bandeja.pedidos.empty():
                pedido = self.bandeja.pedidos.get_nowait()
                if pedido == "mostrar":
                    self.mostrar_janela()
                elif pedido == "aviso":
                    self.mostrar_janela(self._tela_aviso)
                elif pedido == "buscar":
                    self.coletar() if self.entrou else self.mostrar_janela()
                elif pedido == "sair":
                    self.fechar()
                    return
        except Exception as e:  # noqa: BLE001
            registrar_erro(e, "pedidos do ícone")
        self.after(300, self._atender_pedidos)

    def mostrar_janela(self, tela: str | None = None):
        self.deiconify()
        if self._maximizar:
            self._maximizar = False
            self.state("zoomed")
        self.lift()
        self.attributes("-topmost", True)
        self.after(250, lambda: self.attributes("-topmost", False))
        self.focus_force()
        if not self.entrou:
            return
        self.after(300, self._pedir_senha_nova)
        if tela in self.paginas:
            self.mostrar(tela)
        self._tela_aviso = None
        if self._pede_login_onsafety is not None:
            aviso, self._pede_login_onsafety = self._pede_login_onsafety, None
            from onsafe.telas import DialogoOnSafety
            self.after(300, lambda: DialogoOnSafety(self, aviso=aviso, ao_entrar=self.coletar))
        else:
            self.after(400, self.paginas["atualizacoes"].mostrar_pendente)

    def clicou_fechar(self):
        """X da janela: esconde perto do relógio (Configurações › Segundo plano), igual ao Gestão DP."""
        from onsafe.notificar import valor
        if self.bandeja is None or not valor(self.cfg, "fechar_esconde"):
            self.fechar()
            return
        primeira = not self.cfg.get("aviso_bandeja_visto")
        if primeira:
            self.cfg["aviso_bandeja_visto"] = True
            salvar_config(self.cfg)
            if not valor(self.cfg, "notificacoes"):
                messagebox.showinfo(NOME_APP, "O Performance SST continua aberto aqui perto do relógio. Clique no ícone "
                                              "para abrir. Para fechar de vez: botão direito no ícone › Sair do "
                                              "programa.", parent=self)
        self.withdraw()
        if primeira and valor(self.cfg, "notificacoes"):
            self.bandeja.avisar("O Performance SST continua aberto aqui perto do relógio",
                                "Clique no ícone para abrir. Para fechar de vez: botão direito › Sair do programa.")

    def _ciclo(self):
        """Volta de fundo: a cada minuto confere; a cada 5 minutos traz os avisos, busca a OnSafety se já está
        na hora e manda o que mudou para a nuvem."""
        try:
            if self.entrou and time.time() - self._ultimo_ciclo >= 290:
                self._ultimo_ciclo = time.time()
                self._menu_usuarios()
                self._avisos_novos()
                self._busca_sozinha()
                if self.sem_internet:
                    self._voltar_nuvem()
                else:
                    self.sincronizar()
        except Exception as e:  # noqa: BLE001
            registrar_erro(e, "volta de fundo")
        self.after(60_000, self._ciclo)

    def _avisos_novos(self):
        try:
            from onsafe import avisos
        except ImportError:
            return  # a parte da Chloe ainda não chegou nesta versão
        from onsafe import banco
        from onsafe.notificar import TIPOS, pode_avisar, tipo_do_aviso, valor
        con = banco.conectar()
        try:
            lista = avisos.novos(con, sessao=self.sessao)
            feitos = []
            mostrou = False
            for a in lista:
                tipo = tipo_do_aviso(a)
                if not valor(self.cfg, "notificacoes") or not valor(self.cfg, tipo if tipo in TIPOS else
                                                                    "aviso_demanda"):
                    feitos.append(a)  # tipo desligado: não guarda para depois
                elif not mostrou and pode_avisar(self.cfg, tipo):
                    # o Windows mostra um aviso por vez: o resto vai nas próximas voltas
                    mostrou = self._avisar(tipo, a.titulo, a.texto, tela=getattr(a, "tela", None))
                    if mostrou:
                        feitos.append(a)
            if feitos:
                avisos.marcar_mostrados(con, feitos)
        finally:
            con.close()

    def _busca_sozinha(self):
        from onsafe.notificar import valor
        if not valor(self.cfg, "buscar_sozinho") or self._coleta:
            return
        from onsafe import banco, coleta, coletor
        if not coletor.PORTA_TESTE and coletor.ler_login() is None:
            return
        con = banco.conectar()
        try:
            precisa = getattr(coleta, "precisa_coletar", None)
            devido = precisa(con) if precisa else _precisa_coletar(con)
        finally:
            con.close()
        if devido:
            self.coletar(auto=True)

    def _voltar_nuvem(self):
        """Entrou sem internet: tenta de novo a conta guardada, para voltar a salvar na nuvem."""
        def trabalho():
            from onsafe import nuvem
            try:
                s = nuvem.continuar()
            except Exception:  # noqa: BLE001 — ainda sem internet
                return
            if s is not None:
                self.after(0, lambda: self._voltou_nuvem(s))
        threading.Thread(target=trabalho, daemon=True).start()

    def _voltou_nuvem(self, s):
        self.sessao, self.sem_internet = s, False
        self._menu_usuarios()
        self._pedir_senha_nova()
        self._status_padrao()
        self.sincronizar()

    # ── avisos do menu ──
    def aviso_atualizacao(self, versao: str | None):
        self.itens["atualizacoes"].numero("1" if versao else None)
        if versao and self.escondido() and self.cfg.get("versao_avisada") != versao:
            if self._avisar("aviso_versao", f"Versão nova do Performance SST: {versao}",
                            "Clique para ver o que mudou e atualizar.", tela="atualizacoes"):
                self.cfg["versao_avisada"] = versao
                salvar_config(self.cfg)

    def fechar(self):
        """Fecha de vez (Sair do programa, ou o X com o segundo plano desligado)."""
        if self.robo is not None:
            self.robo.parar()
        if self.bandeja is not None:
            self.bandeja.parar()
        if self.sessao is not None and not self.cfg.get("continuar_conectado", True):
            try:  # "Continuar conectado neste computador" desmarcado: esquece a conta ao fechar
                from onsafe import nuvem
                nuvem.sair(self.sessao)
            except Exception:  # noqa: BLE001
                pass
        try:
            self.destroy()
        except Exception:  # noqa: BLE001
            pass


def _quando(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    hoje = date.today()
    if d.date() == hoje:
        return f"hoje às {d:%H:%M}"
    if (hoje - d.date()).days == 1:
        return f"ontem às {d:%H:%M}"
    return f"em {d:%d/%m} às {d:%H:%M}"


def _precisa_coletar(con) -> bool:
    """Se a coleta.py não disser: dia útil, das 07:00 às 19:00, e a última busca tem mais de 2 horas."""
    agora = datetime.now()
    if agora.weekday() >= 5 or not 7 <= agora.hour < 19:
        return False
    r = con.execute("SELECT MAX(inicio) FROM coletas").fetchone()[0]
    if not r:
        return True
    try:
        return (agora - datetime.fromisoformat(r)).total_seconds() >= 2 * 3600
    except ValueError:
        return True


def main(minimizado: bool = False):
    T.aplicar(T.MODO)
    app = App(minimizado=minimizado)
    app.mainloop()
