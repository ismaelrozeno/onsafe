"""
As etapas da publicação do robô, rodadas nas máquinas do GitHub (.github/workflows/publicar-robo.yml).

  preparar   confere se a mudança só mexe no que pode, escreve o número novo e as novidades
  testes     roda os testes do projeto que não dependem de internet
  telas      abre todas as telas do código alterado, no claro e no escuro
  abrir      abre o OnSafe.exe já montado e vê se ele continua de pé
  publicar   passa o código principal para a versão nova e publica o instalador

"preparar" e "publicar" rodam a partir do código principal e nunca executam o código alterado.
Os dados do pedido chegam por variáveis ROBO_*. Quando algo não passa, a última linha é "RECUSA: frase":
a função da nuvem lê essa linha e mostra a frase na tela do administrador.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "ferramentas")]

import publicar as publicador  # noqa: E402  (as mesmas funções da publicação feita pelo time)

INIT, CHANGELOG = "onsafe/__init__.py", "CHANGELOG.md"
HISTORICO = "onsafe/recursos/robo-historico.md"
# A mesma lista de onsafe/robo.py e de banco/funcoes/robo/index.ts (o teste confere se as três combinam).
PROTEGIDOS = {"__init__.py", "__main__.py", "atualizador.py", "atualizacoes.py", "nuvem.py", "sincronia.py",
              "entrada.py", "coletor.py", "previa.py", "robo.py", "robo_tela.py", "robo_nuvem.py",
              "recursos/robo-instrucoes.md", "recursos/robo-historico.md"}
TIPOS = {".py", ".md", ".png", ".ico"}
AUTOR = ["-c", "user.name=IA do SESMT", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
BRASILIA = timezone(timedelta(hours=-3))  # as máquinas do GitHub usam o horário de Londres


class Recusa(Exception):
    """A mudança não pode ser publicada; a frase vai para a tela."""


def git(*args, checar=True, cru=False):
    r = subprocess.run(["git", *args], cwd=RAIZ, capture_output=True)
    if checar and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.decode('utf-8', 'replace')}")
    return r.stdout if cru else r.stdout.decode("utf-8", "replace").strip()


def pedido() -> dict:
    """Os dados do pedido, conferidos um por um (vêm de fora)."""
    regras = {"id": r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", "tipo": r"mudanca|desfazer", "base": r"[0-9a-f]{40}",
              "versao": r"\d+\.\d+\.\d+", "volta": r"([0-9a-f]{40})?"}
    p = {k: os.environ.get(f"ROBO_{k.upper()}", "") for k in regras}
    for k, regra in regras.items():
        if not re.fullmatch(regra, p[k]):
            raise Recusa(f"o pedido chegou incompleto ({k}).")
    if p["tipo"] == "desfazer" and not p["volta"]:
        raise Recusa("o pedido chegou incompleto (volta).")
    return p


def permitido(caminho: str) -> bool:
    return (caminho.startswith("onsafe/") and caminho[7:].lower() not in PROTEGIDOS
            and Path(caminho).suffix.lower() in TIPOS)


def mudados(de: str, para: str) -> list[str]:
    # --no-renames: arquivo trocado de nome aparece como um apagado e um novo, e os dois são conferidos
    return [c for c in git("diff", "--name-only", "--no-renames", "-z", de, para).split("\0") if c]


def ler(commit: str, caminho: str) -> str:
    return git("show", f"{commit}:{caminho}", cru=True).decode("utf-8").replace("\r\n", "\n")


def escrever(caminho: str, texto: str):
    (RAIZ / caminho).write_text(texto, encoding="utf-8", newline="\n")


def _conferir_base(p: dict):
    if git("rev-parse", "origin/main") != p["base"]:
        raise Recusa("saiu outra versão no meio do caminho. Descarte e peça de novo.")


# ── preparar ──

def preparar():
    p = pedido()
    _conferir_base(p)
    base, hoje = p["base"], datetime.now(BRASILIA).strftime("%d/%m/%Y")
    log_base, hist_base = ler(base, CHANGELOG), ler(base, HISTORICO)
    atual = re.search(r'VERSAO = "([\d.]+)"', ler(base, INIT)).group(1)
    if p["versao"] != publicador.subir(atual, "correcao"):
        raise Recusa(f"a versão {p['versao']} não vem logo depois da {atual}.")

    if p["tipo"] == "mudanca":
        git("fetch", "origin", f"+refs/heads/robo/{p['id']}:refs/remotes/origin/robo/{p['id']}")
        alvo = git("rev-parse", f"origin/robo/{p['id']}")
        if git("rev-parse", f"{alvo}^@") != base:  # tem que ser UM passo em cima do código de hoje
            raise Recusa("a mudança não partiu do código que está no ar.")
    else:
        alvo = git("rev-parse", "--verify", f"{p['volta']}^{{commit}}")
        if git("merge-base", alvo, base) != alvo:
            raise Recusa("o código de antes não faz parte da história do programa.")

    caminhos = mudados(base, alvo)
    # No desfazer não se recusa: os outros arquivos (versão, testes, documentação) só ficam como estão hoje.
    proibidos = [c for c in caminhos if c not in (CHANGELOG, HISTORICO) and not permitido(c)]
    if proibidos and p["tipo"] == "mudanca":
        raise Recusa("a mudança mexe em parte protegida: " + ", ".join(Path(c).name for c in proibidos) + ".")
    do_programa = [c for c in caminhos if permitido(c)]
    if not do_programa:
        raise Recusa("a mudança não altera nada no programa.")

    # parte do código de hoje e traz só os arquivos permitidos: o resto nem chega a ser copiado
    git("checkout", "-q", "--detach", base)
    existem = set(git("ls-tree", "-r", "--name-only", "-z", alvo).split("\0"))
    for c in do_programa:
        git(*(["checkout", alvo, "--", c] if c in existem else ["rm", "-q", "--", c]))

    if p["tipo"] == "mudanca":
        historico = ler(alvo, HISTORICO)
        if not historico.startswith(hist_base.rstrip()):
            raise Recusa("a mudança apagou parte do histórico da IA do SESMT.")
        # do CHANGELOG só interessa o que está em "Próxima versão": as versões antigas ficam como estão no ar
        notas = publicador.secao_proxima(ler(alvo, CHANGELOG)) or "### Melhorias\n- **Ajuste no programa:** " \
            "mudança pedida por um administrador."
    else:
        antes = re.search(r'VERSAO = "([\d.]+)"', ler(alvo, INIT)).group(1)
        historico = (hist_base.rstrip()
                     + f"\n\n- **{hoje}** · Desfeita a versão {atual}: voltou a ser como na {antes}.\n")
        notas = f"### Correções\n- **Mudança desfeita:** o programa voltou a ser como na versão {antes}."
    escrever(HISTORICO, historico)
    escrever(CHANGELOG, publicador.fechar_changelog(log_base, p["versao"], notas[:4000], hoje))
    escrever(INIT, re.sub(r'VERSAO = "[\d.]+"', f'VERSAO = "{p["versao"]}"', ler(base, INIT)))

    git("add", "-A", "--", "onsafe", CHANGELOG)
    git(*AUTOR, "commit", "-q", "-m", f"Prumo {p['versao']}: "
        + ("mudança feita pela IA do SESMT" if p["tipo"] == "mudanca" else f"desfaz a {atual}") + f"\n\nPedido {p['id']}")
    commit = git("rev-parse", "HEAD")
    git("push", "-q", "origin", f"+{commit}:refs/heads/pronta/{p['id']}")
    git("checkout", "-q", "--detach", "origin/main")
    if saida := os.environ.get("GITHUB_OUTPUT"):
        with open(saida, "a", encoding="utf-8") as f:
            f.write(f"commit={commit}\n")
    print(f"Versão {p['versao']} pronta para montar ({len(do_programa)} arquivos mudados).")
    return commit


# ── conferir o código alterado (sem nenhuma chave na máquina) ──

def testes():
    r = subprocess.run([sys.executable, "-m", "ruff", "check", "--select", "E9,F63,F7,F82", "onsafe"], cwd=RAIZ)
    if r.returncode:  # só erro de verdade (nome que não existe, sintaxe); estilo não barra ninguém
        raise Recusa("o código tem um erro de escrita.")
    # teste_nuvem_atualizacoes fica de fora: ele fala com a internet e com a versão já publicada
    for nome in ("teste_coleta.py", "teste_conta_sincronia.py", "teste_agenda.py", "teste_gestao.py",
                 "teste_tela_onsafety.py"):
        r = subprocess.run([sys.executable, str(RAIZ / "testes" / nome)], cwd=RAIZ, capture_output=True, text=True,
                           encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        print(r.stdout[-3000:], r.stderr[-3000:])
        if r.returncode:
            falhou = re.findall(r"^FALHOU (.+)$", r.stdout, flags=re.M)
            raise Recusa("a mudança quebrou uma regra do programa" + (f': "{falhou[-1]}".' if falhou else "."))


def telas():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
        saida = Path(pasta) / "telas.txt"
        try:
            subprocess.run([sys.executable, "-m", "onsafe", "--previa-conferir", str(RAIZ), str(saida)], cwd=RAIZ,
                           timeout=240)
        except subprocess.TimeoutExpired:
            raise Recusa("o programa travou ao passar pelas telas.") from None
        if not saida.exists():
            raise Recusa("o programa fechou sozinho antes de abrir as telas.")
        if erros := saida.read_text(encoding="utf-8").strip():
            print(erros[-3000:])
            raise Recusa("uma tela deu erro ao abrir.")
    print("Todas as telas abriram.")


def abrir(comando: list[str] | None = None, segundos: int = 25):
    """Abre o programa montado numa pasta de dados vazia. Ele precisa ficar aberto e sem erro anotado."""
    comando = comando or [str(RAIZ / "build" / "dist" / "OnSafe" / "OnSafe.exe")]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
        p = subprocess.Popen(comando, env={**os.environ, "LOCALAPPDATA": pasta})
        fim = time.time() + segundos
        while time.time() < fim and p.poll() is None:
            time.sleep(.5)
        fechou = p.poll() is not None
        if not fechou:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        erros = Path(pasta) / "OnSafe" / "erros.log"
        texto = erros.read_text(encoding="utf-8") if erros.exists() else ""
        print(texto[-3000:])
        if fechou or texto:
            raise Recusa("o programa montado não abriu direito.")
    print("O programa montado abriu e ficou de pé.")


# ── publicar ──

def gh(*args, checar=True):
    r = subprocess.run(["gh", *args], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8")
    if checar and r.returncode:
        raise RuntimeError(f"gh {args[0]} {args[1]}: {r.stderr}")
    return r


def publicar_versao(pasta: Path = RAIZ / "instalador-pronto"):
    p, commit = pedido(), os.environ.get("ROBO_COMMIT", "")
    _conferir_base(p)
    git("fetch", "origin", f"refs/heads/pronta/{p['id']}")
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or git("rev-parse", "FETCH_HEAD") != commit:
        raise Recusa("o código montado não é o que foi conferido.")
    v, repo = p["versao"], publicador.REPO_ATUALIZACOES
    instalador = pasta / f"Prumo-Setup-{v}.exe"
    if [a.name for a in pasta.iterdir()] != [instalador.name] or instalador.read_bytes()[:2] != b"MZ":
        raise Recusa("o instalador não veio como esperado.")

    log = ler(commit, CHANGELOG)
    notas = publicador.historico(log)[0]["notas"]
    info = publicador.montar_versao_json(v, notas, instalador, False, log)
    info["data"] = datetime.now(BRASILIA).strftime("%d/%m/%Y")
    arq_json, fixo = pasta / "versao.json", pasta / publicador.INSTALADOR_FIXO
    arq_json.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    antigo = pasta / publicador.INSTALADOR_ANTIGO
    shutil.copyfile(instalador, fixo)
    shutil.copyfile(instalador, antigo)

    # 1) sobe tudo como rascunho: ninguém vê ainda, e é a parte que mais demora e falha
    gh("release", "create", f"v{v}", str(instalador), str(fixo), str(arq_json), str(antigo),
       "--repo", repo, "--title", f"Performance SST {v}", "--notes", notas, "--draft")
    # 2) o código principal vira a versão nova; 3) o rascunho aparece para todos
    # Se o 3 falhar, o 2 volta atrás: o código guardado tem que ser sempre o que está no ar.
    try:
        git("push", "origin", f"{commit}:refs/heads/main")
        try:
            gh("release", "edit", f"v{v}", "--repo", repo, "--draft=false", "--latest")
        except Exception:
            git("push", f"--force-with-lease=refs/heads/main:{commit}", "origin", f"+{p['base']}:refs/heads/main")
            raise
    except Exception:
        gh("release", "delete", f"v{v}", "--repo", repo, "--yes", checar=False)
        raise
    for galho in ("robo", "pronta"):  # os galhos de trabalho não servem mais
        git("push", "origin", "--delete", f"refs/heads/{galho}/{p['id']}", checar=False)
    print(f"Versão {v} publicada.")


if __name__ == "__main__":
    etapas = {"preparar": preparar, "testes": testes, "telas": telas, "abrir": abrir, "publicar": publicar_versao}
    try:
        etapas[sys.argv[1]]()
    except Recusa as e:
        sys.exit(f"RECUSA: {e}")
