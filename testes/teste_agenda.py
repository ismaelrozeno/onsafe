"""
Testa as contas da Agenda por TST (agenda_tst.py). Nomes inventados; nada de internet.
    python testes/teste_agenda.py
"""

import sys
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from onsafe import banco
from onsafe.agenda_tst import (
    LISTAS,
    REGRAS,
    TODAS,
    avaliar,
    chave,
    comeco,
    intervalo,
    ler,
)
from onsafe.coletor import _ler_visita

ok = 0


def confere(nome, cond):
    global ok
    print(("OK   " if cond else "FALHOU ") + nome)
    if not cond:
        raise SystemExit(1)
    ok += 1


SEG, DOM = date(2026, 12, 14), date(2026, 12, 20)
SEMPRE = (date.min, date.max, TODAS)
ESCALA = [("171", "Ana Souza", "Ana Souza", *SEMPRE), ("535CE", "Beto Lima", "Beto Lima", *SEMPRE)]


def visita(dia, codigo, tecnico, lista, conforme=9, nao=1):
    return f"2026-12-{dia:02}", codigo, codigo[:3], tecnico, f"v{dia}", lista, conforme, nao, 0


def situacao(visitas, regra, a=SEG, b=DOM, hoje=DOM, escala=ESCALA):
    return [s for _, s, _ in avaliar(visitas, a, b, hoje, escala)[0][0][2][regra]]


# ── períodos ──
confere("semana vira o ano", intervalo(date(2026, 12, 31), "Semana") == (date(2026, 12, 28), date(2027, 1, 3)))
confere("mês inteiro", intervalo(SEG, "Mês") == (date(2026, 12, 1), date(2026, 12, 31)))
confere("ano inteiro", intervalo(SEG, "Ano") == (date(2026, 1, 1), date(2026, 12, 31)))
confere("um dia", intervalo(SEG, "Dia") == (SEG, SEG))

# ── nomes como a OnSafety escreve hoje ──
nome = lambda lista: REGRAS[LISTAS[chave(lista)]][0] if chave(lista) in LISTAS else None
confere("ALOJAMENTO", nome("ALOJAMENTO") == "LV Alojamento (Semanal)")
confere("Forma - Sistema Trepante", nome("Forma - Sistema Trepante") == "LV (Forma)")
confere("Forma Metálica", nome("Forma Metálica - Sistema de Segurança") == "LV (Forma)")
confere("Farol com o ano na frente", nome("2027 - LV FAROL MEIO AMBIENTE") == "Farol Meio Ambiente (90%)")
confere("lista de fora da agenda", nome("LV - Andaimes") is None)

# ── situações (regra 0 = Autos de Infração, segunda) ──
AUTOS = "ADEQUAÇÃO: AUTOS DE INFRAÇÃO"
confere("no prazo", situacao([visita(14, "171C", "ANA SOUZA", AUTOS)], 0) == ["OK"])
confere("nome só com o primeiro também vale",
        situacao([visita(14, "171C", "Ana Souza", AUTOS)], 0, escala=[("171", "Ana", "Ana", *SEMPRE)]) == ["OK"])
confere("com atraso", situacao([visita(16, "171C", "Ana Souza", AUTOS)], 0) == ["Atraso"])
confere("adiantada na mesma semana", situacao([visita(14, "171C", "Ana Souza", "ALOJAMENTO")], 8) == ["OK"])
confere("outra pessoa", situacao([visita(14, "171C", "Beto Lima", AUTOS)], 0) == ["Outro"])
confere("sem visita", situacao([], 0) == ["Rever"])
confere("visita sem resposta não vale", situacao([visita(14, "171C", "Ana Souza", AUTOS, 0, 0)], 0) == ["Rever"])
confere("vence hoje", situacao([], 0, hoje=SEG) == ["Hoje"])
confere("prazo no futuro", situacao([], 4, hoje=SEG) == ["Futuro"])
confere("Forma é todo dia", len(situacao([], 9)) == 7)
confere("Farol com 90% vale", situacao([visita(3, "171C", "Ana Souza", "2026 - LV FAROL MEIO AMBIENTE")], 11) == ["OK"])
confere("Farol abaixo de 90% não vale",
        situacao([visita(3, "171C", "Ana Souza", "2026 - LV FAROL MEIO AMBIENTE", 8, 2)], 11) == ["Rever"])

# ── taxa e revisão ──
linhas, revisar = avaliar([visita(14, "171C", "Ana Souza", AUTOS), visita(14, "535CF", "Beto Lima", AUTOS)],
                          SEG, SEG, DOM, ESCALA)
confere("a taxa não conta o que está em Rever", linhas[0][3] == 1)
misto = [visita(14, "171C", "Ana Souza", AUTOS), visita(16, "171C", "Ana Souza", "LV - Alojamento", 0, 0),
         visita(22, "171C", "Ana Souza", AUTOS)]
confere("taxa = no prazo ÷ confirmados (um no prazo, um com atraso)",
        avaliar(misto, SEG, date(2026, 12, 27), date(2026, 12, 27), ESCALA)[0][0][3] == .5)
juntas, _ = avaliar([], SEG, DOM, DOM, [*ESCALA, ("745", "Ana Souza", "Ana Souza", *SEMPRE)])
confere("uma linha por técnico, com as obras juntas", [(o, n) for o, n, *_ in juntas]
        == [("171, 745", "Ana Souza"), ("535CE", "Beto Lima")])
confere("sem nenhuma visita a taxa fica vazia", linhas[1][3] is None)
confere("parte sem responsável vai para a revisão", len(revisar) == 1 and "535CF" in revisar[0])

# ── lendo do banco ──
with closing(banco.conectar(":memory:")) as con:
    banco.salvar_visita(con, "dez", "DF - OBRA 171C", "Ana Souza", datetime(2026, 12, 1), None,
                        {"LV - FAROL – SAÚDE E SEGURANÇA NO TRABALHO": {"Conforme": 9, "Não conforme": 1}})
    dia = date(2026, 12, 15)
    confere("Farol feito no dia 1º aparece no dia 15",
            avaliar(ler(con, dia, dia), dia, dia, dia, ESCALA)[0][0][2][10][0][1] == "OK")
    confere("o ano conta desde a primeira visita lida",
            comeco(con, date(2026, 1, 1), date(2026, 12, 31)) == date(2026, 12, 1))
    confere("a semana depois dela conta inteira", comeco(con, SEG, DOM) == SEG)
    confere("período sem nada lido não muda", comeco(con, date(2026, 11, 1), date(2026, 11, 30)) == date(2026, 11, 1))

# ── datas das visitas na OnSafety ──
confere("data com ano de 4 dígitos e segundos",
        _ler_visita("1", "02/12/2026 09:08:00 ATE 02/12/2026 15:58:20 - nome@empresa.com").inicio
        == datetime(2026, 12, 2, 9, 8))
confere("data que não existe não derruba a leitura",
        _ler_visita("2", "31/11/26 09:08 até 01/12/26 15:58 - nome@empresa.com") is None)
print(f"\n{ok} testes passaram.")
