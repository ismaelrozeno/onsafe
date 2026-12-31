"""
Atualização automática do Performance SST (o "motor" da página Atualizações do programa).

Funciona igual ao Gestão DP. Cada versão publicada (ferramentas/publicar.py) sobe dois arquivos no
repositório público ismaelrozeno/prumo-atualizacoes, na área "Releases" do GitHub:
  - Prumo-Setup-X.Y.Z.exe: o instalador
  - versao.json: a versão, a data, as novidades, o histórico e a "impressão digital" (SHA-256) do instalador

A tela de Atualizações (Jarvis) só chama três coisas daqui:
  verificar()          -> tem versão nova? (Novidade ou None)
  baixar(nov, barra)   -> baixa o instalador, com a barra de progresso
  iniciar_instalador() -> instala por cima e reabre o programa (fechar o programa logo depois)

O programa lê o versao.json pelo link de download, e não pela API do GitHub, porque a API só deixa
60 consultas por hora por rede. Com vários computadores na mesma obra, o limite estouraria.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from onsafe import REPO_ATUALIZACOES, VERSAO

URL_BASE = f"https://github.com/{REPO_ATUALIZACOES}/releases"
URL_VERSAO = f"{URL_BASE}/latest/download/versao.json"  # "latest" = o GitHub sempre entrega a mais nova
PASTA_DOWNLOADS = Path(os.environ.get("LOCALAPPDATA", ".")) / "OnSafe" / "atualizacoes"
TEMPO_LIMITE = 15
# A internet da obra costuma ser lenta e cair. Cada pedaço pode demorar até 60 s, e se a conexão cair o
# programa tenta de novo continuando de onde parou (não começa do zero).
TEMPO_LIMITE_DOWNLOAD = 60
TENTATIVAS_DOWNLOAD = 6
ESPERA_ENTRE_TENTATIVAS = (2, 4, 8, 15, 30)  # segundos (cada vez espera um pouco mais)


class ErroDownload(Exception):
    """A internet não deixou baixar o instalador inteiro, mesmo tentando várias vezes."""


@dataclass
class Novidade:
    """O que está no versao.json da última versão publicada."""
    versao: str
    data: str = ""
    notas: str = ""          # novidades em Markdown simples ("### Correções", "- item")
    instalador: str = ""     # nome do arquivo, ex.: Prumo-Setup-0.2.0.exe
    sha256: str = ""
    obrigatoria: bool = False
    historico: list[dict] = field(default_factory=list)  # [{"versao", "data", "notas"}], a mais nova primeiro

    @property
    def url_instalador(self) -> str:
        return f"{URL_BASE}/download/v{self.versao}/{self.instalador}"

    @property
    def mais_nova(self) -> bool:
        """É mais nova que a versão instalada neste computador?"""
        return comparar(self.versao) > comparar(VERSAO)


def comparar(v: str) -> tuple[int, ...]:
    """"1.10.0" vira (1, 10, 0), para comparar número a número (como texto, "1.9" passaria na frente de "1.10")."""
    try:
        return tuple(int(p) for p in v.strip().lstrip("v").split("."))
    except ValueError:
        return (0,)


def _abrir(url: str, cabecalhos: dict | None = None, tempo: float = TEMPO_LIMITE):
    # Certificados do próprio Windows (funciona atrás do proxy da empresa).
    # "no-cache": pede a resposta de agora, não uma cópia velha guardada no caminho.
    req = urllib.request.Request(url, headers={"User-Agent": f"Prumo/{VERSAO}", "Cache-Control": "no-cache",
                                               **(cabecalhos or {})})
    return urllib.request.urlopen(req, timeout=tempo, context=ssl.create_default_context())


def verificar() -> Novidade | None:
    """Consulta a última versão publicada. None = ainda não tem nenhuma versão publicada."""
    try:
        with _abrir(URL_VERSAO) as r:
            dados = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:  # o repositório ainda não tem versão (ou ainda não foi criado)
            return None
        raise
    return Novidade(**{k: v for k, v in dados.items() if k in Novidade.__dataclass_fields__})


def mais_recente(nov: Novidade | None) -> Novidade | None:
    """Confere de novo na hora de instalar: se saiu outra versão depois da verificação, instala essa.
    Sem internet nessa hora, fica com a que já tinha achado."""
    try:
        agora = verificar()
    except Exception:  # noqa: BLE001
        return nov
    if agora is None or (nov is not None and comparar(agora.versao) <= comparar(nov.versao)):
        return nov
    return agora


def _baixar_pedaco(url: str, parcial: Path, progresso, tempo: float = TEMPO_LIMITE_DOWNLOAD) -> None:
    """Uma tentativa: continua o arquivo .parcial de onde ele parou (pedido "Range" ao GitHub)."""
    ja = parcial.stat().st_size if parcial.exists() else 0
    cab = {"Range": f"bytes={ja}-"} if ja else {}
    try:
        r = _abrir(url, cab, tempo)
    except urllib.error.HTTPError as e:
        if e.code == 416 and ja:  # "não tem mais nada depois daí": o arquivo já veio inteiro
            return
        raise
    with r:
        if ja and r.status != 206:  # o servidor não aceitou continuar: começa do zero
            ja = 0
        resto = int(r.headers.get("Content-Length") or 0)
        total = ja + resto
        with parcial.open("ab" if ja else "wb") as f:
            lido = ja
            while bloco := r.read(256 * 1024):
                f.write(bloco)
                lido += len(bloco)
                if progresso and total:
                    progresso(min(1.0, lido / total))
        if resto and lido < total:  # a conexão fechou antes do fim: conta como falha (tenta de novo)
            raise ConnectionError(f"veio {lido} de {total} bytes")


def _sha256(arquivo: Path) -> str:
    h = hashlib.sha256()
    with arquivo.open("rb") as f:
        while bloco := f.read(1024 * 1024):
            h.update(bloco)
    return h.hexdigest().lower()


def baixar(nov: Novidade, progresso: Callable[[float], None] | None = None, esperar=time.sleep) -> Path:
    """Baixa o instalador e confere a impressão digital (SHA-256): arquivo estragado ou trocado é jogado fora.
    Se a internet cair no meio, tenta de novo até TENTATIVAS_DOWNLOAD vezes, continuando de onde parou."""
    PASTA_DOWNLOADS.mkdir(parents=True, exist_ok=True)
    destino = PASTA_DOWNLOADS / nov.instalador
    parcial = destino.with_suffix(".parcial")
    # apaga instaladores e pedaços de OUTRAS versões (o pedaço desta versão fica, para continuar)
    for antigo in [*PASTA_DOWNLOADS.glob("*.exe"), *PASTA_DOWNLOADS.glob("*.parcial")]:
        if antigo != parcial:
            antigo.unlink(missing_ok=True)
    ultimo_erro = None
    for tentativa in range(TENTATIVAS_DOWNLOAD):
        try:
            _baixar_pedaco(nov.url_instalador, parcial, progresso)
            break
        except urllib.error.HTTPError as e:
            if e.code < 500:  # 404 e parecidos: não adianta insistir
                raise
            ultimo_erro = e
        except (TimeoutError, ConnectionError, urllib.error.URLError, http.client.HTTPException, OSError) as e:
            ultimo_erro = e  # internet caiu ou ficou lenta demais: espera e continua de onde parou
        if tentativa < TENTATIVAS_DOWNLOAD - 1:
            esperar(ESPERA_ENTRE_TENTATIVAS[min(tentativa, len(ESPERA_ENTRE_TENTATIVAS) - 1)])
    else:
        raise ErroDownload("A internet caiu ou ficou lenta demais durante o download (tentei "
                           f"{TENTATIVAS_DOWNLOAD} vezes). O que já veio ficou guardado: clique em \"Baixar e "
                           "instalar\" de novo para continuar de onde parou.") from ultimo_erro
    if nov.sha256 and _sha256(parcial) != nov.sha256.lower():
        parcial.unlink(missing_ok=True)
        raise ValueError("O arquivo baixado veio diferente do publicado (a conferência SHA-256 falhou). "
                         "Tente de novo.")
    parcial.replace(destino)
    return destino


def iniciar_instalador(instalador: Path):
    """Roda o instalador em silêncio, sem pedir administrador. Quem chama deve fechar o programa logo depois:
    o instalador espera ele fechar, troca os arquivos e abre o programa de novo sozinho."""
    subprocess.Popen([str(instalador), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/REABRIR=1"],
                     close_fds=True, creationflags=0x00000008)  # DETACHED_PROCESS = não fica preso ao programa
