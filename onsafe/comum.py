"""Peças usadas pelo programa inteiro: pastas, configurações, registro de erros e "já está aberto?"."""

from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

PASTA_APP = Path(os.environ.get("LOCALAPPDATA", ".")) / "OnSafe"
ARQ_CONFIG = PASTA_APP / "config.json"
ARQ_ERROS = PASTA_APP / "erros.log"
# O instalador (instalador/onsafe.iss) espera este mutex sumir antes de trocar os arquivos na atualização.
NOME_MUTEX = "OnSafe_Executando"


def recurso(nome: str) -> Path:
    """Arquivo que vai junto com o programa (funciona no .py e no .exe)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "recursos" / nome
    return Path(__file__).resolve().parent / "recursos" / nome


def carregar_config() -> dict:
    try:
        return json.loads(ARQ_CONFIG.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - primeira vez ou arquivo estragado: começa do padrão
        return {}


def salvar_config(cfg: dict):
    PASTA_APP.mkdir(parents=True, exist_ok=True)
    ARQ_CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")


def registrar_erro(exc: BaseException | None = None, contexto: str = "") -> Path:
    """Anota o erro em erros.log (para o suporte) e devolve o caminho do arquivo."""
    texto = "".join(traceback.format_exception(exc)) if exc else traceback.format_exc()
    try:
        PASTA_APP.mkdir(parents=True, exist_ok=True)
        from onsafe import VERSAO
        with ARQ_ERROS.open("a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now():%d/%m/%Y %H:%M:%S}] v{VERSAO} {contexto}\n{texto}")
    except OSError:
        pass
    return ARQ_ERROS


def criar_mutex():
    """Marca "o Performance SST está aberto". Guardar o retorno enquanto o programa roda."""
    try:
        import ctypes
        return ctypes.windll.kernel32.CreateMutexW(None, False, NOME_MUTEX)
    except Exception:  # noqa: BLE001
        return None


def ja_esta_aberto() -> bool:
    try:
        import ctypes
        h = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, NOME_MUTEX)  # SYNCHRONIZE
        if h:
            ctypes.windll.kernel32.CloseHandle(h)
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


# ── "Mostre a janela": abrir o Performance SST de novo, com ele escondido perto do relógio, traz a janela que já está aberta ──
NOME_EVENTO_MOSTRAR = "OnSafe_MostrarJanela"


def criar_evento_mostrar():
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.CreateEventW.restype = ctypes.c_void_p
        return k32.CreateEventW(None, False, False, NOME_EVENTO_MOSTRAR)
    except Exception:  # noqa: BLE001
        return None


def pediram_para_mostrar(evento) -> bool:
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        return bool(evento) and k32.WaitForSingleObject(evento, 0) == 0  # WAIT_OBJECT_0
    except Exception:  # noqa: BLE001
        return False


def pedir_para_mostrar() -> bool:
    """Pede para o Performance SST já aberto mostrar a janela. False se ele é de uma versão sem o pedido (0.1.0)."""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.OpenEventW.restype = ctypes.c_void_p
        k32.SetEvent.argtypes = k32.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k32.OpenEventW(0x0002, False, NOME_EVENTO_MOSTRAR)  # EVENT_MODIFY_STATE
        if not h:
            return False
        k32.SetEvent(h)
        k32.CloseHandle(h)
        return True
    except Exception:  # noqa: BLE001
        return False


# ── Abrir junto com o Windows (HKCU\...\Run: do próprio usuário, sem administrador) ──
CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOME_RUN = "OnSafe"  # o mesmo nome que o instalador apaga ao desinstalar


def _comando_iniciar() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimizado'
    return f'"{sys.executable}" -m onsafe --minimizado'  # rodando do código (desenvolvimento)


def inicia_com_windows() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN) as chave:
            winreg.QueryValueEx(chave, NOME_RUN)
        return True
    except OSError:
        return False


def definir_inicia_com_windows(ligar: bool) -> bool:
    """Liga ou desliga. Retorna True se deu certo."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0, winreg.KEY_SET_VALUE) as chave:
            if ligar:
                winreg.SetValueEx(chave, NOME_RUN, 0, winreg.REG_SZ, _comando_iniciar())
            else:
                try:
                    winreg.DeleteValue(chave, NOME_RUN)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
