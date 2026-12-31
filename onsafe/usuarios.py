"""
Página Usuários (só para administrador): liberar cadastros, mudar o acesso, gerar senha provisória e tirar o acesso.

Quem manda é a nuvem: cada função (cadastros, aprovar, desligar, redefinir_senha, em nuvem.Sessao) confere lá
no banco se a pessoa é administradora. Esconder a página de quem não é serve só para não confundir.

Visual: seção 12 do guia-de-estilo-J.md, da Kara (desenhos j-usuarios e j-usuarios-janelas).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import tkinter as tk
from datetime import datetime, timedelta

import customtkinter as ctk

from onsafe import tema as T
from onsafe.comum import registrar_erro
from onsafe.entrada import _DialogoConta
from onsafe.telas import Pagina

PAPEIS = {"membro": "Equipe", "admin": "Administrador"}
EXPLICA = {"membro": "Vê todas as telas, busca na OnSafety e marca à mão.",
           "admin": "Faz tudo da equipe e também libera, muda e tira o acesso das pessoas."}
FILTROS = (("todos", "Todos"), ("pendente", "Esperando"), ("ativo", "Ativos"), ("desligado", "Sem acesso"))
COLUNAS = (("Pessoa", 32), ("Função", 30), ("Acesso", 16), ("Situação", 19), ("Último acesso", 17), ("", 10))
SITUACAO = {"ativo": ("no_prazo", "Ativo"), "pendente": ("atraso", "Esperando"),
            "desligado": ("pendente", "Sem acesso")}  # símbolo da Rotina (T.simbolo) e a palavra ao lado
MAX_PEDIDOS = 3


def quando(iso: str | None) -> str:
    """Data da nuvem (hora de Londres) na hora deste computador."""
    if not iso:
        return "nunca entrou"
    d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if d.tzinfo:
        d = d.astimezone()
    hoje = datetime.now().date()
    if d.date() == hoje:
        return f"hoje às {d:%H:%M}"
    if d.date() == hoje - timedelta(days=1):
        return f"ontem às {d:%H:%M}"
    return f"{d:%d/%m} às {d:%H:%M}" if d.year == hoje.year else f"{d:%d/%m/%Y}"


def iniciais(nome: str) -> str:
    p = (nome or "?").split() or ["?"]
    return (p[0][0] + (p[-1][0] if len(p) > 1 else "")).upper()


def papel_de(u: dict) -> str:
    return "admin" if u.get("papel") == "admin" else "membro"


def nome_de(u: dict) -> str:
    return u.get("nome") or u.get("email") or "sem nome"


def na_nuvem(janela, fazer, depois, contexto: str):
    """Roda fazer() fora da tela (para não travar) e chama depois(resposta, frase_do_erro)."""
    from onsafe import nuvem
    res = {}

    def trabalho():
        try:
            res["ok"] = fazer()
        except nuvem.ErroNuvem as e:
            res["erro"] = str(e)
        except Exception as e:  # noqa: BLE001
            registrar_erro(e, contexto)
            res["erro"] = "Não consegui falar com a nuvem. Confira a internet e tente de novo."

    t = threading.Thread(target=trabalho, daemon=True)
    t.start()

    def olhar():
        if not janela.winfo_exists():
            return
        if t.is_alive():
            janela.after(80, olhar)
        else:
            depois(res.get("ok"), res.get("erro"))

    janela.after(80, olhar)


# ── peças do desenho ──

def botao_claro(mestre, texto, comando, **kw):
    """Botão de contorno fino e cinza, para as ações secundárias."""
    b = T.botao(mestre, texto, comando, **kw)
    b.configure(border_width=1, border_color=T.NA)
    return b


def linha_fina(mestre, cor=None, altura=1):
    # tk.Frame: o quadro do CustomTkinter não aparece com 1 ponto de altura
    return tk.Frame(mestre, bg=cor or T.LINHA, height=altura, bd=0)


def pessoa(mestre, nome, detalhe, admin=False, cor=None):
    """Bolinha com as iniciais (contorno = Equipe, azul cheia = Administrador), nome e detalhe."""
    fr = ctk.CTkFrame(mestre, fg_color="transparent")
    bola = ctk.CTkFrame(fr, width=36, height=36, corner_radius=18, border_width=0 if admin else 2,
                        border_color=T.TINTA, fg_color=T.OBRIG if admin else T.CHAPA)
    bola.pack(side="left", padx=(0, 12))
    ctk.CTkLabel(bola, text=iniciais(nome), width=22, height=18, fg_color="transparent", font=T.fonte(13, "bold"),
                 text_color="white" if admin else cor or T.TINTA).place(relx=0.5, rely=0.5, anchor="center")
    tx = ctk.CTkFrame(fr, fg_color="transparent")
    tx.pack(side="left", fill="x", expand=True)
    T.rotulo(tx, nome, cor or T.TINTA, 14.5, "semi", height=18, anchor="w").pack(fill="x")
    T.rotulo(tx, detalhe, T.FRACO, 12.5, height=16, anchor="w").pack(fill="x")
    return fr


class Escolha(ctk.CTkFrame):
    """Opções lado a lado, todas à vista; a marcada fica azul."""

    def __init__(self, mestre, opcoes, valor, ao_mudar=None):
        super().__init__(mestre, fg_color=T.CHAPA, corner_radius=8, border_width=1, border_color=T.BORDA)
        self.ao_mudar = ao_mudar
        self.bts = {}
        for i, (chave, texto) in enumerate(opcoes):
            letra = T.fonte(13.5, "semi")
            b = ctk.CTkButton(self, text=texto, width=letra.measure(texto) + 26, height=28, corner_radius=6, font=letra,
                              command=lambda c=chave: self._clicou(c))
            b.pack(side="left", padx=(4 if i == 0 else 0, 4), pady=4)
            self.bts[chave] = b
        self.marcar(valor)

    def _clicou(self, chave):
        self.marcar(chave)
        if self.ao_mudar:
            self.ao_mudar(chave)

    def marcar(self, valor):
        self.valor = valor
        for chave, b in self.bts.items():
            ligado = chave == valor
            b.configure(fg_color=T.OBRIG if ligado else T.CHAPA, text_color="white" if ligado else T.TINTA,
                        hover_color=T.OBRIG if ligado else T.HOVER)


class PaginaUsuarios(Pagina):
    titulo = "Usuários"

    def __init__(self, mestre, app):
        super().__init__(mestre, app)
        self.lista: list[dict] | None = None
        self.erro = ""
        self.filtro = "todos"
        self._carregando = self._ler_de_novo = False
        self._ocupada = False
        self.lida = ""
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self.pedidos = ctk.CTkFrame(self, fg_color="transparent")
        self.pedidos.grid(row=0, column=0, sticky="ew")
        placa = T.Placa(self, "Quem usa o Performance SST", T.SEG)
        placa.grid(row=1, column=0, sticky="nsew")
        barra = ctk.CTkFrame(placa, fg_color="transparent")
        barra.pack(fill="x", padx=18, pady=(12, 4))
        self.filtros = ctk.CTkFrame(barra, fg_color="transparent", height=36)
        self.filtros.pack(side="left")
        caixa = ctk.CTkFrame(barra, fg_color=T.CAMPO, border_width=1, border_color=T.NA, corner_radius=7)
        caixa.pack(side="right")
        S = T.ESCALA
        lupa = tk.Canvas(caixa, width=16 * S, height=16 * S, bg=T.CAMPO, highlightthickness=0, bd=0)
        lupa.create_oval(2 * S, 2 * S, 11 * S, 11 * S, outline=T.FRACO, width=1.8 * S)
        lupa.create_line(10 * S, 10 * S, 14.5 * S, 14.5 * S, fill=T.FRACO, width=1.8 * S)
        lupa.pack(side="left", padx=(12, 4))
        self.busca = T.campo(caixa, width=290, height=32, border_width=0, font=T.fonte(13.5),
                             placeholder_text="Procurar por nome, e-mail ou função", placeholder_text_color=T.FRACO)
        self.busca.pack(side="left", padx=(0, 6), pady=2)
        self.busca.bind("<KeyRelease>", lambda e: self._linhas())
        cab = ctk.CTkFrame(placa, fg_color="transparent")
        cab.pack(fill="x", padx=(18, 24))
        self._colunas(cab)
        for i, (nome, _) in enumerate(COLUNAS):
            T.rotulo(cab, nome, T.TINTA, 13, "semi", anchor="w").grid(row=0, column=i, sticky="ew", padx=(0, 10))
        linha_fina(placa, T.TINTA, 2).pack(fill="x", padx=(18 * S, 24 * S), pady=(4, 0))
        self.rolar = ctk.CTkScrollableFrame(placa, fg_color="transparent", corner_radius=0)
        self.rolar.pack(fill="both", expand=True, padx=(12, 4), pady=(0, 8))
        for w in (self.rolar._parent_canvas, self.rolar):  # muda a janela ou muda o tamanho da lista
            tk.Misc.bind(w, "<Configure>", lambda e: self.after_idle(self._barra_rolagem), add="+")

    def limpar_busca(self):
        if self.busca.get():
            self.busca.delete(0, "end")
        self.busca.configure(placeholder_text="Procurar por nome, e-mail ou função")  # faz a dica voltar

    def _barra_rolagem(self):
        """A barra de rolagem só aparece quando a lista não cabe (o lugar dela fica, para nada pular)."""
        if not self.rolar.winfo_exists():
            return
        cabe = self.rolar.winfo_reqheight() <= self.rolar._parent_canvas.winfo_height()
        self.rolar.configure(scrollbar_button_color=T.CHAPA if cabe else T.NA,
                             scrollbar_button_hover_color=T.CHAPA if cabe else T.FRACO)

    @staticmethod
    def _colunas(fr):
        for i, (_, peso) in enumerate(COLUNAS):
            fr.grid_columnconfigure(i, weight=peso, uniform="u", minsize=90 if i == len(COLUNAS) - 1 else 0)

    def cabecalho(self, frame):
        botao_claro(frame, "Atualizar lista", self.carregar, width=120).pack(side="right")
        self.lb_lida = T.rotulo(frame, self.lida, T.FRACO, 13)
        self.lb_lida.pack(side="right", padx=(0, 12))

    def legenda(self, frame):
        for papel, texto in (("membro", "vê tudo e marca à mão"), ("admin", "também cuida dos usuários")):
            T.rotulo(frame, PAPEIS[papel], T.TINTA, 13, "semi").pack(side="left", padx=(0, 8))
            T.rotulo(frame, texto, T.TINTA, 13).pack(side="left", padx=(0, 24))

    # ── dados ──
    def esquecer(self):
        """Saiu da conta: a lista de pessoas não fica guardada na tela."""
        self.lista, self.erro, self.filtro, self.lida = None, "", "todos", ""
        self.limpar_busca()
        self._desenhar()

    def atualizar(self):
        self._desenhar()
        self.carregar()

    def carregar(self):
        s = self.app.sessao
        if s is None:
            return
        if self._carregando:  # a leitura em andamento pode ser de antes da mudança: lê outra vez no fim
            self._ler_de_novo = True
            return
        self._carregando = True

        def depois(lista, erro):
            self._carregando = False
            de_novo, self._ler_de_novo = self._ler_de_novo, False
            if self.app.sessao is not s:  # saiu ou trocou de conta enquanto carregava
                if self.app.e_admin():
                    self.carregar()
                return
            self.erro = erro or ""
            if erro is None:
                self.lista = lista or []
                self.lida = f"lista lida às {datetime.now():%H:%M}"
                if self.app.atual is self:
                    self.lb_lida.configure(text=self.lida)
                self._guardar_pendentes()
            self._desenhar()
            if de_novo:
                self.carregar()

        na_nuvem(self, s.cadastros, depois, "lista de usuários")

    def _guardar_pendentes(self):
        """Mesmo registro que a sincronia faz: o número do menu e o aviso perto do relógio leem daqui."""
        from onsafe import banco, sincronia
        nomes = [{"usuario": u.get("usuario"), "nome": nome_de(u)} for u in self.lista
                 if u.get("situacao") == "pendente"]
        try:
            con = banco.conectar()
            try:
                with con:
                    sincronia.gravar_estado(con, "cadastros_pendentes", json.dumps(nomes, ensure_ascii=False))
            finally:
                con.close()
        except sqlite3.Error as e:
            registrar_erro(e, "guardar cadastros pendentes")
        self.app.selo_usuarios(len(nomes))

    def _fazer(self, acao, pronto: str):
        """Executa uma mudança, conta como foi no topo e lê a lista de novo."""
        if self._ocupada:
            return
        self._ocupada = True
        self.app.status("Salvando…", T.OBRIG)

        def depois(_, erro):
            self._ocupada = False
            if erro:
                self.app.status("Não deu certo.", T.PROIB)
                Confirmar(self.app, "Não deu certo", erro, "", "Fechar", None, T.PROIB)
            else:
                self.app.status(pronto, T.SEG)
            self.carregar()

        na_nuvem(self, acao, depois, "mudar usuário")

    def eu(self, u: dict) -> bool:
        s = self.app.sessao
        return s is not None and (u.get("email") or "").lower() == (s.email or "").lower()

    # ── desenho ──
    def _esperando(self) -> list[dict]:
        return [u for u in self.lista or [] if u.get("situacao") == "pendente"]

    def _desenhar(self):
        for w in self.pedidos.winfo_children():
            w.destroy()
        espera = self._esperando()
        if espera:
            self._placa_pedidos(espera)
        else:
            # quadro vazio não encolhe sozinho no Tk
            self.pedidos.configure(height=1)
        self._linhas()

    def _placa_pedidos(self, espera):
        n = len(espera)
        p = T.Placa(self.pedidos, "Esperando liberação", T.OBRIG,
                    "1 pessoa pediu acesso" if n == 1 else f"{n} pessoas pediram acesso")
        p.pack(fill="x", pady=(0, 12))
        for i, u in enumerate(espera[:MAX_PEDIDOS]):
            if i:
                linha_fina(p).pack(fill="x", padx=18 * T.ESCALA)
            ln = ctk.CTkFrame(p, fg_color="transparent")
            ln.pack(fill="x", padx=18, pady=12)
            ln.grid_columnconfigure(0, weight=1)
            pessoa(ln, nome_de(u), " · ".join(x for x in (u.get("email"), u.get("funcao")) if x)
                   ).grid(row=0, column=0, sticky="ew")
            T.rotulo(ln, f"pediu {quando(u.get('criado_em'))}", T.FRACO, 13, width=190, anchor="w"
                     ).grid(row=0, column=1, padx=(12, 22))
            T.rotulo(ln, "Entra como", T.TINTA, 13).grid(row=0, column=2, padx=(0, 10))
            papel = Escolha(ln, PAPEIS.items(), "membro")
            papel.grid(row=0, column=3, padx=(0, 22))
            T.botao(ln, "Liberar", lambda u=u, e=papel: self.liberar(u, e.valor), "verde", width=80
                    ).grid(row=0, column=4, padx=(0, 8))
            T.botao(ln, "Recusar", lambda u=u: self.recusar(u), "perigo", width=84).grid(row=0, column=5)
        if n > MAX_PEDIDOS:
            T.rotulo(p, f"Mais {n - MAX_PEDIDOS} na lista de baixo", T.FRACO, 12.5).pack(anchor="w", padx=18,
                                                                                         pady=(0, 10))

    def _filtrar(self, chave):
        self.filtro = chave
        self._linhas()

    def _na_tabela(self) -> list[dict]:
        """Quem espera já está na placa de cima; só entra na tabela quando não coube lá.
        Ordem: a própria conta, administradores, equipe e, no fim, quem está sem acesso."""
        muitos = len(self._esperando()) > MAX_PEDIDOS
        gente = [u for u in self.lista or [] if muitos or u.get("situacao") != "pendente"]
        ordem = {"pendente": 1, "ativo": 2}
        return sorted(gente, key=lambda u: (0 if self.eu(u) else ordem.get(u.get("situacao"), 3),
                                            papel_de(u) != "admin", nome_de(u).lower()))

    def _linhas(self):
        for w in (*self.rolar.winfo_children(), *self.filtros.winfo_children()):
            w.destroy()
        gente = self._na_tabela()
        opcoes = []
        for chave, texto in FILTROS:
            n = len(gente) if chave == "todos" else sum(u.get("situacao") == chave for u in gente)
            if chave != "pendente" or n:
                opcoes.append((chave, f"{texto} · {n}"))
        if self.filtro not in dict(opcoes):
            self.filtro = "todos"
        Escolha(self.filtros, opcoes, self.filtro, self._filtrar).pack()
        if self.erro:
            T.rotulo(self.rolar, self.erro, T.PROIB, 13.5, wraplength=700, justify="left").pack(anchor="w", padx=6,
                                                                                              pady=12)
        elif self.lista is None:
            T.rotulo(self.rolar, "Lendo a lista na nuvem…", T.FRACO, 13.5).pack(anchor="w", padx=6, pady=12)
        t = self.busca.get().strip().lower()
        vis = [u for u in gente if self.filtro in ("todos", u.get("situacao"))
               and t in " ".join(str(u.get(k) or "") for k in ("nome", "email", "funcao")).lower()]
        if self.lista is not None and not vis and not self.erro:
            T.rotulo(self.rolar, "Ninguém aqui com esse filtro.", T.FRACO, 13.5).pack(anchor="w", padx=6, pady=12)
        for i, u in enumerate(vis):
            if i:
                linha_fina(self.rolar).pack(fill="x", padx=6 * T.ESCALA)
            self._linha(u)
        self.after_idle(self._barra_rolagem)

    def _linha(self, u):
        ln = ctk.CTkFrame(self.rolar, fg_color="transparent")
        ln.pack(fill="x", padx=6, pady=7)
        self._colunas(ln)
        sou_eu, sit = self.eu(u), u.get("situacao")
        cor = T.TINTA if sit in ("ativo", "pendente") else T.FRACO
        admin = sit == "ativo" and papel_de(u) == "admin"
        pessoa(ln, nome_de(u), "sua conta" if sou_eu else u.get("email") or "", admin, cor
               ).grid(row=0, column=0, sticky="ew", padx=(0, 10))
        textos = {1: u.get("funcao") or "—", 2: PAPEIS[papel_de(u)] if sit == "ativo" else "—",
                  4: "agora" if sou_eu else quando(u.get("ultimo_acesso"))}
        for col, texto in textos.items():
            T.rotulo(ln, texto, cor, 13.5, anchor="w").grid(row=0, column=col, sticky="ew", padx=(0, 10))
        simbolo, palavra = SITUACAO.get(sit, SITUACAO["desligado"])
        fs = ctk.CTkFrame(ln, fg_color="transparent")
        fs.grid(row=0, column=3, sticky="w")
        S = T.ESCALA
        cv = tk.Canvas(fs, width=28 * S, height=28 * S, bg=T.CHAPA, highlightthickness=0, bd=0)
        T.simbolo(cv, 14 * S, 14 * S, simbolo, S)
        cv.pack(side="left", padx=(0, 8))
        T.rotulo(fs, palavra, cor, 13.5).pack(side="left")
        if sou_eu:  # a própria conta muda em Configurações › Minha conta
            T.rotulo(ln, "você", T.FRACO, 12.5).grid(row=0, column=5, sticky="e")
        else:
            botao_claro(ln, "Mudar" if sit == "ativo" else "Liberar", lambda: DialogoUsuario(self, u), width=74
                        ).grid(row=0, column=5, sticky="e")

    # ── ações (pai: a janela Mudar acesso, que fecha só depois do sim) ──
    def liberar(self, u, papel, pai=None):
        nome, s = nome_de(u), self.app.sessao
        ativo = u.get("situacao") == "ativo"
        pronto = f"{nome} agora é {'administrador(a)' if papel == 'admin' else 'da equipe'}." if ativo else \
            f"{nome} já pode usar o Performance SST."

        def fazer():
            if pai is not None:
                pai.destroy()
            self._fazer(lambda: s.aprovar(u["usuario"], papel), pronto)

        if papel == "admin":
            Confirmar(self.app, "Acesso de administrador", f"Dar acesso de administrador a {nome}?",
                      "Administrador pode liberar e tirar o acesso de qualquer pessoa, inclusive o seu.",
                      "Dar acesso", fazer, T.OBRIG, pai)
        else:
            fazer()

    def recusar(self, u, pai=None):
        nome = nome_de(u)
        self._desligar(u, "Recusar pedido", f"Recusar o pedido de {nome}?",
                       "A pessoa não entra no Performance SST. Dá para liberar depois, em Sem acesso.", "Recusar",
                       f"Pedido de {nome} recusado.", pai)

    def tirar_acesso(self, u, pai=None):
        nome = nome_de(u)
        self._desligar(u, "Tirar o acesso", f"Tirar o acesso de {nome}?",
                       "A conta sai do Performance SST em todos os computadores. O que a pessoa marcou nas obras continua salvo.",
                       "Tirar o acesso", f"{nome} ficou sem acesso.", pai)

    def _desligar(self, u, titulo, pergunta, texto, acao, pronto, pai):
        s = self.app.sessao

        def fazer():
            if pai is not None:
                pai.destroy()
            self._fazer(lambda: s.desligar(u["usuario"]), pronto)

        Confirmar(self.app, titulo, pergunta, texto, acao, fazer, T.PROIB, pai)


class _Janela(_DialogoConta):
    def pe(self, texto, comando, tipo="primario", outro="Cancelar", ao_outro=None):
        """Os dois botões do pé: a ação à direita e o outro (Cancelar) à esquerda dela."""
        b = ctk.CTkFrame(self.c, fg_color="transparent")
        b.pack(fill="x", pady=(16, 0))
        self.bt = T.botao(b, texto, comando, "primario" if tipo == "vermelho" else tipo, width=74)
        if tipo == "vermelho":
            self.bt.configure(fg_color=T.PROIB, hover_color="#b0141a")
        self.bt.pack(side="right")
        if outro:
            self.bt_outro = botao_claro(b, outro, ao_outro or self.destroy, width=74)
            self.bt_outro.pack(side="right", padx=(0, 8))
        from onsafe.telas import centralizar
        centralizar(self, self.app)
        self.after(120, self._na_frente)

    def _na_frente(self):
        if self.winfo_exists():
            self.lift()
            self.focus_set()
            self.grab_set()


class Confirmar(_Janela):
    """Pergunta no visual do programa. O botão repete a ação. Sem fazer, é só um recado com Fechar."""

    def __init__(self, app, titulo, pergunta, texto, acao, fazer, cor, pai=None):
        super().__init__(app, titulo, cor)
        self.pai, self.fazer = pai, fazer
        T.rotulo(self.c, pergunta, T.TINTA, 15.5, "semi", wraplength=330, justify="left").pack(anchor="w")
        if texto:
            T.rotulo(self.c, texto, T.TINTA, 13.5, wraplength=330, justify="left").pack(anchor="w", pady=(10, 0))
        if fazer is None:
            self.pe(acao, self.destroy, outro="")
        else:
            self.pe(acao, self._sim, {T.PROIB: "vermelho", T.SEG: "verde"}.get(cor, "primario"))

    def _sim(self):
        self.destroy()
        self.fazer()

    def destroy(self):
        super().destroy()
        if self.pai is not None and self.pai.winfo_exists():
            self.pai._na_frente()


class DialogoUsuario(_Janela):
    """Botão Mudar (ou Liberar): Equipe ou Administrador, senha provisória e tirar o acesso."""

    def __init__(self, pagina: PaginaUsuarios, u: dict):
        ativo = u.get("situacao") == "ativo"
        super().__init__(pagina.app, "Mudar acesso" if ativo else "Liberar acesso", T.OBRIG)
        self.pagina, self.u, self.ativo = pagina, u, ativo
        admin = ativo and papel_de(u) == "admin"
        pessoa(self.c, nome_de(u), " · ".join(x for x in (u.get("email"), u.get("funcao")) if x), admin
               ).pack(fill="x", pady=(0, 6))
        self.papel = tk.StringVar(value="admin" if admin else "membro")
        self.cartoes = {papel: self._cartao(papel) for papel in PAPEIS}
        self.papel.trace_add("write", lambda *_: self._marcar())
        self._marcar()
        if ativo:
            self._ajuda("Esqueceu a senha?", "Cria uma senha provisória.",
                        lambda m: botao_claro(m, "Gerar senha", self._senha, width=108))
            linha_fina(self.c).pack(fill="x")
            self._ajuda("Saiu da equipe?", "Dá para liberar de novo depois.",
                        lambda m: T.botao(m, "Tirar o acesso", lambda: pagina.tirar_acesso(u, self), "perigo", width=120))
        elif u.get("situacao") == "pendente":
            self._ajuda("Não conhece a pessoa?", "Dá para liberar depois.",
                        lambda m: T.botao(m, "Recusar", lambda: pagina.recusar(u, self), "perigo", width=84))
        self.lb = T.rotulo(self.c, "", T.PROIB, 12.5, wraplength=390, justify="left", height=1)
        self.lb.pack(anchor="w")
        self.pe("Salvar" if ativo else "Liberar", self._salvar, "primario" if ativo else "verde")

    def _cartao(self, papel):
        fr = ctk.CTkFrame(self.c, fg_color="transparent", corner_radius=8, border_width=1, border_color=T.BORDA)
        fr.pack(fill="x", pady=(10, 0))
        ctk.CTkRadioButton(fr, text=PAPEIS[papel], variable=self.papel, value=papel, font=T.fonte(14.5, "semi"),
                           text_color=T.TINTA, fg_color=T.letra(T.OBRIG), hover_color=T.letra(T.OBRIG),
                           border_color=T.FRACO, radiobutton_width=18, radiobutton_height=18,
                           border_width_unchecked=2, border_width_checked=5
                           ).pack(anchor="w", padx=14, pady=(10, 0))
        lb = T.rotulo(fr, EXPLICA[papel], T.FRACO, 12.5, width=350, wraplength=330, justify="left", anchor="w")
        lb.pack(anchor="w", padx=(40, 14), pady=(0, 10))
        for w in (fr, lb):  # o cartão inteiro é clicável
            w.bind("<Button-1>", lambda e: self.papel.set(papel))
        return fr

    def _marcar(self):
        for papel, fr in self.cartoes.items():
            ligado = papel == self.papel.get()
            fr.configure(border_width=2 if ligado else 1, border_color=T.letra(T.OBRIG) if ligado else T.BORDA)

    def _ajuda(self, titulo, texto, botao):
        ln = ctk.CTkFrame(self.c, fg_color="transparent")
        ln.pack(fill="x", pady=13)
        botao(ln).pack(side="right")
        T.rotulo(ln, titulo, T.TINTA, 14, "semi", height=18, anchor="w").pack(fill="x")
        T.rotulo(ln, texto, T.FRACO, 12.5, height=16, anchor="w").pack(fill="x")

    def _salvar(self):
        papel = self.papel.get()
        if self.ativo and papel == papel_de(self.u):
            self.destroy()
            return
        self.pagina.liberar(self.u, papel, self)

    def _senha(self):
        Confirmar(self.app, "Gerar senha", f"Gerar uma senha provisória para {nome_de(self.u)}?",
                  "A senha de agora para de valer e a pessoa sai do Performance SST em todos os computadores. Ao entrar com a "
                  "provisória, ela cria uma senha nova.", "Gerar senha", self._gerar, T.OBRIG, self)

    def _gerar(self):
        s = self.app.sessao
        self.bt.configure(state="disabled")
        self.lb.configure(text="")

        def depois(senha, erro):
            if erro:
                self.bt.configure(state="normal")
                self.lb.configure(text=erro)
                return
            self.destroy()
            DialogoProvisoria(self.app, nome_de(self.u), senha)

        na_nuvem(self, lambda: s.redefinir_senha(self.u["usuario"]), depois, "senha provisória")


class DialogoProvisoria(_Janela):
    """Mostra a senha provisória uma única vez, para o administrador passar à pessoa."""

    def __init__(self, app, nome, senha):
        super().__init__(app, "Senha provisória", T.SEG)
        T.rotulo(self.c, f"Passe esta senha para {nome}:", T.TINTA, 13.5, wraplength=330, justify="left"
                 ).pack(anchor="w")
        self.e = T.campo(self.c, width=330, height=54, corner_radius=8, border_width=2, border_color=T.TINTA,
                         font=ctk.CTkFont("Consolas", 22, "bold"), justify="center")
        self.e.insert(0, senha)
        self.e.configure(state="readonly")
        self.e.pack(pady=12)
        T.rotulo(self.c, "Ela aparece só agora. Ao entrar com ela, a pessoa cria uma senha nova.", T.TINTA, 13.5,
                 wraplength=330, justify="left").pack(anchor="w")

        def copiar():
            app.clipboard_clear()
            app.clipboard_append(senha)
            self.bt_outro.configure(text="Copiada")

        self.pe("Pronto", self.destroy, outro="Copiar", ao_outro=copiar)
