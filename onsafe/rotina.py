"""
Rotina semanal do Calendário SSMA 2027 (aba "Programação") e a ligação de cada demanda
com os setores (listas de verificação) da OnSafety.

Regra usada neste teste (PROVISÓRIA, confirmar com o Ismael):
- a demanda conta como FEITA NO PRAZO se o setor foi inspecionado na obra até o dia marcado na rotina;
- FEITA COM ATRASO se foi inspecionado depois desse dia, mas ainda na mesma semana (segunda a domingo);
- PENDENTE se não aparece em nenhuma visita da semana.
- Partes que não passam pela OnSafety (5S, NetResíduos) ficam como "fora da OnSafety" (marcação manual).
"""

from __future__ import annotations

import calendar
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta


def normalizar(texto: str) -> str:
    """Deixa o nome num formato único só para comparar, para que nomes escritos de jeitos diferentes
    sejam vistos como iguais: "LV – Trabalhos Degradantes" e "LV - TRABALHOS DEGRADANTES" viram a mesma coisa.

    Ordem importa: primeiro troca todo tipo de traço por hífen comum e SÓ DEPOIS tira os acentos.
    (Antes era o contrário: o travessão era apagado junto com os acentos e a troca não tinha efeito.)
    """
    # 1) qualquer traço Unicode (travessão –, travessão longo —, sinal de menos −, hífen sem quebra ‑...) vira "-"
    t = "".join("-" if unicodedata.category(c) == "Pd" or c == "\u2212" else c for c in texto)
    # 2) tira acentos (Á -> A, Ç -> C); NFKD também transforma espaço sem quebra em espaço comum
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    # 3) mesmo espaço em volta do hífen ("LV- X", "LV -X" e "LV - X" ficam iguais), maiúsculas e espaços únicos
    t = t.replace("-", " - ")
    return " ".join(t.upper().split())


@dataclass(frozen=True)
class Demanda:
    dia_semana: int          # 0 = segunda ... 4 = sexta
    nome: str                # como está na planilha de 2027
    setores: tuple[str, ...]  # setores da OnSafety que comprovam a demanda (vazio = fora da OnSafety)
    confirmar: bool = False   # True = ligação que eu deduzi pelo nome e o Ismael precisa confirmar


ROTINA_SEMANAL = [
    Demanda(0, "LVS Autos de Infração", ("ADEQUAÇÃO: AUTOS DE INFRAÇÃO",)),
    Demanda(0, "5S – Organização da sala e documentos", ()),
    Demanda(1, "Risco crítico: Trabalho em altura", ("LV - RISCOS CRÍTICOS - TRABALHO EM ALTURA",)),
    Demanda(1, "Risco crítico: Queda de materiais", ("LV - RISCOS CRÍTICOS - QUEDA DE MATERIAIS",)),
    Demanda(2, "LVS Fiscalização", ("PLANO DE AÇÃO: ATENDIMENTO LEGAL/FISCALIZAÇÕES",), confirmar=True),
    Demanda(2, "Risco crítico: Eletricidade", ("LV - RISCOS CRÍTICOS - ELETRICIDADE",)),
    Demanda(3, "Risco crítico: Máquinas e equipamentos", ("LV - RISCOS CRÍTICOS - MÁQUINAS E EQUIPAMENTOS",)),
    Demanda(3, "Risco crítico: Escavação", ("LV - RISCOS CRÍTICOS - ESCAVAÇÃO",)),
    Demanda(4, "LVS Degradantes", ("LV – TRABALHOS DEGRADANTES",)),
    Demanda(4, "IPS", ("IPS - Rota de Inspeção",)),
    Demanda(4, "Alimentar NetResíduos", ()),
]

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


@dataclass(frozen=True)
class DemandaMensal:
    # prazo: "02".."25" = dia fixo do mês; "F" = fim do mês; "I" = último dia de segunda a sexta;
    # "5DU" = 5º dia útil (descontando feriados). Regras tiradas do rodapé da planilha de 2027.
    prazo: str
    nome: str
    setores: tuple[str, ...] = ()
    confirmar: bool = False


# Entregas mensais da aba "Programação". Só o Farol aparece como lista na OnSafety; o resto é marcação manual.
# O Farol MA vem com o ano no nome ("2026 - LV FAROL MEIO AMBIENTE"), por isso já deixo o de 2027 também.
ROTINA_MENSAL = [
    DemandaMensal("02", "Acompanhamento mensal + Gerenciamento de resíduos"),
    DemandaMensal("05", "Planos de ação PGR, Psicossociais e PCMSO"),
    DemandaMensal("10", "Inventário de riscos + Controle de APRs"),
    DemandaMensal("15", "Farol Segurança (90%)", ("LV - FAROL – SAÚDE E SEGURANÇA NO TRABALHO",), confirmar=True),
    DemandaMensal("15", "Farol Meio Ambiente (90%)",
                  ("2026 - LV FAROL MEIO AMBIENTE", "2027 - LV FAROL MEIO AMBIENTE"), confirmar=True),
    DemandaMensal("15", "Autodoc + SOC GED (dia 15)"),
    DemandaMensal("20", "CIPA, atas e recibos"),
    DemandaMensal("25", "Gestão dos acidentes"),
    DemandaMensal("F", "Autodoc + SOC GED (fim do mês)"),
    DemandaMensal("I", "Indicadores à Engenharia"),
    DemandaMensal("5DU", "Planilha de Gestão de Treinamentos"),
]

# Documentos com vencimento anual por obra (a data de cada obra é cadastrada à mão no banco)
ANUAIS = ["PGR", "PCMSO", "PGRCC", "PIE", "Projeto elétrico", "Laudo de aterramento", "Laudo SPDA"]


def prazo_mensal(codigo: str, ano: int, mes: int, feriados: set[date] = frozenset()) -> date:
    """Converte o código da planilha ("05", "F", "I", "5DU") na data do prazo daquele mês."""
    ultimo = date(ano, mes, calendar.monthrange(ano, mes)[1])
    if codigo == "F":
        return ultimo
    if codigo == "I":  # último dia de segunda a sexta (a planilha não desconta feriado aqui)
        d = ultimo
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return d
    if codigo == "5DU":  # 5º dia útil: segunda a sexta, pulando feriados
        d, uteis = date(ano, mes, 1), 0
        while True:
            if d.weekday() < 5 and d not in feriados:
                uteis += 1
                if uteis == 5:
                    return d
            d += timedelta(days=1)
    return date(ano, mes, int(codigo))  # dia fixo: "demais prazos sem desconto de feriados"


def segunda_da_semana(d: date) -> date:
    return d - timedelta(days=d.weekday())


def avaliar_semana(semana: date, feitos: list[tuple[date, str]]) -> list[dict]:
    """`feitos` = lista de (data da visita, setor inspecionado) de UMA obra.
    Devolve uma linha por demanda da rotina com a situação e a nota (100 no prazo, 50 atraso, 0 pendente)."""
    seg = segunda_da_semana(semana)
    dom = seg + timedelta(days=6)
    na_semana = [(d, normalizar(s)) for d, s in feitos if seg <= d <= dom]
    linhas = []
    for dem in ROTINA_SEMANAL:
        prazo = seg + timedelta(days=dem.dia_semana)
        if not dem.setores:
            linhas.append({"demanda": dem, "prazo": prazo, "situacao": "fora da OnSafety", "nota": None,
                           "quando": None})
            continue
        alvos = {normalizar(s) for s in dem.setores}
        datas = sorted(d for d, s in na_semana if s in alvos)
        if not datas:
            sit, nota, quando = "pendente", 0, None
        elif datas[0] <= prazo:
            sit, nota, quando = "no prazo", 100, datas[0]
        else:
            sit, nota, quando = "com atraso", 50, datas[0]
        linhas.append({"demanda": dem, "prazo": prazo, "situacao": sit, "nota": nota, "quando": quando})
    return linhas
