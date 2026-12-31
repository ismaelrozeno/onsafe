"""
Coletor da OnSafety: entra no site como uma pessoa entraria e baixa os relatórios.

A OnSafety não tem API aberta (é Java com JSF/PrimeFaces: as telas são montadas no servidor).
Por isso o programa abre o site num navegador controlado (Playwright + Edge, que já vem no Windows),
escolhe os filtros e clica em "Emitir Relatório", como a pessoa faria. Depois lê o Excel que baixou.

Regras de segurança deste módulo:
- só LÊ: abre telas e emite relatórios (emitir só gera um arquivo para baixar);
- nunca clica em salvar, excluir, enviar ou "Enviar último relatório para encarregados".

Tudo acontece ESCONDIDO (navegador sem janela), como a busca de terceirizados no Autodoc do Gestão DP.
O login é pedido dentro do próprio Performance SST (tela de Configurações): o e-mail e a senha da OnSafety ficam
no Gerenciador de Credenciais do Windows (nunca num arquivo) e o coletor preenche o login sozinho.
O perfil do navegador (pasta %LOCALAPPDATA%\\OnSafe\\navegador) guarda a sessão entre uma coleta e outra.

Para a tela (Jarvis):
  ler_login()                 -> (email, senha) ou None
  testar_login(email, senha)  -> entra na OnSafety escondido; se der certo, guarda no cofre
                                 (ou PrecisaLogin / ErroOnSafety com a frase pronta)
  apagar_login()              -> esquece o login da OnSafety deste computador
  PrecisaLogin                -> erro de "falta login / senha errada": a tela abre o pedido de login
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import Page, sync_playwright

BASE = "https://app.onsafety.com.br"
TELA_AUDITORIA = BASE + "/paginas/filtros/FiltroRelatorioDetalheChecklist.xhtml"
# O site dá um nome automático ao formulário de filtros (ex.: "j_idt169"), que MUDA quando eles atualizam o site.
# Em 30/12/2026 virou "j_idt187" e a leitura parou em todos os computadores, porque o nome estava fixo aqui.
# Por isso o nome nunca fica escrito no código: é descoberto na página, pelos campos que o formulário tem.
CAMPOS = ("obra", "historicos", "imagem", "formato")
_ACHAR_FORMULARIO = """campos => {
  for (const e of document.querySelectorAll('[id$=":historicos"]')) {
    const f = e.id.slice(0, -":historicos".length);
    if (campos.every(c => document.getElementById(f + ":" + c + "_input"))) return f;
  }
  return null;
}"""
PERFIL = Path(os.environ.get("LOCALAPPDATA", ".")) / "OnSafe" / "navegador"
# Só para os testes da equipe: endereço de uma janela já aberta e logada (variável ONSAFE_CDP).
# O programa instalado NUNCA usa isso: sem a variável, ele abre o próprio navegador escondido.
PORTA_TESTE = os.environ.get("ONSAFE_CDP")
ALVO_COFRE = "OnSafe:onsafety"  # nome do login da OnSafety no Gerenciador de Credenciais do Windows


class ErroOnSafety(Exception):
    """Erro com mensagem já pronta para mostrar ao usuário."""


class TelaMudou(ErroOnSafety):
    """A OnSafety trocou a tela de relatórios. Tentar de novo não resolve: precisa de versão nova do programa.
    Para a leitura inteira (não é problema de uma visita só)."""

    def __init__(self, falta: str):
        super().__init__("A OnSafety mudou a tela de relatórios e o programa ainda não reconhece a nova. Não é a sua "
                         "internet nem a sua senha: avise a equipe do Performance SST.")
        self.falta = falta  # o detalhe vai para o erros.log


class LeituraCancelada(Exception):
    """A pessoa clicou em Cancelar no meio da leitura. Não é ErroOnSafety de propósito: erro de uma visita só
    vira aviso e a leitura segue, e aqui ela tem que parar."""


class PrecisaLogin(ErroOnSafety):
    """Falta o login da OnSafety, ou ela não aceitou o e-mail/senha. A tela deve pedir o login."""


# ── login da OnSafety guardado no cofre do Windows (igual ao Autodoc do Gestão DP) ──

def ler_login() -> tuple[str, str] | None:
    """(email, senha) guardados neste computador, ou None se ainda não entrou."""
    import win32cred

    try:
        c = win32cred.CredRead(ALVO_COFRE, win32cred.CRED_TYPE_GENERIC)
    except Exception:  # noqa: BLE001 — ainda não tem login salvo
        return None
    blob = c["CredentialBlob"]
    return c.get("UserName") or "", blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)


def salvar_login(email: str, senha: str):
    import win32cred

    win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": ALVO_COFRE, "UserName": email,
                         "CredentialBlob": senha, "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                         "Comment": "Performance SST — login da OnSafety"}, 0)


def apagar_login():
    """Esquece o login e a sessão da OnSafety deste computador (botão "Sair da OnSafety")."""
    import win32cred

    try:
        win32cred.CredDelete(ALVO_COFRE, win32cred.CRED_TYPE_GENERIC)
    except Exception:  # noqa: BLE001 — já não tinha
        pass
    shutil.rmtree(PERFIL, ignore_errors=True)  # a sessão guardada no navegador também vai embora


def testar_login(email: str, senha: str):
    """Confere o e-mail e a senha entrando na OnSafety escondido, num navegador limpo (assim a senha
    é testada de verdade, e não uma sessão antiga). Deu certo: guarda no cofre e troca a sessão guardada.
    Leva uns 10 a 20 segundos: chamar numa thread, como a coleta."""
    email = (email or "").strip().lower()
    if "@" not in email:
        raise PrecisaLogin("Digite o e-mail da sua conta da OnSafety.")
    if not senha:
        raise PrecisaLogin("Digite a senha da OnSafety.")
    temp = tempfile.mkdtemp(prefix="onsafe-login-")
    try:
        with SessaoOnSafety(email, senha, perfil=Path(temp), usar_janela_aberta=False):
            pass  # entrar já é o teste
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    salvar_login(email, senha)
    shutil.rmtree(PERFIL, ignore_errors=True)  # a próxima coleta entra com o login novo


@dataclass
class Visita:
    """Uma visita (inspeção) de um técnico a uma obra, como aparece no campo "Histórico"."""
    id: str
    inicio: datetime
    fim: datetime
    email: str


# exemplo de texto do Histórico: "21/12/26 09:08 até 21/12/26 15:58 - nome.sobrenome@empresa.com.br"
_RE_VISITA = re.compile(r"(\d{2}/\d{2}/\d{2} \d{2}:\d{2}) até (\d{2}/\d{2}/\d{2} \d{2}:\d{2}) - (\S+)")


def _ler_visita(valor: str, texto: str) -> Visita | None:
    texto = " ".join(texto.split())
    texto = re.sub(r"(\d{2}/\d{2}/)20(\d\d)(?= )", r"\g<1>\2", texto)
    texto = re.sub(r"(\d\d:\d\d):\d\d(?= )", r"\1", texto)
    texto = re.sub(" (?:ate|até) ", " até ", texto, flags=re.I)
    m = _RE_VISITA.search(texto)
    if not m:
        return None
    data = lambda s: datetime.strptime(s, "%d/%m/%y %H:%M")
    try:
        return Visita(valor, data(m.group(1)), data(m.group(2)), m.group(3).lower())
    except ValueError:
        return None


class SessaoOnSafety:
    """Abre o navegador escondido, entra na OnSafety e oferece as leituras.
    Use com `with SessaoOnSafety() as s:`. Sem e-mail e senha, usa os guardados no cofre do Windows.
    visivel=True mostra a janela (só para a equipe investigar um problema)."""

    def __init__(self, email: str | None = None, senha: str | None = None, *, perfil: Path | None = None,
                 visivel: bool = False, usar_janela_aberta: bool = True, parar: threading.Event | None = None):
        self.email, self.senha = email, senha
        self.perfil = perfil or PERFIL
        self.visivel = visivel
        self.parar = parar  # a tela liga este sinal no botão Cancelar (ver _conferir_parar)
        self.usar_janela_aberta = usar_janela_aberta and bool(PORTA_TESTE)
        self._pw = None
        self._nav = None
        self._ctx = None
        self.aba: Page | None = None
        self.form = ""  # nome do formulário de filtros nesta visita à página (ver _abrir_auditoria)

    def _conferir_parar(self):
        """Chamado entre um passo e outro e dentro das esperas. O navegador só pode ser usado pela thread dele,
        então a tela não o fecha: ela liga o sinal e a leitura sai sozinha por aqui."""
        if self.parar is not None and self.parar.is_set():
            raise LeituraCancelada

    # ── abrir e fechar ──
    def __enter__(self):
        self._pw = sync_playwright().start()
        try:
            if self.usar_janela_aberta:
                try:
                    # só nos testes da equipe (ONSAFE_CDP): usa a janela aberta e logada; não fecha nada dela
                    self._nav = self._pw.chromium.connect_over_cdp(PORTA_TESTE, timeout=5000)
                    self._ctx = self._nav.contexts[0]
                    self.aba = self._ctx.new_page()
                except Exception:  # noqa: BLE001 — sem a janela de teste: segue no modo normal
                    self._nav = self._ctx = None
            if self._ctx is None:
                # programa normal: Edge ESCONDIDO (headless), com perfil próprio que guarda a sessão
                self.perfil.mkdir(parents=True, exist_ok=True)
                self._ctx = self._pw.chromium.launch_persistent_context(
                    str(self.perfil), channel="msedge", headless=not self.visivel, accept_downloads=True)
                # usa a aba que o navegador já abre (antes sobrava uma aba "about:blank")
                self.aba = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()
            # o chat de atendimento embutido no site nunca termina de carregar e trava a espera; bloqueamos
            self.aba.route("**/*pluglead*/**", lambda rota: rota.abort())
            self._garantir_login()
        except BaseException:
            self.__exit__()  # deu erro ao abrir/entrar: fecha o navegador escondido, não deixa nada aberto
            raise
        return self

    def __exit__(self, *_):
        try:
            if self._nav is not None:
                if self.aba and not self.aba.is_closed():
                    self.aba.close()  # janela de teste: fecha só a aba que abrimos
            elif self._ctx is not None:
                self._ctx.close()  # navegador nosso (escondido): fecha tudo
        except Exception:  # noqa: BLE001 — o navegador já estava fechado
            pass
        finally:
            if self._pw:
                self._pw.stop()
            self._pw = self._nav = self._ctx = self.aba = None

    def _garantir_login(self):
        """Abre a OnSafety. Se ela pedir login, preenche o e-mail e a senha sozinho (escondido)."""
        self._conferir_parar()
        self.aba.goto(BASE + "/index.xhtml", wait_until="domcontentloaded", timeout=60000)
        if "login.xhtml" not in self.aba.url:
            return  # a sessão guardada ainda vale
        # o site às vezes entra sozinho em poucos segundos (login lembrado no navegador)
        fim = time.time() + 6
        while "login.xhtml" in self.aba.url and time.time() < fim:
            self._conferir_parar()
            self.aba.wait_for_timeout(1000)
        if "login.xhtml" not in self.aba.url:
            return

        email, senha = self.email, self.senha
        if not (email and senha):
            salvo = ler_login()
            if not salvo:
                raise PrecisaLogin("Para ler a OnSafety, entre com o e-mail e a senha da OnSafety em Configurações.")
            email, senha = salvo
        self.aba.wait_for_selector("[id='formLogin:loginEmail']", state="visible", timeout=30000)
        self.aba.fill("[id='formLogin:loginEmail']", email)
        self.aba.fill("[id='formLogin:loginSenha']", senha)
        # o botão "Entrar" do formulário de e-mail e senha (nunca Google/SSO/Cadastrar)
        self.aba.click("[id='formLogin'] button:has-text('Entrar')")

        fim = time.time() + 60
        while "login.xhtml" in self.aba.url:
            self._conferir_parar()
            if time.time() > fim:
                raise ErroOnSafety("A OnSafety não terminou o login em 1 minuto. Confira a internet e tente de novo.")
            # verificação em 2 etapas: o site abre o campo do código
            if self.aba.is_visible("#mfaLoginCode"):
                raise ErroOnSafety("Esta conta da OnSafety pede código de verificação (2 etapas). "
                                   "Use uma conta sem essa verificação ou fale com a equipe do Performance SST.")
            msg = self.aba.evaluate("() => [...document.querySelectorAll('.ui-growl-message')]"
                                    ".filter(e => e.offsetParent).map(e => e.innerText).join(' ')").strip()
            if msg:
                if "tentativas" in msg.lower():
                    raise PrecisaLogin("A OnSafety bloqueou por muitas tentativas. Espere alguns minutos.")
                raise PrecisaLogin("A OnSafety não aceitou o e-mail ou a senha. Confira e tente de novo.")
            self.aba.wait_for_timeout(1000)
        self.aba.wait_for_load_state("domcontentloaded")

    # ── ajudantes dos campos do PrimeFaces ──
    def _abrir_auditoria(self):
        self._conferir_parar()
        self.aba.goto(TELA_AUDITORIA, wait_until="domcontentloaded", timeout=60000)
        fim = time.time() + 30
        while not (forma := self.aba.evaluate(_ACHAR_FORMULARIO, list(CAMPOS))):
            self._conferir_parar()
            if "login.xhtml" in self.aba.url:
                raise ErroOnSafety("A OnSafety encerrou a sessão no meio da leitura. Tente de novo.")
            if time.time() > fim:
                # página que nem terminou de abrir (site lento) não é "tela nova"
                if self.aba.evaluate("() => document.readyState") == "loading":
                    raise ErroOnSafety("A OnSafety demorou demais para responder. Confira a internet e tente de novo.")
                raise TelaMudou(f"formulário de filtros não encontrado em {self.aba.url}")
            self.aba.wait_for_timeout(500)
        self.form = forma
        self.aba.wait_for_timeout(1200)

    def _escolher(self, campo: str, valor: str):
        """Escolhe um valor numa lista de uma opção só pelo próprio componente do site.

        Cuidado (achado em 24/12/2026): os campos "obra" e "historicos" avisam o servidor pelo evento
        "valueChange", e o selectValue() do componente NÃO dispara esse evento. Sem o aviso, o servidor
        continuava com a obra da última vez (ele lembra a escolha) e todas as obras vinham com a lista
        de visitas da 171C. Por isso: escolhe, dispara o aviso e espera a RESPOSTA do servidor para esse
        campo (só esperar a fila do PrimeFaces não basta: às vezes o pedido sai depois da checagem)."""
        self._conferir_parar()
        id_campo = f"{self.form}:{campo}"
        widget = "Object.values(PrimeFaces.widgets).find(w => w && w.id === id)"
        if not self.aba.evaluate(f"(id) => !!(window.PrimeFaces && {widget})", id_campo):
            raise TelaMudou(f"o campo {campo} não responde mais como lista")
        avisa = self.aba.evaluate(
            f"(id) => {{ const w = {widget}; return !!(w.cfg.behaviors && w.cfg.behaviors.valueChange); }}", id_campo)
        if not avisa:  # campo sem aviso ao servidor (formato, imagem): só escolher já basta
            self.aba.evaluate(f"([id, valor]) => {{ const w = {widget}; w.selectValue(valor); }}", [id_campo, valor])
            self._esperar_ajax()
            return
        # o pedido do aviso leva o nome do campo, assim: javax.faces.source=j_idt169%3Aobra
        marca = "javax.faces.source=" + quote(id_campo, safe="")
        with self.aba.expect_response(lambda r: r.request.method == "POST" and marca in (r.request.post_data or ""),
                                      timeout=60000):
            self.aba.evaluate(f"([id, valor]) => {{ const w = {widget}; w.selectValue(valor); "
                              "w.callBehavior('valueChange'); }", [id_campo, valor])
        self._esperar_ajax()  # a resposta chegou; espera o site redesenhar a lista

    def _esperar_ajax(self):
        """Espera o site terminar de conversar com o servidor. Não dá para esperar a rede "parar":
        os rastreadores de visita (Google, UserGuiding) ficam mandando dados o tempo todo.
        Então olhamos a fila de pedidos do próprio PrimeFaces."""
        self.aba.wait_for_timeout(300)
        self.aba.wait_for_function("() => window.PrimeFaces && PrimeFaces.ajax.Queue.isEmpty()", timeout=30000)
        self.aba.wait_for_timeout(500)

    def _opcoes(self, campo: str) -> list[tuple[str, str]]:
        return self.aba.evaluate(
            "id => [...document.getElementById(id).options].map(o => [o.value, o.text])", f"{self.form}:{campo}_input")

    # ── leituras ──
    def listar_obras(self) -> list[tuple[str, str]]:
        """Lista (código, nome) de todas as obras (projetos) que a conta enxerga."""
        self._abrir_auditoria()
        return [(v, t) for v, t in self._opcoes("obra") if v]

    def listar_visitas(self, obra: str) -> list[Visita]:
        """Visitas registradas na obra, da mais nova para a mais antiga."""
        self._abrir_auditoria()
        self._escolher("obra", obra)
        visitas = [_ler_visita(v, t) for v, t in self._opcoes("historicos") if v]
        self.historicos_invalidos = visitas.count(None)
        return [v for v in visitas if v]

    def baixar_auditoria(self, obra: str, visita: Visita, destino: Path) -> Path:
        """Emite o Relatório de auditoria de UMA visita em Excel, sem fotos, e salva em `destino`."""
        self._abrir_auditoria()
        self._escolher("obra", obra)
        self._escolher("historicos", visita.id)
        self._escolher("imagem", "")       # "Não exibir imagens": com fotos o arquivo passa de 15 MB
        self._escolher("formato", "xlsx")
        marcados = self.aba.evaluate(f"() => document.querySelectorAll(\"input[name='{self.form}:setores']:checked\").length")
        if not marcados:
            raise ErroOnSafety("A OnSafety não marcou nenhum setor nessa visita; o relatório viria vazio.")

        baixados = []

        # o site abre uma aba "gerando-relatorio.html" que se fecha sozinha em ~2 s e o arquivo
        # (um .zip) chega na aba principal. Ouvimos as duas, por garantia.
        # O ouvido só anota o download; salvar o arquivo é feito depois, fora dele (dentro trava o Playwright).
        def ao_abrir(pg: Page):
            pg.on("download", baixados.append)

        self.aba.on("download", baixados.append)
        self._ctx.on("page", ao_abrir)
        try:
            # IMPORTANTE: só o botão "Emitir Relatório". Nunca "Enviar último relatório para encarregados".
            self.aba.click("button:has-text('Emitir Relatório')")
            fim = time.time() + 180
            while not baixados:
                self._conferir_parar()
                if time.time() > fim:
                    raise ErroOnSafety("A OnSafety não entregou o relatório em 3 minutos.")
                msg = self.aba.evaluate("() => [...document.querySelectorAll('.ui-messages-error, "
                                        ".ui-growl-message')].map(e => e.innerText).join(' ')").strip()
                if msg:
                    raise ErroOnSafety(f"A OnSafety recusou o relatório: {msg}")
                self.aba.wait_for_timeout(1000)
        finally:
            self._ctx.remove_listener("page", ao_abrir)
            self.aba.remove_listener("download", baixados.append)
        baixados[0].save_as(destino)
        return destino
