"""
Testes da conta (nuvem.py), da sincronia de todos os dados (sincronia.py) e dos avisos (avisos.py),
sem internet e sem o Supabase de verdade.
Rodar na raiz do projeto: python testes/teste_conta_sincronia.py

A nuvem é trocada por uma "falsa": uma lista na memória que faz o papel da tabela onsafe.registros
(cada gravação ganha uma versão nova, como o gatilho de lá). Dois bancos temporários fazem o papel
de dois computadores da equipe. Nada do computador de verdade é tocado (nem o cofre do Windows).
"""

import json
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from onsafe import avisos, banco, nuvem, sincronia  # noqa: E402
from onsafe.notificar import tipo_do_aviso  # noqa: E402

ok = 0


def confere(nome, cond):
    global ok
    print(("OK   " if cond else "FALHOU ") + nome)
    if not cond:
        raise SystemExit(1)
    ok += 1


def levanta(chamar, *args, **kw):
    """Roda a função e devolve o erro que ela levantou (ou None)."""
    try:
        chamar(*args, **kw)
    except Exception as e:  # noqa: BLE001
        return e
    return None


# ── o cofre do Windows falso (para não mexer na sessão de verdade) ──
cofre = {}
nuvem._salvar_cofre = lambda email, renovar: cofre.update(email=email, renovar=renovar)
nuvem._apagar_cofre = lambda: cofre.clear()
nuvem._ler_cofre = lambda: (cofre["email"], cofre["renovar"]) if cofre else None

# ════════════════════════════════════════ 1. senha forte
print("— senha forte")
confere("senha boa passa", nuvem.conferir_senha("Ab3$xyzw") == [])
confere("curta, sem maiúscula, sem número, sem símbolo",
        nuvem.conferir_senha("abc") == nuvem.REGRAS_SENHA[0:1] + nuvem.REGRAS_SENHA[1:2] + nuvem.REGRAS_SENHA[3:5])
confere("letra com acento não conta como maiúscula (igual ao Supabase)", nuvem.REGRAS_SENHA[1] in
        nuvem.conferir_senha("Éxyz123$"))
confere("não pode ter parte do e-mail", nuvem.REGRAS_SENHA[5] in
        nuvem.conferir_senha("Maria.2026$", "maria.silva@empresa.com"))
confere("não pode ter o nome", nuvem.REGRAS_SENHA[5] in nuvem.conferir_senha("xSilva#2026", nome="Ana Silva"))
confere("senha provisória gerada é sempre forte", all(nuvem.conferir_senha(nuvem.gerar_senha_provisoria()) == []
                                                      for _ in range(50)))

# ════════════════════════════════════════ 2. frases de erro do Supabase
print("— frases de erro")
F = nuvem._frase_erro
confere("senha fraca (GoTrue)", F(422, "weak_password", "x", "/auth/v1/signup").startswith("Senha fraca"))
confere("e-mail já existe", "Já existe uma conta" in F(422, "user_already_exists", "x", "/auth/v1/signup"))
confere("muitas tentativas", "Muitas tentativas" in F(429, "", "x", "/auth/v1/token"))
confere("senha errada", F(400, "invalid_credentials", "x", "/auth/v1/token") == "E-mail ou senha não conferem.")
confere("ficha vencida = sessão expirou", F(400, "refresh_token_not_found", "x", "/auth") == nuvem.SESSAO_EXPIROU)
confere("erro do banco em português passa direto",
        F(400, "P0001", "Você é o último administrador.", "/rest/v1/rpc/excluir_minha_conta")
        == "Você é o último administrador.")
confere("42501 com frase nossa passa direto",
        F(403, "42501", "Só o administrador do OnSafe libera contas.", "/rest") == "Só o administrador do Performance SST "
        "libera contas.")
confere("42501 da regra RLS vira 'sem acesso'",
        F(403, "42501", "new row violates row-level security policy", "/rest") == nuvem.SEM_ACESSO)
confere("401 = sessão expirou", F(401, "", "JWT expired", "/rest") == nuvem.SESSAO_EXPIROU)
confere("função que não existe lá = nuvem antiga", F(404, "PGRST202", "x", "/rest/v1/rpc/eu") == nuvem.NUVEM_ANTIGA)

# ════════════════════════════════════════ 3. cadastro, entrar, continuar (com a nuvem falsa)
print("— conta")
pedidos = []      # o que o programa pediu para a "nuvem"
respostas = {}    # caminho -> resposta (ou erro) da "nuvem"


def pedir_falso(metodo, caminho, token=None, esquema=None, cabecalhos=None, **kw):
    pedidos.append((metodo, caminho, kw.get("json")))
    # procura o caminho inteiro (com ?grant_type=...) e, se não achar, sem o que vem depois do "?"
    r = respostas[caminho] if caminho in respostas else respostas.get(caminho.split("?")[0])
    if isinstance(r, Exception):
        raise r
    return r() if callable(r) else r


nuvem._pedir = pedir_falso
LOGIN = {"access_token": "t1", "refresh_token": "r1", "expires_in": 3600}

e = levanta(nuvem.cadastrar, "Ana", "ana@empresa.com", "Ab3$xyzw")
confere("cadastro: pede o nome completo", "nome completo" in str(e))
e = levanta(nuvem.cadastrar, "Ana Souza", "ana@empresa", "Ab3$xyzw")
confere("cadastro: e-mail inválido", "e-mail válido" in str(e))
e = levanta(nuvem.cadastrar, "Ana Souza", "ana@empresa.com", "Ab3$xyzw", aceitou_termos=False)
confere("cadastro: sem marcar a caixinha dos termos não cria", "aceite os termos" in str(e))
e = levanta(nuvem.cadastrar, "Ana Souza", "ana@empresa.com", "Ab3$xyzw", confirmar="Ab3$xyzW")
confere("cadastro: confirmação de senha diferente", "não são iguais" in str(e))
e = levanta(nuvem.cadastrar, "Ana Souza", "ana@empresa.com", "abcdefgh")
confere("cadastro: senha fraca diz o que falta", "Senha fraca" in str(e) and "MAIÚSCULA" in str(e))
confere("cadastro com erro não chamou a nuvem", pedidos == [])

respostas["/auth/v1/signup"] = LOGIN
respostas["/rest/v1/rpc/eu"] = {"nome": "Ana Souza", "papel": "membro", "funcao": "Técnico(a) de segurança",
                                "situacao": "pendente", "senha_provisoria": False, "versao_aceita": nuvem.VERSAO_TERMOS}
e = levanta(nuvem.cadastrar, " Ana  Souza ", "Ana@Empresa.com ", "Ab3$xyzw", funcao="Técnico(a) de segurança",
            confirmar="Ab3$xyzw")
confere("cadastro novo: fica esperando o administrador (CadastroPendente)", isinstance(e, nuvem.CadastroPendente))
cad = next(p for p in pedidos if p[1] == "/auth/v1/signup")[2]
confere("cadastro manda e-mail minúsculo e o nome arrumado", cad["email"] == "ana@empresa.com"
        and cad["data"]["nome"] == "Ana Souza")
confere("cadastro manda a versão dos termos aceita e a marca do Prumo",
        cad["data"]["versao_termos"] == nuvem.VERSAO_TERMOS and cad["data"]["onsafe"] == "cadastro")
confere("conta pendente fica guardada no cofre (entra sozinha quando liberar)", cofre.get("email") == "ana@empresa.com")

respostas["/auth/v1/token?grant_type=password"] = LOGIN
respostas["/rest/v1/rpc/eu"] = {"nome": "Ana Souza", "papel": "admin", "funcao": "Coordenador(a)",
                                "situacao": "ativo", "senha_provisoria": True, "versao_aceita": "2026-01-01"}
s = nuvem.entrar("ana@empresa.com", "Ab3$xyzw")
confere("entrar: sessão com nome, papel e função", (s.nome, s.papel, s.funcao) ==
        ("Ana Souza", "admin", "Coordenador(a)"))
confere("termos de versão antiga: pede o aceite de novo", s.precisa_aceitar)
confere("senha provisória: avisa para trocar", s.senha_provisoria)

respostas["/rest/v1/rpc/aceitar_documentos"] = None
s.aceitar_documentos()
confere("aceitou: não pede mais", not s.precisa_aceitar and pedidos[-1][2] == {"versao": nuvem.VERSAO_TERMOS})

respostas["/auth/v1/user"] = {}
respostas["/rest/v1/rpc/senha_trocada"] = None
e = levanta(s.trocar_senha, "fraca")
confere("trocar senha: confere a força antes", "Senha fraca" in str(e))
s.trocar_senha("Nova#Senha9")
confere("trocar senha: avisa a nuvem que a provisória saiu", not s.senha_provisoria
        and any(p[1] == "/rest/v1/rpc/senha_trocada" for p in pedidos))

respostas["/rest/v1/rpc/redefinir_senha"] = None
prov = s.redefinir_senha("id-da-pessoa")
confere("administrador: senha provisória forte e mandada para a nuvem", nuvem.conferir_senha(prov) == [] and
        pedidos[-1][2] == {"usuario": "id-da-pessoa", "provisoria": prov})

# a página Usuários (só administradores): o programa manda para a nuvem exatamente o que a tela escolheu
respostas["/rest/v1/rpc/cadastros"] = None
confere("administrador: lista vazia vira [] (a tela não quebra)", s.cadastros() == [])
respostas["/rest/v1/rpc/aprovar"] = respostas["/rest/v1/rpc/desligar"] = None
s.aprovar("id-da-pessoa")
confere("administrador: liberar sem escolher o acesso libera como equipe",
        pedidos[-1][1:] == ("/rest/v1/rpc/aprovar", {"usuario": "id-da-pessoa", "papel": "membro"}))
s.aprovar("id-da-pessoa", "admin")
confere("administrador: mudar o acesso manda o papel escolhido", pedidos[-1][2]["papel"] == "admin")
s.desligar("id-da-pessoa")
confere("administrador: tirar o acesso", pedidos[-1][1:] == ("/rest/v1/rpc/desligar", {"usuario": "id-da-pessoa"}))

respostas["/rest/v1/rpc/eu"] = {"nome": "Bia Lima", "papel": "membro", "situacao": "desligado"}
e = levanta(nuvem.entrar, "bia@empresa.com", "Ab3$xyzw")
confere("conta desligada: não entra e esquece o cofre", str(e) == nuvem.DESLIGADO and not cofre)
respostas["/rest/v1/rpc/eu"] = None
e = levanta(nuvem.entrar, "bia@empresa.com", "Ab3$xyzw")
confere("fora da equipe: não entra", str(e) == nuvem.SEM_ACESSO)

confere("continuar sem cofre: tela de entrar", nuvem.continuar() is None)
cofre.update(email="ana@empresa.com", renovar="r0")
respostas["/auth/v1/token?grant_type=refresh_token"] = nuvem.ErroNuvem(nuvem.SESSAO_EXPIROU)
confere("continuar com ficha vencida: tela de entrar e cofre limpo", nuvem.continuar() is None and not cofre)
cofre.update(email="ana@empresa.com", renovar="r0")
respostas["/auth/v1/token?grant_type=refresh_token"] = nuvem.ErroNuvem("Sem conexão com a nuvem (internet).")
e = levanta(nuvem.continuar)
confere("continuar sem internet: avisa e NÃO apaga o cofre", "Sem conexão" in str(e) and cofre)

confere("esqueci a senha: manda falar com o administrador", "administrador" in str(levanta(nuvem.esqueci_senha, "x")))
confere("termos e privacidade abrem sem internet", nuvem.documento("termos").startswith("# Termos")
        and "## Resumo" in nuvem.documento("privacidade"))
confere("textos sem o e-mail de resumo da semana (não existe mais)",
        "resumo da semana" not in nuvem.documento("privacidade").lower())

respostas["/auth/v1/token?grant_type=password"] = nuvem.ErroNuvem("E-mail ou senha não conferem.")
e = levanta(s.apagar_conta, "errada")
confere("apagar conta com a senha errada: não apaga", str(e) == "A senha não confere.")

# ════════════════════════════════════════ 4. sincronia entre dois computadores
print("— sincronia")


class NuvemFalsa:
    """A tabela onsafe.registros na memória. Cada gravação ganha uma versão nova (como o gatilho)."""

    def __init__(self):
        self.linhas, self.versao = {}, 0

    def baixar(self, desde):
        return sorted((json.loads(json.dumps(r)) for r in self.linhas.values() if r["versao"] > desde),
                      key=lambda r: r["versao"])

    def gravar(self, itens):
        for i in itens:
            self.versao += 1
            # passa por JSON, como pela internet (datas viram texto, tuplas viram listas)
            self.linhas[(i["tabela"], i["chave"])] = json.loads(json.dumps(
                {"tabela": i["tabela"], "chave": i["chave"], "dados": i["dados"], "versao": self.versao},
                default=str))


class SessaoFalsa:
    def __init__(self, loja, email):
        self.loja, self.email, self.papel, self.falhar, self.enviados = loja, email, "membro", False, []

    def baixar_registros(self, desde, lote=1000):
        return self.loja.baixar(desde)

    def gravar_registros(self, itens, lote=500):
        if self.falhar:
            raise nuvem.ErroNuvem("Sem conexão com a nuvem (internet).")
        self.enviados.append(list(itens))
        self.loja.gravar(itens)


tmp = Path(tempfile.mkdtemp())
loja = NuvemFalsa()
A, B = banco.conectar(tmp / "a.db"), banco.conectar(tmp / "b.db")
sa, sb = SessaoFalsa(loja, "a@empresa.com"), SessaoFalsa(loja, "b@empresa.com")
OBRA = "DF - OBRA 171C"
DEM = A.execute("SELECT id FROM demandas WHERE origem = 'manual' AND frequencia = 'semanal' LIMIT 1").fetchone()[0]
PRAZO = date(2026, 12, 21)
CH_MARC = f"{OBRA}|{DEM}|{PRAZO.isoformat()}"

banco.salvar_visita(A, "v1", OBRA, "Técnico Um", datetime(2026, 12, 21, 9), datetime(2026, 12, 21, 10),
                    {"LV - Andaimes": {"Conforme": 3, "Não conforme": 1}}, arquivo=str(tmp / "auditoria_v1.xlsx"),
                    email="tec1@empresa.com")
banco.marcar_manual(A, OBRA, DEM, PRAZO, feita_em=PRAZO, marcado_por="Ana Souza")
with A:
    A.execute("INSERT INTO vencimentos (obra_id, demanda_id, vence_em) VALUES ((SELECT id FROM obras WHERE nome = ?),"
              " 'anual-pgr', '2027-02-01')", (OBRA,))
banco.recalcular(A, date(2026, 12, 21), date(2026, 12, 27), date(2026, 12, 23))

r = sincronia.sincronizar(sa, A, datetime(2026, 12, 23, 14, 32))
confere("A: 1ª sincronia sobe tudo", r["enviados"] > 0 and ("visitas", "v1") in loja.linhas
        and ("marcacoes", CH_MARC) in loja.linhas and ("vencimentos", f"{OBRA}|anual-pgr") in loja.linhas)
confere("A: os resultados também sobem", any(k[0] == "resultados" for k in loja.linhas))
confere("só o nome do arquivo vai para a nuvem (sem a pasta do usuário)",
        loja.linhas[("visitas", "v1")]["dados"]["arquivo"] == "auditoria_v1.xlsx")
confere("rodapé: 'salvo na nuvem às 14:32'",
        sincronia.ultima_sincronia(A, datetime(2026, 12, 23, 15)) == "salvo na nuvem às 14:32")
r = sincronia.sincronizar(sa, A)
confere("A: sem mudança, nada sobe de novo", r["enviados"] == 0 and r["apagados"] == 0)

r = sincronia.sincronizar(sb, B)
vb = B.execute("""SELECT o.nome, t.nome, v.arquivo FROM visitas v JOIN obras o ON o.id = v.obra_id
                  JOIN tecnicos t ON t.id = v.tecnico_id WHERE v.id = 'v1'""").fetchone()
confere("B: recebeu a visita com a obra e o técnico pelo nome",
        vb is not None and tuple(vb[:2]) == (OBRA, "Técnico Um"))
confere("B: arquivo que não existe neste computador fica vazio", vb[2] is None)
confere("B: recebeu as listas da visita", B.execute("SELECT conforme, nao_conforme FROM visita_setores "
                                                    "WHERE visita_id = 'v1'").fetchone()[:] == (3, 1))
confere("B: recebeu a marcação com o nome de quem marcou",
        B.execute("SELECT marcado_por FROM marcacoes_manuais").fetchone()[0] == "Ana Souza")
confere("B: recebeu os resultados", B.execute("SELECT COUNT(*) FROM resultados").fetchone()[0]
        == A.execute("SELECT COUNT(*) FROM resultados").fetchone()[0])
confere("B: feriados iguais nos dois não sobem de novo", r["enviados"] == 0)
r = sincronia.sincronizar(sb, B)
confere("B: 2ª sincronia não sobe nada", r["enviados"] == 0)

# mudança em B chega em A
banco.marcar_manual(B, OBRA, DEM, PRAZO, feita_em=PRAZO, marcado_por="Ana Souza", observacao="corrigido")
r = sincronia.sincronizar(sb, B)
confere("B: mudou uma marcação, sobe só ela", r["enviados"] == 1)
sincronia.sincronizar(sa, A)
confere("A: recebeu a mudança de B", A.execute("SELECT observacao FROM marcacoes_manuais").fetchone()[0] == "corrigido")
confere("A: depois de receber, não devolve a mesma linha", sincronia.sincronizar(sa, A)["enviados"] == 0)

# apagar em A apaga em B
with A:
    A.execute("DELETE FROM marcacoes_manuais")
r = sincronia.sincronizar(sa, A)
confere("A: apagou a marcação, a nuvem fica sabendo", r["apagados"] == 1 and loja.linhas[("marcacoes", CH_MARC)]
        ["dados"] is None)
sincronia.sincronizar(sb, B)
confere("B: a marcação sumiu aqui também", B.execute("SELECT COUNT(*) FROM marcacoes_manuais").fetchone()[0] == 0)

# os dois mudam a mesma linha: vale a de quem sincronizou por último
with A:
    A.execute("UPDATE vencimentos SET vence_em = '2027-03-01'")
with B:
    B.execute("UPDATE vencimentos SET vence_em = '2027-04-01'")
sincronia.sincronizar(sa, A)
sincronia.sincronizar(sb, B)
sincronia.sincronizar(sa, A)
va = A.execute("SELECT vence_em FROM vencimentos").fetchone()[0]
vb = B.execute("SELECT vence_em FROM vencimentos").fetchone()[0]
confere("mesma linha mudada nos dois: os dois terminam iguais (a última)", va == vb == "2027-04-01")

# sem internet: nada se perde
banco.marcar_manual(B, OBRA, DEM, PRAZO + timedelta(days=7), feita_em=PRAZO, marcado_por="Bia Lima")
sb.falhar = True
e = levanta(sincronia.sincronizar, sb, B)
confere("sem internet: avisa com a frase pronta", isinstance(e, nuvem.ErroNuvem))
sb.falhar = False
r = sincronia.sincronizar(sb, B)
confere("internet voltou: a marcação feita sem internet sobe", r["enviados"] == 1
        and loja.linhas[("marcacoes", f"{OBRA}|{DEM}|{(PRAZO + timedelta(days=7)).isoformat()}")]["dados"])

# linha estragada na nuvem não trava as outras, e volta a ser tentada
loja.gravar([{"tabela": "marcacoes", "chave": "x|y|z", "dados": {"obra": OBRA}}])  # falta demanda e prazo
ruim = loja.versao
loja.gravar([{"tabela": "feriados", "chave": "2027-07-09", "dados": {"data": "2027-07-09", "nome": "Teste",
                                                                    "abrangencia": "local"}}])
loja.gravar([{"tabela": "tabela_do_futuro", "chave": "1", "dados": {"x": 1}}])
r = sincronia.sincronizar(sa, A)
confere("linha estragada: as outras entram assim mesmo",
        A.execute("SELECT nome FROM feriados WHERE data = '2027-07-09'").fetchone()[0] == "Teste")
confere("linha estragada: o ponto de parada fica antes dela (tenta de novo depois)",
        int(sincronia.ler_estado(A, "cursor")) < ruim)
confere("tabela de uma versão mais nova do programa é ignorada sem erro", r is not None)

# uma sincronia por vez
sincronia._trava.acquire()
confere("com outra sincronia rodando, a segunda não faz nada", sincronia.sincronizar(sa, A) is None)
sincronia._trava.release()

# frases do rodapé
sincronia.gravar_estado(A, "ultima_sincronia", "2026-12-22T09:05:00")
confere("rodapé: ontem", sincronia.ultima_sincronia(A, datetime(2026, 12, 23, 8)) == "salvo na nuvem ontem às 09:05")
confere("rodapé: outra data", sincronia.ultima_sincronia(A, datetime(2026, 12, 28)) ==
        "salvo na nuvem em 22/12 às 09:05")
confere("rodapé: nunca sincronizou", sincronia.ultima_sincronia(banco.conectar(tmp / "c.db")) ==
        "ainda não foi para a nuvem")

# apagar a conta troca o nome nas marcações deste computador
nuvem._anonimizar_local("Bia Lima", B)
confere("conta apagada: marcações daqui ficam com 'pessoa removida'",
        B.execute("SELECT marcado_por FROM marcacoes_manuais").fetchone()[0] == "pessoa removida")

# administrador: a sincronia guarda quem espera liberação (para o aviso)
sa.papel = "admin"
sa.cadastros = lambda: [{"usuario": "u1", "nome": "Caio Reis", "situacao": "pendente"},
                        {"usuario": "u2", "nome": "Ana Souza", "situacao": "ativo"}]
sincronia.sincronizar(sa, A)
confere("administrador: guarda só as contas pendentes",
        json.loads(sincronia.ler_estado(A, "cadastros_pendentes")) == [{"usuario": "u1", "nome": "Caio Reis"}])

# ════════════════════════════════════════ 5. avisos perto do relógio
print("— avisos")
C = banco.conectar(tmp / "avisos.db")
HOJE = date(2026, 12, 23)  # quarta
banco.salvar_visita(C, "v1", OBRA, "Técnico Um", datetime(2026, 12, 14, 9), None, {})
banco.recalcular(C, HOJE, HOJE, HOJE)
de_hoje = C.execute("SELECT COUNT(*) FROM resultados WHERE prazo = ? AND situacao IN ('a_fazer', 'sem_marcacao')",
                    (HOJE.isoformat(),)).fetchone()[0]
confere("(preparo) existe demanda com prazo hoje", de_hoje > 0)


def em(h, m=0, dia=HOJE):
    return datetime(dia.year, dia.month, dia.day, h, m)


confere("antes das 14:00: sem aviso de demanda", [a for a in avisos.novos(C, em(13, 59)) if a.tipo == "demanda"] == [])
lista = [a for a in avisos.novos(C, em(14, 5)) if a.tipo == "demanda"]
confere("14:05: um aviso só, com todas as obras juntas", len(lista) == 1 and lista[0].chave == "demanda:2026-12-23:14")
confere("aviso de demanda abre a Semana", lista[0].tela == "semana" and "171C" in lista[0].texto)
avisos.marcar_mostrados(C, lista)
confere("já mostrado: não repete às 15:00", [a for a in avisos.novos(C, em(15)) if a.tipo == "demanda"] == [])
lista = [a for a in avisos.novos(C, em(17, 1)) if a.tipo == "demanda"]
confere("17:01: o segundo aviso do dia", len(lista) == 1 and lista[0].chave.endswith(":17"))
confere("sábado: sem aviso de demanda", [a for a in avisos.novos(C, em(14, 5, date(2026, 12, 26)))
                                         if a.tipo == "demanda"] == [])
D = banco.conectar(tmp / "avisos2.db")
banco.salvar_visita(D, "v1", OBRA, "Técnico Um", datetime(2026, 12, 14, 9), None, {})
banco.recalcular(D, HOJE, HOJE, HOJE)
lista = [a for a in avisos.novos(D, em(17, 30)) if a.tipo == "demanda"]
confere("programa aberto só às 17:30: um aviso que vale pelos dois horários",
        len(lista) == 1 and set(lista[0].chaves) == {"demanda:2026-12-23:14", "demanda:2026-12-23:17"})

with C:  # PGR vence em 25 dias; PCMSO em 200 (longe demais para avisar)
    for doc_id, dias in (("anual-pgr", 25), ("anual-pcmso", 200)):
        C.execute("INSERT INTO vencimentos (obra_id, demanda_id, vence_em) VALUES "
                  "((SELECT id FROM obras WHERE nome = ?), ?, ?)",
                  (OBRA, doc_id, (HOJE + timedelta(days=dias)).isoformat()))
doc = [a for a in avisos.novos(C, em(9)) if a.tipo == "documento"]
confere("documento a 25 dias: avisa (faixa de 30); a 200 dias: não", len(doc) == 1 and len(doc[0].chaves) == 1
        and doc[0].chave.endswith(":30") and "PGR" in doc[0].titulo and doc[0].tela == "ano")
avisos.marcar_mostrados(C, doc)
confere("documento: não repete na mesma faixa", [a for a in avisos.novos(C, em(10)) if a.tipo == "documento"] == [])
doc = [a for a in avisos.novos(C, em(9, dia=HOJE + timedelta(days=19))) if a.tipo == "documento"]
confere("documento: avisa de novo quando faltam 7 dias", len(doc) == 1 and doc[0].chave.endswith(":7"))
doc = [a for a in avisos.novos(C, em(9, dia=HOJE + timedelta(days=30))) if a.tipo == "documento"]
confere("documento vencido: diz que venceu", len(doc) == 1 and "venceu" in doc[0].titulo)
confere("faixas: 60, 30, 7 e no dia", [avisos._faixa(d) for d in (61, 60, 31, 30, 8, 7, 1, 0, -3)] ==
        [None, 60, 60, 30, 30, 7, 7, 0, 0])

sincronia.gravar_estado(C, "cadastros_pendentes", json.dumps([{"usuario": "u1", "nome": "Caio Reis"}]))
C.commit()
membro, admin = type("S", (), {"papel": "membro"})(), type("S", (), {"papel": "admin"})()
confere("conta pendente: membro não recebe aviso", [a for a in avisos.novos(C, em(9), membro) if a.tipo == "conta"]
        == [])
conta = [a for a in avisos.novos(C, em(9), admin) if a.tipo == "conta"]
confere("conta pendente: administrador recebe, abrindo a página Usuários",
        len(conta) == 1 and "Caio Reis" in conta[0].texto and conta[0].tela == "usuarios")
confere("tipo do aviso liga na chave certa das Configurações",
        tipo_do_aviso(avisos.Aviso("documento:x", "t", "x", tipo="documento")) == "aviso_documento"
        and tipo_do_aviso(avisos.Aviso("demanda:x", "t", "x")) == "aviso_demanda")

for c in (A, B, C, D):
    c.close()
print(f"\n{ok} testes passaram.")
