"""
IA do SESMT (só para administrador): a pessoa pede uma mudança e o ChatGPT ou o Claude altera o programa.

Quem trabalha é o programa oficial de cada empresa (Codex, da OpenAI, e Claude Code, da Anthropic), sem alteração,
ligado na conta da própria pessoa. O Performance SST só abre esse programa numa CÓPIA do código, mostra a conversa, confere
o resultado e pede o envio. Nada aqui precisa de administrador do Windows: tudo fica em %LOCALAPPDATA%\\OnSafe\\robo.
Nenhuma chave de publicar ou do banco fica no programa: quem publica é a nuvem (robo_nuvem.py, parte da Chloe).
"""

from __future__ import annotations

import errno
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

from onsafe.comum import PASTA_APP, recurso, registrar_erro

PASTA = (PASTA_APP / "robo").resolve()  # caminho por extenso: o Claude recusa o abreviado (MILHOR~1)
BASE, COPIA = PASTA / "projeto" / "base", PASTA / "projeto" / "copia"
ARQ_ESTADO, ARQ_INSTRUCOES = PASTA / "conversa.json", PASTA / "minhas-instrucoes.md"
HISTORICO = "onsafe/recursos/robo-historico.md"  # vai junto com o código: o time lê aqui o que a IA do SESMT mudou
LIMITE_MEMORIA = 32 * 1024  # bytes do AGENTS.md, incluindo títulos e quebras de linha
PEDIDOS_CONVERSA_LONGA = 20  # sugestão para trocar de assunto, sem tentar medir o limite do provedor
TEMPO_LIMITE = 30 * 60
SEM_JANELA = 0x08000000  # CREATE_NO_WINDOW
ENVIO_DESLIGADO = ("O envio para todos ainda não está ligado na nuvem do Performance SST. A mudança ficou guardada neste "
                   "computador.")

# A IA não mexe em quem protege a conta, a atualização, a nuvem e ela mesma. A nuvem confere esta lista de novo.
PROTEGIDOS = {"__init__.py", "__main__.py", "atualizador.py", "atualizacoes.py", "nuvem.py", "sincronia.py",
              "entrada.py", "coletor.py", "previa.py", "robo.py", "robo_tela.py", "robo_nuvem.py",
              "recursos/robo-instrucoes.md", "recursos/robo-historico.md"}
TIPOS = {".py", ".md", ".png", ".ico"}


class ErroRobo(Exception):
    """Problema com uma frase pronta para mostrar. O tipo diz que cartão a tela mostra e qual é o próximo passo."""

    def __init__(self, frase: str, tipo: str = ""):
        super().__init__(frase)
        self.tipo = tipo


# Tipos em que o pedido fica guardado, para tentar de novo ou continuar com a outra conta
RETOMA = {"internet", "limite", "conta", "sistema", "parou"}

LUGARES = {"telas.py": "as telas", "agenda_tela.py": "a página Agenda por TST", "usuarios.py": "a página Usuários", "tema.py": "as cores e as letras",
           "app.py": "o menu e a janela", "rotina.py": "as contas da nota", "painel.py": "as contas da nota",
           "banco.py": "os dados guardados neste computador"}


def _mudando(caminho: str) -> str:
    """O que a IA está mudando, sem nome de arquivo."""
    nome = Path(caminho).name
    return "Escrevendo a novidade" if nome == "CHANGELOG.md" else f"Mudando {LUGARES.get(nome, 'o programa')}"


# ── os dois provedores ──

class Provedor:
    chave = nome = empresa = arquivo = var_conta = ""
    tamanho = 0  # MB que baixa

    def exe(self) -> list[str]:
        """O programa oficial, baixado na pasta do Performance SST. A variável de ambiente é só para os testes."""
        if teste := os.environ.get(f"ONSAFE_ROBO_{self.chave.upper()}"):
            return json.loads(teste)
        return [str(PASTA / "programas" / self.chave / self.arquivo)]

    def instalado(self) -> bool:
        return Path(self.exe()[0]).exists()

    def ambiente(self) -> dict:
        """Sem chaves de API do computador (senão cobraria fora do plano) e com a conta numa pasta só do Performance SST."""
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
                yield "passo", _mudando(c.get("path", ""))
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
                    arq = str(b.get("input", {}).get("file_path", ""))
                    yield "passo", _mudando(arq) if b.get("name") in ("Edit", "Write") else "Lendo o programa"
        elif tipo == "result":
            yield ("erro", str(ev.get("result", ""))) if ev.get("is_error") else ("fim", "")


PROVEDORES = {p.chave: p for p in (ChatGPT(), Claude())}


def _erro_da_ia(prov: Provedor, texto: str) -> ErroRobo:
    t = texto.lower()
    if any(p in t for p in ("usage limit", "rate limit", "session limit", "weekly limit", "quota", "429")):
        return ErroRobo(f"O {prov.nome} só volta quando o limite do seu plano renovar.", "limite")
    if any(p in t for p in ("log in", "login", "401", "unauthorized", "authenticat", "sign in")):
        return ErroRobo("A sua conta foi desconectada.", "conta")
    if "sandbox" in t or "mxc" in t:
        return ErroRobo("Este Windows não tem a proteção que o ChatGPT precisa para trabalhar sem administrador. "
                        "Use o Claude neste computador.", "sistema")
    if any(p in t for p in ("network", "connect", "timed out", "dns", "stream")):
        return ErroRobo(f"Não consegui falar com o {prov.nome}.", "internet")
    return ErroRobo(f"O {prov.nome} parou no meio.", "parou")


# ── baixar o programa oficial ──

def _abrir(url: str, tempo=30):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Performance SST"}), timeout=tempo)


def _ler(url: str) -> bytes:
    with _abrir(url) as r:
        return r.read()


def _json(url: str) -> dict:
    return json.loads(_ler(url))


REDE_PARADA = 30   # segundos sem chegar nada: larga a conexão e continua numa nova
QUEDAS_SEGUIDAS = 6  # quedas sem avançar nada antes de desistir
QUEDAS_NO_TOTAL = 40


def _baixar_tudo(url: str, parcial: Path, progresso, parar: threading.Event):
    """Baixa até o fim. Se a internet cair ou parar no meio, continua de onde parou em vez de recomeçar."""
    from onsafe import atualizador

    def passo(parte):
        if parar.is_set():
            raise ErroRobo("A instalação foi cancelada.", "parado")
        progresso(parte)

    seguidas = 0
    for _ in range(QUEDAS_NO_TOTAL):
        antes = parcial.stat().st_size if parcial.exists() else 0
        try:
            return atualizador._baixar_pedaco(url, parcial, passo, REDE_PARADA)
        except (OSError, http.client.HTTPException) as e:
            if getattr(e, "errno", None) == errno.ENOSPC or isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise  # disco cheio ou endereço recusado: insistir não resolve
            erro = e
        avancou = parcial.exists() and parcial.stat().st_size > antes
        seguidas = 0 if avancou else seguidas + 1
        if seguidas >= QUEDAS_SEGUIDAS:
            break
        if parar.wait(min(2 ** seguidas, 15)):
            raise ErroRobo("A instalação foi cancelada.", "parado")
    registrar_erro(erro, "baixar o programa da IA")
    raise ErroRobo("A internet caiu muitas vezes durante o download. O que já veio ficou guardado: clique em "
                   "Conectar de novo para continuar de onde parou.")


def instalar(prov: Provedor, progresso, parar: threading.Event):
    """Baixa do endereço oficial, confere a assinatura do arquivo (SHA-256) e só então põe no lugar."""
    pasta = PASTA / "programas"
    pasta.mkdir(parents=True, exist_ok=True)
    parcial, novo, destino = None, pasta / f"{prov.chave}.novo", pasta / prov.chave
    guardar = False  # o pedaço baixado só fica quando dá para continuar depois
    try:
        url, certo = prov.origem()
        # o nome leva a assinatura: pedaço de uma versão nunca é continuado com outra
        parcial = pasta / f"{prov.chave}-{certo[:12].lower()}.parcial"
        for velho in pasta.glob(f"{prov.chave}*.parcial"):
            if velho != parcial:
                velho.unlink(missing_ok=True)
        try:
            _baixar_tudo(url, parcial, progresso, parar)
        except ErroRobo as e:
            guardar = e.tipo != "parado"
            raise
        with parcial.open("rb") as f:
            soma = hashlib.file_digest(f, "sha256").hexdigest()
        if soma != certo.lower():
            raise ErroRobo("O arquivo baixado veio diferente do original e foi apagado. Tente de novo.")
        shutil.rmtree(novo, ignore_errors=True)
        novo.mkdir()
        if url.endswith(".tar.gz"):  # o Codex são vários programas que precisam ficar juntos
            with tarfile.open(parcial) as pacote:
                pacote.extractall(novo, filter="data")
        else:
            os.replace(parcial, novo / prov.arquivo)
        if not (novo / prov.arquivo).exists():
            raise ErroRobo(f"O pacote do {prov.nome} mudou de formato. Avise quem cuida do Performance SST.")
        shutil.rmtree(destino, ignore_errors=True)
        os.replace(novo, destino)
    except (OSError, http.client.HTTPException, tarfile.TarError) as e:
        registrar_erro(e, f"instalar {prov.nome}")
        raise ErroRobo(f"Não consegui baixar o programa do {prov.nome}. Confira a internet e o espaço no disco.") from e
    finally:
        if parcial and not guardar:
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
        raise ErroRobo("A IA do SESMT ainda não está ligada na nuvem do Performance SST. Falta essa parte para ela receber o código.")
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
    """Volta ao original o que a IA mexeu e não podia. Devolve os nomes."""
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


def versao_do_codigo() -> str:
    """A versão que estava no ar quando a cópia foi feita ("" = não sei)."""
    try:
        achou = re.search(r'VERSAO\s*=\s*"([\d.]+)"', (BASE / "onsafe/__init__.py").read_text(encoding="utf-8"))
    except OSError:
        return ""
    return achou[1] if achou else ""


def minhas_instrucoes() -> str:
    try:
        return ARQ_INSTRUCOES.read_text(encoding="utf-8")
    except OSError:
        return ""


def _copiar_instrucoes(texto: str):
    PASTA.mkdir(parents=True, exist_ok=True)
    ARQ_INSTRUCOES.write_text(texto.strip(), encoding="utf-8")


def buscar_instrucoes(sessao) -> dict:
    """As instruções que valem para todos: {"versao", "texto", "autor", "quando"}. Guarda uma cópia neste computador.
    Ninguém salvou ainda (versão 0): o que estiver só neste computador fica como está. Sem nuvem dá ErroNuvem."""
    from onsafe.nuvem import ErroNuvem
    n = _nuvem()
    if n is None:
        raise ErroNuvem("As instruções ainda não estão ligadas na nuvem do Performance SST.")
    r = n.ler_instrucoes(sessao)
    if r["versao"]:
        _copiar_instrucoes(r["texto"])
    return r


def salvar_instrucoes(sessao, texto: str, versao: int):
    """Salva para todos os administradores. `versao` é a que veio em buscar_instrucoes."""
    from onsafe.nuvem import ErroNuvem
    n = _nuvem()
    if n is None:
        raise ErroNuvem("As instruções ainda não estão ligadas na nuvem do Performance SST.")
    n.salvar_instrucoes(sessao, texto.strip(), versao)
    _copiar_instrucoes(texto)


def _historico_recente(espaco: int) -> bytes:
    """Escolhe mudanças inteiras da mais nova para trás. Só o AGENTS.md recebe esse recorte."""
    hist = BASE / HISTORICO
    if espaco <= 0 or not hist.exists():
        return b""
    texto = hist.read_text(encoding="utf-8")
    inteiro = ("\n\n" + texto).encode("utf-8")
    if len(inteiro) <= espaco:
        return inteiro

    # Cada registro de linha_historico tem duas linhas. Não leve só o pedido ou só a resposta.
    titulo = "\n\n# Mudanças recentes da IA do SESMT\n".encode()
    espaco -= len(titulo)
    registros = re.findall(r"^- \*\*\d{2}/\d{2}/\d{4}\*\* · Pedido: [^\n]*\n  Feito: [^\n]*$", texto, re.MULTILINE)
    escolhidos = []
    for registro in reversed(registros):
        bloco = ("\n" + registro + "\n").encode("utf-8")
        if len(bloco) <= espaco:
            escolhidos.append(bloco)
            espaco -= len(bloco)
    # Na leitura, a mudança mais nova continua por último, como no histórico completo.
    return titulo + b"".join(reversed(escolhidos)) if escolhidos else b""


def escrever_instrucoes(sessao=None) -> tuple[str, bool]:
    """Prepara a memória e devolve as instruções do administrador e se precisam ir junto do pedido.
    Se a nuvem não responder, vale a cópia deste computador."""
    from onsafe.nuvem import ErroNuvem
    try:
        buscar_instrucoes(sessao)
    except ErroNuvem:
        pass
    except Exception as e:  # noqa: BLE001
        registrar_erro(e, "instruções da IA do SESMT")
    memoria = recurso("robo-instrucoes.md").read_text(encoding="utf-8").encode("utf-8")
    if len(memoria) > LIMITE_MEMORIA:
        raise ErroRobo("As regras do Performance SST passaram do limite de memória da IA. Peça à equipe para revisá-las.")
    regras = minhas_instrucoes()
    extras = ("\n\n# Instruções de quem administra\n\n" + regras).encode("utf-8") if regras else b""
    # Até 8.000 caracteres podem ocupar 32.000 bytes. Nesse caso, mande as regras inteiras no pedido.
    enviar_no_pedido = len(memoria) + len(extras) > LIMITE_MEMORIA
    if not enviar_no_pedido:
        memoria += extras
        memoria += _historico_recente(LIMITE_MEMORIA - len(memoria))
    # Gravar bytes evita que o Windows acrescente um byte por quebra de linha depois da conta.
    (COPIA / "AGENTS.md").write_bytes(memoria)
    return regras, enviar_no_pedido


def linha_historico(pedido: str, resumo: str) -> bytes:
    """O histórico do projeto com esta mudança no fim. Vai no envio, para o time e a própria IA lerem depois."""
    arq = BASE / HISTORICO
    texto = arq.read_text(encoding="utf-8") if arq.exists() else "# O que a IA do SESMT já mudou\n"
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
PASSOS_CONTA = ("Baixar o programa oficial", "Entrar na sua conta", "Pronto para usar")
PASSOS_PEDIDO = ("Pegar uma cópia do Performance SST", "Fazer a mudança", "Abrir todas as telas para conferir")
PASSOS_ENVIO = ("Enviar para a nuvem", "Conferir na nuvem", "Montar a versão nova", "Publicar em Atualizações")
PAGINA_DE_ENTRAR = re.compile(r"https://(?:[\w-]+\.)*(?:openai\.com|chatgpt\.com|claude\.ai|claude\.com|anthropic\.com)"
                              r"/[^\s\x1b\"'<>]+")


def _tipo_da_recusa(motivo: str) -> str:
    """A nuvem recusou: a IA consegue arrumar ("recusada"), foi falha da nuvem e é só enviar de novo ("nuvem"), ou já
    saiu outra versão e o pedido tem de recomeçar ("velha")."""
    m = motivo.lower()
    if any(p in m for p in ("outra versão", "logo depois da", "não partiu do código", "história do programa")):
        return "velha"
    if any(p in m for p in ("não consegui", "não deu para montar", "parou no meio", "instalador não veio",
                            "não é o que foi conferido", "chegou incompleto")):
        return "nuvem"
    return "recusada"


class Conversa:
    """fase: escolher, instalando, entrando, livre, trabalhando, conferindo, pronto, enviando, publicando,
    publicada. A tela só lê os campos e redesenha quando `mudou` cresce."""

    def __init__(self):
        self.mudou, self.fase, self.erro = 0, "escolher", ""
        self.prov: Provedor | None = None
        self.sessao_ia: str | None = None
        self._pedidos = 0  # o histórico visível pode incluir falas de uma sessão anterior
        self.mensagens: list[dict] = []
        self.tipo_erro = ""  # o do ErroRobo: internet, limite, conta, recusada...
        self.passos: list[dict] = []  # o andamento: {"nome", "estado", "ini", "fim", "detalhe"}
        self.fracao = 0.0
        self.pendente = ""  # o pedido que ainda não terminou, para tentar de novo sem escrever outra vez
        self.motivo = ""  # por que a nuvem recusou: vai junto do próximo pedido
        self.viu = False  # a pessoa abriu "Ver como ficou" desta mudança
        self.novo: Provedor | None = None  # o que está sendo conectado
        self.pagina = ""  # o endereço de entrar, dito pelo programa oficial
        self.arquivos: list[str] = []
        self.pedido, self.envio, self.marca, self.versao = "", None, None, ""
        self.desfaz: dict | None = None  # o envio que está sendo (ou foi) desfeito: {"envio", "versao"}
        self.rascunho = ""  # o que a pessoa estava escrevendo quando fechou o painel
        self.conferida = False  # a cópia de agora abriu todas as telas sem erro
        self.instrucoes: str | None = None  # as que a conversa de agora já conhece
        self._proc: subprocess.Popen | None = None
        self._parar = threading.Event()
        self._ler_estado()

    # guardar entre uma abertura e outra
    def _ler_estado(self):
        try:
            d = json.loads(ARQ_ESTADO.read_text(encoding="utf-8"))
            self.prov = PROVEDORES.get(d.get("provedor"))
            self.sessao_ia, self.mensagens = d.get("sessao"), d.get("mensagens", [])
            # Versões antigas só guardavam as últimas 100 falas. Aproveite as da conversa retomada.
            self._pedidos = d.get("pedidos_conversa")
            if not isinstance(self._pedidos, int) or self._pedidos < 0:
                self._pedidos = sum(m.get("quem") == "eu" for m in self.mensagens) if self.sessao_ia else 0
            self.pedido, self.marca, self.envio = d.get("pedido", ""), d.get("marca"), d.get("envio")
            self.versao, self.desfaz = d.get("versao", ""), d.get("desfaz")
            self.conferida, self.instrucoes = bool(d.get("conferida")), d.get("instrucoes")
            self.erro, self.tipo_erro = d.get("erro", ""), d.get("tipo_erro", "")
            self.pendente, self.motivo, self.viu = d.get("pendente", ""), d.get("motivo", ""), bool(d.get("viu"))
            self.passos = d.get("passos", [])
        except (OSError, ValueError, AttributeError):
            return
        if self.prov and self.prov.instalado():
            self.arquivos = [] if self.envio else list(mudancas())
            self.fase = self._parada()

    def _parada(self) -> str:
        """A fase de quando nada está rodando."""
        return "publicada" if self.envio else "pronto" if self.arquivos and self.conferida else "livre"

    def _guardar(self):
        PASTA.mkdir(parents=True, exist_ok=True)
        ARQ_ESTADO.write_text(json.dumps({
            "provedor": self.prov.chave if self.prov else None, "sessao": self.sessao_ia, "pedido": self.pedido,
            "marca": self.marca, "envio": self.envio, "versao": self.versao, "desfaz": self.desfaz,
            "conferida": self.conferida, "instrucoes": self.instrucoes, "viu": self.viu, "erro": self.erro,
            "tipo_erro": self.tipo_erro, "pendente": self.pendente, "motivo": self.motivo, "passos": self.passos,
            "pedidos_conversa": self._pedidos, "mensagens": self.mensagens[-100:]},
            ensure_ascii=False, indent=1), encoding="utf-8")

    def _ir(self, fase: str | None = None, fracao: float | None = None):
        if fase:
            self.fase = fase
        if fracao is not None:
            self.fracao = fracao
        self.mudou += 1

    def _comecar(self, nomes):
        self.passos = [dict(nome=n, estado="falta", ini=None, fim=None, detalhe="") for n in nomes]
        self._passo(0)

    def _passo(self, i: int, detalhe: str = "", estado: str = "agora"):
        """Está no passo i: os de antes ficam feitos e os de depois, por fazer. estado: agora ou recusado."""
        agora = time.time()
        for k, p in enumerate(self.passos):
            if k < i and p["estado"] != "ok":
                p.update(estado="ok", fim=agora, detalhe="")
            elif k == i:
                p.update(estado=estado, detalhe=detalhe, ini=p["ini"] or agora, fim=None)
            elif k > i:
                p.update(estado="falta", ini=None, fim=None, detalhe="")
        self.mudou += 1

    def _onde(self) -> int:
        return next((k for k, p in enumerate(self.passos) if p["estado"] == "agora"), 0)

    def o_que_mudou(self) -> list[str]:
        """Até 3 linhas simples para o cartão, tiradas da resposta da IA. Nunca com nome de arquivo."""
        texto = next((m["texto"] for m in reversed(self.mensagens) if m["quem"] == "robo"), "")
        texto = texto.replace("**", "").replace("`", "")
        linhas = [x.strip()[2:].strip() for x in texto.splitlines() if x.strip().startswith(("- ", "* ", "• "))]
        if not linhas:  # respondeu sem lista: vale a primeira frase
            linhas = [re.split(r"(?<=[.!?])\s", texto.strip())[0]]
        return [x if len(x) <= 120 else x[:117].rstrip() + "…" for x in linhas
                if x and not re.search(r"\w\.(py|md|png|ico)\b", x)][:3]

    def conversa_longa(self) -> bool:
        """Avisa pelo número de pedidos da pessoa. Respostas e tentativas automáticas não contam."""
        return self._pedidos >= PEDIDOS_CONVERSA_LONGA

    def _zerar_sessao(self):
        """Ao deixar de retomar a conversa da IA, o aviso também começa do zero."""
        self.sessao_ia = None
        self._pedidos = 0

    def dizer(self, quem: str, texto: str):
        """quem: eu, robo, aviso ou erro."""
        if texto.strip():
            if quem == "eu":  # tentar de novo não acrescenta outra fala da pessoa
                self._pedidos += 1
            self.mensagens.append({"quem": quem, "texto": texto.strip()})
            self.mudou += 1

    def _em_fundo(self, fazer, volta):
        """Roda fora da tela. Se der erro, mostra a frase e volta para a fase `volta` (ou a que ela responder).
        Se `fazer` devolver uma função, ela roda no fim, como continuação."""
        self.erro = self.tipo_erro = ""
        self._parar.clear()

        def errou(frase, tipo):
            self.erro, self.tipo_erro = frase, tipo
            if tipo not in RETOMA:
                self.pendente = ""
            self._ir(volta() if callable(volta) else volta)

        def trabalho():
            depois = None
            try:
                depois = fazer()
            except ErroRobo as e:
                errou(str(e), e.tipo)
            except Exception as e:  # noqa: BLE001
                from onsafe.nuvem import ErroNuvem
                if not isinstance(e, ErroNuvem):
                    registrar_erro(e, "IA do SESMT")
                    errou("Algo deu errado. O erro foi anotado em erros.log.", "parou")
                elif str(e).startswith("Sem conexão"):
                    errou("Não consegui falar com a nuvem do Performance SST.", "internet")
                else:
                    errou(str(e), "parou")
            finally:
                self._guardar()
            if depois:
                depois()

        threading.Thread(target=trabalho, daemon=True).start()

    @property
    def ocupado(self) -> bool:
        return self.fase in OCUPADO

    # conta
    def conectar(self, chave: str, sessao=None, trocar=False):
        """Entra na conta. trocar: sai da conta de agora antes. Se um pedido parou no meio, continua ele no fim."""
        if self.ocupado:
            return
        prov, antes, retomar = PROVEDORES[chave], (self.erro, self.tipo_erro, self.passos), self.pendente
        volta_para, saiu = self.fase, False
        self.novo, self.pagina = prov, ""
        self._comecar(PASSOS_CONTA)
        if prov.instalado():
            self._passo(1)
        self._ir("entrando" if prov.instalado() else "instalando", 0.0)

        def fazer():
            nonlocal saiu
            if not prov.instalado():
                instalar(prov, lambda f: self._ir(fracao=f), self._parar)
            self._passo(1)
            self._ir("entrando")
            if trocar:
                self._sair(prov)
                saiu = True
            if not prov.conectado():
                self._entrar(prov)
            if self.prov is not prov:
                self._zerar_sessao()  # cada provedor tem a sua conversa
            self.prov = prov
            if retomar:
                return lambda: self._pedir(sessao)
            if antes[2] and antes[1] in ("recusada", "nuvem", "velha"):
                self.erro, self.tipo_erro, self.passos = antes
            self._ir(self._parada())

        def volta():
            if saiu and antes[1] != "conta":
                self.prov = None
                self._zerar_sessao()
            if self.prov is None:
                return "escolher"
            if antes[1]:  # o problema de antes continua valendo
                self.dizer("aviso", self.erro)
                self.erro, self.tipo_erro, self.passos = antes
                self.pendente = retomar
            return volta_para

        self._em_fundo(fazer, volta)

    def _sair(self, prov: Provedor):
        """Sai da conta só aqui no Performance SST. A conversa e a mudança ficam guardadas."""
        try:
            prov._rodar(*prov.args_sair)
        except (OSError, subprocess.SubprocessError) as e:
            registrar_erro(e, "sair da IA do SESMT")
            raise ErroRobo(f"Não consegui sair do {prov.nome}. Tente de novo.") from e

    def _entrar(self, prov: Provedor):
        """O programa oficial abre o navegador na página da empresa; a senha nunca passa pelo Performance SST."""
        self._proc = subprocess.Popen([*prov.exe(), *prov.args_entrar], env=prov.ambiente(), stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                      encoding="utf-8", errors="replace", creationflags=SEM_JANELA)

        def escutar(saida):
            for linha in saida:
                if not self.pagina and (achou := PAGINA_DE_ENTRAR.search(linha)):
                    self.pagina = achou[0]
                    self.mudou += 1

        threading.Thread(target=escutar, args=(self._proc.stdout,), daemon=True).start()
        fim = time.time() + 10 * 60
        try:
            while self._proc.poll() is None:
                if self._parar.is_set() or time.time() > fim:
                    self._matar()
                    if self._parar.is_set():
                        raise ErroRobo("A entrada foi cancelada.", "parado")
                    raise ErroRobo("Passou do tempo de entrar. Clique de novo para tentar.")
                time.sleep(.2)
        finally:
            self._proc = None  # senão o código da próxima entrada iria para a que já acabou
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

    def abrir_pagina(self):
        """Abre de novo a página de entrar (fechou sem querer, ou o navegador não abriu)."""
        if self.pagina:
            webbrowser.open(self.pagina)

    # pedir uma mudança
    def pedir(self, texto: str, sessao=None):
        texto = texto.strip()
        if not texto or self.ocupado or not self.prov:
            return
        self.dizer("eu", texto)
        self.pendente = texto
        self._pedir(sessao)

    def tentar_de_novo(self, sessao=None):
        """O último pedido parou por internet, limite ou conta: manda o mesmo, sem escrever outra vez."""
        if self.pendente and self.prov and not self.ocupado:
            self._pedir(sessao)

    def arrumar(self, sessao=None):
        """A nuvem recusou: a IA recebe o motivo e tenta consertar."""
        self.pedir("Arrume o que a nuvem recusou.", sessao)

    def _pedir(self, sessao):
        texto = self.pendente
        # Se a conversa recomeçou com um pedido pendente, ele é o primeiro da nova sessão.
        if not self._pedidos:
            self._pedidos = 1
        self._comecar(PASSOS_PEDIDO)
        self._ir("trabalhando")

        def fazer():
            if self.envio or not COPIA.exists() or not mudancas():  # começa do código que está no ar
                self.marca, self.envio, self.pedido = baixar_codigo(sessao), None, ""
                self.motivo = ""
            self.conferida = self.viu = False
            if not self.pedido.endswith(texto):  # tentando de novo, ele já está lá
                self.pedido = f"{self.pedido}\n{texto}".strip()
            regras, enviar_no_pedido = escrever_instrucoes(sessao)
            self._passo(1, "Pensando")
            antes = []
            if enviar_no_pedido:
                antes.append("# Instruções de quem administra\n\n" + regras)
            elif self.sessao_ia and regras != self.instrucoes:  # conversa em andamento pode não reler o AGENTS.md
                antes.append("As instruções de quem administra mudaram. Valem estas, no lugar das anteriores:\n\n"
                             f"{regras or '(nenhuma)'}")
            if self.motivo:
                antes.append(f"A nuvem recusou a mudança que está nesta cópia, por isto:\n\n{self.motivo}")
            self._turno("\n\n".join([*antes, f"# Pedido\n\n{texto}"]) if antes else texto)
            self.instrucoes, self.motivo = regras, ""
            for tentativa in range(3):
                voltou = desfazer_proibidos()
                if voltou:
                    self.dizer("aviso", "Esta parte é protegida e voltou como era: " +
                               ", ".join(Path(v).name for v in voltou) + ".")
                self.arquivos = list(mudancas())
                if not self.arquivos:
                    self.pendente = ""
                    self._ir("livre")
                    return
                self._passo(2)
                self._ir("conferindo")
                problema = conferir()
                if self._parar.is_set():
                    raise ErroRobo("Parado. A mudança não foi conferida; peça para continuar ou descarte.", "parado")
                self.conferida = not problema
                if not problema:
                    self.pendente = ""
                    self._ir("pronto")
                    return
                if tentativa == 2:
                    break
                self._passo(1, "Achei um erro e estou consertando")
                self._ir("trabalhando")
                self._turno("O Performance SST abriu todas as telas da cópia e deu este erro. Conserte:\n\n" + problema[-3000:])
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
                        self._passo(1, valor)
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
            raise ErroRobo("Parado. Nada foi enviado.", "parado")
        if estourou.is_set():
            raise ErroRobo("O pedido passou de 30 minutos e foi parado. Tente dividir em pedidos menores.")
        if bloqueio and not mudancas():
            raise _erro_da_ia(prov, "sandbox")
        if erro or not fim:
            detalhe = erro + "\n" + "".join(restos[-20:])
            registrar_erro(RuntimeError(detalhe[-3000:]), f"IA do SESMT ({prov.nome})")
            if not mudancas():
                self._zerar_sessao()  # a conversa guardada pode ter sumido: a próxima começa limpa
            raise _erro_da_ia(prov, detalhe)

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
        self.conferida = self.viu = False
        self.arquivos, self.pedido, self.envio = [], "", None
        self._zerar_sessao()
        self.erro = self.tipo_erro = self.pendente = self.motivo = ""
        self.dizer("aviso", "Mudança descartada. O programa continua como estava.")
        self._ir("livre")
        self._guardar()

    def conversa_nova(self):
        if self.ocupado or self.arquivos:
            return
        self.mensagens = []
        self._zerar_sessao()
        self.erro = self.tipo_erro = self.pendente = self.motivo = ""
        self._ir("livre")
        self._guardar()

    def ver(self):
        """Abre a prévia e anota que a pessoa viu esta mudança."""
        abrir_previa()
        self.viu = True
        self.mudou += 1
        self._guardar()

    def enviar(self, sessao):
        """Manda para a nuvem conferir, montar e publicar para todos."""
        if self.fase != "pronto":
            return
        self._comecar(PASSOS_ENVIO)
        self.motivo = ""
        self._ir("enviando")

        def fazer():
            nuvem = _nuvem()
            if nuvem is None:
                raise ErroRobo(ENVIO_DESLIGADO)
            resumo = next((m["texto"] for m in reversed(self.mensagens) if m["quem"] == "robo"), self.pedido)
            arquivos = {**mudancas(), HISTORICO: linha_historico(self.pedido, resumo)}
            self.envio, self.versao, self.desfaz = None, "", None
            self.envio = nuvem.enviar_mudanca(sessao, self.marca, arquivos, resumo, self.pedido)
            self._guardar()  # fechar o Performance SST agora não perde o envio
            self._acompanhar(nuvem, sessao)

        self._em_fundo(fazer, self._volta_do_envio)

    def _volta_do_envio(self) -> str:
        """Depois que a nuvem recebeu, um erro daqui (internet, login) não pode oferecer enviar de novo."""
        return "publicada" if self.envio else "pronto" if self.arquivos else "livre"

    def _acompanhar(self, nuvem, sessao):
        if len(self.passos) != len(PASSOS_ENVIO):  # reabriu sem o andamento guardado
            self._comecar(PASSOS_ENVIO)
        self._passo(max(1, self._onde()))
        self._ir("publicando")
        fim = time.time() + float(os.environ.get("ONSAFE_ROBO_LIMITE", 40 * 60))
        while time.time() < fim:
            s = nuvem.situacao(sessao, self.envio)
            if s["etapa"] == "publicada":
                self.versao, self.arquivos, self.conferida, self.passos = s.get("versao", ""), [], False, []
                self.dizer("robo", (f"Publiquei a versão {self.versao}, sem a mudança. " if self.desfaz else
                                    f"Publiquei a versão {self.versao} com a mudança. ") +
                           "Ela só aparece depois que cada pessoa atualizar o programa.")
                self._ir("publicada")
                return
            if s["etapa"] == "recusada":
                motivo = s.get("texto") or "a conferência deu erro."
                if self.desfaz:  # não deu para desfazer: a versão com a mudança continua no ar
                    self.envio, self.versao, self.desfaz = self.desfaz["envio"], self.desfaz["versao"], None
                    raise ErroRobo("A nuvem não conseguiu desfazer: " + motivo)
                self.envio, self.arquivos = None, list(mudancas())
                self.motivo = f"{motivo}\n\n{s.get('detalhe') or ''}".strip()
                self._passo(max(1, self._onde()), motivo[:1].upper() + motivo[1:], "recusado")
                raise ErroRobo("A nuvem não publicou: " + motivo, _tipo_da_recusa(motivo))
            passo = 2 if s["etapa"] == "montando" else 1
            if passo != self._onde():
                self._passo(passo)
            time.sleep(float(os.environ.get("ONSAFE_ROBO_ESPERA", "10")))
        self._ir("publicada")  # sem versão: a tela diz que ainda está saindo

    def seguir_envio(self, sessao):
        """Volta a acompanhar um envio que ainda não terminou (o Performance SST foi fechado ou a nuvem demorou)."""
        if self.fase != "publicada" or not self.envio or self.versao:
            return
        self._ir("publicando")

        def fazer():
            nuvem = _nuvem()
            if nuvem is None:
                raise ErroRobo(ENVIO_DESLIGADO)
            self._acompanhar(nuvem, sessao)

        self._em_fundo(fazer, self._volta_do_envio)

    def desfazer(self, sessao):
        """Publica de novo a versão de antes desta mudança."""
        if self.fase != "publicada" or not self.envio or not self.versao or self.desfaz:
            return
        self._comecar(PASSOS_ENVIO)
        self._ir("enviando")

        def fazer():
            nuvem = _nuvem()
            if nuvem is None:
                raise ErroRobo(ENVIO_DESLIGADO)
            novo = nuvem.desfazer(sessao, self.envio)
            self.desfaz = {"envio": self.envio, "versao": self.versao}
            self.envio, self.versao = novo, ""
            self._guardar()
            self._acompanhar(nuvem, sessao)

        self._em_fundo(fazer, "publicada")
