"""
Enche o banco do OnSafe com os relatórios que já estão baixados e mostra o resultado de uma semana.
Não abre a OnSafety: só lê os arquivos de %LOCALAPPDATA%\\OnSafe\\coletas (quem baixa é o teste_semana.py).

Uso:  python atualizar_banco.py 2026-12-14
Saída: o banco em %LOCALAPPDATA%\\OnSafe\\onsafe.db e o painel_<semana>.json para as telas.
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta

from onsafe import banco
from onsafe.leitor_auditoria import ler_auditoria
from onsafe.rotina import segunda_da_semana

PASTA = banco.CAMINHO_PADRAO.parent / "coletas"

ROTULO = {"no_prazo": "no prazo", "atraso": "com atraso", "pendente": "PENDENTE", "a_fazer": "a fazer",
          "sem_marcacao": "marcar à mão", "nao_se_aplica": "não se aplica"}


def main(dia: date):
    con = banco.conectar()

    # 1) cada Excel baixado vira uma visita no banco (o nome do arquivo tem o código da visita)
    novas = 0
    for arq in sorted(PASTA.glob("auditoria_*.xlsx")):
        a = ler_auditoria(arq)
        if not a.inicio or not a.obra:
            print("  ignorado (relatório sem data ou obra):", arq.name)
            continue
        visita_id = arq.stem.removeprefix("auditoria_")
        novas += banco.salvar_visita(con, visita_id, a.obra, a.executado_por, a.inicio, a.fim, a.setores, str(arq))
    total = con.execute("SELECT COUNT(*) FROM visitas").fetchone()[0]
    print(f"Visitas no banco: {total} ({novas} novas)")

    # 2) calcula a semana pedida e o mês dela inteiro
    seg = segunda_da_semana(dia)
    mes_ini = date(seg.year, seg.month, 1)
    mes_fim = date(seg.year + seg.month // 12, seg.month % 12 + 1, 1) - timedelta(days=1)
    n = banco.recalcular(con, min(seg, mes_ini), max(seg + timedelta(days=6), mes_fim))
    print(f"Resultados calculados: {n}\n")

    # 3) mostra e exporta
    painel = banco.exportar_painel(con, seg)
    obras = [o["codigo"] for o in painel["obras"]]
    for titulo, chave in (("SEMANA " + painel["semana"]["inicio"], "semanais"), ("MÊS", "mensais")):
        print(f"{titulo:<52}" + "".join(f"{c:>14}" for c in obras))
        for ln in painel[chave]:
            nome = ln["demanda"][:44] + (" *" if ln["ligacao_a_confirmar"] else "")
            celulas = "".join(f"{ROTULO[ln['obras'][c]['situacao']]:>14}" if c in ln["obras"] else f"{'-':>14}"
                              for c in obras)
            print(f"  {ln['prazo'][5:]} {nome:<46}{celulas}")
        print()
    for titulo, chave in (("Ranking da semana", "ranking_semana"), ("Ranking do mês até hoje", "ranking_mes")):
        print(titulo)
        for r in painel[chave]:
            print(f"  {r['posicao']}º {r['tecnico']:<28} obras {','.join(r['obras']):<10} nota {r['nota']:>5} "
                  f"({r['faixa']}) - {r['no_prazo']} no prazo, {r['atraso']} atraso, {r['pendente']} pendentes")
    print("\n* ligação com a lista da OnSafety ainda a confirmar com o Ismael")

    saida = banco.CAMINHO_PADRAO.parent / f"painel_{seg:%Y-%m-%d}.json"
    saida.write_text(json.dumps(painel, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Painel salvo em", saida)


if __name__ == "__main__":
    main(date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today())
