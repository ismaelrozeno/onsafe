"""
Lê o Excel do "Relatório de auditoria" da OnSafety e tira dele o que o OnSafe precisa:
quem fez, quando, em qual obra e QUAIS setores (listas de verificação) foram inspecionados.

Como o arquivo é: a OnSafety entrega um .zip com nome .xlsx. Dentro vêm várias planilhas
("01 - Checklist.xlsx", "03 - Radar.xlsx", "05 - Pareto..."). A que interessa é a "01 - Checklist",
que é o relatório impresso virado planilha:

    Inspeção iniciada em: 21/12/2026 09:08:51
    Executado por: Samuel de Jesus Correa
    ADEQUAÇÃO: AUTOS DE INFRAÇÃO                  <- nome do setor (sozinho na linha)
    AA - 3 - Proteções contra quedas | Situação   <- grupo de perguntas (tem a palavra "Situação")
    3.1 - Todas as periferias...    | Conforme    <- pergunta e resposta
"""

from __future__ import annotations

import io
import re
import warnings
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import openpyxl

_RE_DATA = re.compile(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}(:\d{2})?")
RESPOSTAS = ("Conforme", "Não conforme", "Insuficiente", "Não aplicável")


@dataclass
class Auditoria:
    obra: str = ""
    executado_por: str = ""
    inicio: datetime | None = None
    fim: datetime | None = None
    # setor -> contagem das respostas (ex.: {"Conforme": 12, "Não aplicável": 3})
    setores: dict[str, dict[str, int]] = field(default_factory=dict)

    def setores_feitos(self) -> list[str]:
        """Setores com ao menos uma resposta diferente de "Não aplicável" (ou seja, realmente vistoriados)."""
        return [s for s, r in self.setores.items() if sum(n for k, n in r.items() if k != "Não aplicável") > 0]


def _abrir_planilha(caminho: Path):
    """Aceita o .zip da OnSafety (com várias planilhas dentro) ou um .xlsx comum."""
    dados = Path(caminho).read_bytes()
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nomes = z.namelist()
        if "[Content_Types].xml" not in nomes:  # é o pacote: pega a planilha do checklist
            interna = next((n for n in nomes if "checklist" in n.lower()), None)
            if not interna:
                raise ValueError(f"Não achei a planilha do checklist dentro de {Path(caminho).name}")
            dados = z.read(interna)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # o arquivo da OnSafety não tem estilo padrão; o aviso não importa
        wb = openpyxl.load_workbook(io.BytesIO(dados), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    ws.reset_dimensions()  # o arquivo diz ter 1 linha só; sem isso o openpyxl não lê o resto
    return ws


def _data(texto: str) -> datetime | None:
    m = _RE_DATA.search(texto)
    if not m:
        return None
    fmt = "%d/%m/%Y %H:%M:%S" if m.group(1) else "%d/%m/%Y %H:%M"
    return datetime.strptime(m.group(0), fmt)


def ler_auditoria(caminho: Path) -> Auditoria:
    ws = _abrir_planilha(caminho)
    linhas = []
    for linha in ws.iter_rows(values_only=True):
        vals = [str(v).strip() for v in linha if v not in (None, "") and str(v).strip()]
        if vals:
            linhas.append(vals)

    a = Auditoria()
    setor_atual = None
    for i, vals in enumerate(linhas):
        junto = " | ".join(vals)
        # cabeçalho do relatório
        if junto.startswith("Relatório de Auditoria"):
            # o nome vem com quebra de linha na frente ("\nDF - OBRA 171C"): split() limpa tudo
            a.obra = " ".join(junto.replace("Relatório de Auditoria", "").replace("|", " ").split())
        if "Inspeção iniciada em:" in junto:
            a.inicio = _data(junto.split("Inspeção iniciada em:")[1])
        if "Inspeção finalizada em:" in junto:
            a.fim = _data(junto.split("Inspeção finalizada em:")[1])
        if junto.startswith("Executado por:"):
            a.executado_por = junto.split(":", 1)[1].strip(" |")

        # nome do setor: linha com um texto só, logo antes de uma linha de grupo (que tem "Situação"),
        # e que não é data, observação nem rodapé
        proxima = linhas[i + 1] if i + 1 < len(linhas) else []
        if (len(vals) == 1 and "Situação" in proxima and not _RE_DATA.search(vals[0])
                and not vals[0].startswith(("Observação", "Criado no sistema", "Documento gerado"))):
            setor_atual = vals[0]
            a.setores.setdefault(setor_atual, {})
            continue

        # pergunta respondida: o último valor da linha é uma das respostas
        if setor_atual and vals[-1] in RESPOSTAS and len(vals) >= 2:
            cont = a.setores[setor_atual]
            cont[vals[-1]] = cont.get(vals[-1], 0) + 1
    return a
