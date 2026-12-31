"""
Quem responde por qual obra na Agenda por TST, com começo, fim e as listas de cada um.

Enquanto o administrador não mexe, o programa deduz pelas visitas (quem mais visitou cada parte da obra em 60 dias),
a mesma ideia de banco._responsavel. Na primeira vez que ele abre "Equipe e obras", essa dedução vira cadastro.
O cadastro fica só neste computador: não vai para a nuvem. Nenhum nome da equipe fica no código (ele é público).

As datas de começo e fim estão incluídas na vigência. date.min e date.max = sem começo e sem fim.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta

from onsafe.agenda_tst import TODAS
from onsafe.banco import OBRAS_DF

SEM_TECNICO = "Sem técnico"


def existe(con) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'df_vinculo'").fetchone() is not None


def _ordem(obra: str):
    return int(re.match(r"\d+", obra)[0]), obra


def deduzir(con, hoje: date | None = None) -> list[tuple[str, str]]:
    """[(obra, técnico)]. As partes com o mesmo técnico viram uma linha com o número da obra ("745"); se cada parte
    tem o seu, cada uma vira uma linha ("535CE", "535CF"). Obra sem visita fica com o técnico vazio."""
    hoje = hoje or date.today()
    contas: dict[str, dict[str, Counter]] = {g: {} for g in OBRAS_DF}
    for grupo, codigo, tecnico in con.execute(
            """SELECT o.grupo, o.codigo, t.nome FROM visitas v JOIN obras o ON o.id = v.obra_id
               JOIN tecnicos t ON t.id = v.tecnico_id
               WHERE o.ativa = 1 AND date(v.inicio) BETWEEN ? AND ? ORDER BY v.inicio""",
            ((hoje - timedelta(days=60)).isoformat(), hoje.isoformat())):
        if grupo in contas:
            contas[grupo].setdefault(codigo, Counter())[tecnico] += 1
    saida = []
    for grupo, partes in contas.items():
        donos = {codigo: c.most_common(1)[0][0] for codigo, c in partes.items()}
        if len(set(donos.values())) > 1:
            saida += donos.items()
        else:
            saida.append((grupo, next(iter(donos.values()), "")))
    return sorted(saida, key=lambda x: _ordem(x[0]))


def preparar(con, escala_inicial=None, inicio=date.min):
    """Cria o cadastro deste computador, já com a dedução, na primeira vez. Depois não muda nada."""
    if existe(con):
        return
    with con:
        con.execute("BEGIN IMMEDIATE")
        if existe(con):
            return
        con.execute("""CREATE TABLE df_tst (id INTEGER PRIMARY KEY, nome TEXT NOT NULL UNIQUE COLLATE NOCASE,
                       ativo INTEGER NOT NULL DEFAULT 1)""")
        con.execute("CREATE TABLE df_obra (cod TEXT PRIMARY KEY, ativo INTEGER NOT NULL DEFAULT 1)")
        con.execute("""CREATE TABLE df_vinculo (id INTEGER PRIMARY KEY, obra TEXT NOT NULL,
                       tst INTEGER NOT NULL REFERENCES df_tst(id), ini TEXT NOT NULL, fim TEXT NOT NULL,
                       mask INTEGER NOT NULL)""")
        if escala_inicial is not None:
            for linha in escala_inicial.strip().splitlines():
                if not linha.strip():
                    continue
                partes = linha.split(maxsplit=1)
                if len(partes) != 2:
                    raise ValueError("Informe a obra e o nome em cada linha.")
                codigos, nome = partes
                nome = " ".join(nome.split())
                if not con.execute("SELECT 1 FROM df_tst WHERE nome = ?", (nome,)).fetchone():
                    cadastrar(con, "tst", nome)
                for codigo in codigos.split("/"):
                    obra = cadastrar(con, "obra", codigo)
                    vincular(con, obra, nome, inicio, date.max, TODAS)
            if not escala_inicial.strip():
                raise ValueError("Cole a lista de obras e responsáveis.")
            return
        for obra, nome in deduzir(con):
            con.execute("INSERT INTO df_obra (cod) VALUES (?)", (obra,))
            if nome:
                con.execute("INSERT OR IGNORE INTO df_tst (nome) VALUES (?)", (nome,))
                con.execute("""INSERT INTO df_vinculo (obra, tst, ini, fim, mask)
                               SELECT ?, id, ?, ?, ? FROM df_tst WHERE nome = ?""",
                            (obra, str(date.min), str(date.max), TODAS, nome))


def escala(con) -> list[tuple]:
    """[(obra, nome, executor, começo, fim, listas)], na ordem das obras. Obra ativa sem ninguém também aparece."""
    if not existe(con):
        return [(o, n or SEM_TECNICO, n, date.min, date.max, TODAS) for o, n in deduzir(con)]
    linhas = [(o, n, n, date.fromisoformat(i), date.fromisoformat(f), m) for o, n, i, f, m in con.execute(
        "SELECT v.obra, t.nome, v.ini, v.fim, v.mask FROM df_vinculo v JOIN df_tst t ON t.id = v.tst")]
    linhas += [(o, SEM_TECNICO, "", date.min, date.max, TODAS) for (o,) in con.execute(
        "SELECT cod FROM df_obra WHERE ativo = 1 AND cod NOT IN (SELECT obra FROM df_vinculo)")
        if not any(conflito(o, x[0]) for x in linhas)]
    return sorted(linhas, key=lambda x: (_ordem(x[0]), x[3]))


def corresponde(obra: str, codigo: str | None, grupo: str | None) -> bool:
    """O número ("535") vale para todas as partes; com letra ("535CE") vale só para aquela parte."""
    parte = re.sub(r"[^A-Z0-9]", "", (codigo or "").upper())
    return obra == parte or (obra.isdigit() and (obra == grupo or re.fullmatch(obra + "[A-Z]*", parte) is not None))


def conflito(a: str, b: str) -> bool:
    return a == b or (a.isdigit() and _ordem(b)[0] == int(a)) or (b.isdigit() and _ordem(a)[0] == int(b))


def vincular(con, obra: str, nome: str, ini: date, fim: date, listas: int, anterior: int | None = None):
    """Põe um técnico numa obra. anterior: o vínculo que termina na véspera (troca de técnico ou de listas).
    Chamar dentro de uma transação: se der ValueError, nada pode ficar gravado."""
    if not listas or ini > fim:
        raise ValueError("Confira as datas e marque pelo menos uma lista.")
    tst = con.execute("SELECT id FROM df_tst WHERE nome = ? AND ativo = 1", (nome,)).fetchone()
    if not tst or not con.execute("SELECT 1 FROM df_obra WHERE cod = ? AND ativo = 1", (obra,)).fetchone():
        raise ValueError("Escolha um técnico e uma obra que estejam ativos.")
    if anterior is not None:
        v = con.execute("SELECT ini, fim FROM df_vinculo WHERE id = ?", (anterior,)).fetchone()
        if not v or not v[0] <= str(ini) <= v[1]:
            raise ValueError("O começo precisa estar dentro do período da linha escolhida.")
        if v[0] == str(ini):
            con.execute("DELETE FROM df_vinculo WHERE id = ?", (anterior,))
        else:
            con.execute("UPDATE df_vinculo SET fim = ? WHERE id = ?", (str(ini - timedelta(days=1)), anterior))
    for (outra,) in con.execute("SELECT obra FROM df_vinculo WHERE ini <= ? AND fim >= ?", (str(fim), str(ini))):
        if conflito(obra, outra):
            raise ValueError(f"A obra {outra} já tem responsável nessas datas. Escolha a linha dela na tabela e use "
                             "Trocar a partir do começo.")
    con.execute("INSERT INTO df_vinculo (obra, tst, ini, fim, mask) VALUES (?, ?, ?, ?, ?)",
                (obra, tst[0], str(ini), str(fim), listas))


def encerrar(con, vinculo: int, fim: date):
    if not con.execute("UPDATE df_vinculo SET fim = ? WHERE id = ? AND ini <= ? AND fim >= ?",
                       (str(fim), vinculo, str(fim), str(fim))).rowcount:
        raise ValueError("O fim precisa estar dentro do período da linha escolhida.")


def cadastrar(con, tabela: str, valor: str) -> str:
    """tabela: "tst" ou "obra". Devolve o valor arrumado."""
    valor = " ".join(valor.split())
    if tabela == "obra":
        valor = valor.upper()
        if not re.fullmatch("[0-9]{1,6}[A-Z]{0,4}", valor):
            raise ValueError("Escreva o código como na OnSafety, por exemplo 812 ou 812CA.")
    elif not re.search(r"[^\W\d_]", valor):
        raise ValueError("Escreva o nome do técnico como aparece na OnSafety.")
    try:
        con.execute(f"INSERT INTO df_{tabela} ({'cod' if tabela == 'obra' else 'nome'}) VALUES (?)", (valor,))
    except sqlite3.IntegrityError as e:
        raise ValueError(f"{valor} já está cadastrado.") from e
    return valor


def corrigir_nome(con, antigo: str, novo: str) -> str:
    novo = " ".join(novo.split())
    if not re.search(r"[^\W\d_]", novo):
        raise ValueError("Escreva o nome do técnico como aparece na OnSafety.")
    try:
        con.execute("UPDATE df_tst SET nome = ? WHERE nome = ?", (novo, antigo))
    except sqlite3.IntegrityError as e:
        raise ValueError(f"{novo} já está cadastrado.") from e
    return novo


def ligar_desligar(con, tabela: str, valor: str, hoje: date | None = None):
    onde = "obra = ?" if tabela == "obra" else "tst = (SELECT id FROM df_tst WHERE nome = ?)"
    if con.execute(f"SELECT 1 FROM df_vinculo WHERE {onde} AND fim >= ?",
                   (valor, str(hoje or date.today()))).fetchone():
        raise ValueError(f"{valor} ainda está em uso. Encerre ou troque a linha na tabela primeiro.")
    con.execute(f"UPDATE df_{tabela} SET ativo = 1 - ativo WHERE {'cod' if tabela == 'obra' else 'nome'} = ?", (valor,))


def ler_data(texto: str) -> date:
    try:
        return datetime.strptime(texto.strip(), "%d/%m/%Y").date()
    except ValueError as e:
        raise ValueError("Escreva a data assim: 21/12/2026.") from e


def data_br(iso: str) -> str:
    return "" if iso in (str(date.min), str(date.max)) else f"{date.fromisoformat(iso):%d/%m/%Y}"
