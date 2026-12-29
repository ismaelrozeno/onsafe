"""Memória da IA sem internet, conta ou banco. Rode com python testes/teste_robo_memoria.py."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from onsafe import robo as R


class Memoria(unittest.TestCase):
    def setUp(self):
        # Até descartar uma mudança só pode atingir a pasta temporária deste teste.
        pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        projeto = pasta / "projeto"
        self.enterContext(patch.multiple(
            R, PASTA=pasta, BASE=projeto / "base", COPIA=projeto / "copia",
            ARQ_ESTADO=pasta / "conversa.json", ARQ_INSTRUCOES=pasta / "instrucoes.md",
            _nuvem=lambda: None,
        ))
        self.hist = R.BASE / R.HISTORICO
        self.hist.parent.mkdir(parents=True)
        R.COPIA.mkdir()
        self.memoria = R.COPIA / "AGENTS.md"
        self.projeto = R.recurso("robo-instrucoes.md").read_text(encoding="utf-8")

    def test_recorte_em_bytes(self):
        # Registros do próprio OnSafe, com acentos e caracteres de quatro bytes.
        regras = "Atenção à obra 🦺\n" * 80
        R._copiar_instrucoes(regras)
        for i in range(30):
            self.hist.write_bytes(R.linha_historico(f"Obra {i:02} " + "á" * 500, f"Fim {i:02} " + "🦺" * 500))
        original = self.hist.read_bytes()
        R.escrever_instrucoes()
        dados = self.memoria.read_bytes()
        texto = dados.decode()
        self.assertLessEqual(len(dados), 32 * 1024)
        self.assertTrue(texto.startswith(self.projeto))
        self.assertIn(regras.strip(), texto)
        self.assertNotIn("Obra 00", texto)
        blocos = original.decode().strip().split("\n\n")[1:]
        quantidade = texto.count("· Pedido:")
        self.assertGreater(quantidade, 1)
        self.assertTrue(texto.endswith("\n\n".join(blocos[-quantidade:]) + "\n"))
        # A próxima publicação ainda leva as mudanças antigas, inclusive a primeira.
        self.assertEqual(self.hist.read_bytes(), original)
        self.assertTrue(R.linha_historico("Outra", "Pronto").startswith(original))

    def test_escolhe_mudancas_inteiras(self):
        # Se uma mudança ocupar mais que a sobra, outra menor ainda pode caber.
        for pedido in ("Antiga", "Grande" * 100, "Recente"):
            self.hist.write_bytes(R.linha_historico(pedido, "Concluída"))
        recorte = R._historico_recente(220)
        self.assertIn(b"Antiga", recorte)
        self.assertIn(b"Recente", recorte)
        self.assertNotIn(b"Grande", recorte)
        self.assertEqual(recorte.count("Feito: Concluída".encode()), 2)
        # Um byte a menos elimina um bloco inteiro, sem cortar a última resposta.
        self.assertEqual(R._historico_recente(len(recorte)), recorte)
        menor = R._historico_recente(len(recorte) - 1)
        self.assertNotIn(b"Antiga", menor)
        self.assertIn(b"Recente", menor)
        self.assertTrue(menor.endswith("Feito: Concluída\n".encode()))

    def test_limite_exato(self):
        # Primeiro sem histórico, depois com espaço exato e com um byte a menos.
        R.escrever_instrucoes()
        self.assertEqual(self.memoria.read_bytes(), self.projeto.encode())
        self.hist.write_bytes(R.linha_historico("Revisar", "Feito"))
        R.escrever_instrucoes()
        completo = self.memoria.read_bytes()
        with patch.object(R, "LIMITE_MEMORIA", len(completo)):
            R.escrever_instrucoes()
            self.assertEqual(self.memoria.read_bytes(), completo)
        with patch.object(R, "LIMITE_MEMORIA", len(self.projeto.encode())):
            R.escrever_instrucoes()
            self.assertEqual(self.memoria.read_bytes(), self.projeto.encode())
        with patch.object(R, "LIMITE_MEMORIA", len(self.projeto.encode()) - 1), self.assertRaises(R.ErroRobo):
            R.escrever_instrucoes()

    def test_instrucao_grande_vai_no_pedido(self):
        # A nuvem aceita até 8.000 caracteres. O pedido deve levar o texto inteiro mesmo ao retomar.
        regras = "🦺" * 8000
        R._copiar_instrucoes(regras)
        c = R.Conversa()
        c.prov = R.PROVEDORES["chatgpt"]
        with patch.object(c, "_em_fundo", lambda fazer, volta: fazer()), patch.object(c, "_turno") as turno:
            for sessao in (None, "retomada"):
                c.sessao_ia = sessao
                c.pedir("Revisar")
                self.assertEqual(self.memoria.read_bytes(), self.projeto.encode())
                pedido = turno.call_args.args[0]
                self.assertIn(regras, pedido)
                self.assertTrue(pedido.endswith("# Pedido\n\nRevisar"))
        self.assertEqual(R.minhas_instrucoes(), regras)

    def test_aviso_e_reabertura(self):
        # Repetir o envio, receber respostas ou deixar o pedido vazio não aumenta o contador.
        c = R.Conversa()
        c.prov = R.PROVEDORES["chatgpt"]
        c.sessao_ia = "atual"
        with patch.object(c, "_em_fundo"):
            for _ in range(19):
                c.pedir("Continuar")
                c._ir("livre")
            c.tentar_de_novo()
            c._ir("livre")
            c.pedir(" ")
            c.dizer("aviso", "Tudo certo")
            self.assertIs(c.conversa_longa(), False)
            c.pedir("Mais um")
        self.assertIs(c.conversa_longa(), True)
        for _ in range(101):
            c.dizer("robo", "Resposta")
        c._guardar()
        outra = R.Conversa()
        self.assertIs(outra.conversa_longa(), True)
        outra.conversa_nova()
        self.assertIs(outra.conversa_longa(), False)
        self.assertIs(R.Conversa().conversa_longa(), False)

    def test_conversa_antiga_e_descarte(self):
        # O formato anterior não tinha contador. Descartar encerra a sessão sem apagar as falas.
        dados = {"sessao": "antiga", "mensagens": [{"quem": "eu", "texto": "Pergunta"}] * 20}
        R.ARQ_ESTADO.write_text(json.dumps(dados), encoding="utf-8")
        c = R.Conversa()
        self.assertIs(c.conversa_longa(), True)
        c.arquivos = ["onsafe/tema.py"]
        c.conversa_nova()
        self.assertIs(c.conversa_longa(), True)
        c.descartar()
        self.assertTrue(c.mensagens)
        self.assertIs(R.Conversa().conversa_longa(), False)

    def test_trocar_de_provedor(self):
        # O Claude não retoma a conversa do ChatGPT, mesmo que a tela ainda mostre as falas.
        c = R.Conversa()
        c.prov = R.PROVEDORES["chatgpt"]
        c.sessao_ia = "anterior"
        for _ in range(20):
            c.dizer("eu", "Pedido")
        with (patch.object(c, "_em_fundo", lambda fazer, volta: fazer()),
              patch.object(R.Provedor, "instalado", return_value=True),
              patch.object(R.Provedor, "conectado", return_value=True)):
            c.conectar("claude")
        self.assertIsNone(c.sessao_ia)
        self.assertIs(c.conversa_longa(), False)


if __name__ == "__main__":
    unittest.main()
