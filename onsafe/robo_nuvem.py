"""
A parte da nuvem da IA do SESMT: buscar o código, enviar uma mudança, acompanhar e desfazer.

O programa só mostra o login do Performance SST (o mesmo de sempre). Quem tem a chave do GitHub é a função "robo", na nuvem
(banco/funcoes/robo/index.ts): ela confere se a conta é de administrador antes de cada pedido.

Quem usa é o robo.py:
  baixar_codigo(sessao, pasta)                              -> marca (guardar e mandar de volta no envio)
  enviar_mudanca(sessao, marca, arquivos, resumo, pedido)   -> id da mudança
  situacao(sessao, id)  -> {"etapa": conferindo | montando | publicada | recusada, "versao", "texto", "detalhe"}
  desfazer(sessao, id)                                      -> id da mudança que desfaz
  ler_instrucoes(sessao)  -> {"versao", "texto", "autor", "quando"}: o que a IA segue sempre, igual para todos
  salvar_instrucoes(sessao, texto, versao)                  -> versão nova
Problema: ErroNuvem com a frase pronta para a tela.
"""

from __future__ import annotations

import base64
import io
import zipfile
from pathlib import Path, PurePosixPath

from onsafe import nuvem
from onsafe.nuvem import ErroNuvem

DESLIGADO = "A IA do SESMT ainda não está ligada na nuvem do Performance SST. Avise quem cuida do programa."
MAX_CODIGO = 60_000_000  # bytes: o código tem menos de 1 MB; muito acima disso, algo veio errado


class SemResposta(ErroNuvem):
    """Problema que costuma passar sozinho: internet caiu ou a nuvem tropeçou."""


def _chamar(sessao, **pedido):
    import requests

    if sessao is None:
        raise ErroNuvem("Entre na sua conta do Performance SST para usar a IA do SESMT.")
    try:
        r = requests.post(f"{nuvem.URL}/functions/v1/robo", json=pedido, timeout=90,
                          headers={"apikey": nuvem.ANON, "Authorization": f"Bearer {sessao.token()}"})
    except requests.RequestException:
        raise SemResposta("Sem conexão com a nuvem da IA do SESMT. Confira a internet e tente de novo.") from None
    if r.ok:
        return r
    try:
        frase = r.json().get("erro")
    except (ValueError, AttributeError):
        frase = None
    if frase:
        raise (SemResposta if r.status_code == 500 else ErroNuvem)(nuvem._nome_novo(frase))  # nome antigo
    if r.status_code == 404:  # a função ainda não foi instalada na nuvem
        raise ErroNuvem(DESLIGADO)
    if r.status_code == 401:
        raise ErroNuvem(nuvem.SESSAO_EXPIROU)
    raise SemResposta(f"A nuvem da IA do SESMT não respondeu direito ({r.status_code}). Tente de novo daqui a pouco.")


def _campo(r, nome: str):
    """Um campo da resposta. Resposta sem ele = nuvem com problema, não erro do programa."""
    try:
        return r.json()[nome]
    except (ValueError, KeyError, TypeError):
        raise ErroNuvem("A nuvem da IA do SESMT respondeu de um jeito inesperado. Tente de novo daqui a pouco.") from None


def baixar_codigo(sessao, pasta: Path) -> str:
    """Põe em `pasta` o código que está no ar: só onsafe/ e o CHANGELOG.md, que é o que a IA pode ver e mudar."""
    r = _chamar(sessao, acao="codigo")
    marca = r.headers.get("x-onsafe-commit", "")
    pasta = Path(pasta)
    try:
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_CODIGO:
                raise ErroNuvem("O código veio maior do que o esperado. Avise quem cuida do programa.")
            achou = False
            for item in z.infolist():
                partes = PurePosixPath(item.filename).parts[1:]  # o GitHub põe tudo dentro de uma pasta com nome
                if item.is_dir() or not partes or ".." in partes:
                    continue
                if partes[0] != "onsafe" and partes != ("CHANGELOG.md",):
                    continue
                destino = pasta.joinpath(*partes)
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(z.read(item))
                achou = achou or partes == ("onsafe", "__init__.py")
    except zipfile.BadZipFile:
        achou = False
    if not achou or not marca:
        raise ErroNuvem("O código não veio inteiro. Confira a internet e tente de novo.")
    return marca


def enviar_mudanca(sessao, marca: str, arquivos: dict[str, bytes | None], resumo: str, pedido: str) -> str:
    """Manda a mudança para a nuvem conferir, montar e publicar. None no lugar do conteúdo = arquivo apagado."""
    lista = [{"caminho": nome, "conteudo": None if dados is None else base64.b64encode(dados).decode()}
             for nome, dados in arquivos.items()]
    return _campo(_chamar(sessao, acao="enviar", base=marca, arquivos=lista, resumo=resumo, pedido=pedido), "id")


def situacao(sessao, envio: str) -> dict:
    try:
        r = _chamar(sessao, acao="situacao", id=envio)
    except SemResposta as e:
        # A publicação continua na nuvem mesmo se a internet daqui cair: quem acompanha pergunta de novo em seguida.
        return {"etapa": "conferindo", "versao": "", "texto": str(e), "detalhe": ""}
    _campo(r, "etapa")
    return r.json()


def desfazer(sessao, envio: str) -> str:
    """Publica de novo o programa como era antes da mudança (sai com um número novo, porque a versão só sobe)."""
    return _campo(_chamar(sessao, acao="desfazer", id=envio), "id")


# ── as instruções que valem para todos os administradores ──
# Estas não passam pela função "robo": não precisam da chave do GitHub, então vão direto ao banco, que confere se a
# conta é de administrador (banco/supabase_05_instrucoes_robo.sql).

def _banco(sessao, funcao: str, **dados):
    if sessao is None:
        raise ErroNuvem("Entre na sua conta do Performance SST para usar a IA do SESMT.")
    return nuvem._pedir("POST", f"/rest/v1/rpc/{funcao}", sessao.token(), json=dados)


def ler_instrucoes(sessao) -> dict:
    """O texto que vale agora. "versao" 0 = ninguém escreveu ainda. Guarde a versão para mandar de volta ao salvar."""
    r = _banco(sessao, "robo_ler_instrucoes")
    if not isinstance(r, dict) or "texto" not in r or "versao" not in r:
        raise ErroNuvem("A nuvem respondeu de um jeito inesperado. Tente de novo daqui a pouco.")
    return r


def salvar_instrucoes(sessao, texto: str, versao: int) -> int:
    """Salva para todos os administradores. `versao` é a que veio no ler_instrucoes: se outra pessoa salvou depois
    disso, a nuvem recusa com uma frase pronta, em vez de apagar o texto dela."""
    return int(_banco(sessao, "robo_salvar_instrucoes", texto=texto, versao=versao))
