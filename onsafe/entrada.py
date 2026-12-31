"""
A porta de entrada do Performance SST: Entrar, Criar conta, Termos e privacidade e os direitos da LGPD (Minha conta).

Desenho da Kara (guia-de-estilo-J.md, seção 11.3 a 11.6). A conta é obrigatória (pedido do Ismael, 24/12/2026:
"todo e qualquer dado, sempre salvar no banco de dados do supabase"), então a TelaConta cobre a janela inteira
até a pessoa entrar. Quem fala com o Supabase é o nuvem.py (Chloe); aqui só tem tela.

Partes da nuvem que esta tela usa (quando existem): cadastrar, conferir_senha, REGRAS_SENHA, VERSAO_TERMOS,
CadastroPendente, documento, esqueci_senha, sessao.precisa_aceitar, sessao.aceitar_documentos,
sessao.meus_dados, sessao.apagar_conta (ou excluir_conta), sessao.corrigir_dados. Se uma ainda não chegou,
a tela diz isso com uma frase simples, em vez de quebrar.
"""

from __future__ import annotations

import inspect
import json
import re
import threading
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox

import customtkinter as ctk

from onsafe import VERSAO
from onsafe import tema as T
from onsafe.comum import recurso, registrar_erro, salvar_config

NOME_APP = "Performance SST"
FUNCOES = ["Técnico(a) de segurança", "Engenheiro(a) de segurança", "Coordenador(a) de SSMA",
           "Estagiário(a) de segurança", "Gestor(a) de obra", "Outra função"]
ESCOLHA = "Escolha a sua função"
TENTATIVAS = 5      # erros seguidos de senha antes de esperar
ESPERA_MIN = 15     # minutos de espera depois disso

REGRAS_LOCAL = ["8 caracteres ou mais", "uma letra MAIÚSCULA", "uma letra minúscula", "um número",
                "um símbolo, como ! @ # $ %", "não pode ter o seu nome ou e-mail"]


def _nuvem():
    from onsafe import nuvem
    return nuvem


def versao_termos() -> str:
    return getattr(_nuvem(), "VERSAO_TERMOS", "2026-12-24")


def regras_senha() -> list[str]:
    return list(getattr(_nuvem(), "REGRAS_SENHA", None) or REGRAS_LOCAL)


def _conferir_local(senha: str, email: str, nome: str) -> list[str]:
    R = REGRAS_LOCAL
    falta = []
    if len(senha) < 8:
        falta.append(R[0])
    if not re.search(r"[A-ZÀ-Ý]", senha):
        falta.append(R[1])
    if not re.search(r"[a-zß-ÿ]", senha):
        falta.append(R[2])
    if not re.search(r"\d", senha):
        falta.append(R[3])
    if not re.search(r"[^\w\s]|_", senha):
        falta.append(R[4])
    baixa = senha.lower()
    partes = [email.split("@")[0]] + nome.split()
    if any(len(p) >= 3 and p.lower() in baixa for p in partes):
        falta.append(R[5])
    return falta


def conferir_senha(senha: str, email: str, nome: str) -> list[str]:
    """O que falta para a senha ser forte (lista vazia = forte). Usa a regra da nuvem quando ela existe."""
    f = getattr(_nuvem(), "conferir_senha", None)
    if f is not None:
        try:
            return list(f(senha, email, nome))
        except Exception as e:  # noqa: BLE001
            registrar_erro(e, "conferir senha")
    return _conferir_local(senha, email, nome)


def _sem_internet(e: Exception) -> bool:
    t = str(e).lower()
    return "sem conexão" in t or "internet" in t


# ───────────────────────────────────────────── pecinhas de tela

def _focar(w):
    """Põe o cursor no campo, se ele ainda existir (a tela pode ter trocado nesse meio tempo)."""
    try:
        if w.winfo_exists():
            w.focus_set()
    except tk.TclError:
        pass


def link(mestre, texto, comando, tamanho=12.5, cor=None):
    lb = ctk.CTkLabel(mestre, text=texto, text_color=T.letra(cor or T.OBRIG), cursor="hand2",
                      font=ctk.CTkFont(family="Bahnschrift SemiBold", size=int(round(tamanho)), underline=True))
    lb.bind("<Button-1>", lambda e: comando())
    return lb


def _olho(cor: str, riscado: bool, tam: int = 20) -> ctk.CTkImage:
    """Desenha o ícone de olho (aberto ou riscado) bem nítido, na cor pedida."""
    from PIL import Image, ImageDraw
    k = 8  # desenha grande e reduz: fica liso
    w = h = tam * k
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    traco = int(1.8 * k)
    caixa = (int(1.5 * k), int(5 * k), w - int(1.5 * k), h - int(5 * k))
    d.arc(caixa, 200, 340, fill=cor, width=traco)   # pálpebra de cima
    d.arc(caixa, 20, 160, fill=cor, width=traco)    # pálpebra de baixo
    cx, cy, r = w / 2, h / 2, 3.2 * k
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=cor, width=traco)  # íris
    if riscado:
        d.line((int(3 * k), int(3 * k), w - int(3 * k), h - int(3 * k)), fill=cor, width=traco)
    im = im.resize((tam * 2, tam * 2), Image.LANCZOS)
    return ctk.CTkImage(light_image=im, dark_image=im, size=(tam, tam))


def caixa_senha(mestre, **kw):
    """Campo de senha com o olhinho de mostrar / esconder dentro da borda."""
    moldura = ctk.CTkFrame(mestre, fg_color=T.CAMPO, corner_radius=6, border_width=2, border_color=T.BORDA)
    ent = ctk.CTkEntry(moldura, show="•", border_width=0, fg_color=T.CAMPO, text_color=T.TINTA,
                       font=T.fonte(14), height=kw.pop("height", 38), **kw)
    ent.pack(side="left", fill="x", expand=True, padx=(4, 0), pady=2)
    cor = T.letra(T.OBRIG)
    olhos = {"aberto": _olho(cor, False), "riscado": _olho(cor, True)}

    def trocar():
        escondida = ent.cget("show") != ""
        ent.configure(show="" if escondida else "•")
        # senha à mostra: olho riscado (clicar esconde); senha escondida: olho aberto (clicar mostra)
        bt.configure(image=olhos["riscado" if escondida else "aberto"])
        dica.configure(text="Esconder a senha" if escondida else "Mostrar a senha")

    bt = ctk.CTkButton(moldura, text="", image=olhos["aberto"], width=36, height=30, corner_radius=6,
                       fg_color="transparent", hover_color=T.HOVER, cursor="hand2", command=trocar)
    bt.pack(side="right", padx=(0, 6))
    # dica pequena ao parar o mouse em cima, para quem não reconhece o ícone
    dica = ctk.CTkLabel(moldura.winfo_toplevel(), text="Mostrar a senha", fg_color=T.TINTA,
                        text_color=T.CHAPA, corner_radius=4, font=T.fonte(11), height=22)

    def ver(_):
        x = bt.winfo_rootx() - moldura.winfo_toplevel().winfo_rootx()
        y = bt.winfo_rooty() - moldura.winfo_toplevel().winfo_rooty() + bt.winfo_height() + 4
        esc = ctk.ScalingTracker.get_widget_scaling(dica)
        dica.place(x=x / esc - 40, y=y / esc)
        dica.lift()

    bt.bind("<Enter>", ver, add="+")
    bt.bind("<Leave>", lambda _: dica.place_forget(), add="+")
    moldura.bind("<Destroy>", lambda _: dica.winfo_exists() and dica.destroy(), add="+")
    moldura.entrada = ent
    return moldura


def campo(mestre, **kw):
    kw.setdefault("height", 42)
    kw.setdefault("font", T.fonte(14))
    kw.setdefault("border_width", 2)
    return T.campo(mestre, **kw)


def marca_regra(mestre, ok: bool | None, texto: str):
    """Item da lista de regras da senha: quadrado verde com ✓ (ok) ou bolinha cinza (falta)."""
    S = T.ESCALA
    linha = ctk.CTkFrame(mestre, fg_color="transparent")
    cv = tk.Canvas(linha, width=18 * S, height=18 * S, bg=T.CHAPA, highlightthickness=0)
    if ok:
        T.retangulo_redondo(cv, 1 * S, 1 * S, 17 * S, 17 * S, 3 * S, fill=T.SEG, outline=T.SEG)
        cv.create_line(4.5 * S, 9 * S, 8 * S, 12.5 * S, 13.5 * S, 5.5 * S, fill="white", width=2 * S)
    else:
        cv.create_oval(2 * S, 2 * S, 16 * S, 16 * S, outline=T.PROIB if ok is False else T.NA, width=1.6 * S)
    cv.pack(side="left", padx=(0, 6))
    T.rotulo(linha, texto, T.TINTA if ok else T.FRACO, 12, anchor="w").pack(side="left")
    return linha


def placa_passos(mestre, titulo, cor, passos):
    p = T.Placa(mestre, titulo, cor)
    for i, (t, d) in enumerate(passos, 1):
        ln = ctk.CTkFrame(p, fg_color="transparent")
        ln.pack(fill="x", padx=18, pady=(12 if i == 1 else 4, 8))
        ctk.CTkLabel(ln, text=str(i), width=26, height=26, corner_radius=13, font=T.fonte(12, "bold"),
                     fg_color=T.SEG if i == len(passos) else T.LINHA,
                     text_color="white" if i == len(passos) else T.TINTA).pack(side="left", anchor="n", padx=(0, 12))
        tx = ctk.CTkFrame(ln, fg_color="transparent")
        tx.pack(side="left", fill="x", expand=True)
        T.rotulo(tx, t, T.TINTA, 13.5, "semi", anchor="w").pack(anchor="w")
        T.rotulo(tx, d, T.FRACO, 12, anchor="w", justify="left", wraplength=250).pack(anchor="w")
        if i < len(passos):
            ctk.CTkFrame(p, fg_color=T.LINHA, height=1).pack(fill="x", padx=18)
    ctk.CTkFrame(p, fg_color="transparent", height=6).pack()
    return p


def placa_lista(mestre, titulo, cor, itens, largura=270):
    p = T.Placa(mestre, titulo, cor)
    for i, t in enumerate(itens):
        ln = ctk.CTkFrame(p, fg_color="transparent")
        ln.pack(fill="x", padx=18, pady=(12 if i == 0 else 6, 6))
        ctk.CTkFrame(ln, fg_color=cor, width=12, height=12, corner_radius=2).pack(side="left", anchor="n",
                                                                                   pady=(4, 0), padx=(0, 12))
        T.rotulo(ln, t, T.TINTA, 12.5, anchor="w", justify="left", wraplength=largura).pack(side="left", fill="x")
        if i < len(itens) - 1:
            ctk.CTkFrame(p, fg_color=T.LINHA, height=1).pack(fill="x", padx=18)
    ctk.CTkFrame(p, fg_color="transparent", height=8).pack()
    return p


# ───────────────────────────────────────────── a tela de conta

class TelaConta(ctk.CTkFrame):
    """Cobre a janela inteira até entrar. ao_entrar(sessao, sem_internet=False) é chamado quando dá certo."""

    def __init__(self, app, ao_entrar):
        super().__init__(app, fg_color=T.PAREDE, corner_radius=0)
        self.app, self.ao_entrar = app, ao_entrar
        self._ocupado = False
        self.continuar_var = tk.BooleanVar(value=app.cfg.get("continuar_conectado", True))
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

    # ── montagem das três colunas ──
    def _limpar(self):
        for w in self.winfo_children():
            w.destroy()

    def _colunas(self, passos=None, entrar=True):
        self._limpar()
        esq = ctk.CTkFrame(self, fg_color=T.SEG, corner_radius=12, width=370, border_width=3,
                           border_color=T.CONTORNO_LOGO)
        esq.grid(row=0, column=0, sticky="nsew", padx=(18, 0), pady=14)
        esq.grid_propagate(False)
        esq.pack_propagate(False)
        self._placa_marca(esq, passos, entrar)
        meio = T.Placa(self)
        meio.grid(row=0, column=1, sticky="nsew", padx=14, pady=14)
        dir_ = ctk.CTkFrame(self, fg_color="transparent", width=360)
        dir_.grid(row=0, column=2, sticky="nsew", padx=(0, 18), pady=14)
        dir_.pack_propagate(False)
        corpo = ctk.CTkFrame(meio, fg_color="transparent")
        corpo.pack(fill="both", expand=True, padx=44, pady=(34, 20))
        return corpo, dir_

    def _placa_marca(self, esq, passos, entrar):
        c = ctk.CTkFrame(esq, fg_color="transparent")
        c.pack(fill="both", expand=True, padx=34, pady=(40, 0))
        quadro = ctk.CTkFrame(c, fg_color=T.SEG, corner_radius=10, border_width=3, border_color=T.ATEN,
                              width=78, height=78)
        quadro.pack(anchor="w")
        quadro.pack_propagate(False)
        try:
            from PIL import Image
            img = ctk.CTkImage(Image.open(recurso("marca.png")), size=(52, 52))
            ctk.CTkLabel(quadro, image=img, text="").pack(expand=True)
        except Exception:  # noqa: BLE001
            pass
        T.rotulo(c, "Performance SST", "white", 30, "bold").pack(anchor="w", pady=(18, 0))
        T.rotulo(c, "Rotina de segurança do trabalho", "white", 16, "semi").pack(anchor="w")
        T.rotulo(c, "Direcional · Regional DF", "#d9f2e3", 13).pack(anchor="w", pady=(2, 26))
        for i, t in enumerate(passos or [], 1):
            ln = ctk.CTkFrame(c, fg_color="transparent")
            ln.pack(fill="x", pady=5)
            ctk.CTkLabel(ln, text=str(i) if entrar is False else "✓", width=28, height=28, corner_radius=5,
                         fg_color="#0a6b35", text_color="white", font=T.fonte(12.5, "bold")
                         ).pack(side="left", anchor="n", padx=(0, 12))
            T.rotulo(ln, t, "white", 13.5, "semi", anchor="w", justify="left", wraplength=240).pack(side="left")
        pe = ctk.CTkFrame(esq, fg_color="transparent")
        pe.pack(side="bottom", fill="x", padx=34, pady=(0, 22))
        ctk.CTkFrame(pe, fg_color="#3a9d66", height=1).pack(fill="x", pady=(0, 12))
        T.rotulo(pe, f"Versão {VERSAO}", "white", 12).pack(side="left")
        if entrar is not None:
            ir = ctk.CTkFrame(pe, fg_color="transparent")
            ir.pack(side="right")
            T.rotulo(ir, "Já tem conta? " if entrar is False else "Ainda não tem conta? ", "white", 12
                     ).pack(side="left")
            link(ir, "Entrar" if entrar is False else "Criar conta", self.entrar if entrar is False else self.criar,
                 12, "white").pack(side="left")

    # ── conferindo a conta guardada ──
    def conferir(self):
        corpo, _ = self._colunas(["Rotina da semana das 9 obras", "Lê a OnSafety sozinho, sem abrir janela",
                                  "Avisa o que falta fazer"], None)
        T.rotulo(corpo, "Conferindo sua conta…", T.TINTA, 26, "semi").pack(anchor="w", pady=(120, 6))
        T.rotulo(corpo, "Só um instante.", T.FRACO, 13).pack(anchor="w")
        barra = ctk.CTkProgressBar(corpo, mode="indeterminate", width=320, height=8, progress_color=T.OBRIG,
                                   fg_color=T.LINHA)
        barra.pack(anchor="w", pady=(18, 0))
        barra.start()
        res = {}

        def trabalho():
            nuvem = _nuvem()
            try:
                res["s"] = nuvem.continuar()
            except Exception as e:  # noqa: BLE001
                res["erro"] = e

        self._esperar(trabalho, lambda: self._conferido(res))

    def _conferido(self, res):
        nuvem = _nuvem()
        if "s" in res:
            if res["s"] is None:
                self.entrar()
            else:
                self._depois_de_entrar(res["s"])
            return
        e = res["erro"]
        pendente = getattr(nuvem, "CadastroPendente", None)
        if pendente is not None and isinstance(e, pendente):
            self.pendente(str(e))
        elif isinstance(e, nuvem.ErroNuvem) and _sem_internet(e) and nuvem._ler_cofre():
            # sem internet, mas já entrou neste computador: deixa usar; vai para a nuvem quando voltar
            self.ao_entrar(None, sem_internet=True)
        elif isinstance(e, nuvem.ErroNuvem):
            self.entrar("Sem internet. O Performance SST precisa da internet para entrar." if _sem_internet(e) else str(e))
        else:
            registrar_erro(e, "conferir a conta")
            self.entrar("Não consegui conferir a sua conta. Entre de novo.")

    def _esperar(self, trabalho, depois):
        t = threading.Thread(target=trabalho, daemon=True)
        t.start()

        def olhar():
            if not self.winfo_exists():
                return
            if t.is_alive():
                self.after(150, olhar)
            else:
                depois()

        olhar()

    # ── Entrar ──
    def entrar(self, aviso: str = ""):
        corpo, dir_ = self._colunas(["Rotina da semana das 9 obras", "Lê a OnSafety sozinho, sem abrir janela",
                                     "Avisa o que falta fazer, perto do relógio"], True)
        caixa = ctk.CTkFrame(corpo, fg_color="transparent", width=520)
        caixa.pack(anchor="n", pady=(30, 0))
        T.rotulo(caixa, "Entrar", T.TINTA, 30, "semi").pack(anchor="w")
        T.rotulo(caixa, "Use o e-mail e a senha da sua conta do Performance SST.", T.FRACO, 12.5).pack(anchor="w",
                                                                                              pady=(0, 18))
        T.rotulo(caixa, "E-mail", T.TINTA, 13, "semi").pack(anchor="w")
        self.e_email = campo(caixa, width=520, placeholder_text="seu.nome@direcional.com.br")
        self.e_email.pack(anchor="w", pady=(4, 14))
        salvo = None
        try:
            salvo = _nuvem()._ler_cofre()
        except Exception:  # noqa: BLE001
            pass
        email_antes = self.app.cfg.get("ultimo_email") or (salvo[0] if salvo else "")
        if email_antes:
            self.e_email.insert(0, email_antes)
        T.rotulo(caixa, "Senha", T.TINTA, 13, "semi").pack(anchor="w")
        self.cx_senha = caixa_senha(caixa, width=420)
        self.cx_senha.pack(anchor="w", fill="x", pady=(4, 10))
        self.e_senha = self.cx_senha.entrada
        ln = ctk.CTkFrame(caixa, fg_color="transparent")
        ln.pack(fill="x")
        ctk.CTkCheckBox(ln, text="Continuar conectado neste computador", variable=self.continuar_var,
                        font=T.fonte(12.5), text_color=T.TINTA, fg_color=T.OBRIG, hover_color=T.OBRIG,
                        border_color=T.TINTA, checkbox_width=20, checkbox_height=20, border_width=2
                        ).pack(side="left")
        link(ln, "Esqueci a senha", self._esqueci).pack(side="right")
        self.lb_erro = T.rotulo(caixa, aviso, T.PROIB, 12.5, wraplength=520, justify="left", anchor="w")
        self.lb_erro.pack(anchor="w", fill="x", pady=(10, 4))
        self.bt_entrar = T.botao(caixa, "Entrar", self._entrar, "primario", width=520, height=44)
        self.bt_entrar.pack(anchor="w")
        sep = ctk.CTkFrame(caixa, fg_color="transparent")
        sep.pack(fill="x", pady=(18, 10))
        ctk.CTkFrame(sep, fg_color=T.LINHA, height=1).pack(side="left", fill="x", expand=True, pady=(2, 0))
        T.rotulo(sep, "  ainda não tem conta?  ", T.FRACO, 12).pack(side="left")
        ctk.CTkFrame(sep, fg_color=T.LINHA, height=1).pack(side="left", fill="x", expand=True, pady=(2, 0))
        T.botao(caixa, "Criar conta", self.criar, "normal", width=520, height=42).pack(anchor="w")
        pe = ctk.CTkFrame(corpo, fg_color="transparent")
        pe.pack(side="bottom")
        link(pe, "Termos de uso e segurança", lambda: abrir_termos(self.app, "termos"), 12).pack(side="left")
        T.rotulo(pe, "   ·   ", T.FRACO, 12).pack(side="left")
        link(pe, "Política de privacidade", lambda: abrir_termos(self.app, "privacidade"), 12).pack(side="left")

        placa_lista(dir_, "Por que precisa entrar", T.OBRIG, [
            "Tudo o que você marca no Performance SST é salvo na nuvem do Performance SST, com o seu nome.",
            "Se o computador der problema, nada se perde: é só entrar em outro.",
            "O administrador vê quem marcou o quê, e libera o acesso de cada pessoa.",
        ]).pack(fill="x")
        placa_lista(dir_, "Esqueceu a senha?", T.OBRIG, [
            "Clique em \"Esqueci a senha\" ou peça ao administrador do Performance SST para trocar.",
            f"Por segurança, depois de {TENTATIVAS} tentativas erradas o Performance SST espera {ESPERA_MIN} minutos.",
        ]).pack(fill="x", pady=(14, 0))

        self.e_email.bind("<Return>", lambda e: self.e_senha.focus_set())
        self.e_senha.bind("<Return>", lambda e: self._entrar())
        self._conferir_bloqueio()
        self.after(150, lambda: _focar(self.e_senha if email_antes else self.e_email))
        if self.app.escondido() and not getattr(self.app, "_avisou_entrar", False):
            self.app._avisou_entrar = True
            self.app._avisar("aviso_leitura", "Entre na sua conta do Performance SST",
                             "Clique aqui para abrir. Sem entrar, o Performance SST não busca a OnSafety.")

    def _bloqueado_ate(self) -> datetime | None:
        b = self.app.cfg.get("login_bloqueio")
        try:
            ate = datetime.fromisoformat(b) if b else None
        except ValueError:
            ate = None
        return ate if ate and ate > datetime.now() else None

    def _conferir_bloqueio(self):
        if not self.winfo_exists() or not hasattr(self, "bt_entrar") or not self.bt_entrar.winfo_exists():
            return
        ate = self._bloqueado_ate()
        if ate:
            self.bt_entrar.configure(state="disabled", text=f"Espere até {ate:%H:%M}")
            self.lb_erro.configure(text=f"Muitas tentativas erradas. Por segurança, espere até {ate:%H:%M} para "
                                        "tentar de novo.", text_color=T.letra(T.PROIB))
            self.after(15_000, self._conferir_bloqueio)
        elif not self._ocupado:
            self.bt_entrar.configure(state="normal", text="Entrar")

    def _erro(self, texto):
        self.lb_erro.configure(text=texto, text_color=T.letra(T.PROIB))

    def _entrar(self):
        if self._ocupado or self._bloqueado_ate():
            return
        email, senha = self.e_email.get().strip(), self.e_senha.get()
        if "@" not in email:
            self._erro("Digite o e-mail da sua conta do Performance SST.")
            return
        if not senha:
            self._erro("Digite a senha.")
            return
        self._ocupado = True
        self.bt_entrar.configure(state="disabled", text="Entrando…")
        self._erro("")
        res = {}

        def trabalho():
            try:
                res["s"] = _nuvem().entrar(email, senha)
            except Exception as e:  # noqa: BLE001
                res["erro"] = e

        def depois():
            self._ocupado = False
            nuvem = _nuvem()
            cfg = self.app.cfg
            if "s" in res:
                cfg["ultimo_email"] = email.lower()
                cfg.pop("login_erros", None)
                cfg.pop("login_bloqueio", None)
                salvar_config(cfg)
                self._depois_de_entrar(res["s"])
                return
            e = res["erro"]
            self.bt_entrar.configure(state="normal", text="Entrar")
            pendente = getattr(nuvem, "CadastroPendente", None)
            if pendente is not None and isinstance(e, pendente):
                self.pendente(str(e))
                return
            if not isinstance(e, nuvem.ErroNuvem):
                registrar_erro(e, "entrar na conta")
                self._erro("Não consegui falar com a nuvem. Confira a internet e tente de novo.")
                return
            if _sem_internet(e):
                self._erro("Sem internet. O Performance SST precisa da internet para entrar.")
                return
            if "não conferem" in str(e):
                n = int(cfg.get("login_erros", 0)) + 1
                if n >= TENTATIVAS:
                    cfg["login_bloqueio"] = (datetime.now() + timedelta(minutes=ESPERA_MIN)).isoformat(
                        timespec="seconds")
                    cfg.pop("login_erros", None)
                else:
                    cfg["login_erros"] = n
                salvar_config(cfg)
                if self._bloqueado_ate():
                    self._conferir_bloqueio()
                    return
                falta = TENTATIVAS - n
                self._erro("E-mail ou senha não conferem. Confira e tente de novo." +
                           (f" Mais {falta} tentativa{'s' if falta > 1 else ''} antes de esperar {ESPERA_MIN} "
                            "minutos." if falta <= 2 else ""))
                self.e_senha.delete(0, "end")
                self.e_senha.focus_set()
                return
            self._erro(str(e))

        self._esperar(trabalho, depois)

    def _esqueci(self):
        email = self.e_email.get().strip()
        f = getattr(_nuvem(), "esqueci_senha", None)
        if f is None or "@" not in email:
            messagebox.showinfo(NOME_APP, "Peça ao administrador do Performance SST para trocar a sua senha." if f is None
                                else "Digite o seu e-mail no campo de cima e clique em \"Esqueci a senha\" de novo.",
                                parent=self)
            return
        try:
            f(email)
            messagebox.showinfo(NOME_APP, "Pronto. Siga as instruções que chegam no seu e-mail.", parent=self)
        except Exception as e:  # noqa: BLE001
            messagebox.showinfo(NOME_APP, str(e) if isinstance(e, _nuvem().ErroNuvem) else
                                "Peça ao administrador do Performance SST para trocar a sua senha.", parent=self)

    def _depois_de_entrar(self, sessao):
        if getattr(sessao, "precisa_aceitar", False):
            self.aceitar_termos(sessao)
            return
        self._pronto(sessao)

    def _pronto(self, sessao):
        self.app.cfg["continuar_conectado"] = bool(self.continuar_var.get())
        salvar_config(self.app.cfg)
        self.ao_entrar(sessao)

    # ── Criar conta ──
    def criar(self):
        corpo, dir_ = self._colunas(["Crie a conta com o seu e-mail de trabalho",
                                     "O administrador do Performance SST libera o seu acesso",
                                     "Entre com o e-mail e a senha"], False)
        T.rotulo(corpo, "Criar conta", T.TINTA, 30, "semi").pack(anchor="w")
        T.rotulo(corpo, "Todos os campos são obrigatórios.", T.FRACO, 12.5).pack(anchor="w", pady=(0, 14))
        g = ctk.CTkFrame(corpo, fg_color="transparent")
        g.pack(fill="x")
        g.grid_columnconfigure((0, 1), weight=1, uniform="c")

        def rot(t, r, c, span=1):
            T.rotulo(g, t, T.TINTA, 13, "semi", anchor="w").grid(row=r, column=c, columnspan=span, sticky="w",
                                                                 padx=(0 if c == 0 else 10, 0), pady=(8, 2))

        rot("Nome completo", 0, 0, 2)
        self.c_nome = campo(g, placeholder_text="ex.: Maria da Silva Souza")
        self.c_nome.grid(row=1, column=0, columnspan=2, sticky="ew")
        rot("E-mail de trabalho", 2, 0)
        self.c_email = campo(g, placeholder_text="seu.nome@direcional.com.br")
        self.c_email.grid(row=3, column=0, sticky="ew", padx=(0, 10))
        rot("Função", 2, 1)
        mold = ctk.CTkFrame(g, fg_color=T.CAMPO, corner_radius=6, border_width=2, border_color=T.BORDA, height=42)
        mold.grid(row=3, column=1, sticky="ew", padx=(10, 0))
        self.c_funcao = ctk.CTkOptionMenu(mold, values=FUNCOES, height=34, font=T.fonte(14),
                                          fg_color=T.CAMPO, button_color=T.CAMPO, button_hover_color=T.HOVER,
                                          text_color=T.TINTA, dropdown_fg_color=T.CHAPA,
                                          dropdown_text_color=T.TINTA, dropdown_hover_color=T.HOVER,
                                          dropdown_font=T.fonte(13), command=lambda _: self._validar())
        self.c_funcao.set(ESCOLHA)
        self.c_funcao.pack(fill="x", padx=4, pady=3)
        rot("Senha", 4, 0)
        rot("Confirmar senha", 4, 1)
        self.cx_s1 = caixa_senha(g)
        self.cx_s1.grid(row=5, column=0, sticky="ew", padx=(0, 10))
        self.cx_s2 = caixa_senha(g)
        self.cx_s2.grid(row=5, column=1, sticky="ew", padx=(10, 0))
        # barra de força (4 pedaços nas cores da NR-26) e o aviso de "não são iguais"
        forca = ctk.CTkFrame(g, fg_color="transparent")
        forca.grid(row=6, column=0, sticky="ew", padx=(0, 10), pady=(8, 0))
        self.pedacos = []
        for _ in range(4):
            p = ctk.CTkFrame(forca, fg_color=T.LINHA, height=6, corner_radius=3, width=60)
            p.pack(side="left", padx=(0, 6))
            self.pedacos.append(p)
        self.lb_forca = T.rotulo(forca, "", T.TINTA, 11.5, "semi")
        self.lb_forca.pack(side="right")
        self.lb_igual = T.rotulo(g, "", T.PROIB, 12, anchor="w")
        self.lb_igual.grid(row=6, column=1, sticky="w", padx=(10, 0), pady=(8, 0))
        self.regras = ctk.CTkFrame(g, fg_color="transparent")
        self.regras.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        for c in range(3):
            self.regras.grid_columnconfigure(c, weight=1, uniform="r")

        aceite = ctk.CTkFrame(corpo, fg_color="transparent", corner_radius=8, border_width=1,
                              border_color=T.BORDA)
        aceite.pack(fill="x", pady=(16, 0))
        self.aceite_var = tk.BooleanVar(value=False)
        ln = ctk.CTkFrame(aceite, fg_color="transparent")
        ln.pack(fill="x", padx=14, pady=12)
        ctk.CTkCheckBox(ln, text="", variable=self.aceite_var, width=24, command=self._validar,
                        fg_color=T.OBRIG, hover_color=T.OBRIG, border_color=T.OBRIG, checkbox_width=22,
                        checkbox_height=22, border_width=2).pack(side="left", anchor="n")
        tx = ctk.CTkFrame(ln, fg_color="transparent")
        tx.pack(side="left", fill="x")
        l1 = ctk.CTkFrame(tx, fg_color="transparent")
        l1.pack(anchor="w")
        alternar = lambda e: (self.aceite_var.set(not self.aceite_var.get()), self._validar())
        for parte in ("Li e aceito os ", ("Termos de uso e segurança", "termos"), " e a ",
                      ("Política de privacidade", "privacidade"), "."):
            if isinstance(parte, tuple):
                link(l1, parte[0], lambda a=parte[1]: abrir_termos(self.app, a), 13).pack(side="left")
            else:
                lb = T.rotulo(l1, parte, T.TINTA, 13)
                lb.pack(side="left")
                lb.bind("<Button-1>", alternar)
        T.rotulo(tx, "obrigatório · você pode ler os dois antes de marcar", T.FRACO, 11.5).pack(anchor="w")

        rod = ctk.CTkFrame(corpo, fg_color="transparent")
        rod.pack(fill="x", pady=(16, 0))
        self.bt_criar = ctk.CTkButton(rod, text="Criar conta", width=230, height=46, corner_radius=6,
                                      font=T.fonte(14, "semi"), command=self._criar)
        self.bt_criar.pack(side="left")
        self.lb_falta = T.rotulo(rod, "", T.FRACO, 12, wraplength=330, justify="left", anchor="w")
        self.lb_falta.pack(side="left", padx=(16, 0), fill="x")
        self.lb_erro = T.rotulo(corpo, "", T.PROIB, 12.5, wraplength=600, justify="left", anchor="w")
        self.lb_erro.pack(anchor="w", pady=(10, 0))

        placa_passos(dir_, "O que acontece depois", T.OBRIG, [
            ("Pedido enviado", "A conta fica guardada, esperando a liberação."),
            ("Aguardando liberação", "O administrador do Performance SST vê o pedido e libera o seu acesso."),
            ("Pronto para usar", "Volte aqui e entre com o seu e-mail e a senha."),
        ]).pack(fill="x")
        placa_lista(dir_, "Seus dados · LGPD", T.SEG, [
            "Pedimos só nome, e-mail e função. Nada de CPF, telefone ou foto.",
            "A senha é guardada embaralhada. Nem o administrador consegue ver.",
            "Os dados ficam na nuvem do Performance SST, protegidos pela sua conta.",
            "Você pode baixar, corrigir ou pedir para apagar seus dados em Configurações › Minha conta.",
        ]).pack(fill="x", pady=(14, 0))

        for w in (self.c_nome, self.c_email, self.cx_s1.entrada, self.cx_s2.entrada):
            w.bind("<KeyRelease>", lambda e: self._validar())
        self.cx_s2.entrada.bind("<Return>", lambda e: self._criar())
        self._validar()
        self.after(150, lambda: _focar(self.c_nome))

    def _validar(self) -> bool:
        if not hasattr(self, "bt_criar") or not self.bt_criar.winfo_exists():
            return False
        nome, email = " ".join(self.c_nome.get().split()), self.c_email.get().strip()
        s1, s2 = self.cx_s1.entrada.get(), self.cx_s2.entrada.get()
        regras = regras_senha()
        falta = conferir_senha(s1, email, nome)
        for w in self.regras.winfo_children():
            w.destroy()
        for i, r in enumerate(regras):
            marca_regra(self.regras, None if not s1 else r not in falta, r).grid(
                row=i // 3, column=i % 3, sticky="w", pady=2)
        n = 0 if not s1 else (4 if not falta else 3 if len(falta) == 1 else 2 if len(falta) <= 3 else 1)
        cor = {1: T.PROIB, 2: T.PERIGO, 3: T.ATEN, 4: T.SEG}.get(n, T.LINHA)
        for i, p in enumerate(self.pedacos):
            p.configure(fg_color=cor if i < n else T.LINHA)
        self.lb_forca.configure(text={0: "", 1: "Fraca", 2: "Média", 3: "Quase lá · falta 1", 4: "Forte"}[n])
        diferente = bool(s2) and s1 != s2
        self.lb_igual.configure(text="⊘  As duas senhas não são iguais." if diferente else "")
        self.cx_s2.configure(border_color=T.PROIB if diferente else (T.SEG if s2 and s1 == s2 else T.BORDA))
        self.cx_s1.configure(border_color=T.SEG if s1 and not falta else (T.OBRIG if s1 else T.BORDA))
        faltam = []
        if len(nome.split()) < 2:
            faltam.append("escreva o nome completo")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            faltam.append("escreva um e-mail válido")
        if self.c_funcao.get() == ESCOLHA:
            faltam.append("escolha a função")
        if falta or not s1:
            faltam.append("crie uma senha com todos os itens")
        if not s2 or diferente:
            faltam.append("repita a senha igual")
        if not self.aceite_var.get():
            faltam.append("marque a caixinha dos termos")
        pronto = not faltam
        if pronto:
            self.bt_criar.configure(state="normal", fg_color=T.OBRIG, hover_color="#004a92", text_color="white")
            self.lb_falta.configure(text="Tudo certo. Pode criar a conta.", text_color=T.letra(T.SEG))
        else:
            self.bt_criar.configure(state="disabled", fg_color=T.LINHA, text_color_disabled=T.FRACO)
            self.lb_falta.configure(text="Para liberar o botão: " + ", ".join(faltam) + ".",
                                    text_color=T.letra(T.FRACO))
        return pronto

    def _criar(self):
        if self._ocupado or not self._validar():
            return
        nuvem = _nuvem()
        f = getattr(nuvem, "cadastrar", None)
        if f is None:
            self.lb_erro.configure(text="O cadastro pela tela ainda está sendo ligado na nuvem. Por enquanto, "
                                        "peça a sua conta ao administrador do Performance SST.")
            return
        nome = " ".join(self.c_nome.get().split())
        email, senha = self.c_email.get().strip().lower(), self.cx_s1.entrada.get()
        valores = {"nome": nome, "email": email, "senha": senha, "confirmar": self.cx_s2.entrada.get(),
                   "aceitou_termos": True, "versao_termos": versao_termos(), "funcao": self.c_funcao.get()}
        try:
            params = inspect.signature(f).parameters
            kw = {k: v for k, v in valores.items() if k in params}
        except (TypeError, ValueError):
            kw = {k: valores[k] for k in ("nome", "email", "senha", "versao_termos")}
        self._ocupado = True
        self.bt_criar.configure(state="disabled", text="Criando…")
        self.lb_erro.configure(text="")
        res = {}

        def trabalho():
            try:
                res["s"] = f(**kw)
            except Exception as e:  # noqa: BLE001
                res["erro"] = e

        def depois():
            self._ocupado = False
            self.bt_criar.configure(text="Criar conta")
            if "s" in res:
                self.app.cfg["ultimo_email"] = email
                salvar_config(self.app.cfg)
                if res["s"] is None:
                    self.pendente("Conta criada. Falta confirmar o e-mail: abra o link que chegou na sua caixa de "
                                  "entrada e depois entre aqui.")
                else:
                    self._depois_de_entrar(res["s"])
                return
            e = res["erro"]
            pendente = getattr(nuvem, "CadastroPendente", None)
            if pendente is not None and isinstance(e, pendente):
                self.app.cfg["ultimo_email"] = email
                salvar_config(self.app.cfg)
                self.pendente(str(e))
                return
            self._validar()
            if isinstance(e, nuvem.ErroNuvem):
                self.lb_erro.configure(text="Sem internet. O Performance SST precisa da internet para criar a conta."
                                       if _sem_internet(e) else str(e))
            else:
                registrar_erro(e, "criar conta")
                self.lb_erro.configure(text="Não consegui criar a conta agora. Confira a internet e tente de novo.")

        self._esperar(trabalho, depois)

    # ── Esperando o administrador liberar ──
    def pendente(self, texto: str):
        corpo, dir_ = self._colunas(["Crie a conta com o seu e-mail de trabalho",
                                     "O administrador do Performance SST libera o seu acesso",
                                     "Entre com o e-mail e a senha"], False)
        p = T.Placa(corpo, "Pedido enviado", T.SEG)
        p.pack(fill="x", pady=(60, 0))
        c = ctk.CTkFrame(p, fg_color="transparent")
        c.pack(fill="x", padx=26, pady=20)
        T.rotulo(c, texto, T.TINTA, 15, "semi", wraplength=560, justify="left", anchor="w").pack(anchor="w")
        T.rotulo(c, "Quando o administrador liberar, volte aqui e clique em Entrar. Não precisa criar a conta "
                    "de novo.", T.FRACO, 12.5, wraplength=560, justify="left", anchor="w").pack(anchor="w",
                                                                                            pady=(8, 16))
        T.botao(c, "Ir para Entrar", self.entrar, "primario", width=180, height=42).pack(anchor="w")
        placa_passos(dir_, "O que acontece agora", T.OBRIG, [
            ("Pedido enviado", "Feito. A conta está guardada."),
            ("Aguardando liberação", "O administrador vê o pedido e libera o seu acesso."),
            ("Pronto para usar", "Entre com o seu e-mail e a senha."),
        ]).pack(fill="x")

    # ── Aceitar os termos (primeira vez ou versão nova) ──
    def aceitar_termos(self, sessao):
        self._limpar()
        primeira = not getattr(sessao, "versao_aceita", None)
        tela = TelaTermos(self, self.app, sessao=None, aceitar=lambda: self._aceitar(sessao, tela),
                          recusar=self._recusar, aviso=None if primeira else
                          "Os termos mudaram desde a última vez. Leia e aceite a versão nova para continuar.")
        tela.grid(row=0, column=0, columnspan=3, sticky="nsew", padx=18, pady=14)

    def _aceitar(self, sessao, tela):
        res = {}

        def trabalho():
            try:
                sessao.aceitar_documentos()
            except Exception as e:  # noqa: BLE001
                res["erro"] = e

        def depois():
            e = res.get("erro")
            if e is None:
                self._pronto(sessao)
                return
            if not isinstance(e, _nuvem().ErroNuvem):
                registrar_erro(e, "aceitar termos")
            tela.erro("Não consegui guardar o aceite. Confira a internet e tente de novo.")

        tela.ocupado()
        self._esperar(trabalho, depois)

    def _recusar(self):
        if messagebox.askyesno(NOME_APP, "Sem aceitar os termos, não dá para usar o Performance SST.\nSair da conta neste "
                                         "computador?", parent=self):
            threading.Thread(target=_nuvem().sair, daemon=True).start()
            self.entrar()


# ───────────────────────────────────────────── termos e privacidade

DOCUMENTOS = {"termos": "Termos de uso e segurança", "privacidade": "Política de privacidade"}


def texto_documento(tipo: str) -> str:
    """Texto do documento: da nuvem; se não vier, o que vai junto com o programa; senão, um aviso."""
    f = getattr(_nuvem(), "documento", None)
    if f is not None:
        try:
            md = f(tipo)
            if isinstance(md, str) and md.strip():
                return md
        except Exception:  # noqa: BLE001
            pass
    try:
        return recurso(f"{tipo}.md").read_text(encoding="utf-8")
    except OSError:
        return (f"# {DOCUMENTOS[tipo]}\n\nO texto ainda está sendo escrito pela equipe e chega com a próxima "
                "versão do Performance SST.")


def secoes(md: str) -> list[tuple[str, list[str]]]:
    """Corta o texto nas linhas "## " (o índice da esquerda)."""
    saida: list[tuple[str, list[str]]] = [("", [])]
    for ln in md.splitlines():
        if ln.startswith("## "):
            saida.append((ln[3:].strip(), []))
        else:
            saida[-1][1].append(ln)
    return saida


class TelaTermos(ctk.CTkFrame):
    """Uma tela com as duas abas. aceitar: mostra "Li e aceito" (primeira vez / versão nova).
    sessao: com a pessoa já dentro, mostra "Seus direitos" (baixar, corrigir, pedir para apagar)."""

    def __init__(self, mestre, app, sessao=None, aba="termos", aceitar=None, recusar=None, fechar=None,
                 aviso=None):
        super().__init__(mestre, fg_color="transparent")
        self.app, self.sessao, self.aba = app, sessao, aba
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        topo = T.Placa(self, height=74)
        topo.grid(row=0, column=0, columnspan=3, sticky="ew")
        topo.pack_propagate(False)
        T.rotulo(topo, "Termos e privacidade", T.TINTA, 24, "semi").pack(side="left", padx=(26, 20))
        self.abas = ctk.CTkSegmentedButton(topo, values=list(DOCUMENTOS.values()), font=T.fonte(13, "semi"),
                                           height=36, selected_color=T.OBRIG, selected_hover_color="#004a92",
                                           unselected_color=T.CHAPA, unselected_hover_color=T.HOVER,
                                           fg_color=T.BORDA, text_color=T.TINTA, command=self._trocar_aba)
        self.abas.pack(side="left")
        self.abas.set(DOCUMENTOS[aba])
        dir_topo = ctk.CTkFrame(topo, fg_color="transparent")
        dir_topo.pack(side="right", padx=22)
        ctk.CTkLabel(dir_topo, text="Rascunho · o jurídico da empresa precisa revisar antes de valer", height=26,
                     corner_radius=5, fg_color=T.ATEN, text_color=T.ESCURO, font=T.fonte(11.5, "semi")
                     ).pack(side="right")
        T.rotulo(dir_topo, f"versão {versao_termos()}", T.FRACO, 12).pack(side="right", padx=(0, 12))

        self.indice = T.Placa(self, "Índice", T.OBRIG, width=250)
        self.indice.grid(row=1, column=0, sticky="nsew", pady=(14, 0))
        self.indice.pack_propagate(False)
        meio = T.Placa(self)
        meio.grid(row=1, column=1, sticky="nsew", padx=14, pady=(14, 0))
        self.texto = ctk.CTkTextbox(meio, wrap="word", fg_color=T.CHAPA, text_color=T.TINTA, border_width=0,
                                    font=T.fonte(13.5), scrollbar_button_color=T.BORDA)
        self.texto.pack(fill="both", expand=True, padx=(26, 8), pady=16)
        tb = self.texto._textbox
        tb.tag_configure("h1", font=T.fonte_tk(21, "semi"), spacing3=10)
        tb.tag_configure("h2", font=T.fonte_tk(16, "semi"), spacing1=16, spacing3=4)
        tb.tag_configure("p", font=T.fonte_tk(13.5), spacing3=6)
        tb.tag_configure("li", font=T.fonte_tk(13.5), lmargin1=12, lmargin2=28, spacing3=3)
        tb.tag_configure("b", font=T.fonte_tk(13.5, "semi"))

        self.lado = ctk.CTkFrame(self, fg_color="transparent", width=330)
        self.lado.grid(row=1, column=2, sticky="nsew", pady=(14, 0))
        self.lado.pack_propagate(False)

        if aceitar or fechar or aviso:
            pe = T.Placa(self, height=64)
            pe.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(14, 0))
            pe.pack_propagate(False)
            self.lb_pe = T.rotulo(pe, aviso or ("Leia os dois textos. Para usar o Performance SST, é preciso aceitar."
                                                if aceitar else ""), T.TINTA if aceitar else T.FRACO, 13)
            self.lb_pe.pack(side="left", padx=26)
            if aceitar:
                self.bt_aceitar = T.botao(pe, "Li e aceito os dois", aceitar, "verde", width=200, height=42)
                self.bt_aceitar.pack(side="right", padx=(8, 22))
                T.botao(pe, "Não aceito", recusar, "normal", width=130, height=42).pack(side="right")
            elif fechar:
                T.botao(pe, "Fechar", fechar, "normal", width=130, height=42).pack(side="right", padx=22)
        self._trocar_aba(DOCUMENTOS[aba])

    def ocupado(self):
        if hasattr(self, "bt_aceitar"):
            self.bt_aceitar.configure(state="disabled", text="Guardando…")

    def erro(self, texto):
        if hasattr(self, "bt_aceitar"):
            self.bt_aceitar.configure(state="normal", text="Li e aceito os dois")
            self.lb_pe.configure(text=texto, text_color=T.letra(T.PROIB))

    def _trocar_aba(self, nome):
        self.aba = next(k for k, v in DOCUMENTOS.items() if v == nome)
        # a aba escolhida tem fundo azul: letra branca nela, letra normal nas outras
        for valor, bt in getattr(self.abas, "_buttons_dict", {}).items():
            bt.configure(text_color="white" if valor == nome else T.TINTA)
        md = texto_documento(self.aba)
        partes = secoes(md)
        tb = self.texto._textbox
        self.texto.configure(state="normal")
        self.texto.delete("1.0", "end")
        for w in self.indice.winfo_children():
            if w is not getattr(self.indice, "faixa", None):
                w.destroy()
        resumo: list[str] = []
        n = 0
        for titulo, linhas in partes:
            if titulo:
                if "resumo" in titulo.lower():
                    resumo = [x.lstrip("-* ").strip() for x in linhas if x.strip().startswith(("-", "*"))]
                    continue
                n += 1
                marca = f"sec{n}"
                tb.mark_set(marca, "end-1c")
                tb.mark_gravity(marca, "left")
                tb.insert("end", titulo + "\n", "h2")
                item = ctk.CTkLabel(self.indice, text=f"{n}.  {titulo}", anchor="w", justify="left",
                                    wraplength=200, text_color=T.TINTA, font=T.fonte(12.5), cursor="hand2")
                item.pack(fill="x", padx=18, pady=(10 if n == 1 else 3, 3))
                item.bind("<Button-1>", lambda e, m=marca: tb.yview(m))
            for ln in linhas:
                s = ln.rstrip()
                if s.startswith("# "):
                    tb.insert("end", s[2:] + "\n", "h1")
                elif s.lstrip().startswith(("- ", "* ")):
                    self._inline("• " + s.lstrip()[2:], "li")
                elif s.strip():
                    self._inline(s.strip(), "p")
        self.texto.configure(state="disabled")
        self._lado(resumo)

    def _inline(self, s: str, tag: str):
        tb = self.texto._textbox
        for i, pedaco in enumerate(re.split(r"\*\*(.+?)\*\*", s)):
            tb.insert("end", pedaco, (tag, "b") if i % 2 else (tag,))
        tb.insert("end", "\n", (tag,))

    def _lado(self, resumo):
        for w in self.lado.winfo_children():
            w.destroy()
        placa_lista(self.lado, "Resumo em 30 segundos", T.OBRIG, resumo or [
            "Leia o texto ao lado com calma.",
            "Dúvidas: fale com o administrador do Performance SST.",
        ], largura=240).pack(fill="x")
        if self.sessao is None:
            return
        p = T.Placa(self.lado, "Seus direitos", T.SEG)
        p.pack(fill="x", pady=(14, 0))
        c = ctk.CTkFrame(p, fg_color="transparent")
        c.pack(fill="x", padx=18, pady=14)
        T.botao(c, "Baixar meus dados", lambda: baixar_dados(self.app, self), width=270).pack(anchor="w")
        T.botao(c, "Corrigir meu nome ou função", lambda: corrigir_dados(self.app, self), width=270
                ).pack(anchor="w", pady=8)
        T.botao(c, "Pedir para apagar minha conta", lambda: pedir_apagar(self.app, self), "perigo", width=270
                ).pack(anchor="w")
        v = getattr(self.sessao, "versao_aceita", None)
        T.rotulo(c, f"Você aceitou a versão {v}." if v else "Prazo de resposta aos pedidos: até 15 dias.",
                 T.FRACO, 11.5, wraplength=270, justify="left").pack(anchor="w", pady=(10, 0))


class JanelaTermos(ctk.CTkToplevel):
    def __init__(self, app, aba="termos"):
        super().__init__(app, fg_color=T.PAREDE)
        self.title(f"{NOME_APP} · termos e privacidade")
        self.transient(app)
        self.after(250, app._icone_em(self))
        self.bind("<Escape>", lambda e: self.destroy())
        larg, alt = self.winfo_screenwidth() / T.ESCALA, self.winfo_screenheight() / T.ESCALA
        w, h = min(1380, int(larg - 80)), min(820, int(alt - 100))
        self.geometry(f"{w}x{h}")
        sessao = app.sessao if app.entrou else None
        TelaTermos(self, app, sessao=sessao, aba=aba, fechar=self.destroy).pack(fill="both", expand=True,
                                                                               padx=18, pady=14)
        from onsafe.telas import centralizar
        centralizar(self, app, (int(w * T.ESCALA), int(h * T.ESCALA)))
        self.after(120, lambda: (self.lift(), self.focus_force()))


def abrir_termos(app, aba="termos"):
    JanelaTermos(app, aba)


# ───────────────────────────────────────────── Minha conta (LGPD)

def _sem_funcao(parent, o_que: str):
    messagebox.showinfo(NOME_APP, f"{o_que} ainda está sendo ligado na nuvem. Por enquanto, peça ao "
                                  "administrador do Performance SST. O prazo de resposta é de até 15 dias.", parent=parent)


def baixar_dados(app, parent):
    s = app.sessao
    f = getattr(s, "meus_dados", None)
    if f is None:
        _sem_funcao(parent, "Baixar os seus dados")
        return
    try:
        dados = f()
    except Exception as e:  # noqa: BLE001
        if not isinstance(e, _nuvem().ErroNuvem):
            registrar_erro(e, "baixar meus dados")
        messagebox.showwarning(NOME_APP, str(e) if isinstance(e, _nuvem().ErroNuvem) else
                               "Não consegui buscar os seus dados. Confira a internet e tente de novo.", parent=parent)
        return
    caminho = filedialog.asksaveasfilename(parent=parent, title="Salvar meus dados do Performance SST",
                                           defaultextension=".json", initialfile="meus-dados-prumo.json",
                                           filetypes=[("Arquivo de dados", "*.json")])
    if not caminho:
        return
    with open(caminho, "w", encoding="utf-8") as arq:
        json.dump(dados, arq, ensure_ascii=False, indent=2, default=str)
    messagebox.showinfo(NOME_APP, "Pronto. Seus dados foram salvos no arquivo escolhido.", parent=parent)


class _DialogoConta(ctk.CTkToplevel):
    def __init__(self, app, titulo, cor):
        super().__init__(app, fg_color=T.PAREDE)
        self.app = app
        self.title(f"{NOME_APP} · {titulo[:1].lower() + titulo[1:]}")
        self.transient(app)
        self.resizable(False, False)
        self.after(250, app._icone_em(self))
        self.bind("<Escape>", lambda e: self.destroy())
        placa = T.Placa(self, titulo, cor)
        placa.pack(fill="both", expand=True, padx=14, pady=14)
        self.c = ctk.CTkFrame(placa, fg_color="transparent")
        self.c.pack(fill="both", expand=True, padx=22, pady=16)

    def rodape(self, texto, comando, tipo):
        self.lb = T.rotulo(self.c, "", T.PROIB, 12, wraplength=360, justify="left")
        self.lb.pack(anchor="w", pady=(6, 0))
        b = ctk.CTkFrame(self.c, fg_color="transparent")
        b.pack(fill="x", pady=(12, 0))
        self.bt = T.botao(b, texto, comando, tipo, width=170)
        self.bt.pack(side="right")
        T.botao(b, "Cancelar", self.destroy, width=100).pack(side="right", padx=(0, 8))
        from onsafe.telas import centralizar
        centralizar(self, self.app)
        self.after(120, lambda: (self.lift(), self.grab_set()))


def corrigir_dados(app, parent):
    s = app.sessao
    f = getattr(s, "corrigir_dados", None)
    if f is None:
        _sem_funcao(parent, "Corrigir o nome ou a função")
        return
    d = _DialogoConta(app, "Corrigir meu nome ou função", T.OBRIG)
    T.rotulo(d.c, "Nome completo", T.TINTA, 13).pack(anchor="w")
    e_nome = T.campo(d.c, width=360, height=36, font=T.fonte(13.5))
    e_nome.insert(0, getattr(s, "nome", "") or "")
    e_nome.pack(anchor="w", pady=(2, 10))
    T.rotulo(d.c, "Função", T.TINTA, 13).pack(anchor="w")
    op = ctk.CTkOptionMenu(d.c, values=FUNCOES, width=360, height=36, font=T.fonte(13.5), fg_color=T.CAMPO,
                           button_color=T.CAMPO, button_hover_color=T.HOVER, text_color=T.TINTA,
                           dropdown_fg_color=T.CHAPA, dropdown_text_color=T.TINTA, dropdown_hover_color=T.HOVER)
    op.set(getattr(s, "funcao", "") or FUNCOES[0])
    op.pack(anchor="w", pady=(2, 0))

    def salvar():
        nome = " ".join(e_nome.get().split())
        if len(nome.split()) < 2:
            d.lb.configure(text="Escreva o nome completo.")
            return
        try:
            params = inspect.signature(f).parameters
            f(**{k: v for k, v in {"nome": nome, "funcao": op.get()}.items() if k in params})
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, _nuvem().ErroNuvem):
                registrar_erro(e, "corrigir dados")
            d.lb.configure(text=str(e) if isinstance(e, _nuvem().ErroNuvem) else
                           "Não consegui salvar. Confira a internet e tente de novo.")
            return
        s.nome = nome
        d.destroy()
        app.recarregar(sincronizar=False)

    d.rodape("Salvar", salvar, "primario")


def pedir_apagar(app, parent):
    s = app.sessao
    f = getattr(s, "apagar_conta", None) or getattr(s, "excluir_conta", None)
    if f is None:
        _sem_funcao(parent, "Pedir para apagar a conta")
        return
    d = _DialogoConta(app, "Pedir para apagar minha conta", T.PROIB)
    T.rotulo(d.c, "A sua conta e os seus dados pessoais (nome, e-mail e função) vão ser apagados, como manda a "
                  "LGPD. Depois disso, você sai do Performance SST neste computador.\n\nPrazo de resposta: até 15 dias.",
             T.TINTA, 12.5, wraplength=360, justify="left").pack(anchor="w")
    T.rotulo(d.c, "Para confirmar, digite a sua senha", T.TINTA, 13, "semi").pack(anchor="w", pady=(14, 2))
    cx = caixa_senha(d.c, width=280)
    cx.pack(anchor="w", fill="x")

    def apagar():
        senha = cx.entrada.get()
        if not senha:
            d.lb.configure(text="Digite a sua senha.")
            return
        if not messagebox.askyesno(NOME_APP, "Tem certeza? Isto não dá para desfazer.", parent=d):
            return
        try:
            r = f(senha)
        except Exception as e:  # noqa: BLE001
            if not isinstance(e, _nuvem().ErroNuvem):
                registrar_erro(e, "apagar conta")
            d.lb.configure(text=str(e) if isinstance(e, _nuvem().ErroNuvem) else
                           "Não consegui enviar o pedido. Confira a internet e tente de novo.")
            return
        d.destroy()
        messagebox.showinfo(NOME_APP, r if isinstance(r, str) and r else
                            "Pedido enviado. Você vai sair do Performance SST neste computador.", parent=app)
        app.sair_da_conta()

    cx.entrada.bind("<Return>", lambda e: apagar())
    d.rodape("Pedir para apagar", apagar, "perigo")
    d.after(200, cx.entrada.focus_set)
