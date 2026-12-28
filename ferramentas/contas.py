"""
Contas do OnSafe (só para o administrador).

O OnSafe tem login próprio, separado do Portal do DP: ninguém se cadastra sozinho; o administrador
cria a conta aqui e já coloca a pessoa na equipe (tabela onsafe.equipe).

Uso (na pasta do projeto):
  python ferramentas/contas.py criar fulano@direcional.com.br "Fulano de Tal" [--admin]
  python ferramentas/contas.py listar
  python ferramentas/contas.py desligar fulano@direcional.com.br     (tira o acesso sem apagar)
  python ferramentas/contas.py religar  fulano@direcional.com.br

A senha é digitada escondida no terminal (ou, com --provisoria, o programa sorteia uma e mostra só
no terminal). A pessoa troca no primeiro acesso.

Precisa da chave de administrador do projeto (service_role), que NUNCA vai para o git nem para o
programa dos usuários: fica no arquivo .env da pasta do projeto, na linha
  ONSAFE_SUPABASE_SERVICE=...
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from onsafe import nuvem  # noqa: E402  (o endereço do projeto fica num lugar só)


def _chave_admin() -> str:
    """Lê a chave service_role do ambiente ou do .env (nunca do código)."""
    chave = os.environ.get("ONSAFE_SUPABASE_SERVICE")
    env = RAIZ / ".env"
    if not chave and env.exists():
        for linha in env.read_text(encoding="utf-8").splitlines():
            if linha.startswith("ONSAFE_SUPABASE_SERVICE="):
                chave = linha.split("=", 1)[1].strip().strip('"')
    if not chave:
        raise SystemExit("Falta a chave ONSAFE_SUPABASE_SERVICE no arquivo .env da pasta do projeto.")
    return chave


def _pedir(metodo: str, caminho: str, **kw):
    """Pedido com a chave de administrador. Com esquema "onsafe" quando é tabela (/rest/)."""
    import requests

    chave = _chave_admin()
    cab = {"apikey": chave, "Authorization": f"Bearer {chave}"}
    if caminho.startswith("/rest/"):
        cab["Content-Profile" if metodo != "GET" else "Accept-Profile"] = nuvem.ESQUEMA
        cab["Prefer"] = "return=representation,resolution=merge-duplicates"
    r = requests.request(metodo, f"{nuvem.URL}{caminho}", headers=cab, timeout=30, **kw)
    if r.status_code >= 400:
        raise SystemExit(f"A nuvem recusou ({r.status_code}): {r.text[:300]}")
    return r.json() if r.content else None


def _achar_usuario(email: str) -> dict | None:
    """Procura a conta pelo e-mail (a lista do login vem em páginas)."""
    pagina = 1
    while True:
        r = _pedir("GET", f"/auth/v1/admin/users?page={pagina}&per_page=200")
        usuarios = r.get("users", []) if isinstance(r, dict) else r
        for u in usuarios:
            if (u.get("email") or "").lower() == email:
                return u
        if len(usuarios) < 200:
            return None
        pagina += 1


def _senha_sorteada() -> str:
    """Senha provisória forte, com a MESMA regra da tela (maiúscula, minúscula, número e símbolo)."""
    return nuvem.gerar_senha_provisoria()


def criar(email: str, nome: str, admin: bool, provisoria: bool):
    email = email.strip().lower()
    if provisoria:
        senha = _senha_sorteada()
    else:
        senha = getpass.getpass(f"Senha para {email} (não aparece ao digitar): ")
        if senha != getpass.getpass("Repita a senha: "):
            raise SystemExit("As senhas não são iguais.")
    falta = nuvem.conferir_senha(senha, email, nome)  # a mesma regra da tela de cadastro
    if falta:
        raise SystemExit("Senha fraca. Falta: " + ", ".join(falta) + ".")
    u = _achar_usuario(email)
    if u:
        # a conta já existe no login: só troca a senha
        _pedir("PUT", f"/auth/v1/admin/users/{u['id']}", json={"password": senha})
    else:
        # email_confirm: a conta já nasce confirmada (não depende de e-mail de confirmação)
        u = _pedir("POST", "/auth/v1/admin/users", json={"email": email, "password": senha, "email_confirm": True})
    _pedir("POST", "/rest/v1/equipe?on_conflict=usuario",
           json={"usuario": u["id"], "nome": nome, "papel": "admin" if admin else "membro", "ativo": True})
    print(f"Conta pronta: {email} ({'admin' if admin else 'membro'}).")
    if provisoria:
        print(f"Senha provisória (passe pessoalmente, não por chat): {senha}")


def listar():
    for e in _pedir("GET", "/rest/v1/equipe?select=usuario,nome,papel,ativo&order=nome"):
        print(f"{'ativo   ' if e['ativo'] else 'desligado'}  {e['papel']:<6}  {e['nome']}")


def ligar(email: str, ativo: bool):
    u = _achar_usuario(email.strip().lower())
    if not u:
        raise SystemExit("Não achei essa conta.")
    _pedir("PATCH", f"/rest/v1/equipe?usuario=eq.{u['id']}", json={"ativo": ativo})
    print("Acesso religado." if ativo else "Acesso tirado (a conta continua guardada).")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Contas do OnSafe (administrador)")
    sub = p.add_subparsers(dest="acao", required=True)
    c = sub.add_parser("criar")
    c.add_argument("email")
    c.add_argument("nome")
    c.add_argument("--admin", action="store_true")
    c.add_argument("--provisoria", action="store_true", help="sorteia a senha e mostra no terminal")
    sub.add_parser("listar")
    for nome in ("desligar", "religar"):
        sub.add_parser(nome).add_argument("email")
    a = p.parse_args()
    if a.acao == "criar":
        criar(a.email, a.nome, a.admin, a.provisoria)
    elif a.acao == "listar":
        listar()
    else:
        ligar(a.email, a.acao == "religar")
