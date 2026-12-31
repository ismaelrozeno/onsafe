"""
Sincronia: TODOS os dados do banco do computador vão para a nuvem do Performance SST, e o que outro
computador mudou vem para cá. Pedido do Ismael (24/12/2026): "todo e qualquer dado, sempre salvar
no banco de dados do supabase".

A nuvem guarda uma cópia de cada linha na tabela onsafe.registros (banco/supabase_02_conta.sql):
  tabela  = "obras", "visitas", "marcacoes", ...
  chave   = o que identifica a linha em QUALQUER computador (nome da obra, código da visita...).
            Os números (id) das obras e técnicos são diferentes em cada computador, por isso
            tudo vai pelo NOME.
  dados   = a linha inteira em JSON (vazio = a linha foi apagada)
  versao  = número que só cresce: cada computador baixa só o que é mais novo do que já viu.

Como cada computador sabe o que mudou? A tabela nuvem_espelho (só aqui no computador) guarda um
"resumo" (hash) de cada linha como estava na última sincronia. Numa sincronia:
  1. baixa da nuvem o que mudou desde a última vez;
     - se a linha também mudou AQUI desde a última sincronia, vale a daqui (vai subir no passo 2);
     - senão, grava a da nuvem aqui (ou apaga, se lá foi apagada);
  2. compara cada linha daqui com o espelho: o que é novo, mudou ou sumiu sobe para a nuvem;
  3. guarda o espelho novo e a hora (a tela mostra "salvo na nuvem às 14:32").
Sem internet, nada se perde: o espelho só muda quando a nuvem confirma.

Quem chama: o programa (app.py) depois de cada mudança e a cada 5 minutos; a coleta, no fim.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from onsafe import banco

# Quantas versões olhar para trás a cada vez: se duas pessoas gravaram ao mesmo tempo, a versão
# menor pode aparecer na nuvem um pouquinho depois da maior. Baixar de novo não estraga nada.
MARGEM = 100

_trava = threading.Lock()  # uma sincronia por vez (o app e a coleta podem chamar juntos)

ESTADO_SQL = """
CREATE TABLE IF NOT EXISTS nuvem_espelho (
    tabela TEXT NOT NULL,
    chave  TEXT NOT NULL,
    hash   TEXT NOT NULL,
    PRIMARY KEY (tabela, chave)
);
CREATE TABLE IF NOT EXISTS nuvem_estado (
    nome  TEXT PRIMARY KEY,
    valor TEXT
);
"""


def preparar(con: sqlite3.Connection):
    """Cria as tabelas da sincronia no banco do computador (se ainda não existem).
    Uma por uma com execute (e não executescript), porque o executescript grava (commit) o que estiver
    pela metade, e isto também roda no meio da gravação do espelho."""
    for comando in ESTADO_SQL.split(";"):
        if comando.strip():
            con.execute(comando)


def ler_estado(con: sqlite3.Connection, nome: str, padrao: str | None = None) -> str | None:
    preparar(con)
    r = con.execute("SELECT valor FROM nuvem_estado WHERE nome = ?", (nome,)).fetchone()
    return r[0] if r and r[0] is not None else padrao


def gravar_estado(con: sqlite3.Connection, nome: str, valor: str | None):
    preparar(con)  # banco que ainda não sincronizou não tem a tabela
    con.execute("INSERT OR REPLACE INTO nuvem_estado (nome, valor) VALUES (?, ?)", (nome, valor))


# ── como cada tabela vira "registro" (e volta) ──

def _linhas(con: sqlite3.Connection, sql: str) -> list[dict]:
    cur = con.execute(sql)
    nomes = [c[0] for c in cur.description]
    return [dict(zip(nomes, r, strict=True)) for r in cur.fetchall()]


def _id_obra(con, nome: str) -> int:
    return banco.obter_obra(con, nome)  # cria a obra se ainda não existir aqui


def _id_tecnico(con, nome: str | None) -> int | None:
    return banco.obter_tecnico(con, nome) if nome else None


def _ler_obras(con):
    return {o["nome"]: o for o in _linhas(con, "SELECT nome, codigo, grupo, onsafety_id, ativa FROM obras")}


def _gravar_obra(con, d):
    _id_obra(con, d["nome"])
    con.execute("UPDATE obras SET codigo = ?, grupo = ?, onsafety_id = ?, ativa = ? WHERE nome = ?",
                (d.get("codigo"), d.get("grupo"), d.get("onsafety_id"), int(d.get("ativa", 1)), d["nome"]))


def _ler_tecnicos(con):
    return {t["nome"]: t for t in _linhas(con, "SELECT nome, email FROM tecnicos")}


def _gravar_tecnico(con, d):
    con.execute("""INSERT INTO tecnicos (nome, email) VALUES (?, ?)
                   ON CONFLICT(nome) DO UPDATE SET email = excluded.email""", (d["nome"], d.get("email")))


def _ler_obra_tecnico(con):
    linhas = _linhas(con, """SELECT o.nome AS obra, t.nome AS tecnico, x.desde, x.ate FROM obra_tecnico x
                             JOIN obras o ON o.id = x.obra_id JOIN tecnicos t ON t.id = x.tecnico_id""")
    return {f"{r['obra']}|{r['desde']}": r for r in linhas}


def _gravar_obra_tecnico(con, d):
    con.execute("""INSERT INTO obra_tecnico (obra_id, tecnico_id, desde, ate) VALUES (?, ?, ?, ?)
                   ON CONFLICT(obra_id, desde) DO UPDATE SET tecnico_id = excluded.tecnico_id, ate = excluded.ate""",
                (_id_obra(con, d["obra"]), _id_tecnico(con, d["tecnico"]), d["desde"], d.get("ate")))


def _apagar_obra_tecnico(con, chave):
    obra, desde = chave.rsplit("|", 1)
    con.execute("DELETE FROM obra_tecnico WHERE desde = ? AND obra_id = (SELECT id FROM obras WHERE nome = ?)",
                (desde, obra))


def _ler_visitas(con):
    visitas = {r["id"]: r for r in _linhas(con, """
        SELECT v.id, o.nome AS obra, t.nome AS tecnico, v.inicio, v.fim, v.arquivo, v.coletada_em
        FROM visitas v JOIN obras o ON o.id = v.obra_id LEFT JOIN tecnicos t ON t.id = v.tecnico_id""")}
    for v in visitas.values():
        v["setores"] = []
        # só o nome do arquivo vai para a nuvem: o caminho inteiro tem o nome do usuário do Windows
        v["arquivo"] = Path(v["arquivo"]).name if v["arquivo"] else None
    for s in _linhas(con, """SELECT visita_id, setor, conforme, nao_conforme, insuficiente, nao_aplicavel
                             FROM visita_setores ORDER BY visita_id, setor"""):
        if s["visita_id"] in visitas:
            visitas[s.pop("visita_id")]["setores"].append(s)
    return visitas


def _gravar_visita(con, d):
    # o arquivo do relatório só vale se existir NESTE computador, na pasta das coletas;
    # senão fica o que já estava aqui (ou nada: a próxima coleta baixa de novo)
    arq = d.get("arquivo")
    aqui = banco.CAMINHO_PADRAO.parent / "coletas" / Path(arq).name if arq else None
    if aqui is not None and aqui.exists():
        arq = str(aqui)
    else:
        antes = con.execute("SELECT arquivo FROM visitas WHERE id = ?", (d["id"],)).fetchone()
        arq = antes[0] if antes else None
    con.execute("""INSERT INTO visitas (id, obra_id, tecnico_id, inicio, fim, arquivo, coletada_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET obra_id = excluded.obra_id, tecnico_id = excluded.tecnico_id,
                       inicio = excluded.inicio, fim = excluded.fim, arquivo = excluded.arquivo,
                       coletada_em = excluded.coletada_em""",
                (d["id"], _id_obra(con, d["obra"]), _id_tecnico(con, d.get("tecnico")), d["inicio"], d.get("fim"),
                 arq, d.get("coletada_em") or banco._agora()))
    con.execute("DELETE FROM visita_setores WHERE visita_id = ?", (d["id"],))
    con.executemany("""INSERT INTO visita_setores (visita_id, setor, conforme, nao_conforme, insuficiente,
                                                   nao_aplicavel)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    [(d["id"], s["setor"], s.get("conforme", 0), s.get("nao_conforme", 0), s.get("insuficiente", 0),
                      s.get("nao_aplicavel", 0)) for s in d.get("setores", [])])


def _ler_marcacoes(con):
    linhas = _linhas(con, """SELECT o.nome AS obra, m.demanda_id, m.prazo, m.feita_em, m.nao_se_aplica,
                                    m.marcado_por, m.observacao, m.criado_em
                             FROM marcacoes_manuais m JOIN obras o ON o.id = m.obra_id""")
    return {f"{r['obra']}|{r['demanda_id']}|{r['prazo']}": r for r in linhas}


def _gravar_marcacao(con, d):
    con.execute("""INSERT INTO marcacoes_manuais (obra_id, demanda_id, prazo, feita_em, nao_se_aplica, marcado_por,
                                                  observacao, criado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(obra_id, demanda_id, prazo) DO UPDATE SET feita_em = excluded.feita_em,
                       nao_se_aplica = excluded.nao_se_aplica, marcado_por = excluded.marcado_por,
                       observacao = excluded.observacao, criado_em = excluded.criado_em""",
                (_id_obra(con, d["obra"]), d["demanda_id"], d["prazo"], d.get("feita_em"),
                 int(d.get("nao_se_aplica") or 0), d.get("marcado_por"), d.get("observacao"),
                 d.get("criado_em") or banco._agora()))


def _apagar_marcacao(con, chave):
    obra, demanda, prazo = chave.rsplit("|", 2)
    con.execute("""DELETE FROM marcacoes_manuais WHERE demanda_id = ? AND prazo = ?
                   AND obra_id = (SELECT id FROM obras WHERE nome = ?)""", (demanda, prazo, obra))


def _ler_vencimentos(con):
    linhas = _linhas(con, """SELECT o.nome AS obra, v.demanda_id, v.vence_em, v.observacao
                             FROM vencimentos v JOIN obras o ON o.id = v.obra_id""")
    return {f"{r['obra']}|{r['demanda_id']}": r for r in linhas}


def _gravar_vencimento(con, d):
    con.execute("""INSERT INTO vencimentos (obra_id, demanda_id, vence_em, observacao) VALUES (?, ?, ?, ?)
                   ON CONFLICT(obra_id, demanda_id) DO UPDATE SET vence_em = excluded.vence_em,
                       observacao = excluded.observacao""",
                (_id_obra(con, d["obra"]), d["demanda_id"], d["vence_em"], d.get("observacao")))


def _apagar_vencimento(con, chave):
    obra, demanda = chave.rsplit("|", 1)
    con.execute("DELETE FROM vencimentos WHERE demanda_id = ? AND obra_id = (SELECT id FROM obras WHERE nome = ?)",
                (demanda, obra))


def _ler_feriados(con):
    return {r["data"]: r for r in _linhas(con, "SELECT data, nome, abrangencia FROM feriados")}


def _gravar_feriado(con, d):
    con.execute("INSERT OR REPLACE INTO feriados (data, nome, abrangencia) VALUES (?, ?, ?)",
                (d["data"], d["nome"], d.get("abrangencia") or "nacional"))


def _ler_resultados(con):
    linhas = _linhas(con, """
        SELECT o.nome AS obra, r.demanda_id, r.prazo, r.janela_inicio, r.janela_fim, r.situacao, r.nota,
               r.feita_em, r.visita_id, te.nome AS executor, tr.nome AS responsavel, r.fonte, r.calculado_em
        FROM resultados r JOIN obras o ON o.id = r.obra_id
        LEFT JOIN tecnicos te ON te.id = r.executor_id LEFT JOIN tecnicos tr ON tr.id = r.responsavel_id""")
    return {f"{r['obra']}|{r['demanda_id']}|{r['prazo']}": r for r in linhas}


def _gravar_resultado(con, d):
    con.execute("""INSERT OR REPLACE INTO resultados (obra_id, demanda_id, prazo, janela_inicio, janela_fim, situacao,
                       nota, feita_em, visita_id, executor_id, responsavel_id, fonte, calculado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (_id_obra(con, d["obra"]), d["demanda_id"], d["prazo"], d["janela_inicio"], d["janela_fim"],
                 d["situacao"], d.get("nota"), d.get("feita_em"), d.get("visita_id"),
                 _id_tecnico(con, d.get("executor")), _id_tecnico(con, d.get("responsavel")), d.get("fonte"),
                 d.get("calculado_em") or banco._agora()))


def _apagar_resultado(con, chave):
    obra, demanda, prazo = chave.rsplit("|", 2)
    con.execute("""DELETE FROM resultados WHERE demanda_id = ? AND prazo = ?
                   AND obra_id = (SELECT id FROM obras WHERE nome = ?)""", (demanda, prazo, obra))


def _ler_coletas(con):
    return {r["inicio"]: r for r in _linhas(con, "SELECT inicio, fim, visitas_novas, erro FROM coletas")}


def _gravar_coleta(con, d):
    antes = con.execute("SELECT id FROM coletas WHERE inicio = ?", (d["inicio"],)).fetchone()
    if antes:
        con.execute("UPDATE coletas SET fim = ?, visitas_novas = ?, erro = ? WHERE id = ?",
                    (d.get("fim"), d.get("visitas_novas"), d.get("erro"), antes[0]))
    else:
        con.execute("INSERT INTO coletas (inicio, fim, visitas_novas, erro) VALUES (?, ?, ?, ?)",
                    (d["inicio"], d.get("fim"), d.get("visitas_novas"), d.get("erro")))


@dataclass(frozen=True)
class Tabela:
    """Como uma tabela do computador vira registro da nuvem e volta.
    ignorar: colunas que mudam sem a informação mudar (ex.: a hora do cálculo). Elas vão para a
    nuvem, mas não contam como "mudou" (senão tudo subiria de novo a cada coleta)."""
    nome: str
    ler: Callable[[sqlite3.Connection], dict[str, dict]]
    gravar: Callable[[sqlite3.Connection, dict], None]
    apagar: Callable[[sqlite3.Connection, str], None] | None = None  # None = nunca se apaga
    ignorar: tuple[str, ...] = ()


# A ordem importa: obras e técnicos primeiro, porque as outras tabelas apontam para eles.
# As demandas (catálogo) não vão: vêm do próprio programa (rotina.py) e são iguais em todo computador.
TABELAS = [
    Tabela("obras", _ler_obras, _gravar_obra),
    Tabela("tecnicos", _ler_tecnicos, _gravar_tecnico),
    Tabela("feriados", _ler_feriados, _gravar_feriado,
           lambda con, chave: con.execute("DELETE FROM feriados WHERE data = ?", (chave,))),
    Tabela("obra_tecnico", _ler_obra_tecnico, _gravar_obra_tecnico, _apagar_obra_tecnico),
    Tabela("visitas", _ler_visitas, _gravar_visita, ignorar=("coletada_em", "arquivo")),
    Tabela("marcacoes", _ler_marcacoes, _gravar_marcacao, _apagar_marcacao),
    Tabela("vencimentos", _ler_vencimentos, _gravar_vencimento, _apagar_vencimento),
    Tabela("resultados", _ler_resultados, _gravar_resultado, _apagar_resultado, ignorar=("calculado_em",)),
    Tabela("coletas", _ler_coletas, _gravar_coleta),
]
POR_NOME = {t.nome: t for t in TABELAS}
ORDEM = {t.nome: i for i, t in enumerate(TABELAS)}


def resumo(tabela: str, dados: dict | None) -> str | None:
    """O "resumo" (hash) de uma linha: muda quando qualquer informação dela muda.
    Linha apagada (dados None) não tem resumo."""
    if dados is None:
        return None
    t = POR_NOME[tabela]
    limpo = {k: v for k, v in dados.items() if k not in t.ignorar}
    texto = json.dumps(limpo, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()


def ler_tudo(con: sqlite3.Connection) -> dict[tuple[str, str], dict]:
    """Todas as linhas daqui, já no formato da nuvem: {(tabela, chave): dados}."""
    tudo = {}
    for t in TABELAS:
        for chave, dados in t.ler(con).items():
            tudo[(t.nome, str(chave))] = dados
    return tudo


# ── a sincronia ──

def sincronizar(sessao, con: sqlite3.Connection, agora: datetime | None = None) -> dict | None:
    """Uma rodada de sincronia (passos no topo do arquivo). Devolve o que fez:
    {"baixados", "aplicados", "enviados", "apagados"}. None = já tinha outra rodando.
    Erro da nuvem (sem internet, sem acesso) sobe como nuvem.ErroNuvem: nada muda aqui."""
    if not _trava.acquire(blocking=False):
        return None
    try:
        return _sincronizar(sessao, con, agora or datetime.now())
    finally:
        _trava.release()


def _sincronizar(sessao, con: sqlite3.Connection, agora: datetime) -> dict:
    preparar(con)
    cursor = int(ler_estado(con, "cursor", "0"))
    espelho = {(t, c): h for t, c, h in con.execute("SELECT tabela, chave, hash FROM nuvem_espelho")}

    # 1. o que mudou na nuvem desde a última vez
    remotos = sessao.baixar_registros(max(0, cursor - MARGEM))
    local = ler_tudo(con)
    resumo_local = {k: resumo(k[0], d) for k, d in local.items()}

    aplicar = []
    for r in remotos:
        k = (r["tabela"], str(r["chave"]))
        if k[0] not in POR_NOME:
            continue  # tabela de uma versão mais nova do programa: este computador ainda não sabe usar
        h_nuvem = resumo(k[0], r.get("dados"))
        if resumo_local.get(k) == h_nuvem:
            espelho[k] = h_nuvem  # já está igual aqui e lá
            continue
        mudou_aqui = k in espelho and resumo_local.get(k) != espelho[k]
        if mudou_aqui:
            continue  # vale a daqui: sobe no passo 2
        aplicar.append(r)

    # grava primeiro as obras e técnicos (as outras linhas apontam para eles); apaga na ordem contrária
    aplicar.sort(key=lambda r: ORDEM[r["tabela"]] if r.get("dados") is not None else 100 - ORDEM[r["tabela"]])
    falhou = None  # a menor versão que não deu para gravar aqui (volta a ser baixada na próxima)
    aplicados = 0
    # Tudo numa transação só (rápido: o disco grava uma vez no fim). Cada linha tem o seu "ponto de
    # volta" (SAVEPOINT): se uma der erro, só ela é desfeita e as outras ficam.
    con.execute("SAVEPOINT tudo")
    try:
        for r in aplicar:
            t, chave, dados = POR_NOME[r["tabela"]], str(r["chave"]), r.get("dados")
            k = (t.nome, chave)
            con.execute("SAVEPOINT linha")  # se esta linha der erro, só ela volta atrás
            try:
                if dados is None:
                    if t.apagar is not None:
                        t.apagar(con, chave)
                    espelho.pop(k, None)
                    resumo_local.pop(k, None)
                    local.pop(k, None)
                else:
                    t.gravar(con, dados)
                    espelho[k] = resumo_local[k] = resumo(t.nome, dados)
                    local[k] = dados
                con.execute("RELEASE linha")
                aplicados += 1
            except (sqlite3.Error, KeyError, ValueError, TypeError):
                con.execute("ROLLBACK TO linha")
                con.execute("RELEASE linha")
                falhou = r["versao"] if falhou is None else min(falhou, r["versao"])
        con.execute("RELEASE tudo")
    except BaseException:
        con.execute("ROLLBACK TO tudo")
        con.execute("RELEASE tudo")
        raise
    con.commit()

    # obras e técnicos novos que vieram da nuvem já entram no "local" (a gravação acima pode ter criado)
    for t in (POR_NOME["obras"], POR_NOME["tecnicos"]):
        for chave, dados in t.ler(con).items():
            k = (t.nome, chave)
            local[k], resumo_local[k] = dados, resumo(t.nome, dados)

    # 2. o que mudou aqui: novo, diferente do espelho, ou apagado
    subir, novo_espelho = [], {}
    for k, h in resumo_local.items():
        if espelho.get(k) != h:
            subir.append({"tabela": k[0], "chave": k[1], "dados": local[k]})
            novo_espelho[k] = h
    for k in list(espelho):
        if k not in resumo_local:
            if POR_NOME.get(k[0]) is not None and POR_NOME[k[0]].apagar is not None:
                subir.append({"tabela": k[0], "chave": k[1], "dados": None})
            novo_espelho[k] = None
    subir.sort(key=lambda x: ORDEM.get(x["tabela"], 99))
    if subir:
        sessao.gravar_registros(subir)  # se falhar (sem internet), o espelho fica como estava

    # 3. guarda o espelho novo, o ponto onde parou e a hora
    espelho.update(novo_espelho)
    maior = max((r["versao"] for r in remotos), default=cursor)
    # sem falha: anda até a maior versão vista; com falha: para antes dela, para tentar de novo
    novo_cursor = max(cursor, maior) if falhou is None else min(maior, falhou - 1)
    with con:
        con.execute("DELETE FROM nuvem_espelho")
        con.executemany("INSERT INTO nuvem_espelho (tabela, chave, hash) VALUES (?, ?, ?)",
                        [(t, c, h) for (t, c), h in espelho.items() if h is not None])
        gravar_estado(con, "cursor", str(novo_cursor))
        gravar_estado(con, "ultima_sincronia", agora.isoformat(timespec="seconds"))
        gravar_estado(con, "conta", getattr(sessao, "email", None))

    _guardar_cadastros(sessao, con)
    return {"baixados": len(remotos), "aplicados": aplicados, "enviados": sum(1 for x in subir if x["dados"]),
            "apagados": sum(1 for x in subir if x["dados"] is None)}


def _guardar_cadastros(sessao, con: sqlite3.Connection):
    """Administrador: guarda aqui quantas contas esperam liberação, para o aviso perto do relógio
    (avisos.py lê daqui, sem precisar da internet na hora de avisar)."""
    if getattr(sessao, "papel", "") != "admin" or not hasattr(sessao, "cadastros"):
        return
    try:
        pendentes = [c for c in sessao.cadastros() if c.get("situacao") == "pendente"]
    except Exception:  # noqa: BLE001 — o aviso é só um extra: a sincronia já deu certo
        return
    nomes = [{"usuario": c.get("usuario"), "nome": c.get("nome") or c.get("email")} for c in pendentes]
    with con:
        gravar_estado(con, "cadastros_pendentes", json.dumps(nomes, ensure_ascii=False))


def ultima_sincronia(con: sqlite3.Connection, agora: datetime | None = None) -> str:
    """Frase para o rodapé da tela: "salvo na nuvem às 14:32" (ou "ontem às ...", ou a data)."""
    valor = ler_estado(con, "ultima_sincronia")
    if not valor:
        return "ainda não foi para a nuvem"
    quando = datetime.fromisoformat(valor)
    agora = agora or datetime.now()
    dias = (agora.date() - quando.date()).days
    if dias == 0:
        return f"salvo na nuvem às {quando:%H:%M}"
    if dias == 1:
        return f"salvo na nuvem ontem às {quando:%H:%M}"
    return f"salvo na nuvem em {quando:%d/%m} às {quando:%H:%M}"
