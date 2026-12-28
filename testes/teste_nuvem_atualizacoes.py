"""
Testes da nuvem e das atualizações (rodar na raiz do projeto: python testes/teste_nuvem_atualizacoes.py).
Não grava nada no banco do DP nem no GitHub: só lê, ou usa arquivos temporários.
"""

import json
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from onsafe import atualizador, banco, nuvem  # noqa: E402

ok = 0


def confere(nome, cond):
    global ok
    print(("OK   " if cond else "FALHOU ") + nome)
    if not cond:
        raise SystemExit(1)
    ok += 1


# ── atualizações ──
confere("1.10.0 é mais nova que 1.9.3", atualizador.comparar("1.10.0") > atualizador.comparar("1.9.3"))
confere("v0.2.0 com 'v' na frente", atualizador.comparar("v0.2.0") == (0, 2, 0))
confere("versão estranha não quebra", atualizador.comparar("abc") == (0,))
nov = atualizador.Novidade(versao="9.0.0", instalador="OnSafe-Setup-9.0.0.exe")
confere("Novidade 9.0.0 é mais nova que a instalada", nov.mais_nova)
confere("link do instalador",
        nov.url_instalador.endswith("/onsafe-atualizacoes/releases/download/v9.0.0/OnSafe-Setup-9.0.0.exe"))
# a 0.1.0 já está publicada: o programa instalado (mesma versão) não pode achar que tem novidade.
# Se ainda não tiver nada publicado, o GitHub responde 404 e verificar() volta None, que também é "nada novo".
_nov = atualizador.verificar()
confere("versão publicada igual à instalada: nada novo", _nov is None or not _nov.mais_nova)

# ── ensaio do publicador (não publica nada) ──
with tempfile.TemporaryDirectory() as pasta:
    falso = Path(pasta) / "OnSafe-Setup-0.1.0.exe"
    falso.write_bytes(b"instalador de mentira")
    r = subprocess.run([sys.executable, str(RAIZ / "ferramentas" / "publicar.py"), "--ensaio", "--instalador",
                        str(falso)], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    confere("ensaio do publicador roda", r.returncode == 0)
    portal = json.loads(r.stdout.split("downloads/onsafe.json:\n", 1)[1])
    confere("onsafe.json com o link fixo do site",
            portal["url"].endswith("/onsafe-atualizacoes/releases/latest/download/OnSafe-Setup.exe"))
    # as novidades saem da seção "Próxima versão" do CHANGELOG; o teste pega a 1ª linha "- " de lá
    # (em vez de um texto fixo) para continuar valendo quando o time escreve novidades novas
    _prox = (RAIZ / "CHANGELOG.md").read_text(encoding="utf-8").split("## Próxima versão", 1)[1].split("\n## ", 1)[0]
    _linha = next((x[2:].replace("**", "").strip() for x in _prox.splitlines() if x.startswith("- ")), "")
    confere("onsafe.json com as novidades do CHANGELOG", _linha[:20] in portal["notas"].replace("**", ""))

# ── nuvem ──
# ignore_cleanup_errors: no Windows o SQLite às vezes segura o arquivo um instante depois de fechar
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
    con = banco.conectar(Path(pasta) / "teste.db")
    try:
        # uma visita de mentira na 171C, com a lista do Farol respondida (5 itens conformes)
        banco.salvar_visita(con, "00000000-0000-0000-0000-0000000000aa", "DF - OBRA 171C", "Técnico Teste",
                            datetime(2026, 12, 15, 9, 0), None,
                            {"LV - FAROL – SAÚDE E SEGURANÇA NO TRABALHO": {"Conforme": 5}})
        banco.recalcular(con, date(2026, 12, 14), date(2026, 12, 20), hoje=date(2026, 12, 23))
        p = nuvem.montar_pacote(con, date(2026, 12, 14), date(2026, 12, 20))
    finally:
        con.close()
confere("pacote leva a obra pelo nome", any(o["nome"] == "DF - OBRA 171C" for o in p["obras"]))
confere("pacote leva a visita com as listas", p["visitas"] and p["visitas"][0]["setores"])
confere("pacote leva sim/não (não 0/1)", isinstance(p["demandas"][0]["ativa"], bool))
confere("pacote leva os resultados da semana", any(r["obra"] == "DF - OBRA 171C" for r in p["resultados"]))
json.dumps(p)  # tem que virar JSON sem erro

# o login só dá para testar quando o projeto Supabase do OnSafe existir (o endereço ainda é provisório)
if "PROJETO-ONSAFE" in nuvem.URL:
    print("PULADO o teste de login: o projeto Supabase do OnSafe ainda não foi criado")
else:
    try:
        nuvem.entrar("conta-que-nao-existe@exemplo.invalid", "senha-errada")
        confere("senha errada é recusada", False)
    except nuvem.ErroNuvem as e:
        confere(f"senha errada é recusada com frase simples ({e})", "não conferem" in str(e))
try:
    nuvem.entrar("sem-arroba", "x")
    confere("e-mail sem @ é recusado antes de ir à nuvem", False)
except nuvem.ErroNuvem as e:
    confere("e-mail sem @ é recusado antes de ir à nuvem", "e-mail" in str(e))

print(f"\n{ok} testes passaram.")
