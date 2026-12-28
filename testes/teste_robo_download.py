"""
IA do SESMT: baixar o programa oficial com a internet caindo no meio (servidor de mentira neste computador).
Rodar: python testes/teste_robo_download.py  (poucos segundos)
"""
import hashlib
import io
import os
import re
import sys
import tarfile
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TEMP = Path(tempfile.mkdtemp(prefix="onsafe-teste-download-"))
os.environ["LOCALAPPDATA"] = str(TEMP)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from onsafe import robo as R  # noqa: E402

R.REDE_PARADA = 1
R.QUEDAS_SEGUIDAS = 2
PROGRAMA = os.urandom(3_000_000)
b = io.BytesIO()
with tarfile.open(fileobj=b, mode="w:gz") as t:
    info = tarfile.TarInfo("bin/codex.exe")
    info.size = len(PROGRAMA)
    t.addfile(info, io.BytesIO(PROGRAMA))
PACOTE = b.getvalue()
pedidos, modo = [], {"v": ""}


class Servidor(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        ini = int((re.findall(r"\d+", self.headers.get("Range") or "") or [0])[0])
        pedidos.append(ini)
        if modo["v"] == "negado":
            return self.send_error(403)
        corpo = PACOTE[ini:]
        self.send_response(206 if ini else 200)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if modo["v"] in ("para", "cai") and len(pedidos) < 3 or modo["v"] == "sempre" and not ini:
            self.wfile.write(corpo[:1_100_000])
            self.wfile.flush()
            if modo["v"] != "cai":
                time.sleep(2)  # a conexão fica aberta, mas não chega mais nada (o caso do Ismael)
        elif modo["v"] != "sempre":
            self.wfile.write(corpo)


srv = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
prov = R.PROVEDORES["chatgpt"]
certo = [hashlib.sha256(PACOTE).hexdigest()]
prov.origem = lambda: (f"http://127.0.0.1:{srv.server_port}/codex.tar.gz", certo[0])
PASTA = R.PASTA / "programas"
total = 0


def confere(nome, ok):
    global total
    assert ok, f"FALHOU: {nome} {pedidos}"
    total += 1
    print("OK  ", nome)


def baixar(m, progresso=lambda _: None, parar=None):
    modo["v"] = m
    pedidos.clear()
    try:
        R.instalar(prov, progresso, parar or threading.Event())
    except R.ErroRobo as e:
        return e
    return None


def pedacos():
    return list(PASTA.glob("*.parcial"))


def instalado():
    return (PASTA / "chatgpt/bin/codex.exe").read_bytes() == PROGRAMA


for m, nome in (("para", "a internet para de mandar"), ("cai", "a conexão fecha")):
    vistos = []
    confere(f"{nome} duas vezes: instala assim mesmo", baixar(m, vistos.append) is None and instalado())
    confere("continuou de onde parou, sem recomeçar", pedidos[0] == 0 and 0 < pedidos[1] < pedidos[2])
    confere("a porcentagem nunca volta e chega em 100%", vistos == sorted(vistos) and vistos[-1] == 1.0)
    confere("não sobra pedaço", not pedacos())
e = baixar("sempre")
confere("caiu de vez: explica e guarda o que veio", "de onde parou" in str(e) and len(pedacos()) == 1)
confere("tentar de novo continua do pedaço guardado", baixar("") is None and pedidos[0] > 0 and instalado())
baixar("sempre")
velho, certo[0] = certo[0], "0" * 64
confere("saiu outra versão: não emenda com o pedaço velho", "diferente" in str(baixar("")) and pedidos[0] == 0)
confere("arquivo diferente do oficial é apagado", not pedacos())
certo[0] = velho
e = baixar("negado")
confere("endereço recusado: não insiste", e is not None and len(pedidos) == 1)
parar = threading.Event()
e = baixar("", lambda _: parar.set(), parar)
confere("cancelar para e não deixa pedaço", e.tipo == "parado" and not pedacos())
confere("o programa que já estava instalado continua lá", instalado())
print(f"\n{total} testes passaram.")
