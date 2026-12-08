"""Régua v3 do benchmark: bugs que mudavam a nota.

  • letra de múltipla escolha ignora artigo ("A alternativa correta é a C" → C, não A);
  • tempo esgotado e erro do modelo contam 0 (antes eram descartados: favorecia o modelo instável);
  • Ollama fora do ar NÃO conta (é a máquina, não o modelo);
  • resposta cortada no limite de tokens conta como erro e aparece na taxa de corte;
  • estimativa de tempo não soma a suíte de visão para quem não lê imagem;
  • resultados de régua anterior não se misturam com os atuais.

    python -m unittest tests.test_bench_regua -v
"""
import json
import socket
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from li import PROTOCOLO, config, resultados  # noqa: E402
from li.bench import custo, suites  # noqa: E402
from li.bench.pontuacao import extrair_letra  # noqa: E402
from li.ollama import ErroOllama, _tipo_erro_rede  # noqa: E402


class TestLetra(unittest.TestCase):
    CASOS = [
        # (resposta do modelo, letra esperada)
        ("A alternativa correta é a C.", "C"),
        ("A resposta correta é a C", "C"),
        ("A resposta é a letra D", "D"),
        ("Resposta: a alternativa B", "B"),
        ("Resposta: B", "B"),
        ("A resposta correta é a alternativa **D**.", "D"),
        ("O é a vogal... a resposta é E", "E"),
        ("Analisando: A errada, B errada. Fico com a D.", "D"),
        ("A é a correta.", "A"),
        ("Letra C", "C"),
        ("The answer is the B.", "B"),
        ("The correct answer is A.", "A"),
        ("A is correct.", "A"),
        ("Answer: D", "D"),
        ("I think the correct option is (c)", "C"),
        ("**b**", "B"),
        ("\\boxed{C}", "C"),
        ("C", "C"),
        ("a)", "A"),
        ("<think>talvez A</think>\nE", "E"),
        ("A banana é amarela. A", "A"),
    ]

    def test_frases_pt_en(self):
        for texto, esperado in self.CASOS:
            with self.subTest(texto):
                self.assertEqual(extrair_letra(texto, "ABCDE"), esperado)

    def test_artigo_nao_vira_letra(self):
        # sem nenhuma letra de verdade, o artigo não pode ser lido como resposta
        self.assertEqual(extrair_letra("A questão é difícil e o enunciado confunde.", "ABCDE"), "")
        self.assertEqual(extrair_letra("O correto seria pensar melhor.", "ABCDE"), "")

    def test_so_letras_validas(self):
        self.assertEqual(extrair_letra("A resposta é F", "ABCD"), "")
        self.assertEqual(extrair_letra("A resposta é J", "ABCDEFGHIJ"), "J")


class OllamaFalso:
    """Devolve respostas prontas ou levanta o erro pedido, como o li.ollama.Ollama."""

    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.chamadas = resposta, erro, []

    def chat(self, modelo, msgs, **kw):
        self.chamadas.append(kw)
        if self.erro:
            raise self.erro
        r = dict(self.resposta)
        r["message"] = dict(r.get("message") or {})
        return r


GSM = {"id": "gsm8k-1", "pergunta": "Quanto é 6 x 7?", "resposta": "42"}


class TestTempoErroCorte(unittest.TestCase):
    def test_resposta_normal(self):
        oll = OllamaFalso({"message": {"content": "6 x 7 = 42\n#### 42"}, "eval_count": 12, "eval_duration": 1e9, "done_reason": "stop"})
        r = suites.executar_item(oll, "gsm8k", "m", GSM, 8192)
        self.assertTrue(r["ok"])
        self.assertTrue(r["valido"])
        self.assertFalse(r["cortado"])
        self.assertNotIn("falha", r)

    def test_tempo_esgotado_conta_zero(self):
        r = suites.executar_item(OllamaFalso(erro=ErroOllama("sem resposta", "tempo")), "gsm8k", "m", GSM, 8192)
        self.assertEqual((r["ok"], r["valido"], r["falha"]), (False, True, "tempo"))

    def test_erro_do_modelo_conta_zero(self):
        r = suites.executar_item(OllamaFalso(erro=ErroOllama("HTTP 500: runner terminated", "http")), "gsm8k", "m", GSM, 8192)
        self.assertEqual((r["ok"], r["valido"], r["falha"]), (False, True, "erro_api"))

    def test_falha_repetida_conta_e_foi_tentada_duas_vezes(self):
        oll = OllamaFalso(erro=ErroOllama("HTTP 500: runner terminated", "http"))
        r = suites.executar_item(oll, "gsm8k", "m", GSM, 8192)
        self.assertEqual(len(oll.chamadas), 2)
        self.assertTrue(r["repetiu"])

    def test_falha_so_na_primeira_chamada_nao_conta(self):
        # carga do Ollama com contexto grande: 1ª chamada volta HTTP 500, a 2ª responde
        class Carga(OllamaFalso):
            def chat(self, modelo, msgs, **kw):
                self.chamadas.append(kw)
                if len(self.chamadas) == 1:
                    raise ErroOllama("HTTP 500: llama runner process has terminated", "http")
                return {"message": {"content": "#### 42"}, "eval_count": 5, "eval_duration": 1e9, "done_reason": "stop"}
        r = suites.executar_item(Carga(), "gsm8k", "m", GSM, 8192)
        self.assertTrue(r["ok"])
        self.assertNotIn("falha", r)
        self.assertTrue(r["repetiu"])
        self.assertIn("HTTP 500", r["det"]["primeira_falha"])

    def test_ollama_fora_do_ar_nao_entra_na_nota(self):
        r = suites.executar_item(OllamaFalso(erro=ErroOllama("Ollama inacessível", "conexao")), "gsm8k", "m", GSM, 8192)
        self.assertEqual((r["valido"], r["falha"]), (False, "infra"))

    def test_cortado_pelo_done_reason_conta_erro_mesmo_acertando(self):
        # parou no meio da conta, mas o "último número" calhou de ser o certo: antes contava acerto
        oll = OllamaFalso({"message": {"content": "Primeiro 6 x 7 = 42 e depois"}, "eval_count": 900, "eval_duration": 1e10, "done_reason": "length"})
        r = suites.executar_item(oll, "gsm8k", "m", GSM, 8192)
        self.assertEqual((r["ok"], r["valido"], r["cortado"], r["falha"]), (False, True, True, "cortado"))

    def test_cortado_pela_contagem_quando_nao_ha_done_reason(self):
        oll = OllamaFalso({"message": {"content": "#### 42"}, "eval_count": 900, "eval_duration": 1e10})
        r = suites.executar_item(oll, "gsm8k", "m", GSM, 8192)
        self.assertTrue(r["cortado"])
        self.assertFalse(r["ok"])

    def test_visao_leve_tolera_resposta_curta(self):
        item = {"id": "v1", "pergunta": "Que cor é o quadrado?", "imagem": "x", "tipo": "cor", "resposta": "red"}
        oll = OllamaFalso({"message": {"content": "The square is red and it sits on"}, "eval_count": 80, "eval_duration": 1e9, "done_reason": "length"})
        r = suites.executar_item(oll, "visao_leve", "m", item, 4096)
        self.assertTrue(r["cortado"])
        self.assertTrue(r["ok"])


class TestTipoErroRede(unittest.TestCase):
    def test_classificacao(self):
        self.assertEqual(_tipo_erro_rede(socket.timeout("timed out")), "tempo")
        self.assertEqual(_tipo_erro_rede(TimeoutError()), "tempo")
        self.assertEqual(_tipo_erro_rede(urllib.error.URLError(socket.timeout("timed out"))), "tempo")
        self.assertEqual(_tipo_erro_rede(ConnectionRefusedError(111, "Connection refused")), "conexao")
        self.assertEqual(_tipo_erro_rede(urllib.error.URLError(ConnectionRefusedError(111, "refused"))), "conexao")


class TestCusto(unittest.TestCase):
    MAQ = {"gpu": {"nome": "GeForce RTX 5060 Ti 16 GB", "vram_gb": 16, "bw_gbs": 448}, "ram_gb": 32,
           "bw_gbs_min": 60, "bw_gbs_max": 80, "simd": ["avx2"]}

    def test_visao_so_para_quem_le_imagem(self):
        p = 5_000_000_000
        sem = custo.segundos(self.MAQ, [p], "padrao", [False])
        com = custo.segundos(self.MAQ, [p], "padrao", [True])
        self.assertLess(sem, com)
        # sem lista de visão = ninguém lê imagem (antes a suíte de visão entrava na conta de todos)
        self.assertEqual(custo.segundos(self.MAQ, [p], "padrao"), sem)
        self.assertEqual(custo.itens_do_nivel("padrao", visao=True) - custo.itens_do_nivel("padrao", visao=False), 12)


class TestResultados(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._ant = config.RESULTADOS
        config.RESULTADOS = Path(self.tmp.name) / "resultados.jsonl"

    def tearDown(self):
        config.RESULTADOS = self._ant
        self.tmp.cleanup()

    def _linha(self, item, ok, falha=None, protocolo=PROTOCOLO, suite="gsm8k"):
        d = {"modelo": "m", "digest": "d", "suite": suite, "item": item, "modo": "base", "valido": True, "ok": ok,
             "protocolo": protocolo, "ts": "2026-12-08T10:00:00"}
        if falha:
            d["falha"] = falha
        with open(config.RESULTADOS, "a", encoding="utf-8") as f:
            f.write(json.dumps(d) + "\n")

    def test_falhas_e_taxa_de_corte(self):
        self._linha("1", True)
        self._linha("2", False, "tempo")
        self._linha("3", False, "cortado")
        self._linha("4", False, "erro_api")
        r = resultados.resumo("m", "d")
        self.assertEqual(r["suites"]["gsm8k"]["n"], 4)       # os erros contam no denominador
        self.assertEqual(r["suites"]["gsm8k"]["acc"], 25.0)
        self.assertEqual(r["falhas"], {"tempo": 1, "erro_api": 1, "cortado": 1})
        self.assertEqual(r["taxa_corte"], 25.0)

    def test_regua_anterior_nao_se_mistura(self):
        self._linha("1", True, protocolo="v2")
        self._linha("2", True, protocolo="v2")
        self.assertIsNone(resultados.resumo("m", "d"))          # a nota atual não usa a régua antiga
        ant = resultados.resumo_anterior("m", "d")
        self.assertEqual(ant["regua_anterior"], "v2")
        self.assertEqual(ant["suites"]["gsm8k"]["n"], 2)
        self._linha("1", False)                                  # medido de novo na régua atual
        self.assertEqual(resultados.resumo("m", "d")["suites"]["gsm8k"]["n"], 1)


if __name__ == "__main__":
    unittest.main()
