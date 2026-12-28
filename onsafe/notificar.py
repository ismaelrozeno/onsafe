"""
As chaves de Configurações › Segundo plano e avisos, e a decisão "este aviso pode aparecer agora?".

Não desenha nada e não fala com o Windows: o app.py chama pode_avisar() e, se der, mostra pelo ícone perto do
relógio (bandeja.py). Os avisos de prazo e de documento vêm de avisos.novos() (Chloe); os de leitura da
OnSafety e de versão nova o próprio programa cria.
"""

from __future__ import annotations

from datetime import datetime

# Tudo ligado na primeira vez (pedido do Ismael, 24/12: "ativado por padrão").
PADRAO = {
    "fechar_esconde": True,     # X da janela: continua perto do relógio
    "iniciar_windows": True,    # abre escondido junto com o Windows
    "buscar_sozinho": True,     # lê a OnSafety sozinho de tempos em tempos
    "notificacoes": True,       # chave geral dos avisos
    "aviso_demanda": True,      # demanda do dia ainda sem fazer
    "aviso_documento": True,    # documento perto de vencer
    "aviso_leitura": True,      # leitura da OnSafety deu erro ou pediu o login
    "aviso_versao": True,       # versão nova do programa
    "aviso_conta": True,        # conta nova esperando liberação (só para o administrador)
    "silencio_ini": "19:00",
    "silencio_fim": "07:00",
    "silencio_fds": True,       # nada no sábado e no domingo
}

TIPOS = {  # chave da configuração -> (título, explicação) na tela
    "aviso_demanda": ("Demanda do dia ainda sem fazer", "às 14:00 e às 17:00, com as obras que faltam"),
    "aviso_documento": ("Documento perto de vencer", "60 dias, 30 dias, 7 dias e no dia"),
    "aviso_leitura": ("Leitura da OnSafety", "só quando der erro ou pedir o login de novo"),
    "aviso_versao": ("Versão nova do programa", "uma vez por versão"),
    "aviso_conta": ("Conta nova esperando liberação", "só para o administrador"),
}


def valor(cfg: dict, chave: str):
    return cfg.get(chave, PADRAO[chave])


def tipo_do_aviso(aviso) -> str:
    """Qual chave liga ou desliga este aviso. O aviso da Chloe diz o tipo no começo da chave
    ("demanda:...", "documento:..."); sem tipo conhecido, vale a chave de demanda."""
    tipo = getattr(aviso, "tipo", None) or str(getattr(aviso, "chave", "")).split(":")[0]
    return f"aviso_{tipo}" if f"aviso_{tipo}" in TIPOS else "aviso_demanda"


def _minutos(hhmm: str) -> int:
    h, m = (int(x) for x in str(hhmm).split(":"))
    return h * 60 + m


def em_silencio(cfg: dict, agora: datetime | None = None) -> bool:
    agora = agora or datetime.now()
    if valor(cfg, "silencio_fds") and agora.weekday() >= 5:
        return True
    try:
        ini, fim = _minutos(valor(cfg, "silencio_ini")), _minutos(valor(cfg, "silencio_fim"))
    except ValueError:
        return False
    m = agora.hour * 60 + agora.minute
    if ini == fim:
        return False
    return ini <= m or m < fim if ini > fim else ini <= m < fim


def pode_avisar(cfg: dict, tipo: str, agora: datetime | None = None, teste=False) -> bool:
    """tipo: uma das chaves de TIPOS. teste=True é o botão "Mostrar um aviso de teste" (ignora o silêncio)."""
    if not valor(cfg, "notificacoes"):
        return False
    if teste:
        return True
    return bool(valor(cfg, tipo)) and not em_silencio(cfg, agora)


def hora_valida(texto: str) -> str | None:
    """"7:00" -> "07:00"; texto que não é hora -> None."""
    try:
        h, m = (int(x) for x in texto.strip().split(":"))
    except ValueError:
        return None
    return f"{h:02d}:{m:02d}" if 0 <= h < 24 and 0 <= m < 60 else None
