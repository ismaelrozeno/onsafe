"""
Testes da coleta completa (onsafe/coleta.py), sem abrir a OnSafety de verdade.
Rodar na raiz do projeto: python testes/teste_coleta.py

A OnSafety é trocada por uma "falsa" (classe abaixo) que devolve obras e visitas inventadas.
O banco e a pasta dos relatórios são temporários: nada do computador de verdade é tocado.
"""

import sys
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from onsafe import coleta, nuvem  # noqa: E402
from onsafe.coletor import ErroOnSafety, LeituraCancelada, PrecisaLogin, Visita  # noqa: E402
from onsafe.leitor_auditoria import Auditoria  # noqa: E402

ok = 0


def confere(nome, cond):
    global ok
    print(("OK   " if cond else "FALHOU ") + nome)
    if not cond:
        raise SystemExit(1)
    ok += 1


# ── a OnSafety falsa ──
OBRAS = [("id-171c", "DF - OBRA 171C (CANARIO)"), ("id-765c", "DF - OBRA 765C (FRONTEIRAS)"),
         ("id-999", "GO - OBRA 999 (FORA DO DF)")]
VISITAS = {
    "id-171c": [Visita("v3", datetime(2026, 12, 22, 9), datetime(2026, 12, 22, 11), "a@x.com"),
                Visita("v2", datetime(2026, 12, 2, 9), datetime(2026, 12, 2, 11), "a@x.com"),
                Visita("v1", datetime(2026, 11, 20, 9), datetime(2026, 11, 20, 11), "a@x.com")],  # fora do mês
    "id-765c": [Visita("v4", datetime(2026, 12, 21, 8), datetime(2026, 12, 21, 9), "b@x.com")],
    "id-999": [Visita("v9", datetime(2026, 12, 21, 8), datetime(2026, 12, 21, 9), "c@x.com")],
}
baixadas = []          # quais visitas a falsa "baixou"
falhar_login = False   # simula a OnSafety pedindo login e ninguém entrando
visita_ruim = None     # simula uma visita com relatório vazio


class OnSafetyFalsa:
    def __init__(self, parar=None):
        pass

    def __enter__(self):
        if falhar_login:
            # o mesmo erro do coletor de verdade quando não tem login salvo
            raise PrecisaLogin("Para ler a OnSafety, entre com o e-mail e a senha da OnSafety em Configurações.")
        return self

    def __exit__(self, *_):
        pass

    def listar_obras(self):
        return OBRAS

    def listar_visitas(self, obra):
        return VISITAS[obra]

    def baixar_auditoria(self, obra, v, destino):
        if v.id == visita_ruim:
            raise ErroOnSafety("A OnSafety não marcou nenhum setor nessa visita; o relatório viria vazio.")
        baixadas.append(v.id)
        destino.write_text(v.id)  # o "relatório" falso guarda só o id da visita
        return destino


def ler_falso(arq):
    vid = Path(arq).read_text()
    v = next(x for lista in VISITAS.values() for x in lista if x.id == vid)
    return Auditoria(obra="", executado_por="Técnico Teste", inicio=v.inicio, fim=v.fim,
                     setores={"LV - Andaimes": {"Conforme": 3}})


class NuvemFalsa:
    def __init__(self, erro=None):
        self.erro, self.pacotes = erro, []

    def enviar(self, pacote):
        if self.erro:
            raise self.erro
        self.pacotes.append(pacote)
        return {"visitas": len(pacote["visitas"])}

    # a sincronia (sincronia.py) também roda no fim da coleta: baixa e grava os registros
    def baixar_registros(self, desde, lote=1000):
        if self.erro:
            raise self.erro
        return []

    def gravar_registros(self, itens, lote=500):
        self.registros = list(itens)


coleta.SessaoOnSafety = OnSafetyFalsa
coleta.ler_auditoria = ler_falso
tmp = Path(tempfile.mkdtemp())
coleta.PASTA = tmp / "coletas"
BANCO = tmp / "teste.db"
SEMANA = date(2026, 12, 23)  # quarta: a semana vai de 21 a 27/12 e o mês é dezembro

# ── 1ª coleta: baixa as visitas da semana e do mês, só das obras do DF ──
passos = []
p = coleta.atualizar(SEMANA, lambda t, f: passos.append((t, f)), caminho_banco=BANCO)
confere("baixou só visitas do mês, das obras do DF", sorted(baixadas) == ["v2", "v3", "v4"])
confere("visita de novembro ficou de fora", "v1" not in baixadas)
confere("3 visitas novas", p["visitas_novas"] == 3)
confere("frase 'Lendo a obra 171C (1 de 2)'", any(t == "Lendo a obra 171C (1 de 2)" for t, _ in passos))
confere("frase 'Lendo a obra 765C (2 de 2)'", any(t == "Lendo a obra 765C (2 de 2)" for t, _ in passos))
confere("barra só anda para frente e termina em 1", [f for _, f in passos] == sorted(f for _, f in passos)
        and passos[-1] == ("Pronto", 1.0))
confere("painel da semana certa", p["semana"] == {"inicio": "2026-12-21", "fim": "2026-12-27"})
confere("painel tem as 2 obras do DF", sorted(o["codigo"] for o in p["obras"]) == ["171C", "765C"])
confere("sem nuvem: sem aviso_nuvem", "aviso_nuvem" not in p)

# ── 2ª coleta: relatório já baixado não é baixado de novo ──
baixadas.clear()
p = coleta.atualizar(SEMANA, caminho_banco=BANCO)
confere("2ª coleta não baixa nada de novo", baixadas == [] and p["visitas_novas"] == 0)

baixadas.clear()
dezembro = (date(2026, 12, 1), date(2026, 12, 31))
coleta.atualizar(SEMANA, caminho_banco=BANCO, janela=dezembro, renovar=True)
confere("a agenda baixa de novo o período dela", sorted(baixadas) == ["v2", "v3", "v4"])
baixadas.clear()
coleta.atualizar(SEMANA, caminho_banco=BANCO, janela=(date(2026, 12, 21), date(2026, 12, 21)), renovar=True)
confere("a agenda não baixa de novo o que está fora do período", baixadas == ["v4"])
visita_ruim = "v2"
coleta.atualizar(SEMANA, caminho_banco=BANCO, janela=dezembro, renovar=True)
confere("falha mantém o relatório anterior", (coleta.PASTA / "auditoria_v2.xlsx").read_text() == "v2")
visita_ruim = None

# ── nuvem ──
n = NuvemFalsa()
p = coleta.atualizar(SEMANA, sessao=n, caminho_banco=BANCO)
confere("com sessão: mandou 1 pacote para a nuvem", len(n.pacotes) == 1 and "aviso_nuvem" not in p)
confere("pacote leva as visitas do mês", sorted(v["id"] for v in n.pacotes[0]["visitas"]) == ["v2", "v3", "v4"])
confere("no fim da coleta, a sincronia subiu as visitas para a nuvem",
        {r["chave"] for r in n.registros if r["tabela"] == "visitas"} == {"v2", "v3", "v4"})
p = coleta.atualizar(SEMANA, sessao=NuvemFalsa(nuvem.ErroNuvem("Sem conexão com a nuvem (internet).")),
                     caminho_banco=BANCO)
confere("nuvem fora: coleta volta com aviso_nuvem", p.get("aviso_nuvem") == "Sem conexão com a nuvem (internet).")
p = coleta.atualizar(SEMANA, sessao=NuvemFalsa(RuntimeError("x")), caminho_banco=BANCO)
confere("erro estranho da nuvem também vira aviso", "Os dados ficaram salvos" in p.get("aviso_nuvem", ""))

# ── problemas ──
p = coleta.atualizar(SEMANA, lambda t, f: 1 / 0, caminho_banco=BANCO)
confere("erro na tela (progresso) não para a coleta", p["semana"]["inicio"] == "2026-12-21")

VISITAS["id-765c"].append(Visita("v5", datetime(2026, 12, 22, 8), datetime(2026, 12, 22, 9), "b@x.com"))
visita_ruim = "v5"
p = coleta.atualizar(SEMANA, caminho_banco=BANCO)
confere("visita com relatório vazio vira aviso e a coleta segue",
        len(p["avisos"]) == 1 and "765C" in p["avisos"][0])

falhar_login = True
try:
    coleta.atualizar(SEMANA, caminho_banco=BANCO)
    confere("sem login: ErroOnSafety", False)
except PrecisaLogin as e:
    confere("sem login: PrecisaLogin com frase pronta", "senha da OnSafety" in str(e))
    confere("PrecisaLogin também é ErroOnSafety (a tela antiga continua pegando)", isinstance(e, ErroOnSafety))

con = coleta.banco.conectar(BANCO)
ultima = con.execute("SELECT fim, erro FROM coletas ORDER BY id DESC LIMIT 1").fetchone()
confere("coleta com erro fica anotada no banco", ultima["fim"] and "senha" in ultima["erro"])
confere("coletas boas ficam sem erro",
        con.execute("SELECT COUNT(*) FROM coletas WHERE erro IS NULL AND fim IS NOT NULL").fetchone()[0] == 10)
con.close()

# ── botão Cancelar ──
falhar_login, visita_ruim = False, None
BANCO2, coleta.PASTA = tmp / "cancelar.db", tmp / "coletas2"
parar, passos = threading.Event(), []
baixadas.clear()


def cancela_na_2a_visita(texto, fracao):
    passos.append(texto)
    if "(2 de 2) " in texto + " " and texto.startswith("Baixando"):
        parar.set()  # como o clique: chega no meio do download da 2ª visita da 1ª obra


n = NuvemFalsa()
try:
    coleta.atualizar(SEMANA, cancela_na_2a_visita, sessao=n, parar=parar, caminho_banco=BANCO2)
    confere("cancelar: sobe LeituraCancelada", False)
except LeituraCancelada as e:
    confere("cancelar: sobe LeituraCancelada, que não é erro da OnSafety", not isinstance(e, ErroOnSafety))
confere("cancelar: não começou a 2ª obra", baixadas == ["v2", "v3"] and not any("765C" in t for t in passos))
confere("cancelar: não calculou nem mandou para a nuvem", "Calculando as notas" not in passos and not n.pacotes)
con = coleta.banco.conectar(BANCO2)
confere("cancelar: o que já foi lido ficou no banco",
        {r[0] for r in con.execute("SELECT id FROM visitas")} == {"v2", "v3"})
r = con.execute("SELECT * FROM coletas").fetchone()
confere("cancelar: fica anotado como cancelada", r["fim"] and r["erro"] == coleta.CANCELADA)
con.execute("UPDATE coletas SET inicio = '2026-12-23T09:30:00'")
con.commit()
confere("cancelar: a busca sozinha não recomeça logo em seguida",
        not coleta.precisa_coletar(con, datetime(2026, 12, 23, 10)))
con.close()
baixadas.clear()
p = coleta.atualizar(SEMANA, parar=threading.Event(), caminho_banco=BANCO2)
confere("depois de cancelar: a próxima só baixa o que faltou", sorted(baixadas) == ["v4", "v5"])

# ── frases dos erros do navegador ──
confere("leitura parou (sem falar de janela, que agora é escondida)",
        "parou no meio" in coleta._frase_navegador("Target page, context or browser has been closed"))
confere("demora", "demorou" in coleta._frase_navegador("Timeout 30000ms exceeded."))

# ── busca sozinha em segundo plano: precisa_coletar ──
con = coleta.banco.conectar(BANCO)
dia_util = datetime(2026, 12, 23, 10)  # quarta, 10:00
con.execute("DELETE FROM coletas")
con.execute("INSERT OR REPLACE INTO feriados (data, nome) VALUES ('2026-12-25', 'Natal')")
con.commit()
confere("nunca leu: precisa ler", coleta.precisa_coletar(con, dia_util))
con.execute("INSERT INTO coletas (inicio) VALUES ('2026-12-23T09:00:00')")
con.commit()
confere("leu há 1 hora: ainda não", not coleta.precisa_coletar(con, dia_util))
confere("leu há 2 horas: lê de novo", coleta.precisa_coletar(con, datetime(2026, 12, 23, 11)))
confere("antes das 7:00 não lê", not coleta.precisa_coletar(con, datetime(2026, 12, 23, 6, 59)))
confere("das 19:00 em diante não lê", not coleta.precisa_coletar(con, datetime(2026, 12, 23, 19)))
confere("sábado não lê", not coleta.precisa_coletar(con, datetime(2026, 12, 26, 12)))
confere("feriado não lê", not coleta.precisa_coletar(con, datetime(2026, 12, 25, 12)))  # Natal
con.close()

print(f"\n{ok} testes passaram.")
