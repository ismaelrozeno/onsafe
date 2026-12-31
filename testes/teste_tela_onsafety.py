"""
A leitura continua quando a OnSafety troca o nome automático do formulário (foi o que parou tudo em 30/12/2026).
Abre páginas inventadas no Edge escondido; nada de internet, nem login.
    python testes/teste_tela_onsafety.py
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from onsafe import coletor  # noqa: E402

ok = 0


def confere(nome, cond):
    global ok
    print(("OK   " if cond else "FALHOU ") + nome)
    if not cond:
        raise SystemExit(1)
    ok += 1


def pagina(form, campos=coletor.CAMPOS):
    """Uma tela de relatórios como a da OnSafety: um formulário sem nada a ver antes e o de filtros."""
    listas = "".join(f'<div id="{form}:{c}"><select id="{form}:{c}_input"><option value="">-</option>'
                     f'<option value="v-{c}">21/12/26 09:08 até 21/12/26 15:58 - a@x.com</option></select></div>'
                     for c in campos)
    return f"""<form id="menuform"><div id="menuform:obra"></div></form><form id="{form}">{listas}</form><script>
      window.PrimeFaces = {{ajax: {{Queue: {{isEmpty: () => true}}}}, widgets: {{}}}};
      for (const c of {list(campos)!r}) PrimeFaces.widgets[c] = {{id: "{form}:" + c, cfg: {{}},
        selectValue(v) {{ document.getElementById(this.id + "_input").value = v; }}}};</script>"""


with sync_playwright() as pw:
    nav = pw.chromium.launch(channel="msedge", headless=True)
    s = coletor.SessaoOnSafety()
    s.aba = nav.new_page()
    html = ""
    s.aba.route("**/*", lambda r: r.fulfill(body=html, content_type="text/html; charset=utf-8"))

    for nome in ("j_idt169", "j_idt187", "filtros:novo"):
        html = pagina(nome)
        visitas = s.listar_visitas("v-obra")
        confere(f"lê as visitas com o formulário {nome}", s.form == nome and [v.id for v in visitas] == ["v-historicos"])
        confere(f"escolhe a obra certa em {nome}",
                s.aba.evaluate("id => document.getElementById(id).value", f"{nome}:obra_input") == "v-obra")

    relogio, coletor.time = coletor.time, type("Relogio", (), {"n": 0, "time": classmethod(
        lambda c: setattr(c, "n", c.n + 10) or c.n)})  # não espera os 30 segundos de verdade
    html = pagina("j_idt200", ("obra", "historicos"))
    try:
        s.listar_visitas("v-obra")
        frase = ""
    except coletor.TelaMudou as e:
        frase = str(e)
    confere("tela que não dá para reconhecer avisa que o site mudou", "mudou a tela" in frase)
    coletor.time = relogio
    nav.close()
print(f"\n{ok} testes passaram.")
