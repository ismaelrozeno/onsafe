"""
Robô: a conversa inteira com programas de mentira no lugar do Codex e do Claude (não usa conta nem internet).
A conferência das telas é a de verdade. Rodar: python testes/teste_robo.py  (perto de 1 minuto)
"""
import json
import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
TEMP = Path(tempfile.mkdtemp(prefix="onsafe-teste-robo-"))
FALSO = r'''
import json, os, sys, time
from pathlib import Path
a, chatgpt = sys.argv[2:], sys.argv[1] == "chatgpt"
conta = Path(os.environ["CODEX_HOME" if chatgpt else "CLAUDE_CONFIG_DIR"]) / "conta"
assert not [k for k in os.environ if k.startswith(("OPENAI_", "ANTHROPIC_"))], "chave do computador vazou"
if "status" in a:
    print(json.dumps({"loggedIn": conta.exists()})); sys.exit(0 if conta.exists() or not chatgpt else 1)
if a[-1] == "login":
    if sys.stdin.readline().strip() == "codigo-certo": conta.write_text("x")
    sys.exit()
if a[-1] == "logout":
    conta.unlink(); sys.exit()
sys.stdin.reconfigure(encoding="utf-8")
t = sys.stdin.read()
p = lambda **k: print(json.dumps(k), flush=True)
p(type="thread.started", thread_id="t1") if chatgpt else p(type="system", subtype="init", session_id="s1")
with open(os.environ["ROBO_COMANDOS"], "a") as f: f.write(json.dumps(a) + "\n")
def poe(arq, texto): Path("onsafe", arq).open("a", encoding="utf-8").write(texto)
if "deu este erro" in t:
    f = Path("onsafe/telas.py"); f.write_text(f.read_text(encoding="utf-8").replace("\nraise RuntimeError('quebrou')\n", ""), encoding="utf-8")
    poe("telas.py", "\n# consertado\n")
elif "quebra" in t: poe("telas.py", "\nraise RuntimeError('quebrou')\n")
elif "proibido" in t: poe("nuvem.py", "\n# mexi\n"); poe("novo.exe", "x"); Path("onsafe/entrada.py").unlink()
elif "demora" in t: time.sleep(60)
elif "limite" in t:
    p(type="turn.failed", error={"message": "usage limit reached"}) if chatgpt else p(type="result", is_error=True, result="usage limit reached")
    sys.exit(1)
elif "muda" in t: poe("tema.py", "\n# mudou\n")
if chatgpt:
    p(type="item.completed", item={"type": "agent_message", "text": "Pronto."}); p(type="turn.completed")
else:
    p(type="assistant", message={"content": [{"type": "text", "text": "Pronto."}]}); p(type="result", is_error=False, result="Pronto.")
'''
(TEMP / "falso.py").write_text(FALSO, encoding="utf-8")
os.environ.update(LOCALAPPDATA=str(TEMP), ROBO_COMANDOS=str(TEMP / "comandos"), ONSAFE_ROBO_ESPERA="0.05", ONSAFE_ROBO_LOCAL="1",
                  OPENAI_API_KEY="nao-pode-passar", ANTHROPIC_API_KEY="nao-pode-passar",
                  **{f"ONSAFE_ROBO_{k.upper()}": json.dumps([sys.executable, str(TEMP / "falso.py"), k])
                     for k in ("chatgpt", "claude")})
sys.path.insert(0, str(RAIZ))
import onsafe
from onsafe import robo as R


def ate(c, *fases, tempo=100):
    fim = time.time() + tempo
    while c.fase not in fases:
        assert time.time() < fim, f"parou em {c.fase}: {c.erro} {c.mensagens[-3:]}"
        time.sleep(.02)
    time.sleep(.15)  # o "guardar" do fim
    return c


def fala(c, texto, *fases):
    c.pedir(texto)
    return ate(c, *fases)


class Sessao:
    pass


falhas = []


def ver(nome, certo, extra=""):
    print("ok   " if certo else "FALHA", nome, "" if certo else extra, flush=True)
    if not certo:
        falhas.append(nome)


def entrar(c, chave, codigo="codigo-certo"):
    c.conectar(chave)
    ate(c, "entrando")
    while c._proc is None:
        time.sleep(.02)
    c.colar_codigo(codigo)
    return ate(c, "livre", "pronto", "escolher")


c = R.Conversa()
ver("começa pedindo a conta", c.fase == "escolher")
entrar(c, "chatgpt", "errado")
ver("código errado não conecta", c.fase == "escolher" and "não confirmou" in c.erro, c.erro)
entrar(c, "chatgpt")
ver("conecta na conta da pessoa", c.fase == "livre" and c.prov.chave == "chatgpt", c.erro)

fala(c, "só uma pergunta", "livre")
ver("pergunta sem mudança", not c.arquivos and c.mensagens[-1]["texto"] == "Pronto.")
fala(c, "mexe no proibido", "livre")
ver("parte protegida volta como era", not c.arquivos and "nuvem.py" in c.mensagens[-1]["texto"]
    and (R.COPIA / "onsafe/entrada.py").exists() and not (R.COPIA / "onsafe/novo.exe").exists(), c.mensagens[-1])
fala(c, "limite", "livre")
ver("fim do plano explicado", "limite de uso" in c.erro, c.erro)
c.pedir("demora")
ate(c, "trabalhando")
time.sleep(1.5)
c.parar()
ate(c, "livre")
ver("parar", c.erro.startswith("Parado"), c.erro)

fala(c, "muda e quebra", "pronto", "livre")
ver("erro nas telas é consertado sozinho", c.fase == "pronto" and c.arquivos == ["onsafe/telas.py"], c.erro)
cmds = [json.loads(x) for x in (TEMP / "comandos").read_text().splitlines()]
ver("continua a mesma conversa", cmds[-1][-3:] == ["resume", "t1", "-"], cmds[-1])
ver("ChatGPT só com proteção", all("windows.sandbox=mxc" in x and "workspace-write" in x for x in cmds))

outro = R.Conversa()
ver("reabrir guarda a mudança pronta", outro.fase == "pronto" and outro.arquivos == c.arquivos, outro.fase)
c.enviar(Sessao())
ate(c, "pronto")
ver("sem nuvem avisa e não perde", c.erro == R.ENVIO_DESLIGADO and c.arquivos)

# nuvem de mentira, no formato combinado com o backend
N = types.ModuleType("onsafe.robo_nuvem")
mandado, etapas = {}, iter([])


def baixar(sessao, destino):
    shutil.copytree(RAIZ / "onsafe", destino / "onsafe", ignore=shutil.ignore_patterns("__pycache__"))
    return "base-1"


def enviar(sessao, base, arquivos, resumo, pedido):
    mandado.update(base=base, arquivos=arquivos, resumo=resumo, pedido=pedido)
    return "e1"


N.baixar_codigo, N.enviar_mudanca, N.desfazer = baixar, enviar, lambda s, i: "e2"
N.situacao = lambda s, i: next(etapas)
del os.environ["ONSAFE_ROBO_LOCAL"]
sys.modules["onsafe.robo_nuvem"] = onsafe.robo_nuvem = N
etapas = iter([{"etapa": "conferindo"}, {"etapa": "recusada", "texto": "o teste deu erro."}])
c.enviar(Sessao())
ate(c, "pronto")
ver("nuvem recusa e a mudança fica", "o teste deu erro" in c.erro and c.arquivos, c.erro)
etapas = iter([{"etapa": "montando"}, {"etapa": "publicada", "versao": "0.3.0"}])
c.enviar(Sessao())
ate(c, "publicada")
ver("publica e manda atualizar", "0.3.0" in c.mensagens[-1]["texto"] and "Instalar agora" in c.mensagens[-1]["texto"])
ver("manda só o que mudou e o histórico", set(mandado["arquivos"]) == {"onsafe/telas.py", R.HISTORICO}
    and "muda e quebra" in mandado["arquivos"][R.HISTORICO].decode())
ver("reabrir depois de publicar", R.Conversa().fase == "publicada")
etapas = iter([{"etapa": "publicada", "versao": "0.3.1"}])
c.desfazer(Sessao())
ate(c, "enviando", "publicando", "publicada")
ate(c, "publicada")
ver("desfazer publica a anterior", "0.3.1" in c.mensagens[-1]["texto"])

c.desconectar()
ate(c, "escolher")
ver("sai da conta", not R.PROVEDORES["chatgpt"].conectado())
entrar(c, "claude")
fala(c, "muda", "pronto", "livre")
cmds = json.loads((TEMP / "comandos").read_text().splitlines()[-1])
ver("Claude muda e começa conversa dele", c.fase == "pronto" and "--resume" not in cmds, c.erro)
ver("Claude sem terminal nem internet", cmds[cmds.index("--tools") + 1] == "Read,Edit,Write,Glob,Grep")
c.descartar()
ver("descartar", c.fase == "livre" and not R.COPIA.exists())

shutil.rmtree(TEMP, ignore_errors=True)
print("\nTudo certo" if not falhas else f"\n{len(falhas)} falhas: {falhas}")
sys.exit(bool(falhas))
