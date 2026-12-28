"""
Junta o painel do banco (uma coluna por PARTE da obra na OnSafety: 171C, 171CC, 171CD...) em uma coluna por
OBRA (171, 296, ...), como a equipe decidiu: o que foi feito em qualquer parte vale para a obra inteira.

Não desenha nada: as telas chamam juntar() e só pintam o resultado. Assim dá para testar sem abrir janela.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

from onsafe.banco import OBRAS_DF, faixa

# Qual situação "ganha" quando as partes da obra discordam (a primeira da lista vence).
# Feito em qualquer parte = feito; "não se aplica" marcado à mão vem antes de "não fez".
ORDEM = ["no_prazo", "atraso", "nao_se_aplica", "pendente", "a_fazer", "sem_marcacao"]
FEITAS = {"no_prazo", "atraso"}
FORA_DA_CONTA = {"nao_se_aplica", "a_fazer", "sem_marcacao"}  # não entram em "Feitas" nem na nota

OBRAS = sorted(OBRAS_DF, key=int)


def _escolher(celulas: list[dict]) -> dict:
    melhor = min(celulas, key=lambda c: ORDEM.index(c["situacao"]) if c["situacao"] in ORDEM else len(ORDEM))
    resp = Counter(c["responsavel"] for c in celulas if c.get("responsavel")).most_common(1)
    return {**melhor, "responsavel": melhor.get("responsavel") or (resp[0][0] if resp else None)}


def _tabela(linhas: list[dict], grupo_de: dict[str, str]) -> list[dict]:
    saida = []
    for ln in linhas:
        por_obra: dict[str, list[dict]] = {}
        for parte, cel in ln["obras"].items():
            g = grupo_de.get(parte)
            if g:
                por_obra.setdefault(g, []).append({**cel, "parte": parte})
        celulas = {g: _escolher(cs) for g, cs in por_obra.items()}
        contam = [c for c in celulas.values() if c["situacao"] not in FORA_DA_CONTA]
        saida.append({"demanda_id": ln["demanda_id"], "demanda": ln["demanda"], "prazo": ln["prazo"],
                      "confirmar": ln.get("ligacao_a_confirmar", False), "celulas": celulas,
                      "feitas": sum(c["situacao"] in FEITAS for c in contam), "total": len(contam)})
    return saida


def _notas(tabela: list[dict]) -> dict[str, dict]:
    """Nota de cada obra: média das demandas que contam (no prazo 100, atraso 50, não fez 0)."""
    notas = {}
    for g in OBRAS:
        cels = [ln["celulas"][g] for ln in tabela if g in ln["celulas"]]
        valores = [c["nota"] for c in cels if c["situacao"] not in FORA_DA_CONTA and c.get("nota") is not None]
        resp = Counter(c["responsavel"] for c in cels if c.get("responsavel")).most_common(1)
        media = sum(valores) / len(valores) if valores else None
        notas[g] = {"nota": round(media, 1) if media is not None else None, "faixa": faixa(media),
                    "tecnico": resp[0][0] if resp else None, "avaliadas": len(valores),
                    "no_prazo": sum(c["situacao"] == "no_prazo" for c in cels),
                    "atraso": sum(c["situacao"] == "atraso" for c in cels),
                    "pendente": sum(c["situacao"] == "pendente" for c in cels)}
    return notas


def ranking(notas: dict[str, dict]) -> list[dict]:
    """Obras com nota, da maior para a menor, com o técnico que responde por cada uma."""
    itens = [{"obra": g, **n} for g, n in notas.items() if n["nota"] is not None]
    itens.sort(key=lambda x: (-x["nota"], int(x["obra"])))
    return [{"posicao": i + 1, **x} for i, x in enumerate(itens)]


def juntar(painel: dict) -> dict:
    grupo_de = {o["codigo"]: o["grupo"] for o in painel.get("obras", []) if o.get("grupo") in OBRAS_DF}
    semanais = _tabela(painel.get("semanais", []), grupo_de)
    mensais = _tabela(painel.get("mensais", []), grupo_de)
    nota_semana, nota_mes = _notas(semanais), _notas(mensais)
    com_dados = {g for g in grupo_de.values()}
    return {"semana": painel["semana"], "mes": painel["mes"], "hoje": painel.get("hoje"),
            "ultima_coleta": painel.get("ultima_coleta"), "obras": OBRAS, "obras_com_dados": com_dados,
            "semanais": semanais, "mensais": mensais, "nota_semana": nota_semana, "nota_mes": nota_mes,
            "ranking_semana": ranking(nota_semana), "ranking_mes": ranking(nota_mes)}


def numero_semana(d: date) -> int:
    return d.isocalendar()[1]
