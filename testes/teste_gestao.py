"""
Testa "Equipe e obras" (gestao.py): dedução pelas visitas, troca de técnico, conflito e o que a coleta lê.
Nomes inventados; nada de internet.
    python testes/teste_gestao.py
"""

import sys
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from onsafe import agenda_tst as A
from onsafe import banco, coleta, gestao

ok = 0


def confere(nome, cond):
    global ok
    print(("OK   " if cond else "FALHOU ") + nome)
    if not cond:
        raise SystemExit(1)
    ok += 1


def recusa(con, fazer) -> bool:
    try:
        with con:
            fazer()
    except ValueError:
        return True
    return False


HOJE = date.today()
VESPERA = HOJE - timedelta(days=1)
with closing(banco.conectar(":memory:")) as c:
    n = 0
    for obra, tecnico, vezes in (("171A", "Ana Souza", 2), ("171C", "Ana Souza", 1), ("535CE", "Beto Lima", 2),
                                 ("535CE", "Ana Souza", 1), ("535CF", "Caio Reis", 1)):
        for _ in range(vezes):
            n += 1
            banco.salvar_visita(c, f"v{n}", f"DF - OBRA {obra}", tecnico, datetime.now() - timedelta(days=n), None,
                                {"LV - Andaimes": {"Conforme": 1}})

    donos = dict(gestao.deduzir(c))
    confere("um técnico em todas as partes: uma linha só", donos["171"] == "Ana Souza")
    confere("técnicos diferentes: uma linha por parte", (donos["535CE"], donos["535CF"]) == ("Beto Lima", "Caio Reis")
            and "535" not in donos)
    confere("obra sem visita aparece vazia", donos["765"] == "")
    antes = gestao.escala(c)
    confere("ver a agenda não cria cadastro", not gestao.existe(c))
    gestao.preparar(c)
    gestao.preparar(c)
    confere("o cadastro começa igual à dedução", [x[:3] for x in gestao.escala(c)] == [x[:3] for x in antes])

    # ── troca de técnico ──
    vinculo = c.execute("SELECT id FROM df_vinculo WHERE obra = '171'").fetchone()[0]
    with c:
        gestao.cadastrar(c, "tst", "  Dora   Nunes ")
        gestao.cadastrar(c, "obra", "812")
        gestao.vincular(c, "171", "Dora Nunes", HOJE, date.max, 1 << 9, vinculo)
        gestao.vincular(c, "812", "Ana Souza", HOJE, date.max, A.TODAS)
    visitas = [(str(d), "171C", "171", quem, "id", "LV Forma", 1, 0, 0)
               for d, quem in ((VESPERA, "Ana Souza"), (HOJE, "Dora Nunes"))]
    por_nome = {x[1]: x for x in A.avaliar(visitas, VESPERA, HOJE, HOJE, gestao.escala(c))[0]}
    velha, nova = por_nome["Ana Souza"], por_nome["Dora Nunes"]
    confere("a linha do técnico junta as obras dele", "171" in velha[0].split(", ") and nova[0] == "171")
    confere("antes da troca vale quem respondia", velha[2][9][0][:2] == (VESPERA, "OK"))
    confere("depois da troca vale o novo", nova[2][9][0][:2] == (HOJE, "OK"))
    confere("só as listas marcadas são cobradas", sum(map(len, nova[2])) == 1)

    # ── o que não pode ──
    total = len(gestao.escala(c))
    confere("duas pessoas na mesma obra", recusa(c, lambda: gestao.vincular(c, "171", "Ana Souza", HOJE, date.max, 1)))
    outro = c.execute("SELECT id FROM df_vinculo WHERE obra = '535CE'").fetchone()[0]
    confere("troca recusada", recusa(c, lambda: gestao.vincular(c, "171", "Ana Souza", HOJE, date.max, 1, outro)))
    confere("e a recusa não muda nada", len(gestao.escala(c)) == total and c.execute(
        "SELECT fim FROM df_vinculo WHERE id = ?", (outro,)).fetchone()[0] == str(date.max))
    confere("nome repetido", recusa(c, lambda: gestao.cadastrar(c, "tst", "dora nunes")))
    confere("código errado", recusa(c, lambda: gestao.cadastrar(c, "obra", "obra 12")))
    confere("desligar quem está em uso", recusa(c, lambda: gestao.ligar_desligar(c, "tst", "Ana Souza")))
    confere("data errada", recusa(c, lambda: gestao.ler_data("2026-12-01")))
    confere("número e parte se chocam", gestao.conflito("535", "535CE") and not gestao.conflito("535CF", "535CE"))

    # ── o que a coleta lê ──
    banco.registrar_obras(c, [("nova", "DF - OBRA 812CA"), ("p171", "DF - OBRA 171Z")])
    c.execute("UPDATE obras SET ativa = 0 WHERE codigo = '171Z'")
    confere("a coleta lê a obra nova", ("812CA", "nova") in coleta._partes_ativas(c, HOJE, HOJE))
    confere("mas não antes do começo dela", ("812CA", "nova") not in coleta._partes_ativas(c, VESPERA, VESPERA))
    confere("parte desligada não volta pelo número da obra", "171Z" not in dict(coleta._partes_ativas(c, HOJE, HOJE)))
print(f"\n{ok} testes passaram.")
