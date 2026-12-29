"""
Agenda por TST: o que cada técnico precisa entregar em cada dia, semana, mês ou ano, e se entregou.

Só contas, sem janela: as telas ficam em agenda_tela.py e a escala (quem responde por qual obra) em gestao.py.
Lê as visitas que já estão no banco deste computador; não busca nada na OnSafety e não grava nada.

Diferente da Rotina da semana (rotina.py): aqui os dias são os da agenda dos TSTs, sem mudar por causa de feriado,
e a entrega só vale para quem responde pela obra.
"""

from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date, timedelta

DIARIA, FAROL = -1, 15  # prazos que não são dia da semana: todo dia, e o dia 15 do mês
META_FAROL = 90  # % de itens conformes

# (nome, prazo, listas da OnSafety que comprovam). Prazo: 0 = segunda ... 4 = sexta.
REGRAS = [
    ("LVS Autos de Infração", 0, (
        "ADEQUAÇÃO: AUTOS DE INFRAÇÃO", "LV - Autos de Infração", "LVS - Autos de Infração - Toda Segunda Feira")),
    ("Risco crítico: Máquinas e equipamentos", 0, (
        "LV - RISCOS CRÍTICOS - MÁQUINAS E EQUIPAMENTOS", "LV - Risco crítico - Máquinas e equipamentos",
        "Riscos críticos - Máquinas e equipamentos", "LV - Máquinas e equipamentos")),
    ("Risco crítico: Trabalho em altura", 1, (
        "LV - RISCOS CRÍTICOS - TRABALHO EM ALTURA", "LV - Risco crítico - Trabalho em altura",
        "Riscos críticos - Trabalho em altura", "LV - Trabalho em altura")),
    ("LVS Fiscalização", 2, (
        "PLANO DE AÇÃO: ATENDIMENTO LEGAL/FISCALIZAÇÕES", "LV - Fiscalização",
        "LVS - Fiscalização - Toda Quarta Feira")),
    ("Risco crítico: Eletricidade", 2, (
        "LV - RISCOS CRÍTICOS - ELETRICIDADE", "LV - Risco crítico - Eletricidade",
        "Riscos críticos - Eletricidade", "LV - Eletricidade")),
    ("Risco crítico: Queda de materiais", 3, (
        "LV - RISCOS CRÍTICOS - QUEDA DE MATERIAIS", "LV - Risco crítico - Queda de materiais",
        "Riscos críticos - Queda de materiais", "LV - Queda de materiais")),
    ("LVS Degradantes", 4, (
        "LV – TRABALHOS DEGRADANTES", "LV - Degradantes")),
    ("IPS", 4, (
        "IPS - Rota de Inspeção", "IPS (Índice de Prática Segura)", "Índice de Prática Segura",
        "IPS - Índice de Prática Segura")),
    ("LV Alojamento (Semanal)", 4, (
        "ALOJAMENTO", "LV - Alojamento", "LV - Alojamentos", "LVS - Alojamento")),
    # na OnSafety a lista tem o tipo da forma no nome: "Forma - Sistema Trepante", "Forma Metálica - ..."
    ("LV (Forma)", DIARIA, (
        "LV - Forma", "LV - Formas", "LV - Fôrma (Diário)", "Forma - Sistema Trepante", "Forma Trepante - Andaime",
        "Forma Metálica - Sistema de Segurança")),
    ("Farol Segurança (90%)", FAROL, (
        "LV - FAROL – SAÚDE E SEGURANÇA NO TRABALHO", "Farol de Segurança do Trabalho",
        "Farol de Segurança do Trabalho - 90%", "LV - Farol de Segurança do Trabalho",
        "LV - Farol Segurança do Trabalho", "LV Farol Saúde e Segurança do Trabalho", "Farol Segurança")),
    ("Farol Meio Ambiente (90%)", FAROL, (
        "2026 - LV FAROL MEIO AMBIENTE", "Farol de Meio Ambiente", "Farol de Meio Ambiente - 90%",
        "LV - Farol de Meio Ambiente")),
]
TITULOS = ["Autos de\ninfração", "Máquinas\ne equip.", "Trabalho\nem altura", "Fiscali-\nzação", "Eletrici-\ndade",
           "Queda de\nmateriais", "Degra-\ndantes", "IPS", "Aloja-\nmento", "Forma\n(todo dia)", "Farol\nSegurança",
           "Farol\nAmbiente"]
TODAS = (1 << len(REGRAS)) - 1  # uma marca (bit) por lista: todas ligadas
UM_DIA = timedelta(days=1)


def chave(texto: str | None) -> str:
    """Nome só com letras e números, para comparar. Tira o ano do começo ou do fim ("2026 - LV FAROL...")."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"^20\d\d | 20\d\d$", "", re.sub("[^A-Z0-9]+", " ", t).strip())


LISTAS = {chave(s): i for i, (nome, _, listas) in enumerate(REGRAS) for s in (nome, *listas)}


def _base(s):
    return re.sub(r"^(?:LVS? )?(?:RISCOS? CRITICOS? )?", "", chave(s))


ALIAS = {_base(s): k for s, k in LISTAS.items()}


def percentual(colunas):
    validos = [s for itens in colunas for _, s, _ in itens if s in ("OK", "Outro", "Atraso", "Pendente")]
    return validos.count("OK") / len(validos) if validos else None


def intervalo(d: date, modo: str) -> tuple[date, date]:
    if modo == "Dia":
        return d, d
    if modo == "Semana":
        seg = d - timedelta(days=d.weekday())
        return seg, seg + timedelta(days=6)
    if modo == "Mês":
        return d.replace(day=1), d.replace(day=calendar.monthrange(d.year, d.month)[1])
    return date(d.year, 1, 1), date(d.year, 12, 31)


def comeco(con, a: date, b: date) -> date:
    """O dia em que a conta do período começa. Antes da primeira visita lida o computador não sabe o que foi feito:
    contar esses prazos daria uma taxa baixa que não é verdade."""
    primeira = con.execute("SELECT MIN(date(inicio)) FROM visitas").fetchone()[0]
    d = date.fromisoformat(primeira) if primeira else a
    return d if a < d <= b else a


def ler(con, a: date, b: date) -> list[tuple]:
    """As visitas do período, mais as da mesma semana e do mesmo mês (adiantadas e atrasadas contam)."""
    ini = min(intervalo(a, "Semana")[0], a.replace(day=1))
    fim = max(intervalo(b, "Semana")[1], intervalo(b, "Mês")[1])
    return [tuple(r) for r in con.execute(
        """SELECT date(v.inicio), o.codigo, o.grupo, t.nome, v.id, s.setor, s.conforme, s.nao_conforme, s.insuficiente
           FROM visitas v JOIN obras o ON o.id = v.obra_id LEFT JOIN tecnicos t ON t.id = v.tecnico_id
           JOIN visita_setores s ON s.visita_id = v.id
           WHERE date(v.inicio) BETWEEN ? AND ? ORDER BY v.inicio""", (ini.isoformat(), fim.isoformat()))]


def _prazo(dia: date, w: int) -> date:
    if w == FAROL:
        return dia.replace(day=FAROL)
    return dia if w == DIARIA else dia + timedelta(days=w - dia.weekday())


def avaliar(visitas: list[tuple], a: date, b: date, hoje: date, escala: list[tuple]):
    """Devolve (linhas, revisar).
    linhas:  uma por técnico: (obras, nome, colunas, taxa). colunas = uma lista por regra, com
             (prazo, situação, visitas). taxa = entregas no prazo ÷ prazos que já venceram; None = sem visita que valha.
    revisar: listas da agenda em visitas de obra sem responsável na data.

    Situações: OK (no prazo, por quem responde), Atraso (depois do prazo, na mesma semana ou mês), Outro (feita por
    outra pessoa), Rever (sem visita que comprove), Hoje (vence hoje) e Futuro."""
    from onsafe.gestao import corresponde
    por_obra: dict[tuple, list] = {}
    for obra, nome, executor, ini, fim, listas in escala:
        # o vínculo fora do período não aparece, mas a visita dele também não pode cair para outra pessoa
        if ini <= b and fim >= a:
            por_obra.setdefault((obra, nome, executor), []).append((ini, fim, listas))
    eventos: dict[tuple, list] = {}
    revisar = []
    for ds, codigo, grupo, tecnico, vid, setor, conf, nao, insuf in dict.fromkeys(visitas):
        dia = date.fromisoformat(ds)
        k = ALIAS.get(_base(setor))
        if k is None or dia > hoje:
            continue  # as outras listas da OnSafety (andaimes, escavação...) não fazem parte da agenda
        prazo = _prazo(dia, REGRAS[k][1])
        texto = f"{dia:%d/%m/%Y} · {codigo} · {tecnico or 'sem executor'} · Inspeção {vid}"
        obra = next((o for (o, _, executor), vs in por_obra.items() if executor and corresponde(o, codigo, grupo)
                     and any(i <= prazo <= f and m & (1 << k) for i, f, m in vs)), None)
        if obra is None:
            if a <= prazo <= b:
                revisar.append(f"{texto} · {setor}")
            continue
        total = conf + nao + insuf
        vale = total > 0 and (REGRAS[k][1] != FAROL or conf * 100 >= total * META_FAROL)
        if not vale:
            texto += f" · abaixo de {META_FAROL}%" if total else " · sem nenhum item respondido"
        abaixo = REGRAS[k][1] == FAROL and total > 0 and not vale
        eventos.setdefault((obra, k, prazo), []).append((dia, chave(tecnico), vale, abaixo, texto))

    grupos = {}
    for (obra, nome, executor), vigencias in por_obra.items():
        quem = chave(executor)
        if not quem:
            revisar.append(f"Obra {obra} · sem responsável definido")
            continue
        obras, colunas = grupos.setdefault(nome, ([], [[] for _ in REGRAS]))
        obras.append(obra)
        for j in range((b - a).days + 1):
            p = a + timedelta(days=j)
            for k, (_, w, _) in enumerate(REGRAS):
                if _prazo(p, w) != p or not any(i <= p <= f and m & (1 << k) for i, f, m in vigencias):
                    continue
                ev = eventos.get((obra, k, p), [])
                dele = [d for d, t, vale, _, _ in ev if vale and (t + " ").startswith(quem + " ")]
                if dele:
                    sit = "OK" if min(dele) <= p else "Atraso"
                elif p > hoje:
                    sit = "Futuro"
                elif any(vale and t for _, t, vale, _, _ in ev):
                    sit = "Outro"
                elif p < hoje and ev and all(e[3] for e in ev):
                    sit = "Pendente"
                else:
                    sit = "Hoje" if p == hoje else "Rever"
                colunas[k].append((p, sit, [f"Obra {obra}", *dict.fromkeys(e[-1] for e in ev)]))
    linhas = [(", ".join(obras), nome, colunas, percentual(colunas))
              for nome, (obras, colunas) in grupos.items()]
    return linhas, revisar
