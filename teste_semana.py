"""
Teste do OnSafe (prova de conceito, sem tela ainda):
entra na OnSafety, pega as visitas de UMA obra numa semana, baixa o relatório de cada uma
e mostra quais demandas da rotina semanal ficariam como feitas.

Não grava nada na OnSafety. As visitas lidas vão para o banco LOCAL do OnSafe (%LOCALAPPDATA%\\OnSafe\\onsafe.db,
veja onsafe/banco.py); depois rode `python atualizar_banco.py <data>` para ver o calendário e o ranking.
Os Excel baixados ficam em %LOCALAPPDATA%\\OnSafe\\coletas
(têm nomes e respostas da equipe, por isso ficam fora da pasta do projeto e do git).

Uso:  python teste_semana.py "DF - OBRA 171C" 2026-12-14
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

from onsafe import banco
from onsafe.coletor import SessaoOnSafety
from onsafe.leitor_auditoria import ler_auditoria
from onsafe.rotina import DIAS, avaliar_semana, segunda_da_semana

PASTA = Path(os.environ.get("LOCALAPPDATA", ".")) / "OnSafe" / "coletas"


def main(nome_obra: str, dia: date):
    seg = segunda_da_semana(dia)
    dom = seg + timedelta(days=6)
    PASTA.mkdir(parents=True, exist_ok=True)
    feitos: list[tuple[date, str]] = []
    visitas_lidas = []

    con = banco.conectar()
    with SessaoOnSafety() as s:
        obras = s.listar_obras()
        banco.registrar_obras(con, obras)  # todas as obras entram no banco, mesmo as sem visita
        # aceita o nome curto ("DF - OBRA 171C") ou o nome completo da lista
        obra = next((v for v, t in obras if t.startswith(nome_obra + " (") or t == nome_obra), None)
        if not obra:
            sys.exit(f"Obra não encontrada: {nome_obra}")
        visitas = [v for v in s.listar_visitas(obra) if seg <= v.inicio.date() <= dom]
        print(f"{nome_obra}: {len(visitas)} visita(s) entre {seg:%d/%m} e {dom:%d/%m}")
        for v in sorted(visitas, key=lambda v: v.inicio):
            arq = PASTA / f"auditoria_{v.id}.xlsx"
            if not arq.exists():  # já baixado antes: não pede de novo à OnSafety
                s.baixar_auditoria(obra, v, arq)
            a = ler_auditoria(arq)
            # guarda a visita no banco local do OnSafe (o arquivo onsafe.db, ao lado das coletas)
            banco.salvar_visita(con, v.id, a.obra or nome_obra, a.executado_por, a.inicio or v.inicio,
                                a.fim or v.fim, a.setores, str(arq), email=v.email, obra_onsafety_id=obra)
            for setor in a.setores_feitos():
                feitos.append((v.inicio.date(), setor))
            visitas_lidas.append({"dia": f"{v.inicio:%d/%m %a}", "tecnico": a.executado_por or v.email,
                                  "setores": a.setores_feitos(), "respostas": a.setores})
            print(f"  {v.inicio:%d/%m %H:%M}  {a.executado_por:<28} {', '.join(a.setores_feitos()) or '(nada)'}")

    print("\nDemandas da semana:")
    linhas = avaliar_semana(seg, feitos)
    for ln in linhas:
        d = ln["demanda"]
        quando = f" (feita {DIAS[ln['quando'].weekday()]} {ln['quando']:%d/%m})" if ln["quando"] else ""
        aviso = "  * ligação a confirmar" if d.confirmar else ""
        print(f"  {DIAS[d.dia_semana]:<8} {d.nome:<42} {ln['situacao']}{quando}{aviso}")
    notas = [ln["nota"] for ln in linhas if ln["nota"] is not None]
    print(f"\nNota da semana (só o que passa pela OnSafety): {sum(notas) / len(notas):.0f}%")

    # guarda o resultado em JSON para o Jarvis montar a tela depois
    saida = PASTA / f"semana_{nome_obra.replace(' ', '')}_{seg:%Y-%m-%d}.json"
    saida.write_text(json.dumps({
        "obra": nome_obra, "semana": f"{seg:%Y-%m-%d}", "visitas": visitas_lidas,
        "demandas": [{"dia": DIAS[ln["demanda"].dia_semana], "demanda": ln["demanda"].nome,
                      "situacao": ln["situacao"], "nota": ln["nota"],
                      "feita_em": ln["quando"].isoformat() if ln["quando"] else None} for ln in linhas],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Resultado salvo em", saida)


if __name__ == "__main__":
    main(sys.argv[1], date.fromisoformat(sys.argv[2]))
