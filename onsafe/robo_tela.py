"""
Painel da IA do SESMT: a coluna de conversa colada à direita da janela, da mesma altura, só com o botão de fechar.
Fechar esconde; o item do menu traz de volta como estava. Só administrador vê.

Aqui é só a tela. Quem faz tudo é a Conversa (robo.py); o painel olha para ela e se redesenha quando muda.
"""

from __future__ import annotations

import time
import tkinter as tk

import customtkinter as ctk

from onsafe import VERSAO
from onsafe import robo as R
from onsafe import tema as T
from onsafe.atualizador import comparar
from onsafe.usuarios import Confirmar, _Janela, botao_claro, linha_fina, na_nuvem, quando

LARGURA = 380
MARGEM = 6  # contorno da cor da parede, quando o painel fica por cima das telas
TEXTO = LARGURA - 62  # largura do texto no meio
CARTAO = LARGURA - 54  # largura do texto dentro de um cartão do pé
EXEMPLOS = ("Aumente a letra da Rotina da semana", "Mostre no Ranking só as obras com nota abaixo de 70",
            "Troque o nome de um item do menu")


def tempo(s: float) -> str:
    """Até 1 minuto em segundos; depois "1 min 20 s"; de 3 minutos em diante, só minutos."""
    s = max(0, int(s))
    m, seg = divmod(s, 60)
    if not m:
        return f"{seg} s"
    if m < 3:
        return f"{m} min {seg} s" if seg else f"{m} min"
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if h else f"{m} min"


def outra(prov: R.Provedor) -> R.Provedor:
    return next(p for p in R.PROVEDORES.values() if p is not prov)


def quadro(mestre, **kw) -> ctk.CTkFrame:
    return ctk.CTkFrame(mestre, fg_color="transparent", **kw)


def sinal(mestre, situacao, fundo) -> tk.Canvas:
    """O símbolo da Rotina, para contar em que passo está."""
    S = T.ESCALA
    cv = tk.Canvas(mestre, width=28 * S, height=26 * S, bg=fundo, highlightthickness=0, bd=0)
    T.simbolo(cv, 14 * S, 13 * S, situacao, S)
    return cv


class PainelRobo(ctk.CTkFrame):
    def __init__(self, app, conversa: R.Conversa):
        super().__init__(app, fg_color=T.PAREDE, corner_radius=0, width=LARGURA)
        self.app, self.cv = app, conversa
        self.por_cima: bool | None = None  # quem põe no lugar é o app (_lugar_painel)
        self._visto = -1
        self._chave = self._chave_meio = None
        self._vivos: list = []  # textos que mudam sozinhos (tempo, detalhe): (peça, função)
        self._vivos_meio: list = []
        self.na_conta = False  # clicou em Conta
        self.texto = None
        self.pack_propagate(False)
        self._montar()
        conversa.seguir_envio(app.sessao)  # fechou o Performance SST no meio da publicação: continua de onde parou
        self._olhar()

    # ── a moldura ──
    def _montar(self):
        self.placa = placa = T.Placa(self)
        placa.pack(fill="both", expand=True)
        faixa = ctk.CTkFrame(placa, fg_color=T.OBRIG, corner_radius=8, height=38)
        faixa.pack(fill="x", padx=4, pady=(4, 0))
        faixa.pack_propagate(False)
        T.rotulo(faixa, "IA do SESMT", "white", 16, "bold").pack(side="left", padx=(14, 0))
        ctk.CTkButton(faixa, text="✕", width=30, height=28, corner_radius=5, fg_color=T.OBRIG, hover_color="#004a92",
                      text_color="white", font=ctk.CTkFont("Segoe UI Symbol", 13),
                      command=lambda: self.app.after(10, self.app.fechar_robo)).pack(side="right", padx=(0, 6))
        self.conta = quadro(placa, height=34)
        self.conta.pack(fill="x", padx=14, pady=(6, 0))
        self.pe = quadro(placa)
        self.pe.pack(side="bottom", fill="x", padx=12, pady=(4, 12))
        self.meio = ctk.CTkScrollableFrame(placa, fg_color="transparent", scrollbar_button_color=T.BORDA,
                                           scrollbar_button_hover_color=T.NA)
        self.meio.pack(fill="both", expand=True, padx=(8, 4), pady=(4, 0))

    def contorno(self, margem: int):
        self.placa.pack_configure(padx=margem, pady=margem)

    def destroy(self):
        self._guardar_rascunho()  # fechou ou trocou claro/escuro no meio da frase: volta escrito
        super().destroy()

    def _guardar_rascunho(self):
        if self._tem_texto():
            self.cv.rascunho = self.texto.get("1.0", "end").strip()

    def _tem_texto(self) -> bool:
        return self.texto is not None and bool(self.texto.winfo_exists())

    # ── acompanhar a conversa ──
    def _olhar(self):
        if not self.winfo_exists():
            return
        if self.cv.mudou != self._visto:
            self._visto = self.cv.mudou
            self._desenhar()
        for peca, dizer in (*self._vivos, *self._vivos_meio):
            if peca.cget("text") != (texto := dizer()):
                peca.configure(text=texto)
        if self._tem_texto():
            self._mostrar_dica()
        self.after(150, self._olhar)

    def _desenhar(self):
        c = self.cv
        if c.ocupado or c.fase == "escolher":
            self.na_conta = False
        # só refaz o que mudou de verdade: a pessoa pode estar escrevendo
        passos = tuple((p["nome"], p["estado"], bool(p["detalhe"])) for p in c.passos)
        chave = (c.fase, c.erro, c.tipo_erro, c.pendente, c.prov and c.prov.chave, tuple(c.arquivos), c.versao, c.viu,
                 passos, self.na_conta, c.conversa_longa(), bool(c.mensagens))
        if chave != self._chave:
            self._guardar_rascunho()
            self._chave, self._vivos = chave, []
            for w in (*self.conta.winfo_children(), *self.pe.winfo_children()):
                w.destroy()
            self.texto = None
            self._linha_conta()
            if self.na_conta:
                ctk.CTkFrame(self.pe, fg_color="transparent", height=1).pack()
            else:
                getattr(self, f"_pe_{c.fase}")()
            if c.rascunho and self._tem_texto():
                self.texto.insert("1.0", c.rascunho)
                self._mostrar_dica()
            if c.mensagens and not self.na_conta:  # o pé mudou de altura: a última fala continua à vista
                self.after(60, self._rolar, 1.0)
        if self.na_conta:
            meio = (self._meio_conta, c.prov.chave)
        elif c.fase == "escolher":
            meio = (self._meio_escolher,)
        elif c.fase in ("instalando", "entrando"):
            meio = (self._meio_conectando, passos, c.fase, bool(c.pagina))
        else:
            meio = (self._meio_conversa, len(c.mensagens))
        if meio != self._chave_meio:
            self._chave_meio, self._vivos_meio = meio, []
            for w in self.meio.winfo_children():
                w.destroy()
            meio[0]()
            fim = meio[0] == self._meio_conversa and bool(c.mensagens)
            self.after(60, self._rolar, 1.0 if fim else 0.0)

    def _rolar(self, onde: float):
        if self.winfo_exists():
            self.meio._parent_canvas.yview_moveto(onde)

    def _linha_conta(self):
        c = self.cv
        caiu = c.tipo_erro == "conta" and c.fase == "livre"
        texto = ("Peça uma mudança no Performance SST" if c.fase == "escolher" else
                 f"Conectando o {c.novo.nome}" if c.fase in ("instalando", "entrando") else
                 "Conta desconectada" if caiu and not self.na_conta else f"Na sua conta do {c.prov.nome}")
        T.rotulo(self.conta, texto, T.FRACO, 12.5, height=28).pack(side="left")
        if self.na_conta:
            botoes = (("Voltar para a conversa", self._ver_conta, 150),)
        elif c.ocupado or c.fase == "escolher" or caiu:
            return
        else:
            botoes = (("Conta", self._ver_conta, 56), ("Instruções", self._ver_instrucoes, 82))
        for texto, fazer, larg in botoes:
            b = botao_claro(self.conta, texto, fazer, width=larg, height=28)
            b.configure(font=T.fonte(12.5, "semi"))
            b.pack(side="right", padx=(6, 0))

    # ── peças ──
    def _titulo(self, texto):
        T.rotulo(self.meio, texto, T.TINTA, 17, "semi", anchor="w").pack(anchor="w", padx=6, pady=(8, 4))

    def _frase(self, mestre, texto, cor=None, tamanho=13, larg=CARTAO, **pack):
        lb = T.rotulo(mestre, texto, cor, tamanho, wraplength=larg, justify="left", anchor="w")
        lb.pack(anchor="w", **{"pady": (0, 8), **pack})
        return lb

    def _cartao(self, contorno=None, titulo="", situacao=None, grosso=2, mestre=None, fundo=None):
        """Cartão: canto 9 e margem 14. Com título, o símbolo da situação vai na frente dele."""
        fundo = fundo or T.CAMPO
        q = ctk.CTkFrame(mestre or self.pe, fg_color=fundo, corner_radius=9, border_width=grosso if contorno else 0,
                         border_color=contorno or fundo)
        q.pack(fill="x", pady=(0, 8), padx=0 if mestre is None else 4)
        d = quadro(q)
        d.pack(fill="x", padx=14, pady=12)
        if titulo:
            l1 = quadro(d)
            l1.pack(fill="x", pady=(0, 6))
            if situacao:
                sinal(l1, situacao, fundo).pack(side="left", padx=(0, 8))
            lb = T.rotulo(l1, titulo, T.TINTA, 15.5, "semi", height=22, wraplength=CARTAO - (36 if situacao else 0),
                          justify="left", anchor="w")
            lb.pack(side="left")
            d.titulo = lb
        return d

    def _largo(self, mestre, texto, fazer, tipo="claro", ultimo=False):
        b = (botao_claro(mestre, texto, fazer) if tipo == "claro" else T.botao(mestre, texto, fazer, tipo))
        b.pack(fill="x", pady=(0, 0 if ultimo else 8))
        return b

    def _andamento(self, mestre, vivos, fundo, larg=CARTAO):
        """Os passos: verde = feito, azul vazado = agora, listrado = falta, proibido = recusado."""
        c = self.cv
        recusou = any(p["estado"] == "recusado" for p in c.passos)
        for k, p in enumerate(c.passos):
            if recusou and p["estado"] == "falta":
                break  # parou ali: o que viria depois não acontece
            if k:
                linha_fina(mestre).pack(fill="x")
            l1 = quadro(mestre)
            l1.pack(fill="x", pady=6)
            estado = p["estado"]
            sinal(l1, {"ok": "no_prazo", "agora": "agora", "recusado": "pendente"}.get(estado, "a_fazer"), fundo
                  ).pack(side="left", anchor="n", padx=(0, 8))
            baixando = estado == "agora" and c.fase == "instalando"
            if baixando or estado == "ok" and p["ini"] and p["fim"] - p["ini"] >= 1:
                lado = T.rotulo(l1, "" if baixando else tempo(p["fim"] - p["ini"]), T.FRACO, 12.5, height=24)
                lado.pack(side="right", anchor="n", padx=(6, 0))
                if baixando:
                    vivos.append((lado, lambda: f"{c.fracao * 100:.0f}%"))
            meio = quadro(l1)
            meio.pack(side="left", fill="x", expand=True)
            T.rotulo(meio, p["nome"], T.FRACO if estado == "falta" else T.TINTA, 13.5,
                     "semi" if estado in ("agora", "recusado") else "normal", height=24, anchor="w").pack(anchor="w")
            if baixando:
                lb = T.rotulo(meio, "", T.FRACO, 12, height=18, anchor="w")
                lb.pack(anchor="w")
                vivos.append((lb, lambda: f"{c.fracao * c.novo.tamanho:.0f} de {c.novo.tamanho} MB"))
                barra = ctk.CTkProgressBar(meio, height=8, progress_color=T.letra(T.OBRIG), fg_color=T.LINHA)
                barra.pack(fill="x", pady=(6, 2))
                lb.barra = barra
            elif p["detalhe"]:
                lb = T.rotulo(meio, p["detalhe"], T.FRACO, 12, height=18, wraplength=larg - 40, justify="left", anchor="w")
                lb.pack(anchor="w")
                vivos.append((lb, lambda p=p: p["detalhe"]))

    # ── o meio ──
    def _meio_conversa(self):
        c = self.cv
        if not c.mensagens:
            self._vazio()
        for m in c.mensagens[-40:]:
            self._fala(m["quem"], m["texto"].replace("**", "").replace("`", "").replace("\n- ", "\n• "))

    def _fala(self, quem, texto):
        """O pedido é um bloco cinza à direita (azul fica só para botão); a resposta é texto solto."""
        if quem == "eu":
            q = ctk.CTkFrame(self.meio, fg_color=T.HOVER, corner_radius=9)
            q.pack(anchor="e", padx=4, pady=6)
            T.rotulo(q, "Você", T.FRACO, 11.5, height=16).pack(anchor="w", padx=12, pady=(7, 0))
            T.rotulo(q, texto, T.TINTA, 13, justify="left", anchor="w", wraplength=276).pack(anchor="w", padx=12, pady=(0, 8))
            return
        q = quadro(self.meio)
        q.pack(anchor="w", padx=6, pady=6)
        if quem == "robo":
            T.rotulo(q, "IA do SESMT", T.OBRIG, 11.5, "semi", height=16).pack(anchor="w")
        T.rotulo(q, texto, T.FRACO if quem == "aviso" else T.TINTA, 13, justify="left", anchor="w", wraplength=TEXTO
                 ).pack(anchor="w")

    def _vazio(self):
        self._titulo("O que você quer mudar?")
        self._frase(self.meio, "Escreva do seu jeito. A IA do SESMT muda uma cópia, você vê como ficou e só depois envia "
                    "para todos.", larg=TEXTO, padx=6, pady=0)
        T.rotulo(self.meio, "Exemplos", T.FRACO, 12, "semi", height=16).pack(anchor="w", padx=6, pady=(14, 0))
        for ex in EXEMPLOS:
            b = botao_claro(self.meio, ex, lambda t=ex: self._exemplo(t), anchor="w", height=38)
            b._text_label.configure(wraplength=int((TEXTO - 24) * T.ESCALA), justify="left")
            b.pack(fill="x", padx=4, pady=(7, 0))

    def _exemplo(self, texto):
        if self._tem_texto():
            self.texto.delete("1.0", "end")
            self.texto.insert("1.0", texto)
            self.texto.focus_set()
            self._mostrar_dica()

    def _instalado(self, mestre, p):
        l1 = quadro(mestre)
        l1.pack(fill="x", pady=(0, 8))
        tem = p.instalado()
        sinal(l1, "no_prazo" if tem else "a_fazer", T.CAMPO).pack(side="left", padx=(0, 6))
        T.rotulo(l1, "Já instalado neste computador." if tem else
                 f"Não instalado. Baixa {p.tamanho} MB, só na primeira vez.", T.TINTA, 12.5).pack(side="left")

    def _meio_escolher(self):
        self._titulo("Conecte a sua conta")
        self._frase(self.meio, "A IA do SESMT usa o seu próprio plano. Você entra na página da empresa, no navegador, e o "
                    "Performance SST não vê a sua senha.", larg=TEXTO, padx=6, pady=(0, 12))
        for p in R.PROVEDORES.values():
            d = self._cartao(T.BORDA, p.nome, mestre=self.meio)
            self._instalado(d, p)
            self._largo(d, f"Conectar o {p.nome}", lambda k=p.chave: self.cv.conectar(k, self.app.sessao), "primario", True)
        self._frase(self.meio, "O pedido e o código do Performance SST vão para a empresa escolhida. Não escreva senha nem dado "
                    "pessoal na conversa.", T.FRACO, 12, larg=TEXTO, padx=6, pady=(4, 0))

    def _meio_conectando(self):
        c = self.cv
        entrando = c.fase == "entrando"
        self._titulo("Entre pelo navegador" if entrando else f"Preparando o {c.novo.nome}")
        q = quadro(self.meio)
        q.pack(fill="x", padx=4)
        self._andamento(q, self._vivos_meio, T.CHAPA, TEXTO)
        for lb, _ in self._vivos_meio:
            if hasattr(lb, "barra"):  # a barra anda junto com o texto dos MB
                self._vivos_meio.append((_Barra(lb.barra), lambda: c.fracao))
                break
        if not entrando:
            self._frase(self.meio, "Pode continuar usando o Performance SST enquanto baixa.", T.FRACO, 12, larg=TEXTO, padx=6, pady=10)
            return
        if c.pagina:
            botao_claro(self.meio, "Abrir a página de novo", c.abrir_pagina).pack(fill="x", padx=4, pady=(8, 0))
        self._frase(self.meio, "A página mostrou um código? Cole aqui.", T.FRACO, 12, larg=TEXTO, padx=6, pady=(14, 4))
        cod = quadro(self.meio)
        cod.pack(fill="x", padx=4)
        campo = T.campo(cod, height=34, font=T.fonte(13), placeholder_text="Código")
        campo.pack(side="left", fill="x", expand=True)

        def mandar(_=None):
            c.colar_codigo(campo.get())
            campo.delete(0, "end")
        campo.bind("<Return>", mandar)
        botao_claro(cod, "Usar", mandar, width=60, height=34).pack(side="left", padx=(6, 0))

    def _meio_conta(self):
        p = self.cv.prov
        o = outra(p)
        self._titulo("Sua conta")
        d = self._cartao(T.SEG, f"{p.nome} conectado", "no_prazo", mestre=self.meio)
        self._frase(d, f"Os pedidos usam o seu plano do {p.nome}.")
        self._largo(d, "Trocar de conta", self._trocar_conta, ultimo=True)
        d = self._cartao(T.BORDA, o.nome, mestre=self.meio)
        self._instalado(d, o)
        self._largo(d, f"Usar o {o.nome}", self._usar_outra, ultimo=True)
        self._frase(self.meio, f"Trocar de conta sai do {p.nome} só aqui no Performance SST. No navegador e no celular nada muda.",
                    T.FRACO, 12, larg=TEXTO, padx=6, pady=(4, 0))

    # ── o pé, conforme a fase ──
    def _erro(self):
        """O problema em cartão amarelo, com o botão do próximo passo."""
        c, tipo = self.cv, self.cv.tipo_erro
        if not c.erro:
            return
        if tipo == "parado":  # foi a própria pessoa que parou
            self._frase(self.pe, c.erro, larg=CARTAO + 20, padx=4)
            return
        d = self._cartao(T.ATEN, {"internet": "Sem internet", "limite": "O limite do seu plano acabou",
                                  "conta": f"Entre de novo no {c.prov.nome if c.prov else ''}"}.get(tipo, "Não deu certo"),
                         "atraso", 3)
        guardado = ("" if not c.pendente else " O seu pedido está guardado e continua depois que você entrar."
                    if tipo == "conta" else " O seu pedido está guardado aqui.")
        lb = self._frase(d, c.erro + guardado)
        botoes = []
        if c.pendente and c.prov:
            troca = (f"Usar o {outra(c.prov).nome}", self._usar_outra)
            de_novo = ("Tentar de novo", lambda: c.tentar_de_novo(self.app.sessao))
            botoes = {"limite": [troca, de_novo], "sistema": [troca],
                      "conta": [("Entrar de novo", lambda: c.conectar(c.prov.chave, self.app.sessao, True)), troca]
                      }.get(tipo, [de_novo])
        for k, (texto, fazer) in enumerate(botoes):
            self._largo(d, texto, fazer, "claro" if k else "primario", k == len(botoes) - 1)
        if not botoes:
            lb.pack_configure(pady=0)

    def _pe_escolher(self):
        self._erro()

    def _pe_instalando(self):
        self._largo(self.pe, "Cancelar", self.cv.parar, ultimo=True)

    _pe_entrando = _pe_instalando

    def _trabalho(self, titulo):
        c = self.cv
        d = self._cartao(T.BORDA, titulo)
        inicio = c.passos[0]["ini"] if c.passos else time.time()
        self._vivos.append((d.titulo, lambda: f"{titulo} há {tempo(time.time() - inicio)}"))
        self._andamento(d, self._vivos, T.CAMPO)

    def _pe_trabalhando(self):
        self._trabalho("Trabalhando")
        self._largo(self.pe, "Parar", self.cv.parar, "perigo")
        T.rotulo(self.pe, "Pode fechar o painel. A IA do SESMT continua.", T.FRACO, 12, height=16).pack()

    _pe_conferindo = _pe_trabalhando

    def _pe_enviando(self):
        self._trabalho("Desfazendo" if self.cv.desfaz else "Indo para todos")
        T.rotulo(self.pe, "Pode fechar o Performance SST. O envio continua na nuvem." if self.cv.fase == "publicando" else
                 "Espere um instante, sem fechar o Performance SST.", T.FRACO, 12, height=16).pack(anchor="w", padx=2)

    _pe_publicando = _pe_enviando

    def _caixa(self, dica: str):
        c = self.cv
        q = ctk.CTkFrame(self.pe, fg_color=T.CAMPO, corner_radius=9, border_width=2, border_color=T.BORDA, height=112)
        q.pack(fill="x")
        q.pack_propagate(False)
        b = quadro(q)
        b.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
        self.texto = ctk.CTkTextbox(q, height=50, fg_color=T.CAMPO, text_color=T.TINTA, font=T.fonte(13.5),
                                    wrap="word", border_width=0, border_spacing=2,
                                    activate_scrollbars=False)  # caixa baixa: rola com a roda do mouse
        self.texto.pack(fill="both", expand=True, padx=6, pady=(6, 0))
        self.dica = T.rotulo(q, dica, T.FRACO, 13.5, height=20, fg_color=T.CAMPO)
        self.dica.bind("<Button-1>", lambda e: self.texto.focus_set())
        T.rotulo(b, "Enter envia", T.FRACO, 11.5, height=16).pack(side="left", padx=(5, 0))
        (botao_claro(b, "Pedir", self._pedir, width=66, height=32) if len(self.pe.winfo_children()) > 1 and c.tipo_erro != "parado"  # azul: o cartão
         else T.botao(b, "Pedir", self._pedir, "primario", width=66, height=32)).pack(side="right")
        if c.arquivos and c.fase == "livre":  # sobrou uma mudança que não passou na conferência
            T.botao(b, "Descartar mudança", self._descartar, "perigo", width=140, height=32).pack(side="right", padx=8)
        elif c.mensagens and c.fase in ("livre", "publicada"):
            botao_claro(b, "Conversa nova", c.conversa_nova, width=112, height=32).pack(side="right", padx=8)
            if c.conversa_longa():
                T.rotulo(self.pe, "Conversa longa. Mudou de assunto? Use Conversa nova.",
                         T.FRACO, 12, wraplength=320, justify="left").pack(before=q, anchor="w", pady=(0, 6))
        self.texto.bind("<Return>", self._enter)
        self.texto.bind("<KeyPress>", lambda e: self.dica.place_forget() if e.char.isprintable() and e.char else None, add="+")
        self._mostrar_dica()

    def _mostrar_dica(self):
        vazio = self.texto.get("1.0", "end-1c") == ""
        if vazio and not self.dica.winfo_manager():
            self.dica.place(x=17, y=12)  # ao lado do tracinho que pisca: por cima, a frase tapava ele
        elif not vazio and self.dica.winfo_manager():
            self.dica.place_forget()

    def _enter(self, ev):
        if ev.state & 0x0001:  # Shift + Enter: linha nova
            return None
        self._pedir()
        return "break"

    def _pedir(self):
        t = self.texto.get("1.0", "end").strip()
        if t:
            self.texto.delete("1.0", "end")
            self.cv.rascunho = ""
            self.cv.pedir(t, self.app.sessao)

    def _pe_livre(self):
        self._erro()
        if self.cv.tipo_erro != "conta":
            self._caixa("O que você quer mudar no Performance SST?")

    def _pe_pronto(self):
        c = self.cv
        if c.tipo_erro in ("recusada", "nuvem", "velha"):
            self._recusada()
            return
        self._erro()
        d = self._cartao(titulo="Mudança pronta", fundo=T.REALCE)
        for texto in c.o_que_mudou():
            li = quadro(d)
            li.pack(fill="x", padx=(4, 0))
            T.rotulo(li, "•", T.TINTA, 13, height=20).pack(side="left", anchor="n", padx=(0, 8))
            T.rotulo(li, texto, T.TINTA, 13, height=20, wraplength=CARTAO - 24, justify="left", anchor="w").pack(side="left")
        l1 = quadro(d)
        l1.pack(fill="x", pady=(6, 2))
        sinal(l1, "no_prazo", T.REALCE).pack(side="left", padx=(0, 6))
        T.rotulo(l1, "Todas as telas abriram sem erro", T.TINTA, 13).pack(side="left")
        self._frase(d, "Só você tem esta mudança. Ninguém recebeu ainda.", T.FRACO, 12)
        # primeiro ver, depois enviar: o botão cheio é o próximo passo
        self._largo(d, "Ver como ficou", self._previa, "claro" if c.viu else "primario")
        l2 = quadro(d)
        l2.pack(fill="x")
        enviar = (T.botao(l2, "Enviar para todos", self._enviar, "verde", width=60) if c.viu else
                  botao_claro(l2, "Enviar para todos", self._enviar, width=60))
        enviar.pack(side="left", fill="x", expand=True, padx=(0, 8))
        T.botao(l2, "Descartar", self._descartar, "perigo", width=94).pack(side="left")
        self._caixa("Quer ajustar alguma coisa?")

    def _recusada(self):
        c = self.cv
        no_ar = R.versao_do_codigo()
        nuvem = c.tipo_erro == "nuvem"
        d = self._cartao(T.PROIB, "A nuvem não conseguiu publicar" if nuvem else "A nuvem recusou a mudança", "pendente", 3)
        self._frase(d, "Ninguém recebeu nada. O Performance SST de todos continua " + (f"na versão {no_ar}." if no_ar else "como estava."),
                    pady=(0, 2))
        self._andamento(d, self._vivos, T.CAMPO)
        if nuvem:  # não é culpa da mudança: não há o que a IA arrumar
            self._largo(d, "Enviar de novo", self._enviar, "primario").pack_configure(pady=(4, 8))
        elif c.tipo_erro == "recusada":
            self._largo(d, "Pedir para arrumar", lambda: c.arrumar(self.app.sessao), "primario").pack_configure(pady=(4, 8))
        self._largo(d, "Descartar", self._descartar, "perigo", True)
        if c.tipo_erro == "recusada":
            self._caixa("Ou explique de outro jeito")

    def _pe_publicada(self):
        """Ensina a atualizar: a mudança só aparece em cada computador depois de Instalar agora."""
        c = self.cv
        self._erro()
        if not c.versao:
            d = self._cartao(T.ATEN, "A versão nova ainda está saindo", "atraso", 3)
            self._frase(d, "Já está na nuvem, não precisa enviar de novo. Quando sair, ela aparece em Atualizações.")
            self._largo(d, "Ver se já saiu", lambda: c.seguir_envio(self.app.sessao), "primario", True)
        elif comparar(VERSAO) >= comparar(c.versao):
            d = self._cartao(T.SEG, "Este computador já atualizou", "no_prazo")
            self._frase(d, f"Aqui já é a versão {VERSAO}. Falta a equipe: cada pessoa abre Atualizações e clica em "
                        "Instalar agora.", pady=0)
        else:
            d = self._cartao(T.SEG, f"Versão {c.versao} publicada", "no_prazo")
            self._frase(d, "O programa volta como era antes. Para isso:" if c.desfaz else
                        "A mudança já está em Atualizações. Para ela aparecer:", pady=(0, 4))
            for antes, forte in (("1. Abra Atualizações.", ""), ("2. Clique em ", "Instalar agora."),
                                 ("3. Avise a equipe para fazer o mesmo.", "")):
                li = quadro(d)
                li.pack(anchor="w", padx=(6, 0))
                T.rotulo(li, antes, T.TINTA, 13, height=22).pack(side="left")
                if forte:
                    T.rotulo(li, forte, T.TINTA, 13, "semi", height=22).pack(side="left")
            self._largo(d, "Abrir Atualizações", self._atualizacoes, "primario", True).pack_configure(pady=(8, 0))
        if c.versao and not c.desfaz:
            d = self._cartao(T.BORDA)
            self._frase(d, "Não gostou? Desfazer publica outra versão, sem esta mudança.", T.FRACO, 12)
            self._largo(d, "Desfazer", self._desfazer, "perigo", True)
        self._caixa("Quer mudar mais alguma coisa?")

    def _atualizacoes(self):
        """Abre a página já procurando de novo: a procura automática só roda de 4 em 4 horas."""
        self.app.mostrar("atualizacoes")
        self.app.paginas["atualizacoes"].verificar()

    # ── ações com pergunta antes ──
    def _previa(self):
        try:
            self.cv.ver()
        except OSError:
            Confirmar(self.app, "Prévia", "Não consegui abrir a prévia.", "Tente de novo.", "Fechar", None, T.PROIB)

    def _descartar(self):
        Confirmar(self.app, "Descartar", "Descartar esta mudança?", "O programa continua como está. Não dá para "
                  "recuperar o que a IA do SESMT fez.", "Descartar", self.cv.descartar, T.PROIB)

    def _enviar(self):
        Confirmar(self.app, "Enviar para todos", "Enviar esta mudança para todos?",
                  ("" if self.cv.viu else "Você ainda não viu como ficou.\n\n") +
                  "A nuvem confere e publica uma versão nova. Cada pessoa instala em Atualizações.\n\n"
                  "Fica registrado que foi você.", "Enviar para todos", lambda: self.cv.enviar(self.app.sessao), T.SEG)

    def _desfazer(self):
        Confirmar(self.app, "Desfazer", "Voltar como era antes?", "A nuvem publica outra versão, sem esta mudança. "
                  f"Quem já instalou a {self.cv.versao} recebe a nova em Atualizações e precisa instalar de novo.",
                  "Desfazer", lambda: self.cv.desfazer(self.app.sessao), T.PROIB)

    # ── conta ──
    def _ver_conta(self):
        self.na_conta = not self.na_conta
        self._desenhar()

    def _usar_outra(self):
        self.cv.conectar(outra(self.cv.prov).chave, self.app.sessao)

    def _trocar_conta(self):
        p = self.cv.prov
        Confirmar(self.app, "Trocar de conta", f"Sair desta conta do {p.nome}?", "Vale só para o Performance SST. No navegador e no "
                  "celular nada muda. A conversa e a mudança ficam guardadas.", "Trocar de conta",
                  lambda: self.cv.conectar(p.chave, self.app.sessao, True), T.OBRIG)

    def _ver_instrucoes(self):
        JanelaInstrucoes(self.app)


class _Barra:
    """A barra de baixar com a mesma cara de um texto que muda sozinho."""

    def __init__(self, barra):
        self.barra = barra

    def cget(self, _):
        return self.barra.get()

    def configure(self, text):
        self.barra.set(text)


class JanelaInstrucoes(_Janela):
    """O que o administrador quer que a IA do SESMT siga sempre. Soma com a memória do projeto (robo-instrucoes.md).
    Fica na nuvem, igual para todos: só dá para salvar depois de ler o texto que vale agora."""

    def __init__(self, app):
        super().__init__(app, "Instruções da IA do SESMT", T.OBRIG)
        T.rotulo(self.c, "A IA do SESMT segue isto em todo pedido.", T.TINTA, 15.5, "semi").pack(anchor="w")
        T.rotulo(self.c, "Ela já conhece o Performance SST, as decisões do projeto, o banco no Supabase e o site na Vercel. "
                 "Escreva aqui só o que for a mais. Vale para todos os administradores, já no próximo pedido.", T.TINTA, 13, wraplength=430,
                 justify="left").pack(anchor="w", pady=(6, 10))
        self.t = ctk.CTkTextbox(self.c, width=440, height=200, fg_color=T.CAMPO, text_color=T.TINTA, wrap="word",
                                font=T.fonte(13.5), border_width=2, border_color=T.BORDA)
        self.t.pack()
        self.aviso = T.rotulo(self.c, "", T.FRACO, 13, wraplength=430, justify="left")
        self.aviso.pack(anchor="w", pady=(8, 0))
        T.rotulo(self.c, "Não escreva senha nem dado de pessoa: este texto vai para a empresa da IA.", T.TINTA, 13,
                 wraplength=430, justify="left").pack(anchor="w", pady=(4, 0))
        self.versao = None
        self.pe("Salvar", self._salvar)
        self._ler()

    def _dizer(self, texto, cor=T.FRACO):
        self.aviso.configure(text=texto, text_color=T.letra(cor))

    def _mostrar(self, texto, escrever: bool):
        self.t.configure(state="normal")
        self.t.delete("1.0", "end")
        self.t.insert("1.0", texto)
        self.t.configure(state="normal" if escrever else "disabled")

    def _ler(self):
        self._mostrar(R.minhas_instrucoes(), False)
        self._dizer("Buscando o texto que vale agora…")
        self.bt.configure(text="Salvar", command=self._salvar, state="disabled")
        na_nuvem(self, lambda: R.buscar_instrucoes(self.app.sessao), self._lido, "ler instruções da IA do SESMT")

    def _lido(self, r, erro):
        if erro:  # sem saber o texto de agora, salvar poderia apagar o de outra pessoa
            self._dizer(f"{erro} Este é o último texto guardado neste computador.", T.PROIB)
            self.bt.configure(text="Tentar de novo", command=self._ler, state="normal")
            return
        self.versao = r["versao"]
        so_aqui = R.minhas_instrucoes() if not self.versao else ""
        self._mostrar(so_aqui or r["texto"], True)
        if self.versao:
            self._dizer(f"Última mudança: {r['autor'] or 'conta apagada'}, {quando(r['quando'])}.")
        else:
            self._dizer("Este texto ainda vale só neste computador. Clique em Salvar para valer para todos." if so_aqui
                        else "Ninguém escreveu instruções ainda.")
        self.bt.configure(state="normal")

    def _salvar(self):
        texto = self.t.get("1.0", "end")
        self.t.configure(state="disabled")
        self.bt.configure(state="disabled")
        self._dizer("Salvando para todos…")
        na_nuvem(self, lambda: R.salvar_instrucoes(self.app.sessao, texto, self.versao), self._salvo,
                 "salvar instruções da IA do SESMT")

    def _salvo(self, _, erro):
        if not erro:
            self.destroy()
            return
        self.t.configure(state="normal")
        self.bt.configure(state="normal")
        self._dizer(f"{erro}\nO que você escreveu continua aqui, mas ainda não foi salvo. Copie antes de fechar.", T.PROIB)
