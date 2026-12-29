"""
Avisos perto do relógio (notificações do Windows): QUAIS avisos estão na hora.

Pedido do Ismael (24/12/2026): "precisa ter notificações tmb (ativado ou nao nas config, ativado por padrão)".
Este arquivo só decide o que avisar; quem mostra é o app.py (ícone perto do relógio, bandeja.py), e quem
liga ou desliga cada tipo é Configurações › Segundo plano e avisos (notificar.py, do Jarvis).

Não usa a internet: lê o banco do computador (que a sincronia mantém igual à nuvem).
Cada aviso tem uma "chave" única; depois de mostrado, a chave vai para a tabela avisos_mostrados
e o mesmo aviso não aparece de novo.

Tipos (o começo da chave diz o tipo, e o app usa isso para a chave de ligar/desligar):
  demanda:AAAA-MM-DD:14   demandas do dia ainda sem fazer, às 14:00 e às 17:00 (dias úteis)
  documento:...           documento (PGR, PCMSO...) que vence em 60, 30 ou 7 dias, ou vence hoje / venceu
  conta:...               (só administrador) conta nova esperando liberação
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime

HORAS_DEMANDA = (14, 17)        # horários do aviso de demanda do dia
FAIXAS_DOCUMENTO = (0, 7, 30, 60)  # avisa quando faltam 60, 30, 7 dias e no dia (ou se já venceu)
MAX_NOMES = 4                    # quantos nomes aparecem no texto antes do "e mais N"

SQL = """
CREATE TABLE IF NOT EXISTS avisos_mostrados (
    chave       TEXT PRIMARY KEY,
    mostrado_em TEXT NOT NULL
);
"""


@dataclass
class Aviso:
    """Um aviso pronto para mostrar.
    chave: identifica o aviso (não mostra duas vezes). tela: qual tela abrir no clique.
    chaves: todas as chaves que este aviso "cobre" (um aviso junta vários documentos, por exemplo)."""
    chave: str
    titulo: str
    texto: str
    tela: str | None = None
    tipo: str = "demanda"  # "demanda", "documento" ou "conta"
    chaves: list[str] = field(default_factory=list)


def preparar(con: sqlite3.Connection):
    """Cria a tabela dos avisos já mostrados (se ainda não existe)."""
    con.executescript(SQL)


def _mostrados(con: sqlite3.Connection) -> set[str]:
    return {r[0] for r in con.execute("SELECT chave FROM avisos_mostrados")}


def _juntar(nomes: list[str]) -> str:
    """["A", "B", "C", "D", "E", "F"] -> "A, B, C, D e mais 2"."""
    nomes = list(dict.fromkeys(nomes))  # tira repetidos, mantém a ordem
    if len(nomes) <= MAX_NOMES:
        return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]
    return ", ".join(nomes[:MAX_NOMES]) + f" e mais {len(nomes) - MAX_NOMES}"


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


# ── demandas do dia ──

def _aviso_demanda(con: sqlite3.Connection, agora: datetime, ja: set[str]) -> Aviso | None:
    """Às 14:00 e às 17:00 dos dias úteis: as demandas com prazo HOJE que ainda faltam.
    Um aviso só, com todas as obras juntas (nunca 9 avisos, um por obra)."""
    if agora.weekday() >= 5:
        return None
    vencidas = [h for h in HORAS_DEMANDA if agora.hour >= h]
    if not vencidas:
        return None
    hoje = agora.date().isoformat()
    chave = f"demanda:{hoje}:{vencidas[-1]}"
    if chave in ja:
        return None
    # "a_fazer" = demanda da OnSafety ainda sem visita; "sem_marcacao" = demanda marcada à mão, ainda sem marcar
    linhas = con.execute(
        """SELECT o.codigo, o.nome AS obra, d.nome AS demanda FROM resultados r
           JOIN obras o ON o.id = r.obra_id JOIN demandas d ON d.id = r.demanda_id
           WHERE r.prazo = ? AND r.situacao IN ('a_fazer', 'sem_marcacao') AND o.ativa = 1
           ORDER BY d.ordem, o.codigo, o.nome""", (hoje,)).fetchall()
    # se é a volta das 17:00, a das 14:00 também conta como feita (não mostra as duas juntas)
    chaves = [f"demanda:{hoje}:{h}" for h in vencidas]
    if not linhas:
        return None
    obras = [r[0] or r[1] for r in linhas]
    demandas = [r[2] for r in linhas]
    n_obras = len(set(obras))
    titulo = f"{_plural(len(linhas), 'demanda de hoje ainda falta', 'demandas de hoje ainda faltam')}"
    texto = f"{_juntar(demandas)}, em {_plural(n_obras, 'obra', 'obras')}: {_juntar(obras)}."
    return Aviso(chave, titulo, texto, tela="semana", tipo="demanda", chaves=chaves)


# ── documentos perto de vencer ──

def _faixa(dias: int) -> int | None:
    """Em qual faixa de aviso o documento está: 0 (vence hoje ou já venceu), 7, 30 ou 60 dias.
    Mais de 60 dias: nenhuma (None)."""
    return next((f for f in FAIXAS_DOCUMENTO if dias <= f), None)


def _aviso_documento(con: sqlite3.Connection, agora: datetime, ja: set[str]) -> Aviso | None:
    """Documentos anuais (PGR, PCMSO, laudos...) que entraram numa faixa nova. Um aviso junta todos."""
    hoje = agora.date()
    novos = []  # (chave, dias, obra, documento)
    for codigo, obra, demanda_id, documento, vence_em in con.execute(
            """SELECT o.codigo, o.nome, v.demanda_id, COALESCE(d.nome, v.demanda_id), v.vence_em
               FROM vencimentos v JOIN obras o ON o.id = v.obra_id
               LEFT JOIN demandas d ON d.id = v.demanda_id
               WHERE o.ativa = 1 ORDER BY v.vence_em"""):
        try:
            dias = (date.fromisoformat(vence_em[:10]) - hoje).days
        except (TypeError, ValueError):
            continue  # data estranha: a tela mostra, o aviso ignora
        faixa = _faixa(dias)
        if faixa is None:
            continue
        chave = f"documento:{obra}:{demanda_id}:{vence_em}:{faixa}"
        if chave not in ja:
            novos.append((chave, dias, codigo or obra, documento))
    if not novos:
        return None
    venceu = [n for n in novos if n[1] < 0]
    itens = [f"{doc} da {obra}" for _, _, obra, doc in novos]
    if len(novos) == 1:
        _, dias, obra, doc = novos[0]
        if dias < 0:
            titulo = f"{doc} venceu"
        elif dias == 0:
            titulo = f"{doc} vence hoje"
        else:
            titulo = f"{doc} vence em {_plural(dias, 'dia', 'dias')}"
        texto = f"Obra {obra}. Abra o Ano para ver e atualizar a data."
    else:
        titulo = f"{len(novos)} documentos perto de vencer"
        if venceu:
            titulo += f" ({_plural(len(venceu), 'já venceu', 'já venceram')})"
        texto = _juntar(itens) + "."
    return Aviso(novos[0][0], titulo, texto, tela="ano", tipo="documento", chaves=[n[0] for n in novos])


# ── contas esperando liberação (só administrador) ──

def _aviso_contas(con: sqlite3.Connection, sessao, ja: set[str]) -> Aviso | None:
    """A sincronia guarda (nuvem_estado "cadastros_pendentes") quem criou conta e espera o administrador."""
    if getattr(sessao, "papel", "") != "admin":
        return None
    try:
        r = con.execute("SELECT valor FROM nuvem_estado WHERE nome = 'cadastros_pendentes'").fetchone()
    except sqlite3.OperationalError:
        return None  # a sincronia ainda não rodou neste computador
    try:
        pendentes = json.loads(r[0]) if r and r[0] else []
    except ValueError:
        return None
    novos = [p for p in pendentes if f"conta:{p.get('usuario')}" not in ja]
    if not novos:
        return None
    nomes = [p.get("nome") or "sem nome" for p in novos]
    titulo = _plural(len(novos), "conta nova espera a sua liberação", "contas novas esperam a sua liberação")
    texto = f"{_juntar(nomes)}. Abra o Performance SST para liberar ou recusar."
    return Aviso(f"conta:{novos[0].get('usuario')}", titulo, texto, tela="usuarios", tipo="conta",
                 chaves=[f"conta:{p.get('usuario')}" for p in novos])


# ── o que o app.py chama ──

def novos(con: sqlite3.Connection, agora: datetime | None = None, sessao=None) -> list[Aviso]:
    """Os avisos que estão na hora e ainda não foram mostrados. O app.py mostra um por volta e
    chama marcar_mostrados() com os que mostrou (ou que estão desligados nas Configurações)."""
    preparar(con)
    agora = agora or datetime.now()
    ja = _mostrados(con)
    lista = []
    for fazer in (lambda: _aviso_demanda(con, agora, ja), lambda: _aviso_documento(con, agora, ja),
                  lambda: _aviso_contas(con, sessao, ja)):
        try:
            a = fazer()
        except sqlite3.Error:
            a = None  # tabela que ainda não existe neste banco: não avisa, mas os outros avisos seguem
        if a is not None:
            lista.append(a)
    return lista


def marcar_mostrados(con: sqlite3.Connection, lista, agora: datetime | None = None):
    """Guarda as chaves dos avisos já mostrados, para não repetir."""
    preparar(con)
    quando = (agora or datetime.now()).isoformat(timespec="seconds")
    chaves = []
    for a in lista:
        chaves.extend(getattr(a, "chaves", None) or [getattr(a, "chave", a)])
    with con:
        con.executemany("INSERT OR REPLACE INTO avisos_mostrados (chave, mostrado_em) VALUES (?, ?)",
                        [(str(c), quando) for c in chaves])
