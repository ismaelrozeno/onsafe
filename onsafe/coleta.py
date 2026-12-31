"""
Coleta completa: o que o botão "Atualizar" do programa faz.

Passo a passo:
  1. abre a OnSafety (SessaoOnSafety) e grava a lista de obras no banco do computador;
  2. para cada parte ativa das 9 obras do DF (171A, 171B, ... 765), lista as visitas e baixa o
     relatório das visitas da semana escolhida e do mês dela, até hoje. Relatório já baixado antes
     não é baixado de novo (o arquivo fica em %LOCALAPPDATA%\\OnSafe\\coletas), menos o das visitas dos últimos
     dois dias, que ainda pode mudar, e o do período aberto na Agenda por TST;
  3. grava as visitas no banco, recalcula as notas e devolve o painel (banco.exportar_painel);
  4. se a pessoa entrou na nuvem (sessao), manda tudo para o Supabase do Performance SST.
     Se a nuvem falhar, a coleta NÃO se perde: o painel volta com a frase em painel["aviso_nuvem"].

Roda numa thread separada da tela: por isso aqui não tem nada de tkinter. A tela fica sabendo do
andamento pela função `progresso(texto, fração de 0 a 1)`.

Só LÊ a OnSafety (ver coletor.py): nunca salva, exclui ou envia nada lá.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

from onsafe import banco
from onsafe.coletor import ErroOnSafety, LeituraCancelada, SessaoOnSafety, TelaMudou
from onsafe.leitor_auditoria import ler_auditoria
from onsafe.rotina import segunda_da_semana

# Onde ficam os Excel baixados. Têm nomes e dados da equipe: ficam só neste computador, fora do projeto.
PASTA = banco.CAMINHO_PADRAO.parent / "coletas"

Progresso = Callable[[str, float], None]

# A leitura do site vai até aqui na barra. Depois é só calcular e mandar para a nuvem: não dá mais para cancelar.
FIM_LEITURA = 0.88
# O que fica anotado na tabela coletas quando a pessoa cancela. A tela compara com isto para não dizer que falhou.
CANCELADA = "Leitura cancelada"


def _avisar(progresso: Progresso | None, texto: str, fracao: float):
    """Conta para a tela o que está acontecendo. Se a tela der erro ao mostrar, a coleta continua."""
    if progresso is None:
        return
    try:
        progresso(texto, max(0.0, min(1.0, fracao)))
    except Exception:  # noqa: BLE001 — um problema na tela não pode parar a coleta
        pass


def _conferir_parar(parar: threading.Event | None):
    if parar is not None and parar.is_set():
        raise LeituraCancelada


def _periodo(semana: date, hoje: date) -> tuple[date, date, date, date]:
    """As datas da coleta. Devolve (seg, ini_visitas, fim_visitas, fim_prazos):
    - visitas: da primeira data entre a segunda da semana e o dia 1º do mês, até o fim da semana
      ou do mês (o que vier depois), mas nunca depois de hoje;
    - prazos: o mesmo começo, mas indo até o fim da semana/mês, para o calendário mostrar o que falta."""
    seg = segunda_da_semana(semana)
    dom = seg + timedelta(days=6)
    mes_ini = date(seg.year, seg.month, 1)
    mes_fim = date(seg.year + seg.month // 12, seg.month % 12 + 1, 1) - timedelta(days=1)
    ini = min(seg, mes_ini)
    fim_prazos = max(dom, mes_fim)
    return seg, ini, min(fim_prazos, hoje), fim_prazos


def _partes_ativas(con, inicio: date = date.min, fim: date = date.max) -> list[tuple[str, str]]:
    """(código da parte, número interno na OnSafety) das partes ativas, na ordem 171A, 171B, ... 765, mais as que
    o administrador pôs em "Equipe e obras" e têm responsável no período. O número de uma obra do DF ("171") não traz
    de volta as partes desligadas dela: só o código da parte ("171B") traz."""
    from onsafe import gestao
    extras = set()
    if gestao.existe(con):
        extras = {o for o, _, quem, i, f, _ in gestao.escala(con) if quem and i <= fim and f >= inicio}
    return [(r["codigo"] or r["nome"], r["onsafety_id"]) for r in con.execute(
        """SELECT codigo, nome, onsafety_id, ativa, grupo FROM obras
           WHERE onsafety_id IS NOT NULL ORDER BY CAST(grupo AS INTEGER), codigo""")
            if r["ativa"] or r["codigo"] in extras or r["grupo"] in extras - banco.OBRAS_DF]


def _frase_navegador(erro: str) -> str:
    """Troca a mensagem técnica do navegador (em inglês) por uma frase simples para a tela."""
    texto = erro.lower()
    if "closed" in texto or "target" in texto:
        # a leitura é escondida (sem janela): a pessoa não fechou nada, a leitura é que parou
        return "A leitura da OnSafety parou no meio. Clique em Atualizar de novo."
    if "timeout" in texto:
        return "A OnSafety demorou demais para responder. Confira a internet e tente de novo."
    if "executable" in texto or "msedge" in texto:
        return "Não consegui abrir o Microsoft Edge, que o Performance SST usa para ler a OnSafety."
    return "A OnSafety não respondeu como esperado. Tente de novo em alguns minutos."


def precisa_coletar(con, agora: datetime | None = None) -> bool:
    """O programa em segundo plano deve ler a OnSafety agora? (o app.py pergunta a cada 5 minutos)
    Sim em dia útil, das 07:00 às 19:00, se a última leitura (de qualquer computador da equipe:
    a tabela coletas vem pela sincronia) começou há 2 horas ou mais. Feriado não lê."""
    agora = agora or datetime.now()
    if agora.weekday() >= 5 or not 7 <= agora.hour < 19:
        return False
    try:
        if con.execute("SELECT 1 FROM feriados WHERE data = ?", (agora.date().isoformat(),)).fetchone():
            return False
        ultima = con.execute("SELECT MAX(inicio) FROM coletas").fetchone()[0]
    except Exception:  # noqa: BLE001 — banco sem as tabelas ainda: deixa ler
        return True
    if not ultima:
        return True
    try:
        return (agora - datetime.fromisoformat(ultima)).total_seconds() >= 2 * 3600
    except ValueError:
        return True


def atualizar(semana: date, progresso: Progresso | None = None, sessao=None, *,
              parar: threading.Event | None = None, so_obras: set[str] | None = None,
              caminho_banco: Path | str | None = None,
              janela: tuple[date, date] | None = None, renovar: bool = False) -> dict:
    """Baixa as visitas da OnSafety, grava no banco, recalcula e devolve o painel da semana.

    semana:   qualquer dia da semana que a tela está mostrando.
    progresso: função chamada com (frase simples, fração 0..1), ex.: ("Lendo a obra 171C (3 de 27)", 0.15).
    sessao:   nuvem.Sessao de quem entrou; se vier, manda o pacote para a nuvem no fim.
    parar:    sinal do botão Cancelar. Ligado, a leitura para em alguns segundos e sobe LeituraCancelada. As
              visitas já lidas ficam no banco e os relatórios baixados não são baixados de novo; as notas não são
              recalculadas (com metade das obras lidas, as outras apareceriam como "não fez").
    janela:   período aberto na Agenda por TST: busca também as visitas dele. As notas continuam sendo as da semana e
              do mês de `semana`, senão um mês lido pela metade viraria "não fez".
    renovar:  baixa de novo os relatórios da janela, para pegar o que foi corrigido na OnSafety.
    so_obras: só para testes, ex.: {"171C"} lê só essa parte. O programa não usa.

    Erros da OnSafety (login, site fora do ar) sobem como ErroOnSafety, com a frase pronta para a tela.
    Falta de login ou senha errada sobem como coletor.PrecisaLogin (um tipo de ErroOnSafety): a tela
    abre o pedido de e-mail e senha da OnSafety. Tudo roda escondido: nenhuma janela aparece.
    Problema numa visita só (ex.: relatório vazio) não para a coleta: vai em painel["avisos"].
    """
    from playwright.sync_api import Error as ErroNavegador  # TimeoutError do Playwright também é Error

    hoje = date.today()
    seg, ini, fim_visitas, fim_prazos = _periodo(semana, hoje)
    # a entrega feita antes do prazo, na mesma semana, também conta: por isso lê desde a segunda da semana do começo
    ini_visitas = segunda_da_semana(ini)
    if janela:
        ini_visitas = min(ini_visitas, segunda_da_semana(janela[0].replace(day=1)))
        fim_mes = _periodo(janela[1].replace(day=7), hoje)[3]
        fim_visitas = min(hoje, max(fim_visitas, fim_mes, segunda_da_semana(janela[1]) + timedelta(days=6)))
    PASTA.mkdir(parents=True, exist_ok=True)
    con = banco.conectar(caminho_banco)
    # anota o começo da coleta (tabela coletas): a tela pode mostrar "atualizado em ..." e erros antigos
    with con:
        coleta_id = con.execute("INSERT INTO coletas (inicio) VALUES (?)",
                                (datetime.now().isoformat(timespec="seconds"),)).lastrowid
    novas, avisos, erro = 0, [], None
    comeco = time.time()
    try:
        _avisar(progresso, "Abrindo a OnSafety", 0.0)
        try:
            with SessaoOnSafety(parar=parar) as s:
                _avisar(progresso, "Lendo a lista de obras", 0.03)
                banco.registrar_obras(con, s.listar_obras())
                partes = _partes_ativas(con, ini_visitas, fim_visitas)
                if so_obras:
                    partes = [p for p in partes if p[0] in so_obras]
                if not partes:
                    raise ErroOnSafety("A OnSafety não mostrou nenhuma das obras do DF para esta conta.")

                for i, (codigo, obra) in enumerate(partes, start=1):
                    _conferir_parar(parar)
                    # 5% a 85% da barra: a leitura das obras é a parte demorada
                    base = 0.05 + 0.80 * (i - 1) / len(partes)
                    _avisar(progresso, f"Lendo a obra {codigo} ({i} de {len(partes)})", base)
                    visitas = [v for v in s.listar_visitas(obra) if ini_visitas <= v.inicio.date() <= fim_visitas]
                    invalidos = getattr(s, "historicos_invalidos", 0)
                    if invalidos:
                        avisos.append(f"Obra {codigo}: não consegui ler a data de {invalidos} visita(s).")
                    for j, v in enumerate(sorted(visitas, key=lambda v: v.inicio), start=1):
                        _conferir_parar(parar)
                        arq = PASTA / f"auditoria_{v.id}.xlsx"
                        dia = v.inicio.date()
                        baixar = (not arq.exists() or (hoje - dia).days <= 2
                                  or bool(renovar and janela and janela[0] <= dia <= janela[1]))
                        try:
                            if baixar:
                                _avisar(progresso, f"Baixando a visita de {v.inicio:%d/%m} da obra {codigo} "
                                                   f"({j} de {len(visitas)})",
                                        base + 0.80 / len(partes) * (j - 1) / len(visitas))
                                # só troca o arquivo depois de conseguir ler o novo: se falhar, o antigo fica
                                with TemporaryDirectory(dir=PASTA) as tmp:
                                    novo = Path(tmp) / "visita.xlsx"
                                    s.baixar_auditoria(obra, v, novo)
                                    a = ler_auditoria(novo)
                                    novo.replace(arq)
                            else:
                                a = ler_auditoria(arq)
                        except TelaMudou:
                            raise  # vale para todas as visitas: não adianta tentar as outras
                        except ErroOnSafety as e:
                            # problema só nesta visita (ex.: relatório vazio): anota e segue para a próxima
                            avisos.append(f"Obra {codigo}, visita de {v.inicio:%d/%m %H:%M}: {e}")
                            continue
                        except (ValueError, OSError, KeyError, BadZipFile) as e:
                            if not baixar:  # o arquivo guardado estragou: apaga para baixar de novo na próxima vez
                                arq.unlink(missing_ok=True)
                            avisos.append(f"Obra {codigo}, visita de {v.inicio:%d/%m %H:%M}: o relatório "
                                          f"veio com defeito ({type(e).__name__}). Tente atualizar de novo.")
                            continue
                        # salva de novo mesmo se já existia: o relatório pode ter mudado e a data
                        # "última coleta" do painel fica certa
                        if banco.salvar_visita(con, v.id, a.obra or codigo, a.executado_por, a.inicio or v.inicio,
                                               a.fim or v.fim, a.setores, str(arq), email=v.email,
                                               obra_onsafety_id=obra):
                            novas += 1
        except ErroNavegador as e:
            _conferir_parar(parar)  # já ia parar: o erro do navegador não interessa mais
            # erro do navegador (janela fechada, site sem responder): troca por uma frase simples
            raise ErroOnSafety(_frase_navegador(str(e))) from e

        # notas: recalcula a semana e o mês inteiros (o que ainda não venceu fica "pendente")
        _avisar(progresso, "Calculando as notas", FIM_LEITURA)
        banco.recalcular(con, ini, fim_prazos, hoje)
        painel = banco.exportar_painel(con, seg, hoje)
        painel["visitas_novas"] = novas
        painel["avisos"] = avisos
        painel["duracao_s"] = round(time.time() - comeco)

        if sessao is not None:
            _avisar(progresso, "Enviando para a nuvem", 0.94)
            from onsafe import nuvem

            # duas entregas: o pacote da semana (calendário da nuvem) e a sincronia de TODOS os dados
            # (sincronia.py). Uma falhar não impede a outra; a coleta nunca se perde por causa da nuvem.
            for enviar in (lambda: sessao.enviar(nuvem.montar_pacote(con, ini, fim_prazos)),
                           lambda: nuvem.sincronizar(sessao, con)):
                try:
                    enviar()
                except nuvem.ErroNuvem as e:
                    painel.setdefault("aviso_nuvem", str(e))
                except Exception:  # noqa: BLE001 — qualquer outra falha da nuvem também não apaga a coleta
                    painel.setdefault("aviso_nuvem", "Não deu para mandar para a nuvem agora. "
                                                     "Os dados ficaram salvos neste computador.")

        _avisar(progresso, "Pronto", 1.0)
        return painel
    except LeituraCancelada:
        erro = CANCELADA
        raise
    except Exception as e:
        erro = str(e) or type(e).__name__
        raise
    finally:
        # fecha o registro da coleta (com o erro, se houve) e o banco, aconteça o que acontecer
        try:
            with con:
                con.execute("UPDATE coletas SET fim = ?, visitas_novas = ?, erro = ? WHERE id = ?",
                            (datetime.now().isoformat(timespec="seconds"), novas, erro, coleta_id))
        finally:
            con.close()


if __name__ == "__main__":
    # Teste manual: python -m onsafe.coleta 2026-12-21 171C   (sem o código da obra = todas as 27 partes)
    # Não manda para a nuvem; só lê a OnSafety e grava no banco deste computador.
    import sys

    dia = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    filtro = set(sys.argv[2:]) or None
    t0 = time.time()
    p = atualizar(dia, lambda txt, f: print(f"[{f:4.0%}] {txt} ({time.time() - t0:.0f} s)", flush=True),
                  so_obras=filtro)
    print(f"Terminou em {time.time() - t0:.0f} s: {p['visitas_novas']} visitas novas, {len(p['avisos'])} avisos.")
    for a in p["avisos"]:
        print(" -", a)
