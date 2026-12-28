"""
Robô do OnSafe (só para administrador): a pessoa pede uma mudança e o ChatGPT ou o Claude altera o programa.

Quem trabalha é o programa oficial de cada empresa (Codex, da OpenAI, e Claude Code, da Anthropic), sem alteração,
ligado na conta da própria pessoa. O OnSafe só abre esse programa numa CÓPIA do código, mostra a conversa, confere
o resultado e pede o envio. Nada aqui precisa de administrador do Windows: tudo fica em %LOCALAPPDATA%\\OnSafe\\robo.
Nenhuma chave de publicar ou do banco fica no programa: quem publica é a nuvem (robo_nuvem.py, parte da Chloe).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from onsafe.comum import PASTA_APP, recurso, registrar_erro

PASTA = (PASTA_APP / "robo").resolve()  # caminho por extenso: o Claude recusa o abreviado (MILHOR~1)
BASE, COPIA = PASTA / "projeto" / "base", PASTA / "projeto" / "copia"
ARQ_ESTADO, ARQ_INSTRUCOES = PASTA / "conversa.json", PASTA / "minhas-instrucoes.md"
HISTORICO = "onsafe/recursos/robo-historico.md"  # vai junto com o código: o time lê aqui o que o robô mudou
TEMPO_LIMITE = 30 * 60
SEM_JANELA = 0x08000000  # CREATE_NO_WINDOW
ENVIO_DESLIGADO = ("O envio para todos ainda não está ligado na nuvem do OnSafe. A mudança ficou guardada neste "
                   "computador.")

# O robô não mexe em quem protege a conta, a atualização, a nuvem e ele mesmo. A nuvem confere esta lista de novo.
PROTEGIDOS = {"__init__.py", "__main__.py", "atualizador.py", "atualizacoes.py", "nuvem.py", "sincronia.py",
              "entrada.py", "coletor.py", "previa.py", "robo.py", "robo_tela.py", "robo_nuvem.py",
              "recursos/robo-instrucoes.md", "recursos/robo-historico.md"}
TIPOS = {".py", ".md", ".png", ".ico"}


class ErroRobo(Exception):
    """Problema com uma frase pronta para mostrar."""


# ── os dois provedores ──

class Provedor:
    chave = nome = empresa = arquivo = var_conta = ""
    tamanho = 0  # MB que baixa

    def exe(self) -> list[str]:
        """O programa oficial, baixado na pasta do OnSafe. A variável de ambiente é só para os testes."""
        if teste := os.environ.get(f"ONSAFE_ROBO_{self.chave.upper()}"):
            return json.loads(teste)
        return [str(PASTA / "programas" / self.chave / self.arquivo)]

    def instalado(self) -> bool:
        return Path(self.exe()[0]).exists()

    def ambiente(self) -> dict:
        """Sem chaves de API do computador (senão cobraria fora do plano) e com a conta numa pasta só do OnSafe."""
        amb = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("CLAUDE", "ANTHROPIC_", "OPENAI_", "CODEX_"))}
        if not os.environ.get("ONSAFE_ROBO_CONTA_DO_PC"):  # só nos testes usa a conta que já está no computador
            pasta = PASTA / "contas" / self.chave
            pasta.mkdir(parents=True, exist_ok=True)
            amb[self.var_conta] = str(pasta)
        return amb

    def _rodar(self, *args, tempo=60) -> subprocess.CompletedProcess:
        return subprocess.run([*self.exe(), *args], check=False, env=self.ambiente(), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=tempo,
                              creationflags=SEM_JANELA)

    def conectado(self) -> bool:
        try:
            return self.instalado() and self._ver_conta()
        except (OSError, subprocess.SubprocessError, ValueError):
            return False


class ChatGPT(Provedor):
    chave, nome, empresa, arquivo = "chatgpt", "ChatGPT", "OpenAI", "bin/codex.exe"
    var_conta, tamanho = "CODEX_HOME", 209
    args_entrar, args_sair = ("login",), ("logout",)

    def _ver_conta(self):
        return self._rodar("login", "status").returncode == 0

    def origem(self) -> tuple[str, str]:
        r = _json("https://api.github.com/repos/openai/codex/releases/latest")
        for a in r.get("assets", []):
            if a["name"] == "codex-package-x86_64-pc-windows-msvc.tar.gz" and str(a.get("digest")).startswith("sha256:"):
                return a["browser_download_url"], a["digest"][7:]
        raise ErroRobo("Não achei o programa do ChatGPT para Windows. Tente mais tarde.")

    def comando(self, sessao: str | None) -> list[str]:
        # mxc: a proteção do Windows que não pede administrador. Sem ela o Codex recusa; nunca rodamos sem proteção.
        base = [*self.exe(), "exec", "--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
                "-s", "workspace-write", "-c", "windows.sandbox=mxc", "-C", str(COPIA)]
        return [*base, "resume", sessao, "-"] if sessao else [*base, "-"]

    def ler(self, ev: dict):
        tipo, item = ev.get("type"), ev.get("item") or {}
        if tipo == "thread.started":
            yield "sessao", ev.get("thread_id")
        elif tipo == "item.completed" and item.get("type") == "agent_message":
            yield "texto", item.get("text", "")
        elif tipo == "item.started" and item.get("type") in ("command_execution", "tool_call"):
            yield "passo", "Lendo o programa"
        elif tipo == "item.completed" and item.get("type") == "file_change":
            if item.get("status") == "failed":
                yield "bloqueio", ""
            for c in item.get("changes", []):
                yield "passo", f"Mudando {Path(c.get('path', '')).name}"
        elif tipo == "turn.completed":
            yield "fim", ""
        elif tipo == "turn.failed":
            yield "erro", str((ev.get("error") or {}).get("message", ""))


class Claude(Provedor):
    chave, nome, empresa, arquivo = "claude", "Claude", "Anthropic", "claude.exe"
    var_conta, tamanho = "CLAUDE_CONFIG_DIR", 329
    args_entrar, args_sair = ("auth", "login"), ("auth", "logout")
    FERRAMENTAS = "Read,Edit,Write,Glob,Grep"  # só arquivos da cópia: não roda comandos nem abre a internet

    def _ver_conta(self):
        return bool(json.loads(self._rodar("auth", "status").stdout or "{}").get("loggedIn"))

    def origem(self) -> tuple[str, str]:
        raiz = "https://downloads.claude.ai/claude-code-releases"
        versao = _ler(f"{raiz}/latest").decode().strip()
        p = _json(f"{raiz}/{versao}/manifest.json")["platforms"]["win32-x64"]
        return f"{raiz}/{versao}/win32-x64/claude.exe", p["checksum"]

    def comando(self, sessao: str | None) -> list[str]:
        base = [*self.exe(), "-p", "--output-format", "stream-json", "--verbose", "--restricted",
                "--strict-mcp-config", "--tools", self.FERRAMENTAS, "--permission-mode", "acceptEdits",
                "--append-system-prompt-file", str(COPIA / "AGENTS.md")]
        return [*base, "--resume", sessao] if sessao else base

    def ler(self, ev: dict):
        tipo = ev.get("type")
        if tipo == "system" and ev.get("subtype") == "init":
            yield "sessao", ev.get("session_id")
        elif tipo == "assistant" and not ev.get("parent_tool_use_id"):
            for b in ev.get("message", {}).get("content", []):
                if b.get("type") == "text":
                    yield "texto", b.get("text", "")
                elif b.get("type") == "tool_use":
                    arq = Path(str(b.get("input", {}).get("file_path", ""))).name
                    yield "passo", f"Mudando {arq}" if b.get("name") in ("Edit", "Write") else "Lendo o programa"
        elif tipo == "result":
            yield ("erro", str(ev.get("result", ""))) if ev.get("is_error") else ("fim", "")


PROVEDORES = {p.chave: p for p in (ChatGPT(), Claude())}


def _frase_erro(prov: Provedor, texto: str) -> str:
    t = texto.lower()
    if any(p in t for p in ("usage limit", "rate limit", "session limit", "weekly limit", "quota", "429")):
        return f"O limite de uso do seu plano do {prov.nome} acabou por enquanto. Tente mais tarde."
    if any(p in t for p in ("log in", "login", "401", "unauthorized", "authenticat", "sign in")):
        return f"O {prov.nome} pediu para entrar de novo. Clique em Conta › Trocar de conta."
    if "sandbox" in t or "mxc" in t:
        return ("Este Windows não tem a proteção que o ChatGPT precisa para trabalhar sem administrador. "
                "Use o Claude neste computador.")
    if any(p in t for p in ("network", "connect", "timed out", "dns", "stream")):
        return f"Não consegui falar com o {prov.nome}. Confira a internet e tente de novo."
    return f"O {prov.nome} parou no meio. Tente pedir de novo."


# ── baixar o programa oficial ──

def _abrir(url: str, tempo=30):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "OnSafe"}), timeout=tempo)


def _ler(url: str) -> bytes:
    with _abrir(url) as r:
        return r.read()


def _json(url: str) -> dict:
    return json.loads(_ler(url))


def instalar(prov: Provedor, progresso, parar: threading.Event):
    """Baixa do endereço oficial, confere a assinatura do arquivo (SHA-256) e só então põe no lugar."""
    pasta = PASTA / "programas"
    pasta.mkdir(parents=True, exist_ok=True)
    parcial, novo, destino = pasta / f"{prov.chave}.parcial", pasta / f"{prov.chave}.novo", pasta / prov.chave
    try:
        url, certo = prov.origem()
        soma, lido = hashlib.sha256(), 0
        with _abrir(url, 60) as r, parcial.open("wb") as f:
            total = int(r.headers.get("Content-Length") or prov.tamanho * 1_000_000)
            while pedaco := r.read(1 << 20):
                if parar.is_set():
                    raise ErroRobo("A instalação foi cancelada.")
                f.write(pedaco)
                soma.update(pedaco)
                lido += len(pedaco)
                progresso(min(lido / total, 1.0))
        if soma.hexdigest().lower() != certo.lower():
            raise ErroRobo("O arquivo baixado veio diferente do original e foi apagado. Tente de novo.")
        shutil.rmtree(novo, ignore_errors=True)
        novo.mkdir()
        if url.endswith(".tar.gz"):  # o Codex são vários programas que precisam ficar juntos
            with tarfile.open(parcial) as pacote:
                pacote.extractall(novo, filter="data")
        else:
            os.replace(parcial, novo / prov.arquivo)
        if not (novo / prov.arquivo).exists():
            raise ErroRobo(f"O pacote do {prov.nome} mudou de formato. Avise quem cuida do OnSafe.")
        shutil.rmtree(destino, ignore_errors=True)
        os.replace(novo, destino)
    except (OSError, tarfile.TarError) as e:
        registrar_erro(e, f"instalar {prov.nome}")
        raise ErroRobo(f"Não consegui baixar o programa do {prov.nome}. Confira a internet e o espaço no disco.") from e
    finally:
        parcial.unlink(missing_ok=True)
        shutil.rmtree(novo, ignore_errors=True)


# ── a cópia do código ──

def _nuvem():
    """A parte da nuvem. None = não existe, ou os testes pediram o código desta pasta (só rodando do código)."""
    if os.environ.get("ONSAFE_ROBO_LOCAL") and not getattr(sys, "frozen", False):
        return None
    try:
        from onsafe import robo_nuvem
        return robo_nuvem
    except ImportError:
        return None


def _arquivos(raiz: Path) -> dict[str, Path]:
    achados = {}
    for p in (raiz / "onsafe").rglob("*"):
        if p.is_file() and "__pycache__" not in p.parts:
            achados[p.relative_to(raiz).as_posix()] = p
    if (raiz / "CHANGELOG.md").exists():
        achados["CHANGELOG.md"] = raiz / "CHANGELOG.md"
    return achados


def _permitido(nome: str) -> bool:
    if nome == "CHANGELOG.md":
        return True
    return nome.startswith("onsafe/") and nome[7:].lower() not in PROTEGIDOS and Path(nome).suffix.lower() in TIPOS


def baixar_codigo(sessao):
    """Põe em BASE o código da versão que está no ar e começa a cópia igual a ele."""
    nuvem = _nuvem()
    if nuvem is None and getattr(sys, "frozen", False):
        raise ErroRobo("O robô ainda não está ligado na nuvem do OnSafe. Falta essa parte para ele receber o código.")
    shutil.rmtree(BASE.parent, ignore_errors=True)
    BASE.mkdir(parents=True)
    if nuvem is not None:
        marca = nuvem.baixar_codigo(sessao, BASE)
    else:  # rodando do código (desenvolvimento): usa a própria pasta do projeto
        raiz = Path(__file__).resolve().parent.parent
        for nome, p in _arquivos(raiz).items():
            (BASE / nome).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, BASE / nome)
        marca = "local"
    shutil.copytree(BASE, COPIA)
    return marca


def desfazer_proibidos() -> list[str]:
    """Volta ao original o que o robô mexeu e não podia. Devolve os nomes."""
    antes, agora = _arquivos(BASE), _arquivos(COPIA)
    voltou = []
    for nome in antes.keys() | agora.keys():
        if _permitido(nome):
            continue
        a, b = antes.get(nome), agora.get(nome)
        if a and b and a.read_bytes() == b.read_bytes():
            continue
        voltou.append(nome)
        if a:
            (COPIA / nome).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(a, COPIA / nome)
        else:
            b.unlink()
    return sorted(voltou)


def mudancas() -> dict[str, bytes | None]:
    """O que mudou na cópia, só do que é permitido. None = o arquivo foi apagado."""
    if not BASE.exists() or not COPIA.exists():
        return {}
    antes, agora = _arquivos(BASE), _arquivos(COPIA)
    saida = {}
    for nome in sorted(antes.keys() | agora.keys()):
        if not _permitido(nome):
            continue
        novo = agora[nome].read_bytes() if nome in agora else None
        if nome not in antes or novo != antes[nome].read_bytes():
            saida[nome] = novo
    return saida


def minhas_instrucoes() -> str:
    try:
        return ARQ_INSTRUCOES.read_text(encoding="utf-8")
    except OSError:
        return ""


def salvar_instrucoes(texto: str):
    PASTA.mkdir(parents=True, exist_ok=True)
    ARQ_INSTRUCOES.write_text(texto.strip(), encoding="utf-8")


def escrever_instrucoes():
    """AGENTS.md da cópia: o que o robô precisa saber (memória do projeto + instruções de quem administra)."""
    partes = [recurso("robo-instrucoes.md").read_text(encoding="utf-8")]
    if minhas_instrucoes():
        partes.append("# Instruções de quem administra\n\n" + minhas_instrucoes())
    hist = BASE / HISTORICO
    if hist.exists():
        partes.append(hist.read_text(encoding="utf-8"))
    (COPIA / "AGENTS.md").write_text("\n\n".join(partes), encoding="utf-8")


def linha_historico(pedido: str, resumo: str) -> bytes:
    """O histórico do projeto com esta mudança no fim. Vai no envio, para o time e o próprio robô lerem depois."""
    arq = BASE / HISTORICO
    texto = arq.read_text(encoding="utf-8") if arq.exists() else "# O que o robô já mudou\n"
    um = lambda t: " ".join(t.split())[:600]
    return (texto.rstrip() + f"\n\n- **{datetime.now():%d/%m/%Y}** · Pedido: {um(pedido)}\n  Feito: {um(resumo)}\n").encode()


# ── conferir e mostrar a prévia ──

def _comando_previa(modo: str) -> list[str]:
    prog = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "onsafe"]
    return [*prog, modo, str(COPIA)]


def _pasta_do_programa() -> str:
    return str(Path(__file__).resolve().parent.parent) if not getattr(sys, "frozen", False) else str(PASTA)


def conferir() -> str:
    """Abre todas as telas da cópia, no claro e no escuro, sem mexer em nada real. "" = tudo certo."""
    for nome, dados in mudancas().items():
        if nome.endswith(".py") and dados is not None:
            try:
                compile(dados, nome, "exec")
            except (SyntaxError, ValueError) as e:
                return f"{nome}: {e}"
    saida = PASTA / "conferencia.txt"
    saida.unlink(missing_ok=True)
    try:
        subprocess.run([*_comando_previa("--previa-conferir"), str(saida)], cwd=_pasta_do_programa(), timeout=120,
                       check=False, creationflags=SEM_JANELA, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "O programa abriu, mas travou ao passar pelas telas."
    if not saida.exists():
        return "O programa alterado fechou sozinho antes de abrir as telas."
    return saida.read_text(encoding="utf-8").strip()


def abrir_previa() -> subprocess.Popen:
    return subprocess.Popen(_comando_previa("--previa"), cwd=_pasta_do_programa(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ── a conversa (vive fora da tela: trocar o tema ou fechar o painel não interrompe) ──

OCUPADO = {"instalando", "entrando", "trabalhando", "conferindo", "enviando", "publicando"}


class Conversa:
    """fase: escolher, instalando, entrando, livre, trabalhando, conferindo, pronto, enviando, publicando,
    publicada. A tela só lê os campos e redesenha quando `mudou` cresce."""

    def __init__(self):
        self.mudou, self.fase, self.erro = 0, "escolher", ""
        self.prov: Provedor | None = None
        self.sessao_ia: str | None = None
        self.mensagens: list[dict] = []
        self.passo, self.fracao = "", 0.0
        self.arquivos: list[str] = []
        self.pedido, self.envio, self.marca, self.versao = "", None, None, ""
        self.conferida = False  # a cópia de agora abriu todas as telas sem erro
        self._proc: subprocess.Popen | None = None
        self._parar = threading.Event()
        self._ler_estado()

    # guardar entre uma abertura e outra
    def _ler_estado(self):
        try:
            d = json.loads(ARQ_ESTADO.read_text(encoding="utf-8"))
            self.prov = PROVEDORES.get(d.get("provedor"))
            self.sessao_ia, self.mensagens = d.get("sessao"), d.get("mensagens", [])
            self.pedido, self.marca, self.envio = d.get("pedido", ""), d.get("marca"), d.get("envio")
            self.conferida = bool(d.get("conferida"))
        except (OSError, ValueError, AttributeError):
            return
        if self.prov and self.prov.instalado():
            self.arquivos = [] if self.envio else list(mudancas())
            self.fase = "publicada" if self.envio else "pronto" if self.arquivos and d.get("conferida") else "livre"

    def _guardar(self):
        PASTA.mkdir(parents=True, exist_ok=True)
        ARQ_ESTADO.write_text(json.dumps({
            "provedor": self.prov.chave if self.prov else None, "sessao": self.sessao_ia, "pedido": self.pedido,
            "marca": self.marca, "envio": self.envio, "conferida": self.conferida,
            "mensagens": self.mensagens[-100:]}, ensure_ascii=False, indent=1), encoding="utf-8")

    def _ir(self, fase: str | None = None, passo: str | None = None, fracao: float | None = None):
        if fase:
            self.fase = fase
        if passo is not None:
            self.passo = passo
        if fracao is not None:
            self.fracao = fracao
        self.mudou += 1

    def dizer(self, quem: str, texto: str):
        """quem: eu, robo, aviso ou erro."""
        if texto.strip():
            self.mensagens.append({"quem": quem, "texto": texto.strip()})
            self.mudou += 1

    def _em_fundo(self, fazer, volta: str):
        """Roda fora da tela. Se der erro, mostra a frase e volta para a fase `volta`."""
        self.erro = ""
        self._parar.clear()

        def trabalho():
            try:
                fazer()
            except ErroRobo as e:
                self.erro = str(e)
                self._ir(volta)
            except Exception as e:  # noqa: BLE001
                from onsafe.nuvem import ErroNuvem
                if not isinstance(e, ErroNuvem):
                    registrar_erro(e, "robô")
                self.erro = str(e) if isinstance(e, ErroNuvem) else "Algo deu errado. O erro foi anotado em erros.log."
                self._ir(volta)
            finally:
                self._guardar()

        threading.Thread(target=trabalho, daemon=True).start()

    @property
    def ocupado(self) -> bool:
        return self.fase in OCUPADO

    # conta
    def conectar(self, chave: str):
        if self.ocupado:
            return
        prov, conferida = PROVEDORES[chave], self.conferida
        self._ir("instalando" if not prov.instalado() else "entrando", "", 0.0)

        def fazer():
            if not prov.instalado():
                instalar(prov, lambda f: self._ir(fracao=f), self._parar)
            self._ir("entrando")
            if not prov.conectado():
                self._entrar(prov)
            if self.prov is not prov:
                self.sessao_ia = None  # cada provedor tem a sua conversa
            self.prov = prov
            self._ir("pronto" if conferida else "livre")

        self._em_fundo(fazer, "escolher")

    def _entrar(self, prov: Provedor):
        """O programa oficial abre o navegador na página da empresa; a senha nunca passa pelo OnSafe."""
        self._proc = subprocess.Popen([*prov.exe(), *prov.args_entrar], env=prov.ambiente(), stdin=subprocess.PIPE,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True,
                                      encoding="utf-8", creationflags=SEM_JANELA)
        fim = time.time() + 10 * 60
        while self._proc.poll() is None:
            if self._parar.is_set() or time.time() > fim:
                self._matar()
                raise ErroRobo("A entrada foi cancelada." if self._parar.is_set() else
                               "Passou do tempo de entrar. Clique de novo para tentar.")
            time.sleep(.2)
        self._proc = None
        if not prov.conectado():
            raise ErroRobo(f"O {prov.nome} não confirmou a conta. Clique de novo para tentar.")

    def colar_codigo(self, codigo: str):
        """Quando o navegador mostra um código em vez de voltar sozinho."""
        p = self._proc
        if self.fase == "entrando" and p and p.stdin and codigo.strip():
            try:
                p.stdin.write(codigo.strip() + "\n")
                p.stdin.flush()
            except OSError:
                pass

    def desconectar(self):
        """Sai da conta só aqui no OnSafe e volta para a escolha. A conversa e a mudança ficam guardadas."""
        if self.ocupado or not self.prov:
            return
        prov = self.prov

        def fazer():
            try:
                prov._rodar(*prov.args_sair)
            except (OSError, subprocess.SubprocessError) as e:
                registrar_erro(e, "sair do robô")
                raise ErroRobo(f"Não consegui sair do {prov.nome}. Tente de novo.") from e
            self.prov, self.sessao_ia = None, None
            self._ir("escolher")

        self._em_fundo(fazer, self.fase)

    # pedir uma mudança
    def pedir(self, texto: str, sessao=None):
        texto = texto.strip()
        if not texto or self.ocupado or not self.prov:
            return
        self.dizer("eu", texto)
        self._ir("trabalhando", "Pensando")

        def fazer():
            if self.envio or not COPIA.exists() or not mudancas():  # começa do código que está no ar
                self._ir(passo="Pegando o código do OnSafe")
                self.marca, self.envio, self.pedido = baixar_codigo(sessao), None, ""
            self.conferida = False
            self.pedido = f"{self.pedido}\n{texto}".strip()
            escrever_instrucoes()
            self._ir(passo="Pensando")
            self._turno(texto)
            for tentativa in range(3):
                voltou = desfazer_proibidos()
                if voltou:
                    self.dizer("aviso", "Esta parte é protegida e voltou como era: " +
                               ", ".join(Path(v).name for v in voltou) + ".")
                self.arquivos = list(mudancas())
                if not self.arquivos:
                    self._ir("livre")
                    return
                self._ir("conferindo", "Abrindo todas as telas para conferir")
                problema = conferir()
                if self._parar.is_set():
                    raise ErroRobo("Parado. A mudança não foi conferida; peça para continuar ou descarte.")
                self.conferida = not problema
                if not problema:
                    self._ir("pronto")
                    return
                if tentativa == 2:
                    break
                self._ir("trabalhando", "Achei um erro e estou consertando")
                self._turno("O OnSafe abriu todas as telas da cópia e deu este erro. Conserte:\n\n" + problema[-3000:])
            raise ErroRobo("A mudança ainda dá erro ao abrir as telas, então não pode ser enviada. "
                           "Explique de outro jeito ou descarte.")

        self._em_fundo(fazer, "livre")

    def _turno(self, texto: str):
        prov = self.prov
        self._proc = p = subprocess.Popen(
            prov.comando(self.sessao_ia), cwd=COPIA, env=prov.ambiente(), stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
            creationflags=SEM_JANELA)
        restos: list[str] = []
        lado = threading.Thread(target=lambda: restos.extend(p.stderr), daemon=True)
        lado.start()
        estourou = threading.Event()
        relogio = threading.Timer(TEMPO_LIMITE, lambda: (estourou.set(), self._matar(p)))
        relogio.daemon = True
        relogio.start()
        fim, erro, bloqueio = False, "", False
        try:
            try:
                p.stdin.write(texto)
                p.stdin.close()
            except OSError:
                pass  # fechou antes de ler: a saída abaixo diz o motivo
            for linha in p.stdout:
                try:
                    ev = json.loads(linha)
                except ValueError:
                    continue
                for tipo, valor in prov.ler(ev):
                    if tipo == "texto":
                        self.dizer("robo", valor)
                    elif tipo == "passo":
                        self._ir(passo=valor)
                    elif tipo == "sessao" and valor:
                        self.sessao_ia = valor
                    elif tipo == "fim":
                        fim = True
                    elif tipo == "erro":
                        erro = valor or "?"
                    elif tipo == "bloqueio":
                        bloqueio = True
            p.wait()
            lado.join(5)
        finally:
            relogio.cancel()
            self._proc = None
        if self._parar.is_set():
            raise ErroRobo("Parado. Nada foi enviado.")
        if estourou.is_set():
            raise ErroRobo("O pedido passou de 30 minutos e foi parado. Tente dividir em pedidos menores.")
        if bloqueio and not mudancas():
            raise ErroRobo(_frase_erro(prov, "sandbox"))
        if erro or not fim:
            detalhe = erro + "\n" + "".join(restos[-20:])
            registrar_erro(RuntimeError(detalhe[-3000:]), f"robô ({prov.nome})")
            if not mudancas():
                self.sessao_ia = None  # a conversa guardada pode ter sumido: a próxima começa limpa
            raise ErroRobo(_frase_erro(prov, detalhe))

    def parar(self):
        self._parar.set()
        self._matar()

    def _matar(self, p=None):
        p = p or self._proc
        if p and p.poll() is None:  # /T: leva junto os processos que ele abriu
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True,
                           check=False, creationflags=SEM_JANELA)

    # o que fazer com a mudança
    def descartar(self):
        if self.ocupado:
            return
        shutil.rmtree(BASE.parent, ignore_errors=True)
        self.conferida = False
        self.arquivos, self.pedido, self.envio, self.sessao_ia, self.erro = [], "", None, None, ""
        self.dizer("aviso", "Mudança descartada. O programa continua como estava.")
        self._ir("livre")
        self._guardar()

    def conversa_nova(self):
        if self.ocupado or self.arquivos:
            return
        self.mensagens, self.sessao_ia, self.erro = [], None, ""
        self._ir("livre")
        self._guardar()

    def enviar(self, sessao):
        """Manda para a nuvem conferir, montar e publicar para todos."""
        if self.fase != "pronto":
            return
        self._ir("enviando", "Enviando para a nuvem")

        def fazer():
            nuvem = _nuvem()
            if nuvem is None:
                raise ErroRobo(ENVIO_DESLIGADO)
            resumo = next((m["texto"] for m in reversed(self.mensagens) if m["quem"] == "robo"), self.pedido)
            arquivos = {**mudancas(), HISTORICO: linha_historico(self.pedido, resumo)}
            self.envio = nuvem.enviar_mudanca(sessao, self.marca, arquivos, resumo, self.pedido)
            self._guardar()  # fechar o OnSafe agora não perde o envio
            self._acompanhar(nuvem, sessao)

        self._em_fundo(fazer, "pronto")

    def _acompanhar(self, nuvem, sessao):
        self._ir("publicando", "Conferindo na nuvem")
        fim = time.time() + 40 * 60
        while time.time() < fim:
            s = nuvem.situacao(sessao, self.envio)
            if s["etapa"] == "publicada":
                self.versao, self.arquivos, self.conferida = s.get("versao", ""), [], False
                self.dizer("robo", f"A versão {self.versao} está no ar para todos. Para receber, abra Atualizações "
                                   "no menu e clique em Instalar agora. Avise a equipe para fazer o mesmo.")
                self._ir("publicada")
                return
            if s["etapa"] == "recusada":
                self.envio = None
                raise ErroRobo("A nuvem não publicou: " + (s.get("texto") or "a conferência deu erro."))
            self._ir(passo={"montando": "Montando a versão nova"}.get(s["etapa"], "Conferindo na nuvem"))
            time.sleep(float(os.environ.get("ONSAFE_ROBO_ESPERA", "10")))
        self.dizer("aviso", "A publicação está demorando. Olhe a página Atualizações daqui a pouco.")
        self._ir("publicada")

    def desfazer(self, sessao):
        """Publica de novo a versão de antes desta mudança."""
        if self.fase != "publicada" or not self.envio:
            return
        self._ir("enviando", "Pedindo para desfazer")

        def fazer():
            nuvem = _nuvem()
            if nuvem is None:
                raise ErroRobo(ENVIO_DESLIGADO)
            self.envio = nuvem.desfazer(sessao, self.envio)
            self._acompanhar(nuvem, sessao)

        self._em_fundo(fazer, "publicada")
