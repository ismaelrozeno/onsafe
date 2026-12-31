"""
Gera o instalador:  python ferramentas/build.py
Saída: dist/Prumo-Setup-<versão>.exe  (o único arquivo para levar a outro PC)

1) PyInstaller monta o programa (pasta com o .exe + Python embutido) em build/dist/OnSafe
2) Inno Setup empacota essa pasta num instalador que NÃO pede administrador

A coleta usa o Microsoft Edge que já vem no Windows (Playwright, canal msedge): não leva navegador junto,
só o "driver" do Playwright.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BUILD = RAIZ / "build"
DIST = RAIZ / "dist"
SEP = os.pathsep


def versao() -> str:
    texto = (RAIZ / "onsafe" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'VERSAO = "([\d.]+)"', texto).group(1)


def achar_iscc() -> str:
    for p in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
              Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
              Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe"):
        if p.exists():
            return str(p)
    if achado := shutil.which("ISCC"):
        return achado
    sys.exit("Inno Setup não encontrado. Instale com:  winget install JRSoftware.InnoSetup --scope user")


def arquivo_versao(v: str) -> Path:
    """Informações do .exe (Propriedades > Detalhes) — também ajuda o antivírus a confiar no programa."""
    n = ", ".join((v.split(".") + ["0"] * 4)[:4])
    destino = BUILD / "versao_exe.txt"
    destino.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({n}), prodvers=({n})),
  kids=[StringFileInfo([StringTable('041604B0', [
    StringStruct('CompanyName', 'SSMA Direcional DF'),
    StringStruct('FileDescription', 'Performance SST - rotina de segurança do trabalho'),
    StringStruct('FileVersion', '{v}'),
    StringStruct('InternalName', 'OnSafe'),
    StringStruct('OriginalFilename', 'OnSafe.exe'),
    StringStruct('ProductName', 'Performance SST'),
    StringStruct('ProductVersion', '{v}')])]),
    VarFileInfo([VarStruct('Translation', [1046, 1200])])])
""", encoding="utf-8")
    return destino


def conferir_pacote(pasta: Path):
    """Antes de fechar o instalador: os arquivos sem os quais o programa não abre estão lá?"""
    dll = f"python{sys.version_info.major}{sys.version_info.minor}.dll"
    for nome in ("OnSafe.exe", "_internal/" + dll, "_internal/base_library.zip",
                 "_internal/playwright/driver/node.exe", "_internal/recursos/icone.ico"):
        item = pasta / nome
        if not item.is_file() or not item.stat().st_size:
            raise SystemExit(f"Montagem incompleta. Arquivo ausente ou vazio: {nome}")


def main() -> Path:
    if sys.platform != "win32":
        sys.exit("A montagem do instalador requer Windows.")
    v = versao()
    print(f"\n=== Gerando Performance SST {v} ===\n")
    for falta in ("icone.ico", "marca.png"):
        if not (RAIZ / "onsafe" / "recursos" / falta).exists():
            sys.exit(f"Falta onsafe/recursos/{falta}. Gere com:  python ferramentas/icone.py")
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()
    DIST.mkdir(exist_ok=True)

    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--onedir",
        "--name", "OnSafe", "--paths", str(RAIZ),
        "--icon", str(RAIZ / "onsafe" / "recursos" / "icone.ico"),
        "--version-file", str(arquivo_versao(v)),
        "--workpath", str(BUILD / "work"), "--distpath", str(BUILD / "dist"), "--specpath", str(BUILD),
        "--add-data", f"{RAIZ / 'onsafe' / 'recursos'}{SEP}recursos",
        "--add-data", f"{RAIZ / 'CHANGELOG.md'}{SEP}recursos",
        "--collect-data", "customtkinter",
        # o Playwright precisa do "driver" (node + pacote) que vem dentro dele
        "--collect-data", "playwright", "--collect-binaries", "playwright",
        # as telas são importadas só na hora de abrir (app.py)
        "--hidden-import", "onsafe.telas", "--hidden-import", "onsafe.atualizacoes",
        "--hidden-import", "onsafe.coleta", "--hidden-import", "onsafe.nuvem",
        "--hidden-import", "onsafe.entrada", "--hidden-import", "onsafe.bandeja",
        "--hidden-import", "onsafe.notificar", "--hidden-import", "onsafe.sincronia",
        "--hidden-import", "onsafe.usuarios", "--hidden-import", "onsafe.agenda_tst",
        "--hidden-import", "onsafe.agenda_tela", "--hidden-import", "onsafe.gestao",
        # o Robô (só administrador) e a prévia da cópia que ele altera
        "--hidden-import", "onsafe.robo", "--hidden-import", "onsafe.robo_tela", "--hidden-import", "onsafe.previa",
        *(["--hidden-import", "onsafe.robo_nuvem"] if (RAIZ / "onsafe" / "robo_nuvem.py").exists() else []),
        # o ícone perto do relógio: o pystray escolhe o jeito do Windows só na hora
        "--hidden-import", "pystray._win32",
        # os avisos da nuvem (parte da Chloe): entra quando o arquivo existir
        *(["--hidden-import", "onsafe.avisos"] if (RAIZ / "onsafe" / "avisos.py").exists() else []),
        # o pywin32 carrega na hora ao ler datas do cofre do Windows (conta na nuvem)
        "--hidden-import", "win32timezone",
        "--exclude-module", "numpy", "--exclude-module", "pandas",
        str(RAIZ / "onsafe" / "__main__.py"),
    ], cwd=RAIZ, check=True)

    conferir_pacote(BUILD / "dist" / "OnSafe")
    subprocess.run([achar_iscc(), f"/DVersao={v}", "/Q", str(RAIZ / "instalador" / "onsafe.iss")],
                   cwd=RAIZ, check=True)
    instalador = DIST / f"Prumo-Setup-{v}.exe"
    print(f"\nPronto: {instalador}  ({instalador.stat().st_size / 1e6:.1f} MB)")
    return instalador


if __name__ == "__main__":
    main()
