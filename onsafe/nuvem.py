"""
Nuvem do Performance SST: contas (cadastro, login, LGPD) e o envio dos dados para o Supabase do Performance SST.

O Performance SST tem um projeto Supabase SÓ DELE, separado do Portal do DP (pedido do Ismael, 23/12/2026:
"queria que fosse separado", "são coisas distintas"). As tabelas estão em banco/supabase.sql e
banco/supabase_02_conta.sql.

Como funciona:
  - Cadastro pela tela (pedido do Ismael, 24/12/2026: "registro como qualquer site pede, seguindo as
    regras lgpd"): nome, e-mail, função, senha forte e o aceite dos termos. A conta nasce esperando
    o administrador liberar (CadastroPendente). E-mail convidado pelo administrador já nasce liberado.
  - Entrar: e-mail e senha da conta do Performance SST. A sessão fica guardada no Gerenciador de Credenciais
    do Windows, nunca num arquivo.
  - Quem pode: quem está liberado na equipe do Performance SST (tabela onsafe.equipe). Quem confere é o banco
    (regras RLS); o programa só avisa antes, com uma frase clara.
  - Dados: sincronia.py manda TODAS as linhas do banco do computador para a nuvem e baixa o que
    mudou em outro computador (nuvem.sincronizar). montar_pacote()/enviar() continuam mandando o
    período da coleta para as tabelas de relatório (onsafe.obras, onsafe.visitas, ...).
  - Sem internet: o banco do computador continua valendo; vai para a nuvem quando a internet voltar.

Para as telas (Jarvis):
  continuar()                    -> Sessao ou None (None = mostrar a tela de entrar)
  entrar(email, senha)           -> Sessao (ou ErroNuvem / CadastroPendente com a frase pronta)
  cadastrar(nome, email, senha, versao_termos, funcao) -> Sessao (ou CadastroPendente, o normal)
  conferir_senha(senha, email, nome) -> o que falta para a senha ser forte ([] = forte)
  esqueci_senha(email), documento("termos" | "privacidade"), sair(sessao)
  sessao.nome / papel / funcao / precisa_aceitar / versao_aceita / aceitar_documentos()
  sessao.meus_dados() / corrigir_dados(nome, funcao) / apagar_conta(senha) / trocar_senha(nova)
  administrador: sessao.cadastros() / aprovar(usuario, papel) / desligar(usuario) / redefinir_senha(usuario)
  sincronizar(sessao, con) / ultima_sincronia(con)  (estão em sincronia.py; aqui só repassa)

Sem chave de administrador no programa: a chave "publishable" é pública (só abre o login; o resto é RLS).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import string
import time
from dataclasses import dataclass, field
from datetime import date

# Endereço e chave pública do projeto Supabase do Performance SST (organização "OnSafe", plano grátis,
# separado do portal). A chave "publishable" é pública de propósito: sozinha ela não lê nada,
# porque o banco exige login de alguém da equipe (RLS). A chave secreta NUNCA vai no programa.
# Nos testes dá para trocar pelas variáveis ONSAFE_SUPABASE_URL e ONSAFE_SUPABASE_ANON.
URL = os.environ.get("ONSAFE_SUPABASE_URL", "https://ykeewosqqhqxkpdombpr.supabase.co")
ANON = os.environ.get("ONSAFE_SUPABASE_ANON", "sb_publishable_0e40fIJuyma9Bbh0uFzCjg_3_vJbomW")
ESQUEMA = "onsafe"  # a "pasta" do Performance SST dentro do banco
# Nome da sessão no cofre do Windows. Nos testes (endereço trocado), usa outro nome e não mexe na de verdade.
ALVO_COFRE = "OnSafe:supabase" + (":teste" if "ONSAFE_SUPABASE_URL" in os.environ else "")
TEMPO = 30  # segundos de espera por resposta

# Versão dos termos de uso e da política de privacidade (onsafe/recursos/termos.md e privacidade.md).
# Mudou o texto? Troque a data aqui: na próxima entrada, o programa pede o aceite de novo (LGPD).
VERSAO_TERMOS = "2026-12-28"

# Regra da senha forte, na MESMA ordem e com os mesmos textos da tela (entrada.REGRAS_LOCAL).
# A nuvem (Supabase) confere de novo as 4 primeiras + o símbolo; o "nome ou e-mail" é só aqui.
REGRAS_SENHA = ["8 caracteres ou mais", "uma letra MAIÚSCULA", "uma letra minúscula", "um número",
                "um símbolo, como ! @ # $ %", "não pode ter o seu nome ou e-mail"]
# Os símbolos que o Supabase aceita como "símbolo" (a mesma lista da configuração de lá).
SIMBOLOS = "!@#$%^&*()_+-=[]{};'\\:\"|<>?,./`~"

PENDENTE = "Conta criada. Falta o administrador liberar seu acesso."
DESLIGADO = "Esta conta foi desligada do Performance SST. Fale com o administrador."
SESSAO_EXPIROU = "A sessão expirou: entre de novo."
SEM_ACESSO = "Esta conta não está na equipe do Performance SST. Peça ao administrador para incluir você."
NUVEM_ANTIGA = ("A nuvem do Performance SST ainda não recebeu a atualização desta versão do programa. "
                "Avise o administrador do Performance SST.")


class ErroNuvem(Exception):
    """Erro já com a frase pronta para mostrar na tela."""


class CadastroPendente(ErroNuvem):
    """A conta existe, mas o administrador ainda não liberou. A tela mostra "Pedido enviado"."""


# ── senha forte ──

def conferir_senha(senha: str, email: str = "", nome: str = "") -> list[str]:
    """O que falta para a senha ser forte, com os textos de REGRAS_SENHA (lista vazia = senha forte).
    Letras e símbolos são os mesmos que o Supabase confere (sem acento), para a tela e a nuvem
    nunca discordarem: uma senha que passa aqui também passa lá."""
    R = REGRAS_SENHA
    falta = []
    if len(senha) < 8:
        falta.append(R[0])
    if not re.search(r"[A-Z]", senha):
        falta.append(R[1])
    if not re.search(r"[a-z]", senha):
        falta.append(R[2])
    if not re.search(r"[0-9]", senha):
        falta.append(R[3])
    if not any(c in SIMBOLOS for c in senha):
        falta.append(R[4])
    # partes do e-mail (antes do @) e do nome com 3 letras ou mais não podem aparecer na senha
    baixa = senha.lower()
    partes = re.split(r"[._\-+]", (email or "").split("@")[0]) + [(email or "").split("@")[0]] + (nome or "").split()
    if any(len(p) >= 3 and p.lower() in baixa for p in partes):
        falta.append(R[5])
    return falta


def _frase_senha(falta: list[str]) -> str:
    return "Senha fraca. Falta: " + ", ".join(falta) + "."


# ── pedidos ao Supabase ──

def _pedir(metodo: str, caminho: str, token: str | None = None, esquema: str | None = ESQUEMA,
           cabecalhos: dict | None = None, **kw):
    """Um pedido ao Supabase, com os erros trocados por frases simples.
    esquema: em qual "pasta" do banco está a função ou tabela (None nos pedidos de login).
    cabecalhos: cabeçalhos a mais (ex.: o "Prefer" do envio de registros)."""
    import requests

    cab = {"apikey": ANON, "Authorization": f"Bearer {token or ANON}"}
    if esquema:
        cab["Content-Profile" if metodo != "GET" else "Accept-Profile"] = esquema
    cab.update(cabecalhos or {})
    try:
        r = requests.request(metodo, f"{URL}{caminho}", headers=cab, timeout=TEMPO, **kw)
    except requests.RequestException:
        raise ErroNuvem("Sem conexão com a nuvem (internet). Os dados continuam salvos neste computador.") from None
    if r.status_code < 400:
        return r.json() if r.content else None
    try:
        corpo = r.json()
    except ValueError:
        corpo = {}
    if not isinstance(corpo, dict):
        corpo = {}
    texto = str(corpo.get("msg") or corpo.get("message") or corpo.get("error_description") or r.text)
    codigo = str(corpo.get("error_code") or corpo.get("code") or "")
    raise ErroNuvem(_frase_erro(r.status_code, codigo, texto, caminho))


def _nome_novo(texto: str) -> str:
    """As mensagens da nuvem ainda trazem os nomes antigos do programa. O \\b protege "OnSafety", que é outro sistema."""
    return re.sub(r"\b(?:OnSafe|Prumo)\b", "Performance SST", texto)


def _frase_erro(status: int, codigo: str, texto: str, caminho: str) -> str:
    """Troca a resposta de erro do Supabase (em inglês, técnica) por uma frase simples."""
    baixo = texto.lower()
    # erros do login (GoTrue): vêm com um "error_code" fixo
    ja_existe = "Já existe uma conta com este e-mail. Use Entrar (ou peça ao administrador uma senha nova)."
    frases = {
        "weak_password": _frase_senha(REGRAS_SENHA[:5]),
        "user_already_exists": ja_existe,
        "email_exists": ja_existe,
        "signup_disabled": ("O cadastro pela tela ainda não foi liberado na nuvem. "
                            "Peça a sua conta ao administrador do Performance SST."),
        "email_not_confirmed": "Falta confirmar o e-mail: abra o link que chegou na sua caixa de entrada.",
        "same_password": "A senha nova precisa ser diferente da atual.",
        "email_address_invalid": "Este e-mail não é aceito. Confira se digitou certo.",
        "invalid_credentials": "E-mail ou senha não conferem.",
        "user_banned": DESLIGADO,
        # a ficha guardada neste computador não vale mais (saiu em outro lugar, ou o administrador derrubou)
        "refresh_token_not_found": SESSAO_EXPIROU,
        "refresh_token_already_used": SESSAO_EXPIROU,
        "session_not_found": SESSAO_EXPIROU,
        "session_expired": SESSAO_EXPIROU,
    }
    if codigo in frases:
        return frases[codigo]
    if status == 429 or codigo.startswith("over_"):
        return "Muitas tentativas seguidas. Espere um minuto e tente de novo."
    if status == 400 and "invalid" in baixo and "/auth/" in caminho:
        return "E-mail ou senha não conferem."
    if status == 422 and "password" in baixo:
        return _frase_senha(REGRAS_SENHA[:5])
    # erros que as funções do banco levantam de propósito, já em português (supabase_02_conta.sql)
    # (o banco ainda escreve o nome antigo do programa)
    if codigo in ("P0001", "P0002", "22023"):
        return _nome_novo(texto)
    if codigo == "42501" and "row-level" not in baixo and "permission denied" not in baixo:
        return _nome_novo(texto)  # ex.: "Só o administrador do Performance SST libera contas."
    if status == 401 or "jwt expired" in baixo:
        return SESSAO_EXPIROU
    if status == 403 or codigo == "42501":
        return SEM_ACESSO
    if status == 404 or codigo in ("PGRST202", "PGRST205", "42883", "42P01"):
        return NUVEM_ANTIGA  # função ou tabela nova que ainda não foi criada lá
    return f"A nuvem recusou o pedido ({status}): {texto[:200]}"


# ── cofre do Windows (a sessão fica guardada lá, não num arquivo) ──

def _salvar_cofre(email: str, renovar: str):
    import win32cred

    win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": ALVO_COFRE, "UserName": email,
                         "CredentialBlob": renovar, "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                         "Comment": "Performance SST — sessão do programa"}, 0)


def _ler_cofre() -> tuple[str, str] | None:
    import win32cred

    try:
        c = win32cred.CredRead(ALVO_COFRE, win32cred.CRED_TYPE_GENERIC)
    except Exception:  # noqa: BLE001 — ainda não entrou neste computador
        return None
    blob = c["CredentialBlob"]
    return c["UserName"], blob.decode("utf-16-le") if isinstance(blob, bytes) else blob


def _apagar_cofre():
    import win32cred

    try:
        win32cred.CredDelete(ALVO_COFRE, win32cred.CRED_TYPE_GENERIC)
    except Exception:  # noqa: BLE001 — já não tinha sessão
        pass


def sair(sessao: Sessao | None = None):
    """Esquece a sessão deste computador (botão "Sair"). Com a sessão aberta, também avisa a nuvem,
    para a ficha guardada não valer mais em lugar nenhum. Sem internet, sai assim mesmo."""
    if sessao is not None:
        try:
            _pedir("POST", "/auth/v1/logout", sessao.token(), esquema=None)
        except ErroNuvem:
            pass
    _apagar_cofre()


# ── sessão ──

@dataclass
class Sessao:
    email: str
    _token: str
    _renovar: str
    _validade: float
    nome: str = ""        # nome na equipe do Performance SST (para mostrar na tela)
    papel: str = field(default="membro")  # "admin" ou "membro"
    funcao: str = ""      # "Técnico(a) de segurança", ... (escolhida no cadastro)
    situacao: str = "ativo"               # "ativo", "pendente" ou "desligado"
    versao_aceita: str | None = None      # última versão dos termos que a pessoa aceitou
    senha_provisoria: bool = False        # o administrador gerou uma senha provisória: trocar ao entrar
    nuvem_nova: bool = True               # False = a nuvem ainda não tem as funções de conta (parte 2)

    def token(self) -> str:
        """O login vale 1 hora. Perto de vencer, renova sozinho com a ficha de renovar (refresh token)."""
        if time.time() > self._validade - 60:
            r = _pedir("POST", "/auth/v1/token?grant_type=refresh_token", esquema=None,
                       json={"refresh_token": self._renovar})
            self._token, self._renovar = r["access_token"], r["refresh_token"]
            self._validade = time.time() + int(r.get("expires_in", 3600))
            _salvar_cofre(self.email, self._renovar)  # cada ficha só vale uma vez: guarda a nova
        return self._token

    def _rpc(self, funcao: str, **args):
        """Chama uma função do banco (rpc) com o login desta sessão."""
        return _pedir("POST", f"/rest/v1/rpc/{funcao}", self.token(), json=args)

    def tem_acesso(self) -> bool:
        return bool(self._rpc("tenho_acesso"))

    # ── termos (LGPD) ──
    @property
    def precisa_aceitar(self) -> bool:
        """True = mostrar os termos antes de entrar (nunca aceitou, ou o texto mudou de versão).
        Com a nuvem ainda sem a parte 2, não tem onde guardar o aceite: não trava a pessoa."""
        return self.nuvem_nova and self.versao_aceita != VERSAO_TERMOS

    def aceitar_documentos(self):
        """Guarda na nuvem que a pessoa aceitou os termos e a política desta versão (com a hora)."""
        self._rpc("aceitar_documentos", versao=VERSAO_TERMOS)
        self.versao_aceita = VERSAO_TERMOS

    # ── direitos da LGPD ──
    def meus_dados(self) -> dict:
        """Tudo o que a nuvem guarda sobre a pessoa (para o botão "Baixar os meus dados")."""
        dados = self._rpc("meus_dados") or {}
        dados["neste_computador"] = ("A sessão do Performance SST e o login da OnSafety ficam no Gerenciador de "
                                     "Credenciais do Windows deste computador. O banco do programa "
                                     "(%LOCALAPPDATA%\\OnSafe\\onsafe.db) tem a cópia dos dados das obras.")
        return dados

    def corrigir_dados(self, nome: str, funcao: str | None = None):
        """Corrige o próprio nome e a função."""
        nome = " ".join((nome or "").split())
        if len(nome.split()) < 2:
            raise ErroNuvem("Escreva o nome completo.")
        funcao = self.funcao if funcao is None else funcao
        self._rpc("corrigir_dados", nome=nome, funcao=funcao or "")
        self.nome, self.funcao = nome, funcao or ""

    def apagar_conta(self, senha: str, con: sqlite3.Connection | None = None) -> str:
        """Apaga a conta (LGPD). Pede a senha de novo para ninguém apagar a conta de outra pessoa
        num computador deixado aberto. As marcações feitas nas obras ficam, com o nome trocado por
        "pessoa removida" (aqui no computador e na nuvem)."""
        try:
            r = _pedir("POST", "/auth/v1/token?grant_type=password", esquema=None,
                       json={"email": self.email, "password": senha})
        except ErroNuvem as e:
            if "não conferem" in str(e):
                raise ErroNuvem("A senha não confere.") from None
            raise
        # usa o login recém-feito (prova de que é a própria pessoa) para apagar
        _pedir("POST", "/rest/v1/rpc/excluir_minha_conta", r["access_token"], json={})
        _anonimizar_local(self.nome, con)
        _apagar_cofre()
        return ("Pronto: a sua conta foi apagada. As marcações nas obras ficaram com o nome trocado por "
                "\u201cpessoa removida\u201d.")

    excluir_conta = apagar_conta  # o mesmo, com outro nome (a tela aceita os dois)

    def trocar_senha(self, nova: str):
        """Troca a senha da própria conta (ex.: no primeiro acesso, trocar a senha provisória)."""
        falta = conferir_senha(nova, self.email, self.nome)
        if falta:
            raise ErroNuvem(_frase_senha(falta))
        _pedir("PUT", "/auth/v1/user", self.token(), esquema=None, json={"password": nova})
        if self.senha_provisoria:
            try:
                self._rpc("senha_trocada")
            except ErroNuvem:
                pass  # a troca valeu; só o aviso de "senha provisória" fica para a próxima
            self.senha_provisoria = False

    # ── administrador ──
    def cadastros(self) -> list[dict]:
        """Todas as contas: usuario, email, nome, funcao, papel, situacao, criado_em, ultimo_acesso."""
        return self._rpc("cadastros") or []

    def aprovar(self, usuario: str, papel: str = "membro"):
        """Libera o acesso de um cadastro (ou muda o papel de quem já está liberado)."""
        self._rpc("aprovar", usuario=usuario, papel=papel)

    def desligar(self, usuario: str):
        """Tira o acesso de alguém (sem apagar a conta). Derruba as sessões abertas da pessoa."""
        self._rpc("desligar", usuario=usuario)

    def redefinir_senha(self, usuario: str) -> str:
        """Gera uma senha provisória forte para quem esqueceu a senha. Devolve a senha para o
        administrador passar para a pessoa (ela troca ao entrar). Sem e-mail próprio, é assim."""
        provisoria = gerar_senha_provisoria()
        self._rpc("redefinir_senha", usuario=usuario, provisoria=provisoria)
        return provisoria

    # ── dados ──
    def enviar(self, pacote: dict) -> dict:
        """Manda o pacote de montar_pacote(). Volta quantas visitas e resultados o banco gravou."""
        return self._rpc("enviar", pacote=pacote)

    def ler_calendario(self, inicio: date, fim: date) -> list[dict]:
        """O calendário já calculado (visão v_calendario), para as telas lerem da nuvem."""
        return _pedir("GET", "/rest/v1/v_calendario", self.token(),
                      params={"prazo": [f"gte.{inicio.isoformat()}", f"lte.{fim.isoformat()}"],
                              "order": "grupo,codigo,ordem"})

    def baixar_registros(self, desde: int, lote: int = 1000) -> list[dict]:
        """As linhas da tabela registros com versão maior que `desde`, em ordem (de mil em mil)."""
        tudo = []
        while True:
            parte = _pedir("GET", "/rest/v1/registros", self.token(),
                           params={"select": "tabela,chave,dados,versao", "versao": f"gt.{desde}",
                                   "order": "versao.asc", "limit": str(lote)}) or []
            tudo += parte
            if len(parte) < lote:
                return tudo
            desde = parte[-1]["versao"]

    def gravar_registros(self, itens: list[dict], lote: int = 500):
        """Grava (ou troca) linhas na tabela registros: [{tabela, chave, dados}] (dados None = apagada).
        Vai de 500 em 500, para nenhum pedido ficar grande demais."""
        for i in range(0, len(itens), lote):
            _pedir("POST", "/rest/v1/registros", self.token(),
                   cabecalhos={"Prefer": "resolution=merge-duplicates,return=minimal"},
                   params={"on_conflict": "tabela,chave"}, json=itens[i:i + lote])


def gerar_senha_provisoria(tamanho: int = 14) -> str:
    """Senha aleatória forte (com maiúscula, minúscula, número e símbolo), sem letras parecidas (O/0, l/1)."""
    letras = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    while True:
        s = "".join(secrets.choice(letras) for _ in range(tamanho - 2))
        s += secrets.choice("!@#$%&*?") + secrets.choice(string.digits[2:])
        s = "".join(secrets.SystemRandom().sample(s, len(s)))
        if not conferir_senha(s):
            return s


def _anonimizar_local(nome: str, con: sqlite3.Connection | None):
    """Troca o nome da pessoa por "pessoa removida" nas marcações deste computador."""
    if not nome:
        return
    abrir = con is None
    try:
        if abrir:
            from onsafe import banco
            con = banco.conectar()
        with con:
            con.execute("UPDATE marcacoes_manuais SET marcado_por = 'pessoa removida' WHERE marcado_por = ?", (nome,))
    except sqlite3.Error:
        pass  # a conta já foi apagada na nuvem; o banco daqui acerta na próxima sincronia
    finally:
        if abrir and con is not None:
            con.close()


def _abrir(email: str, resposta: dict) -> Sessao:
    """Monta a sessão com a resposta do login e pergunta à nuvem quem é a pessoa (função eu)."""
    s = Sessao(email, resposta["access_token"], resposta["refresh_token"],
               time.time() + int(resposta.get("expires_in", 3600)))
    # eu() devolve nome, papel, função, situação e a versão aceita dos termos.
    # Vazio = a conta existe no login, mas não tem linha na equipe do Performance SST.
    eu = _pedir("POST", "/rest/v1/rpc/eu", s.token(), json={})
    if not eu:
        _apagar_cofre()
        raise ErroNuvem(SEM_ACESSO)
    s.nome, s.papel = eu.get("nome") or email, eu.get("papel") or "membro"
    s.funcao = eu.get("funcao") or ""
    s.versao_aceita = eu.get("versao_aceita")
    s.senha_provisoria = bool(eu.get("senha_provisoria"))
    s.nuvem_nova = "situacao" in eu  # a nuvem antiga (só parte 1) não manda a situação
    s.situacao = eu.get("situacao") or "ativo"
    if s.situacao == "desligado":
        _apagar_cofre()
        raise ErroNuvem(DESLIGADO)
    # conta pendente também fica guardada: quando o administrador liberar, o programa entra sozinho
    _salvar_cofre(email, s._renovar)
    if s.situacao == "pendente":
        raise CadastroPendente(PENDENTE)
    return s


def entrar(email: str, senha: str) -> Sessao:
    """E-mail + senha da conta do Performance SST. Guarda a sessão neste computador para a próxima vez."""
    email = email.strip().lower()
    if "@" not in email:
        raise ErroNuvem("Digite o e-mail da sua conta do Performance SST.")
    if not senha:
        raise ErroNuvem("Digite a senha.")
    r = _pedir("POST", "/auth/v1/token?grant_type=password", esquema=None, json={"email": email, "password": senha})
    return _abrir(email, r)


def continuar() -> Sessao | None:
    """Entra com a sessão guardada neste computador. None = precisa entrar com a senha."""
    salvo = _ler_cofre()
    if not salvo:
        return None
    email, renovar = salvo
    try:
        r = _pedir("POST", "/auth/v1/token?grant_type=refresh_token", esquema=None, json={"refresh_token": renovar})
    except ErroNuvem as e:
        if str(e) in (SESSAO_EXPIROU, "E-mail ou senha não conferem."):
            _apagar_cofre()  # ficha vencida ou derrubada pelo administrador: pede a senha de novo
            return None
        raise  # sem internet ou nuvem fora do ar: a tela decide (deixa usar com o que já está aqui)
    return _abrir(email, r)


def cadastrar(nome: str, email: str, senha: str, versao_termos: str = VERSAO_TERMOS, funcao: str = "",
              confirmar: str | None = None, aceitou_termos: bool = True) -> Sessao | None:
    """Cria a conta pela tela. Confere tudo de novo aqui (a tela pode ter deixado passar algo).

    O normal é levantar CadastroPendente ("Falta o administrador liberar"): a tela mostra "Pedido enviado".
    Volta a Sessao quando o e-mail era convidado (já liberado). Volta None se a nuvem pedir para
    confirmar o e-mail antes (só se um dia ligarmos o envio de e-mail)."""
    nome = " ".join((nome or "").split())
    email = (email or "").strip().lower()
    if len(nome.split()) < 2:
        raise ErroNuvem("Escreva o nome completo.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ErroNuvem("Digite um e-mail válido.")
    if not aceitou_termos:
        raise ErroNuvem("Para criar a conta, leia e aceite os termos de uso e a política de privacidade.")
    if confirmar is not None and confirmar != senha:
        raise ErroNuvem("As duas senhas não são iguais.")
    falta = conferir_senha(senha, email, nome)
    if falta:
        raise ErroNuvem(_frase_senha(falta))
    # "data" vai junto com a conta: o gatilho onsafe.nova_conta lê e cria a linha da equipe e o aceite
    r = _pedir("POST", "/auth/v1/signup", esquema=None, json={
        "email": email, "password": senha,
        "data": {"onsafe": "cadastro", "nome": nome, "funcao": funcao or "", "versao_termos": versao_termos}})
    if not r or not r.get("access_token"):
        return None  # a nuvem pediu para confirmar o e-mail primeiro
    return _abrir(email, r)


def esqueci_senha(email: str):
    """Sem um servidor de e-mail próprio, o Supabase grátis só manda e-mail para a própria equipe
    do projeto. Por isso, quem troca a senha esquecida é o administrador (senha provisória)."""
    raise ErroNuvem("Peça ao administrador do Performance SST para trocar a sua senha. Ele gera uma senha "
                    "provisória, e você troca por uma sua ao entrar.")


def documento(tipo: str) -> str:
    """Texto dos termos ("termos") ou da política de privacidade ("privacidade"), em Markdown.
    Vem junto com o programa (onsafe/recursos), para abrir mesmo sem internet."""
    if tipo not in ("termos", "privacidade"):
        raise ValueError(f"documento desconhecido: {tipo}")
    from onsafe.comum import recurso

    return recurso(f"{tipo}.md").read_text(encoding="utf-8")


# ── sincronia (o código fica em sincronia.py; aqui só repassa, para a tela achar em nuvem.*) ──

def sincronizar(sessao: Sessao, con: sqlite3.Connection) -> dict | None:
    from onsafe import sincronia

    return sincronia.sincronizar(sessao, con)


def ultima_sincronia(con: sqlite3.Connection) -> str:
    from onsafe import sincronia

    return sincronia.ultima_sincronia(con)


# ── o pacote: o que vai do banco do computador para as tabelas de relatório da nuvem ──

def _linhas(con: sqlite3.Connection, sql: str, *args) -> list[dict]:
    con.row_factory = sqlite3.Row
    return [dict(r) for r in con.execute(sql, args)]


def montar_pacote(con: sqlite3.Connection, inicio: date, fim: date) -> dict:
    """Junta tudo o que a nuvem precisa para o período [inicio, fim] (datas de prazo).
    Obras e técnicos vão pelo NOME, porque os números do computador e da nuvem são diferentes
    (a função onsafe.enviar acha o número certo lá)."""
    ini, fi = inicio.isoformat(), fim.isoformat()
    demandas = _linhas(con, "SELECT id, nome, frequencia, prazo, origem, confirmar, ordem, ativa FROM demandas")
    setores = {}
    for r in _linhas(con, "SELECT demanda_id, setor FROM demanda_setores"):
        setores.setdefault(r["demanda_id"], []).append(r["setor"])
    for d in demandas:
        d["confirmar"], d["ativa"] = bool(d["confirmar"]), bool(d["ativa"])  # SQLite guarda 0/1
        d["setores"] = setores.get(d["id"], [])

    obras = _linhas(con, "SELECT nome, codigo, grupo, onsafety_id, ativa FROM obras")
    for o in obras:
        o["ativa"] = bool(o["ativa"])

    # visitas que podem contar no período (a janela de atraso vai até o fim da semana ou do mês)
    visitas = _linhas(con, """
        SELECT v.id, o.nome AS obra, t.nome AS tecnico, v.inicio, v.fim, v.arquivo
        FROM visitas v JOIN obras o ON o.id = v.obra_id LEFT JOIN tecnicos t ON t.id = v.tecnico_id
        WHERE date(v.inicio) BETWEEN date(?, '-31 days') AND date(?, '+31 days')""", ini, fi)
    for v in visitas:
        v["setores"] = _linhas(con, """SELECT setor, conforme, nao_conforme, insuficiente, nao_aplicavel
                                       FROM visita_setores WHERE visita_id = ?""", v["id"])

    marcacoes = _linhas(con, """
        SELECT o.nome AS obra, m.demanda_id, m.prazo, m.feita_em, m.nao_se_aplica, m.marcado_por, m.observacao
        FROM marcacoes_manuais m JOIN obras o ON o.id = m.obra_id WHERE m.prazo BETWEEN ? AND ?""", ini, fi)
    for m in marcacoes:
        m["nao_se_aplica"] = bool(m["nao_se_aplica"])

    resultados = _linhas(con, """
        SELECT o.nome AS obra, r.demanda_id, r.prazo, r.janela_inicio, r.janela_fim, r.situacao, r.nota,
               r.feita_em, r.visita_id, te.nome AS executor, tr.nome AS responsavel, r.fonte
        FROM resultados r JOIN obras o ON o.id = r.obra_id
        LEFT JOIN tecnicos te ON te.id = r.executor_id LEFT JOIN tecnicos tr ON tr.id = r.responsavel_id
        WHERE r.prazo BETWEEN ? AND ?""", ini, fi)

    return {
        "demandas": demandas,
        "feriados": _linhas(con, "SELECT data, nome, abrangencia FROM feriados"),
        "obras": obras,
        "tecnicos": _linhas(con, "SELECT nome, email FROM tecnicos"),
        "visitas": visitas,
        "marcacoes": marcacoes,
        # "periodo": a nuvem troca os resultados desse período pelos que vão aqui (o programa recalcula tudo junto)
        "periodo": {"inicio": ini, "fim": fi},
        "resultados": resultados,
    }


if __name__ == "__main__":
    # Uso de conferência: python -m onsafe.nuvem 2026-12-01 2026-12-31  -> mostra o tamanho do pacote (não envia)
    import sys

    from onsafe import banco

    a, b = (date.fromisoformat(x) for x in sys.argv[1:3])
    p = montar_pacote(banco.conectar(), a, b)
    print(json.dumps({k: len(v) if isinstance(v, list) else v for k, v in p.items()}, ensure_ascii=False))
