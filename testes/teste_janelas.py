"""
As janelinhas abrem no meio do Prumo (rodar na raiz do projeto: python testes/teste_janelas.py).
Não abre janela nenhuma: usa um programa de mentira e lê o código.
"""

import ast
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from onsafe import telas  # noqa: E402

ok = 0


def confere(nome, cond, extra=""):
    global ok
    print(("OK   " if cond else "FALHOU ") + nome, "" if cond else extra)
    if not cond:
        raise SystemExit(1)
    ok += 1


# ── toda janela pede para abrir no meio ──
classes = {}
for arq in (RAIZ / "onsafe").glob("*.py"):
    for no in ast.walk(ast.parse(arq.read_text(encoding="utf-8"))):
        if isinstance(no, ast.ClassDef):
            chamadas = {getattr(c.func, "id", getattr(c.func, "attr", "")) for c in ast.walk(no) if isinstance(c, ast.Call)}
            classes[no.name] = ({getattr(b, "id", getattr(b, "attr", "")) for b in no.bases}, chamadas)


def janela(nome):
    return nome == "CTkToplevel" or any(janela(b) for b in classes.get(nome, (set(), set()))[0])


janelas = [n for n in classes if janela(n)]
confere("achou as janelinhas", len(janelas) >= 8, janelas)
for n in janelas:  # direto, ou pelo rodape()/pe() das janelas de conta e de usuários, e pelo _pronto() das janelas da agenda
    confere(f"{n} abre no meio", classes[n][1] & {"centralizar", "rodape", "pe", "_pronto"})


# ── a conta do lugar ──
class Falso:
    def __init__(self, x, y, w, h, estado="normal"):
        self.v, self.estado, self.lugar = (x, y, w, h), estado, None

    winfo_x = lambda s: s.v[0]  # noqa: E731
    winfo_y = lambda s: s.v[1]  # noqa: E731
    winfo_rootx = lambda s: s.v[0] + 8  # noqa: E731
    winfo_rooty = lambda s: s.v[1] + 31  # noqa: E731
    winfo_width = winfo_reqwidth = lambda s: s.v[2]  # noqa: E731
    winfo_height = winfo_reqheight = lambda s: s.v[3]  # noqa: E731
    state = lambda s: s.estado  # noqa: E731
    update_idletasks = lambda s: None  # noqa: E731

    def geometry(self, g):
        self.lugar = g


def lugar(app, monitor=(0, 0, 1920, 1032), w=620, h=474):
    telas._area_do_monitor = lambda _: monitor
    j = Falso(0, 0, w, h)
    telas.centralizar(j, app)
    return j.lugar


confere("no meio do programa", lugar(Falso(202, 91, 1516, 860)) == "+650+299", lugar(Falso(202, 91, 1516, 860)))
confere("na tela da esquerda, o número é negativo",
        lugar(Falso(-1800, 91, 1516, 860), (-1920, 0, 0, 1032)) == "+-1352+299")
confere("programa quase fora da tela: a janelinha não sai dela", lugar(Falso(1700, 900, 1516, 860)) == "+1284+519",
        lugar(Falso(1700, 900, 1516, 860)))
confere("minimizado: no meio da tela", lugar(Falso(-32000, -32000, 160, 28, "iconic")) == "+650+279")
confere("janelinha maior que a tela: o topo continua à vista", lugar(Falso(0, 0, 1180, 640), h=1200) == "+280+0",
        lugar(Falso(0, 0, 1180, 640), h=1200))

print(f"\n{ok} testes passaram")
