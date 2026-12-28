"""
Aplica as partes 2 e 3 da nuvem do OnSafe (contas com cadastro, LGPD, a sincronia de todos os dados
e as travas da página Usuários).

Faz duas coisas no projeto Supabase do OnSafe:
  1. roda o banco/supabase_02_conta.sql e o supabase_03_usuarios.sql (pode rodar de novo sem estragar);
  2. liga o cadastro pela tela com a regra da senha forte (a mesma da tela: 8 caracteres, maiúscula,
     minúscula, número e símbolo) e sem e-mail de confirmação (o administrador libera a conta).
  Opcional: --admin email@empresa coloca esse e-mail como convidado administrador (a conta já nasce
  liberada como administrador quando a pessoa se cadastrar pela tela).

Precisa do token da conta Supabase que é dona do projeto (Account › Access Tokens), na variável
SUPABASE_ACCESS_TOKEN. O token NUNCA vai para o git nem para o chat.

Uso (na pasta do projeto):
  python ferramentas/aplicar_nuvem.py                  só mostra o que faria (não muda nada)
  python ferramentas/aplicar_nuvem.py --aplicar        aplica de verdade
  python ferramentas/aplicar_nuvem.py --aplicar --admin ismael@empresa.com.br

Só rodar com a aprovação do Ismael: é o banco de produção do OnSafe.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from onsafe import nuvem  # noqa: E402  (o endereço do projeto fica num lugar só)

API = "https://api.supabase.com/v1/projects"
REF = re.match(r"https://([a-z0-9]+)\.supabase\.co", nuvem.URL).group(1)
# nesta ordem: a parte 3 troca uma função que a parte 2 cria
SQLS = [RAIZ / "banco" / "supabase_02_conta.sql", RAIZ / "banco" / "supabase_03_usuarios.sql",
        RAIZ / "banco" / "supabase_04_robo.sql", RAIZ / "banco" / "supabase_05_instrucoes_robo.sql"]

# Configuração do login (Auth) que a tela de cadastro precisa
CONFIG_AUTH = {
    "disable_signup": False,          # deixa criar conta pela tela
    "mailer_autoconfirm": True,       # sem e-mail de confirmação: quem libera é o administrador
    "password_min_length": 8,
    # minúscula : maiúscula : número : símbolo (os mesmos símbolos de nuvem.SIMBOLOS)
    "password_required_characters": ("abcdefghijklmnopqrstuvwxyz:ABCDEFGHIJKLMNOPQRSTUVWXYZ:0123456789:"
                                     + nuvem.SIMBOLOS),
}


def _pedir(metodo: str, caminho: str, **kw):
    import requests

    token = os.environ.get("SUPABASE_ACCESS_TOKEN")
    if not token:
        raise SystemExit("Falta a variável SUPABASE_ACCESS_TOKEN (token da conta dona do projeto).")
    r = requests.request(metodo, f"{API}/{REF}{caminho}", headers={"Authorization": f"Bearer {token}"},
                         timeout=60, **kw)
    if r.status_code == 403:
        raise SystemExit("O token não tem acesso a este projeto (403). "
                         "Use o token da conta dona da organização OnSafe.")
    if r.status_code >= 400:
        raise SystemExit(f"A Supabase recusou ({r.status_code}): {r.text[:300]}")
    return r.json() if r.content else None


def _sql(texto: str):
    return _pedir("POST", "/database/query", json={"query": texto})


def main():
    p = argparse.ArgumentParser(description="Aplica as partes 2 e 3 da nuvem do OnSafe")
    p.add_argument("--aplicar", action="store_true", help="aplica de verdade (sem isto, só mostra)")
    p.add_argument("--admin", help="e-mail que vira administrador ao se cadastrar")
    a = p.parse_args()

    # confere o acesso e mostra como está hoje (nada muda aqui)
    atual = _pedir("GET", "/config/auth")
    print(f"Projeto {REF}: acesso ok.")
    for chave, novo in CONFIG_AUTH.items():
        print(f"  {chave}: {atual.get(chave)!r} -> {novo!r}")
    tem = _sql("select to_regclass('onsafe.registros') is not null as ja")[0]["ja"]
    print(f"  parte 2 do banco: {'já aplicada (roda de novo sem estragar)' if tem else 'ainda não aplicada'}")
    if a.admin:
        print(f"  convite de administrador: {a.admin.strip().lower()}")

    if not a.aplicar:
        print("\nSó mostrei. Para aplicar: --aplicar (com a aprovação do Ismael).")
        return

    for arquivo in SQLS:
        _sql(arquivo.read_text(encoding="utf-8"))
        print(f"Banco: {arquivo.name} aplicado.")
    _pedir("PATCH", "/config/auth", json=CONFIG_AUTH)
    print("Login: cadastro pela tela ligado, com a regra da senha forte.")
    if a.admin:
        email = a.admin.strip().lower().replace("'", "''")  # aspas simples dobradas: o e-mail vai no SQL
        _sql(f"insert into onsafe.convites (email, papel) values ('{email}', 'admin') "
             "on conflict (email) do update set papel = 'admin'")
        print(f"Convite de administrador: {email}. Ao se cadastrar pela tela, a conta já nasce liberada.")


if __name__ == "__main__":
    main()
