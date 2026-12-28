"""
Painel do Robô: a coluna de conversa colada à direita da janela, da mesma altura, com os próprios botões de
recolher, aumentar e fechar (esboço do Ismael). Só administrador vê.

Aqui é só a tela. Quem faz tudo é a Conversa (robo.py); o painel olha para ela e se redesenha quando muda.
"""

from __future__ import annotations

import customtkinter as ctk

from onsafe import robo as R
from onsafe import tema as T
from onsafe.usuarios import Confirmar, _Janela, botao_claro

LARGURA, LARGURA_GRANDE, TIRA = 380, 600, 46
EXEMPLOS = ("Aumente a letra da Rotina da semana", "Mostre no Ranking só as obras com nota abaixo de 70",
            "Troque o nome de um item do menu")


class PainelRobo(ctk.CTkFrame):
    def __init__(self, app, conversa: R.Conversa):
        super().__init__(app, fg_color="transparent", width=LARGURA)
        self.app, self.cv = app, conversa
        self._visto = self._qtd = -1
        self._montado = None
        self.pack_propagate(False)
        self._montar()
        self._olhar()

    # ── a moldura ──
    def _montar(self):
        for w in self.winfo_children():
            w.destroy()
        self._montado, self._qtd = None, -1
        modo = self.app.robo_modo
        self.configure(width={"tira": TIRA, "grande": LARGURA_GRANDE}.get(modo, LARGURA))
        if modo == "tira":
            placa = T.Placa(self)
            placa.pack(fill="both", expand=True)
            self._janela(placa, "‹", "Abrir o Robô", lambda: self.app.robo_tamanho("normal"), T.TINTA, T.CHAPA,
                         T.HOVER).pack(pady=(10, 6))
            nome = T.rotulo(placa, "\n".join("ROBÔ"), T.TINTA, 13, "bold", cursor="hand2")
            nome.pack()
            nome.bind("<Button-1>", lambda e: self.app.robo_tamanho("normal"))
            self.ponto = T.rotulo(placa, "", T.OBRIG, 18, "bold")
            self.ponto.pack(pady=6)
            return
        placa = T.Placa(self)
        placa.pack(fill="both", expand=True)
        faixa = ctk.CTkFrame(placa, fg_color=T.OBRIG, corner_radius=8, height=38)
        faixa.pack(fill="x", padx=4, pady=(4, 0))
        faixa.pack_propagate(False)
        T.rotulo(faixa, "Robô", "white", 16, "bold").pack(side="left", padx=(14, 0))
        for texto, dica, fazer in (("✕", "Fechar", self.app.fechar_robo),
                                   ("❐" if modo == "grande" else "▢", "Aumentar",
                                    lambda: self.app.robo_tamanho("normal" if modo == "grande" else "grande")),
                                   ("–", "Recolher", lambda: self.app.robo_tamanho("tira"))):
            self._janela(faixa, texto, dica, fazer, "white", T.OBRIG, "#004a92"
                         ).pack(side="right", padx=(0, 6 if texto == "✕" else 2))
        self.conta = ctk.CTkFrame(placa, fg_color="transparent", height=40)
        self.conta.pack(fill="x", padx=14, pady=(6, 0))
        self.pe = ctk.CTkFrame(placa, fg_color="transparent")
        self.pe.pack(side="bottom", fill="x", padx=12, pady=(4, 12))
        self.meio = ctk.CTkScrollableFrame(placa, fg_color="transparent", scrollbar_button_color=T.BORDA,
                                           scrollbar_button_hover_color=T.NA)
        self.meio.pack(fill="both", expand=True, padx=(8, 4), pady=(4, 0))

    def _janela(self, mestre, texto, _dica, fazer, cor, fundo, por_cima):
        return ctk.CTkButton(mestre, text=texto, width=30, height=28, corner_radius=5, fg_color=fundo,
                             hover_color=por_cima, text_color=cor, font=ctk.CTkFont("Segoe UI Symbol", 13),
                             command=lambda: self.after(10, fazer))

    @property
    def larg(self) -> int:
        """Largura do texto dentro do painel."""
        return (LARGURA_GRANDE if self.app.robo_modo == "grande" else LARGURA) - 62

    # ── acompanhar a conversa ──
    def _olhar(self):
        if not self.winfo_exists():
            return
        if self.cv.mudou != self._visto:
            self._visto = self.cv.mudou
            self._desenhar()
        self.after(150, self._olhar)

    def _desenhar(self):
        c = self.cv
        if self.app.robo_modo == "tira":
            self.ponto.configure(text="…" if c.ocupado else "●" if c.fase == "pronto" else "")
            return
        # só refaz o que mudou de verdade: a pessoa pode estar escrevendo
        chave = (c.fase, c.erro, c.prov.chave if c.prov else "", tuple(c.arquivos))
        if chave != self._montado:
            rascunho = self.texto.get("1.0", "end").strip() if self._tem_texto() else ""
            self._montado, self._qtd = chave, -1
            for w in (*self.conta.winfo_children(), *self.pe.winfo_children()):
                w.destroy()
            self.lb_passo = self.barra = self.texto = None
            self._linha_conta()
            getattr(self, f"_pe_{c.fase}", self._pe_ocupado)()
            if rascunho and self._tem_texto():
                self.texto.insert("1.0", rascunho)
        if self._qtd != len(c.mensagens):
            self._qtd = len(c.mensagens)
            self._mensagens()
        if self.lb_passo is not None:
            self.lb_passo.configure(text=self._frase_passo())
        if self.barra is not None and c.fase == "instalando":
            self.barra.set(c.fracao)

    def _tem_texto(self) -> bool:
        t = getattr(self, "texto", None)
        return t is not None and bool(t.winfo_exists())

    def _linha_conta(self):
        c = self.cv
        if c.prov is None or c.fase in ("escolher", "instalando", "entrando"):
            T.rotulo(self.conta, "Peça uma mudança no OnSafe", T.FRACO, 12.5, height=28).pack(side="left")
            return
        T.rotulo(self.conta, f"Na sua conta do {c.prov.nome}", T.FRACO, 12.5, height=28).pack(side="left")
        if not c.ocupado:
            for texto, fazer in (("Conta", self._ver_conta), ("Instruções", self._ver_instrucoes)):
                botao_claro(self.conta, texto, fazer, width=62 if texto == "Conta" else 88, height=28
                            ).pack(side="right", padx=(6, 0))

    # ── a conversa ──
    def _mensagens(self):
        for w in self.meio.winfo_children():
            w.destroy()
        c = self.cv
        if c.fase in ("escolher", "instalando", "entrando") and not c.mensagens:
            self._boas_vindas()
        elif not c.mensagens:
            self._vazio()
        for m in c.mensagens[-40:]:
            self._balao(m["quem"], m["texto"])
        self.after(60, self._ir_para_o_fim)

    def _ir_para_o_fim(self):
        if self.winfo_exists() and self.app.robo_modo != "tira" and self.cv.mensagens:
            self.meio._parent_canvas.yview_moveto(1.0)

    def _balao(self, quem, texto):
        fundo, letra, lado = {"eu": (T.OBRIG, "white", "e"), "robo": (T.HOVER, T.TINTA, "w"),
                              "aviso": ("transparent", T.FRACO, "w")}.get(quem, (T.HOVER_PERIGO, T.PROIB, "w"))
        q = ctk.CTkFrame(self.meio, fg_color=fundo, corner_radius=9)
        q.pack(anchor=lado, padx=4, pady=4)
        T.rotulo(q, texto.replace("**", "").replace("`", ""), letra, 13, justify="left", anchor="w",
                 wraplength=self.larg - (50 if quem == "eu" else 24)).pack(padx=12, pady=8)

    def _boas_vindas(self):
        T.rotulo(self.meio, "Conecte a sua conta", T.TINTA, 17, "semi", anchor="w").pack(anchor="w", padx=6, pady=(8, 4))
        T.rotulo(self.meio, "O Robô usa o seu próprio plano do ChatGPT ou do Claude. Você entra na página da empresa, "
                 "no navegador. O OnSafe não vê a sua senha.", T.TINTA, 13, wraplength=self.larg, justify="left"
                 ).pack(anchor="w", padx=6)
        if self.cv.fase != "escolher":
            return
        for p in R.PROVEDORES.values():
            cartao = ctk.CTkFrame(self.meio, fg_color=T.CAMPO, corner_radius=9, border_width=1, border_color=T.BORDA)
            cartao.pack(fill="x", padx=4, pady=(12, 0))
            T.rotulo(cartao, p.nome, T.TINTA, 16, "bold", height=22).pack(anchor="w", padx=14, pady=(12, 0))
            T.rotulo(cartao, f"da {p.empresa}" if p.instalado() else
                     f"da {p.empresa} · baixa {p.tamanho} MB na primeira vez", T.FRACO, 12, height=18
                     ).pack(anchor="w", padx=14)
            T.botao(cartao, f"Conectar o {p.nome}", lambda k=p.chave: self.cv.conectar(k), "primario"
                    ).pack(fill="x", padx=14, pady=(8, 14))
        T.rotulo(self.meio, "O pedido e o código do OnSafe vão para a empresa escolhida. Não escreva senha nem dado "
                 "pessoal na conversa.", T.FRACO, 12, wraplength=self.larg, justify="left"
                 ).pack(anchor="w", padx=6, pady=(14, 0))

    def _vazio(self):
        T.rotulo(self.meio, "O que você quer mudar?", T.TINTA, 17, "semi", anchor="w").pack(anchor="w", padx=6, pady=(8, 4))
        T.rotulo(self.meio, "Escreva do seu jeito. O Robô muda uma cópia, você vê como ficou e só depois envia para "
                 "todos.", T.TINTA, 13, wraplength=self.larg, justify="left").pack(anchor="w", padx=6)
        T.rotulo(self.meio, "EXEMPLOS", T.FRACO, 10.5, "semi", height=14).pack(anchor="w", padx=6, pady=(16, 2))
        for ex in EXEMPLOS:
            b = botao_claro(self.meio, ex, lambda t=ex: self._exemplo(t), anchor="w")
            b._text_label.configure(wraplength=int((self.larg - 24) * T.ESCALA), justify="left")
            b.pack(fill="x", padx=4, pady=(6, 0))

    def _exemplo(self, texto):
        if self._tem_texto():
            self.texto.delete("1.0", "end")
            self.texto.insert("1.0", texto)
            self.texto.focus_set()

    # ── o pé, conforme a fase ──
    def _frase_passo(self) -> str:
        c = self.cv
        if c.fase == "instalando":
            return f"Baixando o programa oficial: {c.fracao * 100:.0f}%"
        if c.fase == "entrando":
            return "Entre na sua conta na página que abriu no navegador."
        return (c.passo or "Trabalhando") + "…"

    def _erro(self):
        if self.cv.erro:
            T.rotulo(self.pe, self.cv.erro, T.PROIB, 12.5, wraplength=self.larg + 10, justify="left", anchor="w"
                     ).pack(anchor="w", padx=4, pady=(4, 6))

    def _pe_escolher(self):
        self._erro()

    def _pe_ocupado(self):
        c = self.cv
        self.lb_passo = T.rotulo(self.pe, self._frase_passo(), T.OBRIG, 13, "semi", wraplength=self.larg + 10,
                                 justify="left", anchor="w")
        self.lb_passo.pack(anchor="w", padx=4, pady=(4, 4))
        self.barra = ctk.CTkProgressBar(self.pe, height=8, progress_color=T.OBRIG, fg_color=T.LINHA)
        self.barra.pack(fill="x", padx=4, pady=(0, 8))
        if c.fase == "instalando":
            self.barra.set(c.fracao)
        else:
            self.barra.configure(mode="indeterminate")
            self.barra.start()
        if c.fase == "entrando":
            cod = ctk.CTkFrame(self.pe, fg_color="transparent")
            cod.pack(fill="x", padx=4, pady=(0, 8))
            campo = T.campo(cod, height=34, font=T.fonte(13), placeholder_text="A página mostrou um código? Cole aqui")
            campo.pack(side="left", fill="x", expand=True)

            def mandar():
                c.colar_codigo(campo.get())
                campo.delete(0, "end")
            botao_claro(cod, "Usar", mandar, width=60, height=34).pack(side="left", padx=(6, 0))
        if c.fase not in ("enviando", "publicando"):
            T.botao(self.pe, "Parar" if c.fase in ("trabalhando", "conferindo") else "Cancelar", c.parar
                    ).pack(fill="x", padx=4)

    def _caixa(self, dica: str):
        self._erro()
        q = ctk.CTkFrame(self.pe, fg_color=T.CAMPO, corner_radius=9, border_width=2, border_color=T.BORDA)
        q.pack(fill="x")
        T.rotulo(q, dica, T.FRACO, 11.5, height=16).pack(anchor="w", padx=12, pady=(6, 0))
        self.texto = ctk.CTkTextbox(q, height=70, fg_color=T.CAMPO, text_color=T.TINTA, font=T.fonte(13.5),
                                    wrap="word", border_width=0)
        self.texto.pack(fill="x", padx=6)
        b = ctk.CTkFrame(q, fg_color="transparent")
        b.pack(fill="x", padx=8, pady=(0, 8))
        T.botao(b, "Pedir", self._pedir, "normal" if self.cv.fase == "pronto" else "primario", width=90, height=32
                ).pack(side="right")
        if self.cv.arquivos and self.cv.fase == "livre":  # sobrou uma mudança que não passou na conferência
            T.botao(b, "Descartar mudança", self._descartar, "perigo", width=140, height=32).pack(side="left")
        elif self.cv.mensagens and self.cv.fase != "pronto":
            botao_claro(b, "Conversa nova", self.cv.conversa_nova, width=116, height=32).pack(side="left")
        self.texto.bind("<Return>", self._enter)

    def _enter(self, ev):
        if ev.state & 0x0001:  # Shift + Enter: linha nova
            return None
        self._pedir()
        return "break"

    def _pedir(self):
        t = self.texto.get("1.0", "end").strip()
        if t:
            self.texto.delete("1.0", "end")
            self.cv.pedir(t, self.app.sessao)

    def _pe_livre(self):
        self._caixa("O que você quer mudar no OnSafe?")

    def _pe_pronto(self):
        n = len(self.cv.arquivos)
        cartao = ctk.CTkFrame(self.pe, fg_color=T.REALCE, corner_radius=9)
        cartao.pack(fill="x", pady=(2, 8))
        T.rotulo(cartao, "A mudança está pronta", T.TINTA, 14.5, "semi", height=20).pack(anchor="w", padx=12, pady=(10, 0))
        T.rotulo(cartao, "Todas as telas abriram sem erro · " + ("1 arquivo mudou" if n == 1 else
                                                                      f"{n} arquivos mudaram"),
                 T.FRACO, 12, height=18).pack(anchor="w", padx=12)
        l1 = ctk.CTkFrame(cartao, fg_color="transparent")
        l1.pack(fill="x", padx=12, pady=(8, 0))
        T.botao(l1, "Ver como ficou", self._previa).pack(side="left", fill="x", expand=True, padx=(0, 6))
        T.botao(l1, "Descartar", self._descartar, "perigo", width=100).pack(side="left")
        T.botao(cartao, "Enviar para todos", self._enviar, "verde").pack(fill="x", padx=12, pady=(8, 12))
        self._caixa("Quer ajustar alguma coisa?")

    def _pe_publicada(self):
        self._erro()
        l1 = ctk.CTkFrame(self.pe, fg_color="transparent")
        l1.pack(fill="x", pady=(2, 8))
        T.botao(l1, "Abrir Atualizações", lambda: self.app.mostrar("atualizacoes"), "primario"
                ).pack(side="left", fill="x", expand=True, padx=(0, 6))
        T.botao(l1, "Desfazer", self._desfazer, "perigo", width=100).pack(side="left")
        self.cv.erro, erro = "", self.cv.erro
        self._caixa("Quer mudar mais alguma coisa?")
        self.cv.erro = erro

    # ── ações com pergunta antes ──
    def _previa(self):
        try:
            R.abrir_previa()
        except OSError:
            Confirmar(self.app, "Prévia", "Não consegui abrir a prévia.", "Tente de novo.", "Fechar", None, T.PROIB)

    def _descartar(self):
        Confirmar(self.app, "Descartar", "Descartar esta mudança?", "O programa continua como está. Não dá para "
                  "recuperar o que o Robô fez.", "Descartar", self.cv.descartar, T.PROIB)

    def _enviar(self):
        Confirmar(self.app, "Enviar para todos", "Enviar esta mudança para todos?", "A nuvem confere e publica uma "
                  "versão nova. Cada pessoa recebe em Atualizações. Fica registrado que foi você.", "Enviar",
                  lambda: self.cv.enviar(self.app.sessao), T.SEG)

    def _desfazer(self):
        Confirmar(self.app, "Desfazer", "Voltar como era antes?", "A nuvem publica uma versão nova sem esta mudança.",
                  "Desfazer", lambda: self.cv.desfazer(self.app.sessao), T.PROIB)

    def _ver_conta(self):
        p = self.cv.prov
        Confirmar(self.app, "Conta do Robô", f"Você está usando o {p.nome}.", "Para usar outra conta ou trocar entre "
                  "ChatGPT e Claude, saia desta. A saída vale só para o OnSafe.", "Trocar de conta",
                  self.cv.desconectar, T.OBRIG)

    def _ver_instrucoes(self):
        JanelaInstrucoes(self.app)


class JanelaInstrucoes(_Janela):
    """O que o administrador quer que o Robô siga sempre. Soma com a memória do projeto (robo-instrucoes.md)."""

    def __init__(self, app):
        super().__init__(app, "Instruções do Robô", T.OBRIG)
        T.rotulo(self.c, "O Robô segue isto em todo pedido.", T.TINTA, 15.5, "semi").pack(anchor="w")
        T.rotulo(self.c, "Ele já conhece o OnSafe, as decisões do projeto, o banco no Supabase e o site na Vercel. "
                 "Escreva aqui só o que for a mais. Vale neste computador.", T.TINTA, 13, wraplength=430,
                 justify="left").pack(anchor="w", pady=(6, 10))
        self.t = ctk.CTkTextbox(self.c, width=440, height=200, fg_color=T.CAMPO, text_color=T.TINTA, wrap="word",
                                font=T.fonte(13.5), border_width=2, border_color=T.BORDA)
        self.t.insert("1.0", R.minhas_instrucoes())
        self.t.pack()
        self.pe("Salvar", self._salvar)

    def _salvar(self):
        R.salvar_instrucoes(self.t.get("1.0", "end"))
        self.destroy()
