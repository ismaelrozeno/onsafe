"""
Testes da parte da nuvem do robô (rodar na raiz do projeto: python testes/teste_robo_nuvem.py).
Nada sai para a internet: a nuvem é um servidorzinho local e o GitHub são pastas temporárias.
"""

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "ferramentas")]

import robo_ci  # noqa: E402

from onsafe import nuvem, robo_nuvem  # noqa: E402

ok = 0


def confere(nome, cond, extra=""):
    global ok
    print(("OK   " if cond else "FALHOU ") + nome + ("" if cond else f"  -> {extra}"))
    if not cond:
        raise SystemExit(1)
    ok += 1


def erro_de(fazer) -> str:
    try:
        fazer()
    except nuvem.ErroNuvem as e:
        return str(e)
    return ""


# ── 1. o programa conversando com a nuvem ──
resposta, recebido = {}, {}


class Falsa(BaseHTTPRequestHandler):
    def do_POST(self):
        recebido.update(json=json.loads(self.rfile.read(int(self.headers["Content-Length"]))), caminho=self.path,
                        cab=dict(self.headers))
        self.send_response(resposta.get("status", 200))
        for k, v in resposta.get("cab", {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(resposta["corpo"])

    def log_message(self, *_):
        pass


class Sessao:
    def token(self):
        return "ficha-da-pessoa"


def zip_com(arquivos: dict) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, texto in arquivos.items():
            z.writestr(nome, texto)
    return b.getvalue()


srv = HTTPServer(("127.0.0.1", 0), Falsa)
threading.Thread(target=srv.serve_forever, daemon=True).start()
nuvem.URL = f"http://127.0.0.1:{srv.server_port}"
s = Sessao()

with tempfile.TemporaryDirectory() as t:
    pasta = Path(t) / "base"
    resposta.update(cab={"x-onsafe-commit": "abc"}, corpo=zip_com({
        "dono-onsafe-abc/onsafe/__init__.py": "VERSAO", "dono-onsafe-abc/onsafe/recursos/marca.png": "png",
        "dono-onsafe-abc/CHANGELOG.md": "novidades", "dono-onsafe-abc/ferramentas/build.py": "x",
        "dono-onsafe-abc/onsafe/../../fora.py": "x", "dono-onsafe-abc/banco/supabase.sql": "x"}))
    confere("baixar devolve a marca", robo_nuvem.baixar_codigo(s, pasta) == "abc")
    vieram = sorted(p.relative_to(t).as_posix() for p in Path(t).rglob("*") if p.is_file())
    confere("só vem o programa e o CHANGELOG, e nada escapa da pasta",
            vieram == ["base/CHANGELOG.md", "base/onsafe/__init__.py", "base/onsafe/recursos/marca.png"], vieram)
    confere("vai o login da pessoa", recebido["cab"]["Authorization"] == "Bearer ficha-da-pessoa"
            and recebido["caminho"] == "/functions/v1/robo" and recebido["json"] == {"acao": "codigo"})
    resposta.update(corpo=b"PK quebrado")
    confere("zip quebrado vira frase", "não veio inteiro" in erro_de(lambda: robo_nuvem.baixar_codigo(s, pasta)))

resposta.update(cab={}, corpo=b'{"id": "m1"}')
arqs = {"onsafe/a.py": b"\xc3\xa7", "onsafe/b.py": None}
confere("enviar devolve o número", robo_nuvem.enviar_mudanca(s, "abc", arqs, "fiz", "faz") == "m1")
confere("arquivo vai inteiro e o apagado vai vazio", recebido["json"]["arquivos"] == [
    {"caminho": "onsafe/a.py", "conteudo": base64.b64encode(b"\xc3\xa7").decode()},
    {"caminho": "onsafe/b.py", "conteudo": None}] and recebido["json"]["base"] == "abc")
confere("desfazer", robo_nuvem.desfazer(s, "m1") == "m1" and recebido["json"] == {"acao": "desfazer", "id": "m1"})
resposta.update(corpo=b'{"etapa": "montando", "versao": "0.3.1", "texto": "", "detalhe": ""}')
confere("situação", robo_nuvem.situacao(s, "m1")["etapa"] == "montando")
resposta.update(status=409, corpo='{"erro": "Outra mudança está saindo."}'.encode())
confere("frase da nuvem chega na tela", erro_de(lambda: robo_nuvem.desfazer(s, "m1")) == "Outra mudança está saindo.")
confere("recusa da nuvem ao acompanhar aparece", bool(erro_de(lambda: robo_nuvem.situacao(s, "m1"))))
resposta.update(status=404, corpo=b'{"code": "NOT_FOUND"}')
confere("função ainda não instalada", erro_de(lambda: robo_nuvem.desfazer(s, "m1")) == robo_nuvem.DESLIGADO)
resposta.update(status=502, corpo=b"<html>")
confere("tropeço da nuvem não derruba o acompanhamento", robo_nuvem.situacao(s, "m1")["etapa"] == "conferindo")

# as instruções vão direto ao banco, no esquema onsafe, com o login da pessoa
resposta.update(status=200, corpo='{"versao": 3, "texto": "Fale curto", "autor": "Ana", "quando": "2026"}'.encode())
confere("lê as instruções", robo_nuvem.ler_instrucoes(s)["texto"] == "Fale curto"
        and recebido["caminho"] == "/rest/v1/rpc/robo_ler_instrucoes" and recebido["cab"]["Content-Profile"] == "onsafe"
        and recebido["cab"]["Authorization"] == "Bearer ficha-da-pessoa")
resposta.update(corpo=b"4")
confere("salva mandando a versão que estava na tela", robo_nuvem.salvar_instrucoes(s, "Novo", 3) == 4
        and recebido["json"] == {"texto": "Novo", "versao": 3})
resposta.update(status=400, corpo='{"code": "P0001", "message": "Outro administrador mudou."}'.encode())
confere("recusa do banco chega na tela", erro_de(lambda: robo_nuvem.salvar_instrucoes(s, "x", 1)) == "Outro administrador mudou.")
resposta.update(status=404, corpo=b'{"code": "PGRST202", "message": "x"}')
confere("banco ainda sem esta parte avisa", erro_de(lambda: robo_nuvem.ler_instrucoes(s)) == nuvem.NUVEM_ANTIGA)
confere("instruções sem login avisa", "Entre na sua conta" in erro_de(lambda: robo_nuvem.ler_instrucoes(None)))
srv.shutdown()
srv.server_close()
confere("sem internet não derruba o acompanhamento", robo_nuvem.situacao(s, "m1")["etapa"] == "conferindo")
confere("sem internet no envio avisa", "Sem conexão" in erro_de(lambda: robo_nuvem.desfazer(s, "m1")))
confere("sem login avisa", "Entre na sua conta" in erro_de(lambda: robo_nuvem.desfazer(None, "m1")))

# ── 2. a publicação, com um GitHub de mentira (pastas) ──
ID, ID2 = "11111111-2222-3333-4444-555555555555", "99999999-2222-3333-4444-555555555555"
INIT, LOG, HIST = "onsafe/__init__.py", "CHANGELOG.md", "onsafe/recursos/robo-historico.md"


def git(onde, *args):
    quem = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=true"]
    r = subprocess.run(["git", *quem, *args], cwd=onde, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError(f"git {args}: {r.stderr}")
    return r.stdout.strip()


def grava(raiz, nome, texto):
    (raiz / nome).parent.mkdir(parents=True, exist_ok=True)
    (raiz / nome).write_text(texto, encoding="utf-8", newline="\n")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
    t = Path(t)
    github, eu = t / "github.git", t / "eu"
    git(t, "init", "-q", "--bare", "-b", "main", str(github))
    git(t, "clone", "-q", str(github), str(eu))
    git(eu, "checkout", "-q", "-B", "main")
    for nome in ("ferramentas/robo_ci.py", "ferramentas/publicar.py", ".gitattributes"):
        grava(eu, nome, (RAIZ / nome).read_text(encoding="utf-8"))
    grava(eu, INIT, re.sub(r'VERSAO = "[\d.]+"', 'VERSAO = "0.3.0"', (RAIZ / INIT).read_text(encoding="utf-8")))
    grava(eu, LOG, "# Novidades\n\n## Próxima versão\n\n## 0.3.0 — 01/12/2026\n\n### Novo\n- **Antiga:** nota.\n")
    grava(eu, HIST, "# O que o robô já mudou\n")
    grava(eu, "onsafe/telas.py", "x = 1\n")
    grava(eu, "onsafe/velho.py", "x = 1\n")
    grava(eu, "onsafe/nuvem.py", "x = 1\n")
    git(eu, "add", "-A")
    git(eu, "commit", "-q", "-m", "0.3.0")
    git(eu, "push", "-q", "origin", "main")
    BASE = git(eu, "rev-parse", "HEAD")

    def no_github(ref, nome=None):
        return git(github, "show", f"{ref}:{nome}") if nome else git(github, "rev-parse", ref)

    def propor(id_, mudar, base=None):
        """Faz o que a função da nuvem faz: um passo em cima do código de hoje, num galho separado."""
        git(eu, "fetch", "-q", "origin")
        git(eu, "checkout", "-q", "--detach", base or "origin/main")
        mudar()
        git(eu, "add", "-A")
        git(eu, "commit", "-q", "-m", "mudança")
        git(eu, "push", "-q", "origin", f"+HEAD:refs/heads/robo/{id_}")

    def etapa(nome, codigo=None, **dados):
        """Roda uma etapa numa cópia nova, como a máquina do GitHub faz. Devolve (deu certo, tudo que escreveu)."""
        maquina = Path(tempfile.mkdtemp(dir=t))
        git(t, "clone", "-q", str(github), str(maquina))
        amb = {**os.environ, "PYTHONIOENCODING": "utf-8", "GITHUB_OUTPUT": str(t / "saida.txt"),
               **{f"ROBO_{k.upper()}": v for k, v in dados.items()}}
        if codigo:  # publicar: troca o programa "gh" por um de mentira
            cmd = [sys.executable, "-c", "import sys; sys.path.insert(0, 'ferramentas')\n" + codigo]
        else:
            cmd = [sys.executable, "ferramentas/robo_ci.py", nome]
        r = subprocess.run(cmd, cwd=maquina, env=amb, capture_output=True, text=True, encoding="utf-8")
        return r.returncode == 0, r.stdout + r.stderr

    def mudanca():
        grava(eu, "onsafe/telas.py", "x = 2\r\n")  # final de linha do Windows de propósito
        (eu / "onsafe/velho.py").unlink()
        grava(eu, "onsafe/novo.py", "y = 1\n")
        # tentou reescrever a nota de uma versão antiga: não pode valer
        grava(eu, LOG, "# Novidades\n\n## Próxima versão\n\n### Melhorias\n- **Botão maior:** em C:\\1.\n\n"
                       "## 0.3.0 — 01/12/2026\n\n- trocada\n")
        grava(eu, HIST, "# O que o robô já mudou\n\n- **28/12/2026** · Pedido: botão\n  Feito: botão\n")

    PED = {"id": ID, "tipo": "mudanca", "base": BASE, "versao": "0.3.1", "volta": ""}
    propor(ID, mudanca)
    certo, saida = etapa("preparar", **PED)
    confere("preparar aceita uma mudança boa", certo, saida)
    pronta = (t / "saida.txt").read_text().strip().removeprefix("commit=")
    confere("a máquina seguinte recebe o código conferido", pronta == no_github(f"pronta/{ID}"))
    confere("o código principal ainda não mudou", no_github("main") == BASE)
    confere("versão nova no lugar", 'VERSAO = "0.3.1"' in no_github(pronta, INIT))
    log = no_github(pronta, LOG)
    confere("novidades na versão nova, e a antiga como estava",
            "## 0.3.1 — " in log and "**Botão maior:** em C:\\1." in log and "**Antiga:** nota." in log
            and "trocada" not in log and log.index("0.3.1") < log.index("0.3.0"), log)
    lista = git(github, "ls-tree", "-r", "--name-only", pronta).splitlines()
    confere("arquivo novo entra e o apagado sai", "onsafe/novo.py" in lista and "onsafe/velho.py" not in lista)
    confere("final de linha do Windows não suja o código",
            b"\r" not in subprocess.run(["git", "show", f"{pronta}:onsafe/telas.py"], cwd=github,
                                        capture_output=True).stdout)

    def recusa(nome, frase, mudar=None, **troca):
        if mudar:
            propor(ID2, mudar)
        certo, saida = etapa("preparar", **{**PED, "id": ID2, **troca})
        confere(nome, not certo and "RECUSA: " in saida and frase in saida, saida)

    recusa("recusa arquivo protegido", "nuvem.py", lambda: grava(eu, "onsafe/nuvem.py", "x = 2\n"))
    recusa("recusa mudar a própria conferência", "robo_ci.py", lambda: grava(eu, "ferramentas/robo_ci.py", "x"))
    recusa("recusa mudar a receita do GitHub", "x.yml", lambda: grava(eu, ".github/workflows/x.yml", "x"))
    recusa("recusa apagar o histórico do robô", "histórico",
           lambda: (grava(eu, HIST, "limpo\n"), grava(eu, "onsafe/telas.py", "x = 3\n")))
    recusa("recusa mudança sem nada no programa", "não altera nada", lambda: grava(eu, LOG, "x"))
    recusa("recusa pular versão", "não vem logo depois", versao="0.9.0")
    recusa("recusa versão com comando dentro", "incompleto (versao)", versao="0.3.1; rm -rf /")
    recusa("recusa pedido que partiu de outro código", "outra versão no meio", base="f" * 40)

    # publicar
    GH = """
import os, json, robo_ci
from pathlib import Path
chamadas = []
def gh(*args, checar=True):
    chamadas.append(args[:2])
    if os.environ.get('ROBO_QUEBRA') == args[1]:
        raise RuntimeError('gh quebrou')
    if args[1] == 'create':
        Path(os.environ['ROBO_GUARDAR']).write_text(Path(args[5]).read_text(encoding='utf-8'), encoding='utf-8')
robo_ci.gh = gh
p = robo_ci.RAIZ / 'instalador-pronto'
p.mkdir()
(p / os.environ.get('ROBO_ARQ', 'OnSafe-Setup-0.3.1.exe')).write_bytes(b'MZ instalador')
try:
    robo_ci.publicar_versao()
except robo_ci.Recusa as e:
    print('RECUSA:', e)
    raise SystemExit(1)
finally:
    print(chamadas)
"""
    PUB = {**PED, "commit": pronta, "guardar": str(t / "versao.json")}
    certo, saida = etapa("publicar", GH, **PUB, arq="outro.exe")
    confere("instalador com outro nome não publica", not certo and "create" not in saida, saida)
    certo, saida = etapa("publicar", GH, **{**PUB, "commit": BASE})
    confere("código diferente do conferido não publica", not certo and "não é o que foi conferido" in saida, saida)
    certo, saida = etapa("publicar", GH, **PUB, quebra="create")
    confere("GitHub falhou ao subir: nada muda", not certo and no_github("main") == BASE, saida)
    certo, saida = etapa("publicar", GH, **PUB, quebra="edit")
    confere("GitHub falhou ao liberar: o código volta e o rascunho é apagado",
            not certo and no_github("main") == BASE and "delete" in saida, saida)
    certo, saida = etapa("publicar", GH, **PUB)
    confere("publica", certo, saida)
    confere("o código principal vira a versão nova", no_github("main") == pronta)
    confere("os galhos de trabalho somem", git(github, "branch", "--list", "robo/" + ID, "pronta/*") == "")
    info = json.loads((t / "versao.json").read_text(encoding="utf-8"))
    confere("versao.json com número, novidades e a impressão digital do instalador",
            info["versao"] == "0.3.1" and "Botão maior" in json.dumps(info, ensure_ascii=False)
            and hashlib.sha256(b"MZ instalador").hexdigest() in json.dumps(info), info)
    certo, saida = etapa("publicar", GH, **PUB)
    confere("publicar duas vezes é barrado", not certo and "outra versão" in saida, saida)

    # desfazer, com um teste mudado pelo time no meio (não pode voltar nem atrapalhar)
    git(eu, "fetch", "-q", "origin")
    git(eu, "checkout", "-q", "-B", "main", "origin/main")
    grava(eu, "testes/novo_teste.py", "z = 1\n")
    git(eu, "add", "-A")
    git(eu, "commit", "-q", "-m", "teste novo")
    git(eu, "push", "-q", "origin", "main")
    certo, saida = etapa("preparar", id=ID2, tipo="desfazer", base=no_github("main"), versao="0.3.2", volta=BASE)
    confere("prepara o desfazer", certo, saida)
    lista = git(github, "ls-tree", "-r", "--name-only", f"pronta/{ID2}").splitlines()
    confere("o programa volta ao que era", no_github(f"pronta/{ID2}", "onsafe/telas.py") == "x = 1"
            and "onsafe/velho.py" in lista and "onsafe/novo.py" not in lista)
    confere("o resto fica como está hoje", "testes/novo_teste.py" in lista
            and 'VERSAO = "0.3.2"' in no_github(f"pronta/{ID2}", INIT))
    confere("fica escrito que desfez, sem perder a história",
            "Desfeita a versão 0.3.1" in no_github(f"pronta/{ID2}", HIST) and "Pedido: botão" in
            no_github(f"pronta/{ID2}", HIST) and "**Mudança desfeita:**" in no_github(f"pronta/{ID2}", LOG))

# ── 3. abrir o programa montado (com programas de mentira) ──
MENTIRA = "import os,sys,time,pathlib; p=pathlib.Path(os.environ['LOCALAPPDATA'],'OnSafe'); p.mkdir(); "
robo_ci.abrir([sys.executable, "-c", MENTIRA + "time.sleep(60)"], 3)
confere("programa que fica de pé passa", True)
for nome, resto in (("programa que fecha sozinho é recusado", "sys.exit(0)"),
                    ("programa que anota erro é recusado", "(p/'erros.log').write_text('x'); time.sleep(60)")):
    try:
        robo_ci.abrir([sys.executable, "-c", MENTIRA + resto], 3)
        confere(nome, False)
    except robo_ci.Recusa:
        confere(nome, True)

shutil.rmtree(RAIZ / "ferramentas" / "__pycache__", ignore_errors=True)
print(f"\n{ok} testes OK")
