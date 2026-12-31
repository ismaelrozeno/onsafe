"""
Ícone do Performance SST perto do relógio (área de notificação do Windows), igual ao do Gestão DP.

O X da janela esconde o programa ali, e ele continua buscando a OnSafety e avisando. Clique no ícone (ou
"Abrir o Performance SST" no botão direito) traz a janela de volta. O ícone roda numa thread própria (pystray); os
cliques viram pedidos numa fila que a janela atende no laço do Tk (o Tk não aceita outra thread).
"""

from __future__ import annotations

import queue
import threading

NOME_APP = "Performance SST"
NIN_BALLOONUSERCLICK = 0x405  # o Windows manda isto quando a pessoa clica no aviso


class Bandeja:
    def __init__(self, ultima_busca=lambda: ""):
        """ultima_busca: devolve o texto cinza do menu, ex.: "Última busca: hoje às 08:12"."""
        import pystray
        from PIL import Image

        from onsafe.comum import recurso

        self.pedidos: queue.Queue[str] = queue.Queue()  # "mostrar" / "buscar" / "sair" / "aviso"
        menu = pystray.Menu(
            pystray.MenuItem(f"Abrir o {NOME_APP}", lambda: self.pedidos.put("mostrar"), default=True),
            pystray.MenuItem("Buscar na OnSafety agora", lambda: self.pedidos.put("buscar")),
            pystray.MenuItem(lambda _: ultima_busca() or "Ainda não buscou", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Sair do programa", lambda: self.pedidos.put("sair")),
        )
        img = Image.open(recurso("icone.png")).convert("RGBA").resize((64, 64))
        pedidos = self.pedidos

        class Icone(pystray.Icon):
            def _on_notify(self, wparam, lparam):
                if lparam == NIN_BALLOONUSERCLICK:  # clicou no aviso: abre na tela certa
                    pedidos.put("aviso")
                    return 0
                return super()._on_notify(wparam, lparam)

        self.icone = Icone("Performance SST", img, NOME_APP, menu)
        threading.Thread(target=self.icone.run, daemon=True).start()

    def avisar(self, titulo: str, texto: str):
        """Aviso do Windows (balão no canto). O pystray mostra só título e texto, sem botões."""
        try:
            self.icone.notify(texto or " ", titulo[:63])
        except Exception:  # noqa: BLE001
            pass

    def atualizar_menu(self):
        try:
            self.icone.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def parar(self):
        try:
            self.icone.stop()
        except Exception:  # noqa: BLE001
            pass
