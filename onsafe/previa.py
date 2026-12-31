"""
Prévia da IA do SESMT: abre o Performance SST ALTERADO (a cópia) sem tocar em nada real.

--previa <pasta>                    abre a janela para a pessoa ver como ficou
--previa-conferir <pasta> <saída>   passa por todas as telas no claro e no escuro e escreve os erros em <saída>

Usa uma cópia do banco numa pasta temporária. Fica desligado: conta, nuvem, OnSafety, atualização, ícone perto do
relógio e "abrir junto com o Windows".
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path


def _preparar(pasta: Path) -> Path:
    """Troca as pastas e faz o Python carregar o onsafe da cópia (funciona também no OnSafe.exe)."""
    temp = Path(tempfile.mkdtemp(prefix="onsafe-previa-"))
    (temp / "OnSafe").mkdir()
    real = Path(os.environ.get("LOCALAPPDATA", ".")) / "OnSafe"
    if (real / "onsafe.db").exists():
        de = sqlite3.connect(f"file:{(real / 'onsafe.db').as_posix()}?mode=ro", uri=True)
        para = sqlite3.connect(temp / "OnSafe" / "onsafe.db")
        de.backup(para)
        de.close()
        para.close()
    if (real / "config.json").exists():
        shutil.copy2(real / "config.json", temp / "OnSafe" / "config.json")
    os.environ["LOCALAPPDATA"] = str(temp)
    for m in [m for m in sys.modules if m == "onsafe" or m.startswith("onsafe.")]:
        del sys.modules[m]
    sys.path.insert(0, str(pasta))
    sys.dont_write_bytecode = True
    return temp


def _app(pasta: Path, erros: list[str]):
    import onsafe
    if Path(onsafe.__file__).resolve().parent != (pasta / "onsafe").resolve():
        raise RuntimeError("a prévia carregou o programa instalado em vez da cópia")
    from onsafe import comum
    comum.recurso = lambda nome: (pasta / "CHANGELOG.md" if nome == "CHANGELOG.md"
                                  else pasta / "onsafe" / "recursos" / nome)
    comum.criar_evento_mostrar = lambda: None
    comum.definir_inicia_com_windows = lambda ligar: True
    anotar = comum.registrar_erro

    def registrar(exc=None, contexto=""):
        erros.append(f"[{contexto}] " + ("".join(traceback.format_exception(exc)) if exc else traceback.format_exc()))
        return anotar(exc, contexto)
    comum.registrar_erro = registrar

    from onsafe import atualizador, coletor, nuvem
    aviso = "Isto é só a prévia: aqui nada vai para a nuvem."

    def sem_nuvem(*_, **__):
        raise nuvem.ErroNuvem(aviso)
    nuvem._pedir = sem_nuvem
    nuvem._ler_cofre = lambda: None
    nuvem._salvar_cofre = nuvem._apagar_cofre = lambda *_: None
    nuvem.sincronizar = lambda *_: None
    coletor.ler_login = lambda: None
    coletor.salvar_login = coletor.apagar_login = lambda *_: None

    def sem_onsafety(*_, **__):
        raise coletor.ErroOnSafety("Isto é só a prévia: a OnSafety fica desligada.")
    coletor.testar_login = sem_onsafety
    atualizador.verificar = lambda: None

    class SessaoPrevia:
        nome, email, papel, funcao = "Prévia", "previa@prumo.local", "admin", "Administração"
        precisa_aceitar = senha_provisoria = False
        versao_aceita = getattr(nuvem, "VERSAO_TERMOS", "")

        def cadastros(self):
            return []

        def __getattr__(self, _nome):
            return sem_nuvem

    from onsafe import app as modulo

    class AppPrevia(modulo.App):
        def _ligar_bandeja(self):
            return None

        def _registrar_inicio(self):
            pass

        def abrir_conta(self, modo="conferir", aviso=""):
            self._ciclo_ligado = True  # sem a volta de fundo
            self._entrou_na_conta(SessaoPrevia())

        def coletar(self, auto=False):
            self.status("Isto é só a prévia: a busca na OnSafety fica desligada.", modulo.T.OBRIG)

        def sincronizar(self):
            pass

        def abrir_robo(self):
            self.status("Isto é só a prévia: a IA do SESMT fica na janela de verdade.", modulo.T.OBRIG)

        def sair_da_conta(self):
            self.status("Isto é só a prévia: a conta fica desligada.", modulo.T.OBRIG)

        def report_callback_exception(self, tipo, valor, rastro):
            erros.append("".join(traceback.format_exception(tipo, valor, rastro)))

    return AppPrevia, modulo


def _passear(app, erros: list[str]):
    """Abre cada tela nos dois modos."""
    for modo in ("escuro", "claro") if app.cfg.get("tema") != "escuro" else ("claro", "escuro"):
        for chave in list(app.paginas):
            antes = len(erros)
            app.mostrar(chave)
            app.update()
            if len(erros) > antes:
                erros[antes] = f"Tela {chave}: {erros[antes]}"
        app.trocar_tema(modo)
        app.update()
    for chave in list(app.paginas):
        app.mostrar(chave)
        app.update()


def abrir(pasta: str, saida: str | None = None):
    pasta_copia, erros = Path(pasta).resolve(), []
    temp = _preparar(pasta_copia)
    try:
        Janela, _ = _app(pasta_copia, erros)
        if saida:
            app = Janela(minimizado=True)
            app.update()
            _passear(app, erros)
            app.destroy()
        else:
            app = Janela()
            app.title("Performance SST · PRÉVIA (nada aqui é de verdade)")
            app.mainloop()
    except Exception:  # noqa: BLE001
        erros.append(traceback.format_exc())
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    if saida:
        Path(saida).write_text("\n\n".join(erros), encoding="utf-8")
    elif erros and "app" not in locals():
        from tkinter import Tk, messagebox
        r = Tk()
        r.withdraw()
        messagebox.showerror("Performance SST", "A prévia não conseguiu abrir.\n\n" + erros[-1][-600:])
        r.destroy()
