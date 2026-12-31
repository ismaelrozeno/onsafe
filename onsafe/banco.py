"""
Banco de dados do Performance SST.

Hoje ele é um arquivo SQLite no próprio PC (%LOCALAPPDATA%\\OnSafe\\onsafe.db), como no Gestão DP:
não precisa de conta, de internet nem de senha. As tabelas têm o mesmo desenho do arquivo
banco/supabase.sql. Se a equipe decidir usar o Supabase, aplicamos aquele arquivo lá
(só com aprovação do Ismael) e mandamos os mesmos dados.

Caminho dos dados:
  OnSafety -> coletor baixa o relatório -> salvar_visita() grava em `visitas` e `visita_setores`
  -> recalcular() cruza as visitas com o catálogo de `demandas` e grava a situação em `resultados`
  -> as telas leem as visões `v_calendario` e `v_ranking_mensal`, ou o JSON de exportar_painel().

Situações possíveis de uma demanda numa obra:
  no_prazo (nota 100), atraso (50), pendente (0: o prazo passou e não foi feita),
  a_fazer (o prazo ainda não chegou), sem_marcacao (demanda fora da OnSafety que ninguém marcou),
  nao_se_aplica (marcado à mão, ex.: obra sem escavação). As três últimas não entram na nota.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from onsafe.rotina import ANUAIS, ROTINA_MENSAL, ROTINA_SEMANAL, normalizar, prazo_mensal, segunda_da_semana

CAMINHO_PADRAO = Path(os.environ.get("LOCALAPPDATA", ".")) / "OnSafe" / "onsafe.db"

NOTAS = {"no_prazo": 100, "atraso": 50, "pendente": 0}

# Obras da Regional DF acompanhadas no protótipo (Ranking_SSMA_DF). Mudou a carteira? É só editar aqui
# ou trocar a coluna `ativa` na tabela obras.
OBRAS_DF = {"171", "296", "369", "390", "516", "535", "597", "745", "765"}

SCHEMA = """
PRAGMA foreign_keys = ON;

-- Obras como aparecem na OnSafety ("DF - OBRA 171C"). Cada obra do protótipo (171) tem várias partes
-- na OnSafety (171C, 171CC, 171CD...): codigo = a parte ("171C"), grupo = a obra ("171").
CREATE TABLE IF NOT EXISTS obras (
    id          INTEGER PRIMARY KEY,
    nome        TEXT NOT NULL UNIQUE,
    codigo      TEXT,
    grupo       TEXT,
    onsafety_id TEXT,
    ativa       INTEGER NOT NULL DEFAULT 1
);

-- Técnicos de segurança (quem aparece em "Executado por" no relatório da OnSafety)
CREATE TABLE IF NOT EXISTS tecnicos (
    id    INTEGER PRIMARY KEY,
    nome  TEXT NOT NULL UNIQUE,
    email TEXT
);

-- Quem responde por cada obra (para o ranking). Se ninguém cadastrar, o programa deduz
-- pelo técnico que mais visitou a obra nos últimos 60 dias.
CREATE TABLE IF NOT EXISTS obra_tecnico (
    obra_id    INTEGER NOT NULL REFERENCES obras(id),
    tecnico_id INTEGER NOT NULL REFERENCES tecnicos(id),
    desde      TEXT NOT NULL,
    ate        TEXT,
    PRIMARY KEY (obra_id, desde)
);

-- Uma linha por visita do Histórico da OnSafety. id = o código da visita na OnSafety (não muda).
CREATE TABLE IF NOT EXISTS visitas (
    id          TEXT PRIMARY KEY,
    obra_id     INTEGER NOT NULL REFERENCES obras(id),
    tecnico_id  INTEGER REFERENCES tecnicos(id),
    inicio      TEXT NOT NULL,
    fim         TEXT,
    arquivo     TEXT,
    coletada_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_visitas_obra_inicio ON visitas(obra_id, inicio);

-- Listas (setores) respondidas em cada visita, com a contagem das respostas
CREATE TABLE IF NOT EXISTS visita_setores (
    visita_id     TEXT NOT NULL REFERENCES visitas(id) ON DELETE CASCADE,
    setor         TEXT NOT NULL,
    conforme      INTEGER NOT NULL DEFAULT 0,
    nao_conforme  INTEGER NOT NULL DEFAULT 0,
    insuficiente  INTEGER NOT NULL DEFAULT 0,
    nao_aplicavel INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (visita_id, setor)
);

-- Catálogo das demandas (vem do Calendário SSMA 2027). prazo: "0".."4" = dia da semana (segunda = 0);
-- "02".."25", "F", "I" ou "5DU" para as mensais; vazio para as anuais.
CREATE TABLE IF NOT EXISTS demandas (
    id         TEXT PRIMARY KEY,
    nome       TEXT NOT NULL,
    frequencia TEXT NOT NULL CHECK (frequencia IN ('semanal', 'mensal', 'anual')),
    prazo      TEXT,
    origem     TEXT NOT NULL CHECK (origem IN ('onsafety', 'manual')),
    confirmar  INTEGER NOT NULL DEFAULT 0,
    ordem      INTEGER NOT NULL DEFAULT 0,
    ativa      INTEGER NOT NULL DEFAULT 1
);

-- De-para: quais listas da OnSafety comprovam cada demanda
CREATE TABLE IF NOT EXISTS demanda_setores (
    demanda_id TEXT NOT NULL REFERENCES demandas(id) ON DELETE CASCADE,
    setor      TEXT NOT NULL,
    PRIMARY KEY (demanda_id, setor)
);

CREATE TABLE IF NOT EXISTS feriados (
    data        TEXT PRIMARY KEY,
    nome        TEXT NOT NULL,
    abrangencia TEXT NOT NULL DEFAULT 'nacional'
);

-- Marcação feita por uma pessoa: demandas fora da OnSafety (5S, NetResíduos, CIPA...),
-- ou "não se aplica" (ex.: obra sem fase de escavação). Vale mais que a OnSafety.
CREATE TABLE IF NOT EXISTS marcacoes_manuais (
    id            INTEGER PRIMARY KEY,
    obra_id       INTEGER NOT NULL REFERENCES obras(id),
    demanda_id    TEXT NOT NULL REFERENCES demandas(id),
    prazo         TEXT NOT NULL,
    feita_em      TEXT,
    nao_se_aplica INTEGER NOT NULL DEFAULT 0,
    marcado_por   TEXT,
    observacao    TEXT,
    criado_em     TEXT NOT NULL,
    UNIQUE (obra_id, demanda_id, prazo)
);

-- Vencimento dos documentos anuais por obra (PGR, PCMSO, laudos...)
CREATE TABLE IF NOT EXISTS vencimentos (
    obra_id    INTEGER NOT NULL REFERENCES obras(id),
    demanda_id TEXT NOT NULL REFERENCES demandas(id),
    vence_em   TEXT NOT NULL,
    observacao TEXT,
    PRIMARY KEY (obra_id, demanda_id)
);

-- Resultado calculado: a situação de cada demanda, em cada obra, em cada prazo.
-- Pode ser apagado e recalculado a qualquer hora a partir das tabelas acima.
CREATE TABLE IF NOT EXISTS resultados (
    obra_id        INTEGER NOT NULL REFERENCES obras(id),
    demanda_id     TEXT NOT NULL REFERENCES demandas(id),
    prazo          TEXT NOT NULL,
    janela_inicio  TEXT NOT NULL,
    janela_fim     TEXT NOT NULL,
    situacao       TEXT NOT NULL CHECK (situacao IN
                       ('no_prazo', 'atraso', 'pendente', 'a_fazer', 'sem_marcacao', 'nao_se_aplica')),
    nota           INTEGER,
    feita_em       TEXT,
    visita_id      TEXT REFERENCES visitas(id),
    executor_id    INTEGER REFERENCES tecnicos(id),
    responsavel_id INTEGER REFERENCES tecnicos(id),
    fonte          TEXT,
    calculado_em   TEXT NOT NULL,
    PRIMARY KEY (obra_id, demanda_id, prazo)
);

-- Registro de cada coleta (para a tela mostrar "atualizado em ...")
CREATE TABLE IF NOT EXISTS coletas (
    id            INTEGER PRIMARY KEY,
    inicio        TEXT NOT NULL,
    fim           TEXT,
    visitas_novas INTEGER,
    erro          TEXT
);

-- Visão pronta para o calendário: uma linha por demanda x obra x prazo
CREATE VIEW IF NOT EXISTS v_calendario AS
SELECT o.codigo, o.grupo, o.nome AS obra, d.frequencia, d.ordem, d.id AS demanda_id, d.nome AS demanda,
       r.prazo, r.situacao, r.nota, r.feita_em, r.visita_id, r.fonte,
       te.nome AS executor, tr.nome AS responsavel
FROM resultados r
JOIN obras o ON o.id = r.obra_id
JOIN demandas d ON d.id = r.demanda_id
LEFT JOIN tecnicos te ON te.id = r.executor_id
LEFT JOIN tecnicos tr ON tr.id = r.responsavel_id;

-- Ranking por mês: média das notas das demandas das obras de cada técnico
CREATE VIEW IF NOT EXISTS v_ranking_mensal AS
SELECT substr(r.prazo, 1, 7) AS mes, t.nome AS tecnico,
       COUNT(r.nota) AS demandas_avaliadas,
       ROUND(AVG(r.nota), 1) AS nota,
       CASE WHEN AVG(r.nota) >= 85 THEN 'verde' WHEN AVG(r.nota) >= 70 THEN 'amarelo'
            WHEN AVG(r.nota) >= 50 THEN 'laranja' ELSE 'vermelho' END AS faixa
FROM resultados r JOIN tecnicos t ON t.id = r.responsavel_id
WHERE r.nota IS NOT NULL
GROUP BY mes, t.id;
"""

# Feriados que mudam prazos: nacionais de 2026 e 2027 + os do DF. Pontos facultativos (Carnaval,
# Corpus Christi) ficam fora, como diz a planilha. Conferir e completar com o Ismael.
FERIADOS = [
    ("2026-01-01", "Confraternização Universal", "nacional"), ("2026-04-03", "Sexta-feira Santa", "nacional"),
    ("2026-04-21", "Tiradentes / Aniversário de Brasília", "nacional"), ("2026-05-01", "Dia do Trabalho", "nacional"),
    ("2026-09-07", "Independência", "nacional"), ("2026-10-12", "Nossa Senhora Aparecida", "nacional"),
    ("2026-11-02", "Finados", "nacional"), ("2026-11-15", "Proclamação da República", "nacional"),
    ("2026-11-20", "Consciência Negra", "nacional"), ("2026-11-30", "Dia do Evangélico", "DF"),
    ("2026-12-25", "Natal", "nacional"),
    ("2027-01-01", "Confraternização Universal", "nacional"), ("2027-03-26", "Sexta-feira Santa", "nacional"),
    ("2027-04-21", "Tiradentes / Aniversário de Brasília", "nacional"), ("2027-05-01", "Dia do Trabalho", "nacional"),
    ("2027-09-07", "Independência", "nacional"), ("2027-10-12", "Nossa Senhora Aparecida", "nacional"),
    ("2027-11-02", "Finados", "nacional"), ("2027-11-15", "Proclamação da República", "nacional"),
    ("2027-11-20", "Consciência Negra", "nacional"), ("2027-11-30", "Dia do Evangélico", "DF"),
    ("2027-12-25", "Natal", "nacional"),
]


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _slug(texto: str) -> str:
    """Transforma o nome da demanda num código fixo, ex.: "Risco crítico: Escavação" -> "risco-critico-escavacao"."""
    return re.sub(r"[^a-z0-9]+", "-", normalizar(texto).lower()).strip("-")


def faixa(nota: float | None) -> str | None:
    """Mesmas faixas de cor do protótipo: verde 85+, amarelo 70-84, laranja 50-69, vermelho abaixo de 50."""
    if nota is None:
        return None
    return "verde" if nota >= 85 else "amarelo" if nota >= 70 else "laranja" if nota >= 50 else "vermelho"


# ---------------------------------------------------------------- abrir o banco

def conectar(caminho: Path | str | None = None) -> sqlite3.Connection:
    """Abre (ou cria) o banco, garante as tabelas e atualiza o catálogo de demandas."""
    caminho = Path(caminho or CAMINHO_PADRAO)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.row_factory = sqlite3.Row  # deixa ler as colunas pelo nome: linha["obra"]
    _migrar(con)
    con.executescript(SCHEMA)
    _semear(con)
    return con


def _codigos(nome: str) -> tuple[str | None, str | None]:
    """"DF - OBRA 171CC" -> ("171CC", "171"): a parte da obra na OnSafety e o número da obra."""
    m = re.search(r"OBRA\s+((\d+)\w*)", nome, re.I)
    return (m.group(1).upper(), m.group(2)) if m else (None, None)


def _migrar(con: sqlite3.Connection):
    """Atualiza um banco criado pela versão anterior, sem perder nada. A versão antiga guardava
    só o número ("171") em codigo, e as 6 partes da obra 171 ficavam com o mesmo código."""
    colunas = [r[1] for r in con.execute("PRAGMA table_info(obras)")]
    if colunas and "grupo" not in colunas:
        with con:
            con.execute("ALTER TABLE obras ADD COLUMN grupo TEXT")
            for oid, nome in con.execute("SELECT id, nome FROM obras").fetchall():
                codigo, grupo = _codigos(nome)
                con.execute("UPDATE obras SET codigo = ?, grupo = ? WHERE id = ?", (codigo, grupo, oid))
            con.execute("DROP VIEW IF EXISTS v_calendario")  # a visão é recriada com a coluna grupo


def _semear(con: sqlite3.Connection):
    """Grava o catálogo do Calendário 2027 e os feriados. Pode rodar sempre: atualiza sem duplicar."""
    itens = []  # (id, nome, frequencia, prazo, setores, confirmar)
    for d in ROTINA_SEMANAL:
        itens.append(("sem-" + _slug(d.nome), d.nome, "semanal", str(d.dia_semana), d.setores, d.confirmar))
    for d in ROTINA_MENSAL:
        itens.append(("mes-" + _slug(d.nome), d.nome, "mensal", d.prazo, d.setores, d.confirmar))
    for nome in ANUAIS:
        itens.append(("anual-" + _slug(nome), nome, "anual", None, (), False))

    with con:  # tudo ou nada: se der erro no meio, nada fica pela metade
        for ordem, (did, nome, freq, prazo, setores, confirmar) in enumerate(itens):
            con.execute(
                """INSERT INTO demandas (id, nome, frequencia, prazo, origem, confirmar, ordem)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET nome = excluded.nome, prazo = excluded.prazo,
                       origem = excluded.origem, confirmar = excluded.confirmar, ordem = excluded.ordem""",
                (did, nome, freq, prazo, "onsafety" if setores else "manual", int(confirmar), ordem))
            con.execute("DELETE FROM demanda_setores WHERE demanda_id = ?", (did,))
            con.executemany("INSERT INTO demanda_setores (demanda_id, setor) VALUES (?, ?)",
                            [(did, s) for s in setores])
        con.executemany("INSERT OR IGNORE INTO feriados (data, nome, abrangencia) VALUES (?, ?, ?)", FERIADOS)


# ---------------------------------------------------------------- gravar o que veio da OnSafety

def obter_obra(con: sqlite3.Connection, nome: str, onsafety_id: str | None = None) -> int:
    """Devolve o id da obra, criando se for nova. codigo = "171C" (a parte), grupo = "171" (a obra)."""
    nome = " ".join(nome.split())
    codigo, grupo = _codigos(nome)
    # só as partes das 9 obras do protótipo entram no calendário; as outras ficam guardadas, mas desligadas
    con.execute("INSERT OR IGNORE INTO obras (nome, codigo, grupo, ativa) VALUES (?, ?, ?, ?)",
                (nome, codigo, grupo, int(grupo in OBRAS_DF)))
    if onsafety_id:
        con.execute("UPDATE obras SET onsafety_id = ? WHERE nome = ?", (onsafety_id, nome))
    return con.execute("SELECT id FROM obras WHERE nome = ?", (nome,)).fetchone()[0]


def registrar_obras(con: sqlite3.Connection, obras: list[tuple[str, str]]):
    """Grava a lista de obras do coletor ([(valor interno, texto)]), para obra sem visita também
    aparecer no calendário (com tudo pendente). O texto vem como "DF - OBRA 171C (DIRECIONAL...)"."""
    with con:
        for valor, texto in obras:
            obter_obra(con, texto.split(" (")[0], valor)


def obter_tecnico(con: sqlite3.Connection, nome: str, email: str | None = None) -> int | None:
    nome = " ".join((nome or "").split())
    if not nome:
        return None
    con.execute("INSERT OR IGNORE INTO tecnicos (nome, email) VALUES (?, ?)", (nome, email))
    if email:
        con.execute("UPDATE tecnicos SET email = ? WHERE nome = ? AND email IS NULL", (email, nome))
    return con.execute("SELECT id FROM tecnicos WHERE nome = ?", (nome,)).fetchone()[0]


def salvar_visita(con: sqlite3.Connection, visita_id: str, obra: str, tecnico: str, inicio: datetime,
                  fim: datetime | None, setores: dict[str, dict[str, int]], arquivo: str | None = None,
                  email: str | None = None, obra_onsafety_id: str | None = None) -> bool:
    """Grava uma visita e as listas respondidas nela. Devolve True se a visita era nova.
    Se a visita já existia, as listas são trocadas pelas novas (o relatório pode ter mudado)."""
    with con:
        nova = con.execute("SELECT 1 FROM visitas WHERE id = ?", (visita_id,)).fetchone() is None
        obra_id = obter_obra(con, obra, obra_onsafety_id)
        tec_id = obter_tecnico(con, tecnico, email)
        con.execute(
            """INSERT INTO visitas (id, obra_id, tecnico_id, inicio, fim, arquivo, coletada_em)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET obra_id = excluded.obra_id, tecnico_id = excluded.tecnico_id,
                   inicio = excluded.inicio, fim = excluded.fim, arquivo = excluded.arquivo,
                   coletada_em = excluded.coletada_em""",
            (visita_id, obra_id, tec_id, inicio.isoformat(timespec="seconds"),
             fim.isoformat(timespec="seconds") if fim else None, arquivo, _agora()))
        con.execute("DELETE FROM visita_setores WHERE visita_id = ?", (visita_id,))
        con.executemany(
            """INSERT INTO visita_setores (visita_id, setor, conforme, nao_conforme, insuficiente, nao_aplicavel)
               VALUES (?, ?, ?, ?, ?, ?)""",
            [(visita_id, s, r.get("Conforme", 0), r.get("Não conforme", 0), r.get("Insuficiente", 0),
              r.get("Não aplicável", 0)) for s, r in setores.items()])
    return nova


def marcar_manual(con: sqlite3.Connection, obra: str, demanda_id: str, prazo: date, feita_em: date | None = None,
                  nao_se_aplica: bool = False, marcado_por: str | None = None, observacao: str | None = None):
    """Marca à mão uma demanda (feita em tal dia, ou "não se aplica"). Depois é só chamar recalcular()."""
    with con:
        obra_id = obter_obra(con, obra)
        con.execute(
            """INSERT INTO marcacoes_manuais
                   (obra_id, demanda_id, prazo, feita_em, nao_se_aplica, marcado_por, observacao, criado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(obra_id, demanda_id, prazo) DO UPDATE SET feita_em = excluded.feita_em,
                   nao_se_aplica = excluded.nao_se_aplica, marcado_por = excluded.marcado_por,
                   observacao = excluded.observacao, criado_em = excluded.criado_em""",
            (obra_id, demanda_id, prazo.isoformat(), feita_em.isoformat() if feita_em else None,
             int(nao_se_aplica), marcado_por, observacao, _agora()))


# ---------------------------------------------------------------- calcular as demandas

def _feriados(con) -> set[date]:
    return {date.fromisoformat(r[0]) for r in con.execute("SELECT data FROM feriados")}


def _prazo_semanal(segunda: date, dia: int, feriados: set[date]) -> date:
    """Dia da rotina na semana. Se cair em feriado, passa para o próximo dia útil da mesma semana
    (regra PROVISÓRIA, confirmar com o Ismael)."""
    d = segunda + timedelta(days=dia)
    while d in feriados and d.weekday() < 4:
        d += timedelta(days=1)
    return d


def _responsavel(con, obra_id: int, dia: date) -> int | None:
    """Técnico que responde pela obra no dia: o cadastrado em obra_tecnico; se não houver,
    quem mais visitou a obra 60 dias antes ou depois do dia (olhar para frente também cobre
    a primeira semana coletada, que ainda não tem histórico para trás)."""
    r = con.execute("""SELECT tecnico_id FROM obra_tecnico WHERE obra_id = ? AND desde <= ?
                       AND (ate IS NULL OR ate >= ?) ORDER BY desde DESC LIMIT 1""",
                    (obra_id, dia.isoformat(), dia.isoformat())).fetchone()
    if r:
        return r[0]
    linhas = con.execute("""SELECT tecnico_id FROM visitas WHERE obra_id = ? AND tecnico_id IS NOT NULL
                            AND date(inicio) BETWEEN ? AND ?""",
                         (obra_id, (dia - timedelta(days=60)).isoformat(),
                          (dia + timedelta(days=60)).isoformat())).fetchall()
    contagem = Counter(x[0] for x in linhas)
    return contagem.most_common(1)[0][0] if contagem else None


def _feitos(con, obra_id: int, ini: date, fim: date) -> list[tuple[date, str, str, int | None]]:
    """(data, setor normalizado, visita, técnico) das listas realmente respondidas na obra no período.
    "Realmente" = ao menos uma resposta diferente de "Não aplicável"."""
    linhas = con.execute(
        """SELECT date(v.inicio) AS dia, s.setor, v.id, v.tecnico_id FROM visitas v
           JOIN visita_setores s ON s.visita_id = v.id
           WHERE v.obra_id = ? AND date(v.inicio) BETWEEN ? AND ?
             AND s.conforme + s.nao_conforme + s.insuficiente > 0
           ORDER BY v.inicio""", (obra_id, ini.isoformat(), fim.isoformat())).fetchall()
    return [(date.fromisoformat(r[0]), normalizar(r[1]), r[2], r[3]) for r in linhas]


def _avaliar(prazo: date, fim_janela: date, quando: date | None, hoje: date) -> tuple[str, int | None]:
    """Regra da nota (PROVISÓRIA): feita até o prazo = no prazo; depois do prazo, dentro da mesma
    semana (ou mês) = atraso; não feita = pendente se o prazo já passou, "a fazer" se ainda não."""
    if quando and quando <= fim_janela:
        sit = "no_prazo" if quando <= prazo else "atraso"
    else:
        sit = "a_fazer" if hoje <= prazo else "pendente"
    return sit, NOTAS.get(sit)


def recalcular(con: sqlite3.Connection, inicio: date, fim: date, hoje: date | None = None) -> int:
    """Calcula a situação de todas as demandas semanais e mensais, de todas as obras ativas,
    entre `inicio` e `fim`. Pode rodar quantas vezes quiser: regrava o mesmo resultado.
    Semanas e meses que ainda não começaram ficam de fora. Devolve quantas linhas gravou."""
    hoje = hoje or date.today()
    feriados = _feriados(con)
    demandas = con.execute("SELECT * FROM demandas WHERE ativa = 1 AND frequencia != 'anual'").fetchall()
    setores = {}
    for r in con.execute("SELECT demanda_id, setor FROM demanda_setores"):
        setores.setdefault(r[0], set()).add(normalizar(r[1]))

    # todas as janelas (semana ou mês) com o prazo de cada demanda
    janelas = []  # (demanda, prazo, inicio da janela, fim da janela)
    seg = segunda_da_semana(inicio)
    while seg <= fim:
        if seg <= hoje:
            for d in (x for x in demandas if x["frequencia"] == "semanal"):
                janelas.append((d, _prazo_semanal(seg, int(d["prazo"]), feriados), seg, seg + timedelta(days=6)))
        seg += timedelta(days=7)
    mes = date(inicio.year, inicio.month, 1)
    while mes <= fim:
        prox = date(mes.year + mes.month // 12, mes.month % 12 + 1, 1)
        if mes <= hoje:
            for d in (x for x in demandas if x["frequencia"] == "mensal"):
                janelas.append((d, prazo_mensal(d["prazo"], mes.year, mes.month, feriados), mes,
                                prox - timedelta(days=1)))
        mes = prox

    obras = con.execute("SELECT id FROM obras WHERE ativa = 1").fetchall()
    linhas = []
    for (obra_id,) in obras:
        feitos = _feitos(con, obra_id, inicio - timedelta(days=31), fim + timedelta(days=31))
        manuais = {(r["demanda_id"], r["prazo"]): r for r in con.execute(
            "SELECT * FROM marcacoes_manuais WHERE obra_id = ?", (obra_id,))}
        for d, prazo, j_ini, j_fim in janelas:
            resp = _responsavel(con, obra_id, min(prazo, hoje))
            manual = manuais.get((d["id"], prazo.isoformat()))
            visita = executor = quando = None
            fonte = "onsafety"
            if manual and manual["nao_se_aplica"]:
                sit, nota, fonte = "nao_se_aplica", None, "manual"
            elif manual and manual["feita_em"]:
                quando, fonte = date.fromisoformat(manual["feita_em"]), "manual"
                sit, nota = _avaliar(prazo, j_fim, quando, hoje)
            elif d["id"] in setores:
                # primeira visita da janela que respondeu uma das listas ligadas à demanda
                achou = next((f for f in feitos if j_ini <= f[0] <= j_fim and f[1] in setores[d["id"]]), None)
                if achou:
                    quando, _, visita, executor = achou
                sit, nota = _avaliar(prazo, j_fim, quando, hoje)
            else:  # demanda fora da OnSafety e ninguém marcou ainda
                sit, nota, fonte = "sem_marcacao", None, None
            linhas.append((obra_id, d["id"], prazo.isoformat(), j_ini.isoformat(), j_fim.isoformat(), sit, nota,
                           quando.isoformat() if quando else None, visita, executor, resp, fonte, _agora()))
    with con:
        con.executemany(
            """INSERT OR REPLACE INTO resultados (obra_id, demanda_id, prazo, janela_inicio, janela_fim, situacao,
                   nota, feita_em, visita_id, executor_id, responsavel_id, fonte, calculado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", linhas)
    return len(linhas)


# ---------------------------------------------------------------- ler para as telas

def ranking(con: sqlite3.Connection, inicio: date, fim: date) -> list[dict]:
    """Ranking dos técnicos no período: média das notas das demandas das obras de cada um."""
    linhas = con.execute(
        """SELECT t.nome AS tecnico, COUNT(r.nota) AS avaliadas, AVG(r.nota) AS media,
                  SUM(r.situacao = 'no_prazo') AS no_prazo, SUM(r.situacao = 'atraso') AS atraso,
                  SUM(r.situacao = 'pendente') AS pendente, GROUP_CONCAT(DISTINCT o.codigo) AS obras
           FROM resultados r JOIN tecnicos t ON t.id = r.responsavel_id JOIN obras o ON o.id = r.obra_id
           WHERE r.nota IS NOT NULL AND r.prazo BETWEEN ? AND ?
           GROUP BY t.id ORDER BY media DESC, t.nome""", (inicio.isoformat(), fim.isoformat())).fetchall()
    return [{"posicao": i + 1, "tecnico": r["tecnico"], "obras": sorted((r["obras"] or "").split(",")),
             "nota": round(r["media"], 1), "faixa": faixa(r["media"]), "avaliadas": r["avaliadas"],
             "no_prazo": r["no_prazo"], "atraso": r["atraso"], "pendente": r["pendente"]}
            for i, r in enumerate(linhas)]


def exportar_painel(con: sqlite3.Connection, semana: date, hoje: date | None = None) -> dict:
    """Junta tudo o que as telas precisam numa estrutura só (o formato está em Shared\\OnSafe\\dados\\formato.md):
    calendário da semana e do mês por demanda (linha) x obra (coluna), e o ranking."""
    hoje = hoje or date.today()
    seg = segunda_da_semana(semana)
    dom = seg + timedelta(days=6)
    mes_ini = date(seg.year, seg.month, 1)
    mes_fim = date(seg.year + seg.month // 12, seg.month % 12 + 1, 1) - timedelta(days=1)
    obras = [dict(r) for r in con.execute(
        "SELECT codigo, grupo, nome FROM obras WHERE ativa = 1 ORDER BY CAST(grupo AS INTEGER), codigo")]

    def tabela(frequencia: str, ini: date, fim: date) -> list[dict]:
        linhas: dict[str, dict] = {}
        for r in con.execute(
                """SELECT c.*, d.prazo AS codigo_prazo, d.confirmar FROM v_calendario c
                   JOIN demandas d ON d.id = c.demanda_id
                   WHERE c.frequencia = ? AND c.prazo BETWEEN ? AND ? ORDER BY c.ordem, c.prazo""",
                (frequencia, ini.isoformat(), fim.isoformat())):
            ln = linhas.setdefault(r["demanda_id"], {
                "demanda_id": r["demanda_id"], "demanda": r["demanda"], "prazo": r["prazo"],
                "ligacao_a_confirmar": bool(r["confirmar"]), "obras": {}})
            ln["obras"][r["codigo"] or r["obra"]] = {
                "situacao": r["situacao"], "nota": r["nota"], "feita_em": r["feita_em"],
                "visita_id": r["visita_id"], "executor": r["executor"], "responsavel": r["responsavel"],
                "fonte": r["fonte"]}
        return list(linhas.values())

    ultima = con.execute("SELECT MAX(coletada_em) FROM visitas").fetchone()[0]
    return {
        "gerado_em": _agora(), "ultima_coleta": ultima, "hoje": hoje.isoformat(),
        "semana": {"inicio": seg.isoformat(), "fim": dom.isoformat()},
        "mes": {"inicio": mes_ini.isoformat(), "fim": mes_fim.isoformat()},
        "obras": obras,
        "semanais": tabela("semanal", seg, dom),
        "mensais": tabela("mensal", mes_ini, mes_fim),
        "ranking_semana": ranking(con, seg, dom),
        "ranking_mes": ranking(con, mes_ini, min(mes_fim, hoje)),
    }


def visitas_da_demanda(con: sqlite3.Connection, obra_codigo: str, demanda_id: str, prazo: date) -> dict | None:
    """Tela de detalhe: qual visita cumpriu a demanda, com data, técnico e as listas da visita."""
    r = con.execute("""SELECT * FROM v_calendario WHERE codigo = ? AND demanda_id = ? AND prazo = ?""",
                    (obra_codigo, demanda_id, prazo.isoformat())).fetchone()
    if not r:
        return None
    det = dict(r)
    if r["visita_id"]:
        v = con.execute("SELECT inicio, fim FROM visitas WHERE id = ?", (r["visita_id"],)).fetchone()
        det["visita"] = {"inicio": v["inicio"], "fim": v["fim"], "listas": [dict(x) for x in con.execute(
            "SELECT setor, conforme, nao_conforme, insuficiente, nao_aplicavel FROM visita_setores "
            "WHERE visita_id = ?", (r["visita_id"],))]}
    return det
