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
    print("Abra https://auth.openai.com/entrar?x=1 no navegador", flush=True)
    if sys.stdin.readline().strip() == "codigo-certo": conta.write_text("x")
    sys.exit()
if a[-1] == "logout":
    conta.unlink(); sys.exit()
sys.stdin.reconfigure(encoding="utf-8")
t = sys.stdin.read()
Path(os.environ["ROBO_COMANDOS"] + "-pedido").write_text(t, encoding="utf-8")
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
elif Path(os.environ["ROBO_COMANDOS"] + "-falha").exists():
    m = Path(os.environ["ROBO_COMANDOS"] + "-falha").read_text()
    p(type="turn.failed", error={"message": m}) if chatgpt else p(type="result", is_error=True, result=m)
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
from onsafe.nuvem import ErroNuvem


def ate(c, *fases, tempo=60):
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
    return ate(c, "livre", "pronto", "escolher", "publicada")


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
ver("fim do plano explicado e pedido guardado", (c.tipo_erro, c.pendente) == ("limite", "limite"), c.erro)
falha = TEMP / "comandos-falha"
for texto, tipo in (("network error", "internet"), ("401 unauthorized", "conta"), ("explodiu", "parou")):
    falha.write_text(texto)
    fala(c, f"pedido {tipo}", "livre")
    ver(f"erro de {tipo} guarda o pedido", (c.tipo_erro, c.pendente) == (tipo, f"pedido {tipo}"), c.erro)
outro = R.Conversa()
ver("reabrir guarda o problema e o pedido", (outro.tipo_erro, outro.pendente) == ("parou", "pedido parou"), outro.tipo_erro)
falha.write_text("401 unauthorized")
fala(c, "pedido da conta", "livre")
c.conectar("chatgpt", None, True)
ate(c, "entrando")
while not c.pagina:
    time.sleep(.02)
ver("acha a página de entrar", c.pagina == "https://auth.openai.com/entrar?x=1", c.pagina)
c.parar()
ate(c, "livre")
ver("cancelar a entrada não perde o pedido", (c.tipo_erro, c.pendente) == ("conta", "pedido da conta"), c.erro)
falha.unlink()
quantas = len(c.mensagens)
c.conectar("chatgpt", None, True)
while c._proc is None:
    time.sleep(.02)
c.colar_codigo("codigo-certo")
ate(c, "livre")
ver("depois de entrar, o pedido continua sozinho", (TEMP / "comandos-pedido").read_text(encoding="utf-8").endswith("pedido da conta")
    and not c.erro and not c.pendente and [m["quem"] for m in c.mensagens[quantas:]] == ["robo"], c.mensagens[-3:])
c.pedir("demora")
ate(c, "trabalhando")
time.sleep(1.5)
c.parar()
ate(c, "livre")
ver("parar", c.tipo_erro == "parado" and not c.pendente, c.erro)

fala(c, "muda e quebra", "pronto", "livre")
ver("erro nas telas é consertado sozinho", c.fase == "pronto" and c.arquivos == ["onsafe/telas.py"], c.erro)
ver("andamento todo feito, com o tempo de cada passo", [p["nome"] for p in c.passos] == list(R.PASSOS_PEDIDO)
    and all(p["estado"] == "ok" and p["fim"] >= p["ini"] for p in c.passos[:2]) and c.passos[2]["ini"], c.passos)
abriu = R.abrir_previa
R.abrir_previa = lambda: None
ver("mudança nova ainda não foi vista", not c.viu)
c.ver()
ver("ver como ficou fica anotado", c.viu and R.Conversa().viu)
R.abrir_previa = abriu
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
nuvem_diz = {"versao": 0, "texto": "", "autor": "", "quando": None}
salvos = []


def ler_instrucoes(sessao):
    if isinstance(nuvem_diz["texto"], Exception):
        raise nuvem_diz["texto"]
    return dict(nuvem_diz)


def salvar_instrucoes(sessao, texto, versao):
    if versao != nuvem_diz["versao"]:
        raise ErroNuvem("Outro administrador mudou.")
    salvos.append((texto, versao))
    nuvem_diz.update(texto=texto, versao=versao + 1)
    return versao + 1


N.ler_instrucoes, N.salvar_instrucoes = ler_instrucoes, salvar_instrucoes
del os.environ["ONSAFE_ROBO_LOCAL"]
sys.modules["onsafe.robo_nuvem"] = onsafe.robo_nuvem = N
etapas = iter([{"etapa": "conferindo"}, {"etapa": "recusada", "texto": "uma tela deu erro ao abrir.", "detalhe": "linha 7"}])
c.enviar(Sessao())
ate(c, "pronto")
ver("nuvem recusa e a mudança fica", c.tipo_erro == "recusada" and c.arquivos, c.erro)
ver("mostra o passo recusado e o motivo", [p["estado"] for p in c.passos] == ["ok", "recusado", "falta", "falta"]
    and c.passos[1]["detalhe"] == "Uma tela deu erro ao abrir.", c.passos)
outro = R.Conversa()
ver("reabrir guarda a recusa", (outro.fase, outro.tipo_erro, len(outro.passos)) == ("pronto", "recusada", 4), outro.tipo_erro)
c.conectar("claude")
ate(c, "entrando")
c.parar()
ate(c, "pronto")
ver("desistir de trocar de conta mantém a recusa", c.tipo_erro == "recusada" and c.passos[1]["estado"] == "recusado"
    and c.prov.chave == "chatgpt", c.erro)
c.arrumar(Sessao())
ate(c, "pronto", "livre")
pedido = (TEMP / "comandos-pedido").read_text(encoding="utf-8")
ver("pedir para arrumar manda o motivo", "uma tela deu erro ao abrir." in pedido and "linha 7" in pedido
    and c.fase == "pronto" and not c.motivo and not c.erro, pedido)
for frase, tipo in (("não deu para montar o instalador.", "nuvem"), ("saiu outra versão no meio do caminho.", "velha"),
                    ("a mudança quebrou uma regra do programa.", "recusada")):
    ver(f"recusa do tipo {tipo}", R._tipo_da_recusa(frase) == tipo)
c.dizer("robo", "Aumentei a letra.\n- A letra foi de **14** para 16.\n- Mudei `telas.py`.\n- As linhas cresceram.\n- Três.\n- Quatro.")
ver("cartão: até 3 linhas, sem arquivo", c.o_que_mudou() == ["A letra foi de 14 para 16.", "As linhas cresceram.", "Três."],
    c.o_que_mudou())
etapas = iter([{"etapa": "montando"}, {"etapa": "publicada", "versao": "0.3.0"}])
c.enviar(Sessao())
ate(c, "publicada")
ver("publica e manda atualizar", "0.3.0" in c.mensagens[-1]["texto"] and "atualizar" in c.mensagens[-1]["texto"])
ver("manda só o que mudou e o histórico", set(mandado["arquivos"]) == {"onsafe/telas.py", "onsafe/tema.py", R.HISTORICO}
    and "muda e quebra" in mandado["arquivos"][R.HISTORICO].decode())
time.sleep(.3)
outro = R.Conversa()
ver("reabrir depois de publicar", (outro.fase, outro.versao) == ("publicada", "0.3.0"), outro.versao)
etapas = iter([{"etapa": "recusada", "texto": "deu erro."}])
c.desfazer(Sessao())
ate(c, "enviando", "publicando")
ate(c, "publicada")
ver("desfazer recusado mantém a versão no ar", (c.envio, c.versao, c.desfaz) == ("e1", "0.3.0", None), c.erro)
etapas = iter([{"etapa": "publicada", "versao": "0.3.1"}])
c.desfazer(Sessao())
ate(c, "enviando", "publicando", "publicada")
ate(c, "publicada")
ver("desfazer publica a anterior", "0.3.1" in c.mensagens[-1]["texto"] and c.versao == "0.3.1" and c.desfaz)

# OnSafe fechado no meio da publicação: ao abrir de novo, continua acompanhando o mesmo envio
time.sleep(.3)
c.envio, c.versao, c.desfaz = "e1", "", None
c._guardar()
outro = R.Conversa()
ver("reabrir no meio da publicação", outro.fase == "publicada" and not outro.versao)
etapas = iter([{"etapa": "publicada", "versao": "0.3.2"}])
outro.seguir_envio(Sessao())
ate(outro, "publicada")
ver("continua até sair a versão", outro.versao == "0.3.2", outro.erro)

c.conectar("chatgpt", None, True)
ate(c, "entrando")
while c._proc is None:
    time.sleep(.02)
c.parar()
ate(c, "escolher")
ver("trocar de conta sai da de agora", not R.PROVEDORES["chatgpt"].conectado())
entrar(c, "claude")
fala(c, "muda", "pronto", "livre")
cmds = json.loads((TEMP / "comandos").read_text().splitlines()[-1])
ver("Claude muda e começa conversa dele", c.fase == "pronto" and "--resume" not in cmds, c.erro)
ver("Claude sem terminal nem internet", cmds[cmds.index("--tools") + 1] == "Read,Edit,Write,Glob,Grep")

# instruções de quem administra: vêm da nuvem a cada pedido, com cópia para quando faltar internet
agents = lambda: (R.COPIA / "AGENTS.md").read_text(encoding="utf-8")
recebido = lambda: (TEMP / "comandos-pedido").read_text(encoding="utf-8")
R.ARQ_INSTRUCOES.write_text("Texto antigo daqui", encoding="utf-8")
R.escrever_instrucoes(Sessao())
ver("ninguém salvou na nuvem: o texto deste computador não se perde", "Texto antigo daqui" in agents())
nuvem_diz.update(versao=5, texto="Use letra grande")
fala(c, "só uma pergunta", "pronto", "livre")
ver("a IA recebe o texto da nuvem", "Use letra grande" in agents() and "Texto antigo daqui" not in agents())
ver("conversa em andamento fica sabendo da troca", "Use letra grande" in recebido()
    and recebido().endswith("só uma pergunta"), recebido())
ver("fica uma cópia no computador", R.minhas_instrucoes() == "Use letra grande")
fala(c, "outra pergunta", "pronto", "livre")
ver("sem troca, manda só o pedido", recebido() == "outra pergunta", recebido())
for falta in (ErroNuvem("Sem conexão."), RuntimeError("resposta estranha")):
    nuvem_diz["texto"] = falta
    R.escrever_instrucoes(Sessao())
    ver(f"nuvem com problema usa a cópia ({type(falta).__name__})", "Use letra grande" in agents())
nuvem_diz["texto"] = "Use letra grande"
R.salvar_instrucoes(Sessao(), "  Texto novo\n", 5)
ver("salva na nuvem com a versão lida", salvos == [("Texto novo", 5)] and R.minhas_instrucoes() == "Texto novo", salvos)
try:
    R.salvar_instrucoes(Sessao(), "Por cima", 5)
    ver("não salva por cima de outro administrador", False)
except ErroNuvem:
    ver("não salva por cima de outro administrador", nuvem_diz["texto"] == R.minhas_instrucoes() == "Texto novo")
nuvem_diz.update(versao=7, texto="")
R.escrever_instrucoes(Sessao())
ver("apagado na nuvem some daqui", "quem administra\n\n" not in agents() and R.minhas_instrucoes() == "")

c.descartar()
ver("descartar", c.fase == "livre" and not R.COPIA.exists())

shutil.rmtree(TEMP, ignore_errors=True)
print("\nTudo certo" if not falhas else f"\n{len(falhas)} falhas: {falhas}")
sys.exit(bool(falhas))
