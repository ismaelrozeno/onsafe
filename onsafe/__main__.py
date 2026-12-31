"""Ponto de entrada: `python -m onsafe` ou o OnSafe.exe instalado.

--minimizado: abre escondido perto do relógio (é assim que o Windows abre o Performance SST ao ligar o computador).
"""

import sys

from onsafe.comum import criar_mutex, ja_esta_aberto, pedir_para_mostrar, registrar_erro


def iniciar():
    if len(sys.argv) > 2 and sys.argv[1] in ("--previa", "--previa-conferir"):
        # a IA do SESMT mostrando ou conferindo uma cópia alterada: não mexe no Performance SST que está aberto
        from onsafe import previa
        previa.abrir(sys.argv[2], sys.argv[3] if sys.argv[1] == "--previa-conferir" else None)
        return
    if ja_esta_aberto():
        # já está rodando (talvez escondido perto do relógio): só mostra a janela que já existe
        if "--minimizado" in sys.argv or pedir_para_mostrar():
            return
        try:
            from tkinter import Tk, messagebox
            r = Tk()
            r.withdraw()
            messagebox.showinfo("Performance SST", "O Performance SST já está aberto neste computador.")
            r.destroy()
        except Exception:  # noqa: BLE001
            pass
        return
    trava = criar_mutex()  # noqa: F841 — fica guardado enquanto o programa roda
    try:
        from onsafe import app
        app.main(minimizado="--minimizado" in sys.argv)
    except Exception as e:  # noqa: BLE001
        caminho = registrar_erro(e, "iniciar")
        try:
            from tkinter import Tk, messagebox
            r = Tk()
            r.withdraw()
            messagebox.showerror("Performance SST", f"O Performance SST não conseguiu abrir.\n\nO erro foi anotado em:\n{caminho}")
            r.destroy()
        except Exception:  # noqa: BLE001
            pass
        sys.exit(1)


if __name__ == "__main__":
    iniciar()
