"""
Publica uma versão nova do Prumo para todos os computadores:  python ferramentas/publicar.py
(só quando o Ismael aprovar; é o mesmo caminho do Gestão DP)

O que ele faz:
  1. Pega o texto de "## Próxima versão" do CHANGELOG.md (são as novidades que aparecem na página
     Atualizações do programa e no cartão do site)
  2. Sobe o número da versão (correção, melhoria ou mudança grande)
  3. Gera o instalador (ferramentas/build.py, que entra junto com as telas do Jarvis)
  4. Publica o instalador + versao.json no repositório público ismaelrozeno/prumo-atualizacoes
     -> os programas instalados avisam a versão nova na página Atualizações
  5. Atualiza o cartão do Prumo no portal (www.admdf.site › Ferramentas › Segurança do trabalho),
     gravando downloads/onsafe.json no repositório do site (a Vercel publica sozinha)

Ensaio, sem publicar nada (confere o versao.json e o onsafe.json que seriam gravados):
  python ferramentas/publicar.py --ensaio --instalador caminho\\do\\Prumo-Setup.exe
Sem perguntas (para automação):  --tipo correcao|melhoria|grande  [--obrigatoria]  --sim
"""

import argparse
import base64
import hashlib
import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "ferramentas"))

from onsafe import REPO_ATUALIZACOES  # noqa: E402

INIT = RAIZ / "onsafe" / "__init__.py"
CHANGELOG = RAIZ / "CHANGELOG.md"
PROXIMA = "## Próxima versão"
# Nome fixo: o link ".../releases/latest/download/Prumo-Setup.exe" baixa sempre a versão mais nova
INSTALADOR_FIXO = "Prumo-Setup.exe"
# O programa se chamava OnSafe: links antigos (cartão do site, favoritos) ainda pedem este nome
INSTALADOR_ANTIGO = "OnSafe-Setup.exe"
URL_DOWNLOAD = f"https://github.com/{REPO_ATUALIZACOES}/releases/latest/download/{INSTALADOR_FIXO}"
# Site do DP: o cartão do Prumo em Ferramentas.html (feito pelo Jarvis) lê este arquivo.
# Enquanto o "url" dele estiver vazio, o cartão mostra "Em breve".
REPO_PORTAL = "ismaelrozeno/portaldpissell"
JSON_PORTAL = "downloads/onsafe.json"
TIPOS = {"correcao": "Correção (ex.: 1.2.0 → 1.2.1)", "melhoria": "Melhoria (ex.: 1.2.0 → 1.3.0)",
         "grande": "Mudança grande (ex.: 1.2.0 → 2.0.0)"}


def rodar(*cmd, checar=True, capturar=False):
    r = subprocess.run(cmd, cwd=RAIZ, text=True, capture_output=capturar, encoding="utf-8")
    if checar and r.returncode:
        raise SystemExit(f"\nERRO ao rodar: {' '.join(cmd)}\n{r.stderr or ''}")
    return r


def secao_proxima(texto: str) -> str:
    """O que está escrito embaixo de "## Próxima versão" no CHANGELOG.md."""
    m = re.search(rf"^{PROXIMA}\s*\n(.*?)(?=^## |\Z)", texto, flags=re.S | re.M)
    return m.group(1).strip() if m else ""


def historico(texto: str) -> list[dict]:
    """Versões já publicadas no CHANGELOG, a mais nova primeiro (a página Atualizações mostra a lista)."""
    itens = re.findall(r"^## (\d+\.\d+\.\d+) — (\S+)\s*\n(.*?)(?=^## |\Z)", texto, flags=re.S | re.M)
    return [{"versao": v, "data": d, "notas": n.strip()} for v, d, n in itens][:20]


def fechar_changelog(texto: str, nova: str, notas: str, hoje: str) -> str:
    """"Próxima versão" fica vazia no alto e as notas viram a versão nova logo abaixo.
    (lambda: assim uma barra "\\" escrita nas notas não é lida como comando do re.sub)"""
    return re.sub(rf"^{PROXIMA}\s*\n.*?(?=^## |\Z)", lambda _: f"{PROXIMA}\n\n## {nova} — {hoje}\n\n{notas}\n\n",
                  texto, count=1, flags=re.S | re.M)


def conferir_codigo_em_dia():
    """O robô também publica, a partir do código guardado no GitHub. Publicar daqui sem as mudanças dele
    apagaria o que ele fez em todos os computadores. Sem a pasta .git ainda não existe código no GitHub."""
    if not (RAIZ / ".git").exists():
        return
    rodar("git", "fetch", "origin", "main", capturar=True)
    if rodar("git", "merge-base", "--is-ancestor", "origin/main", "HEAD", checar=False).returncode:
        raise SystemExit("O robô (ou outra pessoa) publicou mudanças que não estão nesta pasta.\n"
                         "Puxe o código antes (Controle do Código-Fonte › ⋯ › Pull) e publique de novo.")


def subir(v: str, tipo: str) -> str:
    a, b, c = (int(x) for x in v.split("."))
    return {"correcao": f"{a}.{b}.{c + 1}", "melhoria": f"{a}.{b + 1}.0", "grande": f"{a + 1}.0.0"}[tipo]


def ja_publicada(v: str) -> bool:
    return rodar("gh", "release", "view", f"v{v}", "--repo", REPO_ATUALIZACOES,
                 checar=False, capturar=True).returncode == 0


def montar_versao_json(nova: str, notas: str, instalador: Path, obrigatoria: bool, changelog: str) -> dict:
    """O versao.json que o programa instalado lê para saber se tem versão nova (onsafe/atualizador.py)."""
    return {"versao": nova, "data": date.today().strftime("%d/%m/%Y"), "notas": notas,
            "instalador": instalador.name, "sha256": hashlib.sha256(instalador.read_bytes()).hexdigest(),
            "obrigatoria": obrigatoria, "historico": historico(changelog)}


def montar_json_portal(info: dict, tamanho: int) -> dict:
    """O downloads/onsafe.json do site: o cartão mostra a versão, a data, o tamanho, as novidades e o link."""
    return {"versao": info["versao"], "data": info["data"], "notas": info["notas"], "url": URL_DOWNLOAD,
            "tamanho_mb": round(tamanho / 1e6, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tipo", choices=TIPOS)
    ap.add_argument("--obrigatoria", action="store_true")
    ap.add_argument("--sim", action="store_true", help="não pede confirmação")
    ap.add_argument("--ensaio", action="store_true", help="só mostra o que seria gravado; não publica nada")
    ap.add_argument("--instalador", type=Path, help="no ensaio: um instalador já gerado")
    ap.add_argument("--sem-site", action="store_true",
                    help="não grava o downloads/onsafe.json no portal (só mostra; vai por PR)")
    args = ap.parse_args()

    texto = CHANGELOG.read_text(encoding="utf-8")
    notas = secao_proxima(texto)
    if not notas:
        raise SystemExit(f'Escreva o que mudou em "{PROXIMA}" no CHANGELOG.md antes de publicar.')
    atual = re.search(r'VERSAO = "([\d.]+)"', INIT.read_text(encoding="utf-8")).group(1)

    if args.ensaio:
        # Ensaio: não sobe número, não gera, não grava no GitHub. Só mostra os dois arquivos.
        if not args.instalador or not args.instalador.exists():
            raise SystemExit("No ensaio, passe --instalador com um arquivo que exista.")
        info = montar_versao_json(atual, notas, args.instalador, args.obrigatoria, texto)
        print("versao.json:\n" + json.dumps(info, ensure_ascii=False, indent=2))
        print("\ndownloads/onsafe.json:\n" + json.dumps(montar_json_portal(info, args.instalador.stat().st_size),
                                                       ensure_ascii=False, indent=2))
        return

    conferir_codigo_em_dia()
    import build  # gera o instalador (PyInstaller + Inno Setup); entra junto com as telas do programa

    rodar("gh", "auth", "status", capturar=True)  # falha cedo se o GitHub não estiver logado
    if not ja_publicada(atual):
        nova = atual  # primeira publicação desta versão
    else:
        tipo = args.tipo or list(TIPOS)[0]
        nova = subir(atual, tipo)
    print(f"\nVersão {nova}{' (OBRIGATÓRIA)' if args.obrigatoria else ''}\n{notas}\n")
    if not args.sim and not input("Publicar para todos os computadores? [s/N]: ").strip().lower().startswith("s"):
        raise SystemExit("Cancelado.")

    # 1) número da versão + CHANGELOG (guarda o original para desfazer se algo falhar)
    originais = {p: p.read_text(encoding="utf-8") for p in (INIT, CHANGELOG)}
    hoje = date.today().strftime("%d/%m/%Y")
    novo_log = fechar_changelog(texto, nova, notas, hoje)
    try:
        INIT.write_text(re.sub(r'VERSAO = "[\d.]+"', f'VERSAO = "{nova}"', originais[INIT]), encoding="utf-8")
        CHANGELOG.write_text(novo_log, encoding="utf-8")
        instalador = build.main()
    except BaseException:
        for p, t in originais.items():
            p.write_text(t, encoding="utf-8")
        print("\nFalhou ao gerar: nada foi publicado e os arquivos voltaram como estavam.")
        raise

    # 2) versao.json + release pública (com versão no nome, para o programa, e com nome fixo, para o site)
    info = montar_versao_json(nova, notas, instalador, args.obrigatoria, novo_log)
    arq_json = build.DIST / "versao.json"
    arq_json.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    fixo = build.DIST / INSTALADOR_FIXO
    antigo = build.DIST / INSTALADOR_ANTIGO
    shutil.copyfile(instalador, fixo)
    shutil.copyfile(instalador, antigo)
    rodar("gh", "release", "create", f"v{nova}", str(instalador), str(fixo), str(arq_json), str(antigo),
          "--repo", REPO_ATUALIZACOES, "--title", f"Performance SST {nova}", "--notes", notas, "--latest")
    print(f"\n✓ Versão {nova} publicada! Os computadores veem a atualização na página Atualizações.")
    if (RAIZ / ".git").exists():
        print("  FALTA mandar o código desta versão para o GitHub (Commit e Push na main). Até lá, o robô fica parado.")

    # 3) cartão no site do DP
    if args.sem_site:
        dados = montar_json_portal(info, instalador.stat().st_size)
        (build.DIST / "onsafe.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")
        print(f"\nSite não alterado. O {JSON_PORTAL} ficou em {build.DIST / 'onsafe.json'}")
        return
    atualizar_portal(info, instalador.stat().st_size)


def atualizar_portal(info: dict, tamanho: int):
    """Grava downloads/onsafe.json direto no GitHub do portal. A Vercel republica o site em 1 ou 2 minutos."""
    dados = montar_json_portal(info, tamanho)
    conteudo = base64.b64encode((json.dumps(dados, ensure_ascii=False, indent=2) + "\n").encode()).decode()
    atual = rodar("gh", "api", f"repos/{REPO_PORTAL}/contents/{JSON_PORTAL}", "--jq", ".sha",
                  checar=False, capturar=True)
    campos = ["-f", f"message=Prumo {info['versao']} no cartão de Segurança do trabalho",
              "-f", f"content={conteudo}"]
    if atual.returncode == 0:
        campos += ["-f", f"sha={atual.stdout.strip()}"]
    r = rodar("gh", "api", "-X", "PUT", f"repos/{REPO_PORTAL}/contents/{JSON_PORTAL}", *campos,
              checar=False, capturar=True)
    if r.returncode:
        print(f"\n⚠ O programa foi publicado, mas o site não foi atualizado:\n{r.stderr}")
    else:
        print("✓ Site do DP atualizado (www.admdf.site › Ferramentas › Segurança do trabalho).")


if __name__ == "__main__":
    main()
