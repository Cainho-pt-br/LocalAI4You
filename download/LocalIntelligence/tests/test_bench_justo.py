"""Etapa 2 do benchmark: comparação justa.

  • itens idênticos em qualquer máquina: amostra só do arquivo congelado (nunca da rede), conferida pelo sha256,
    e o hash vai em cada resultado; a retomada e a comparação só usam respostas dadas aos MESMOS itens;
  • modo de raciocínio registrado e mostrado; comparar quem pensou com quem não pensou gera aviso;
  • na lista por função, quem empata estatisticamente com o 1º é marcado (em vez de ordenar por décimos).

    python -m unittest tests.test_bench_justo -v
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from li import PROTOCOLO, config, decide, resultados  # noqa: E402
from li.bench import amostras, suites  # noqa: E402


class TestAmostrasCongeladas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._ant = config.AMOSTRAS
        config.AMOSTRAS = Path(self.tmp.name)
        shutil.copy(self._ant / "gsm8k.json", config.AMOSTRAS / "gsm8k.json")
        amostras._CACHE.clear()

    def tearDown(self):
        config.AMOSTRAS = self._ant
        amostras._CACHE.clear()
        self.tmp.cleanup()

    def test_nunca_vai_a_rede(self):
        with mock.patch.object(amostras, "http_json", side_effect=AssertionError("foi à rede")):
            itens = amostras.itens_do_nivel("gsm8k", "padrao")
        self.assertEqual(len(itens), amostras.NIVEIS["padrao"]["gsm8k"])

    def test_arquivo_faltando_avisa_em_vez_de_baixar(self):
        with mock.patch.object(amostras, "http_json", side_effect=AssertionError("foi à rede")):
            with self.assertRaises(amostras.AmostraIndisponivel):
                amostras.carregar("humaneval")

    def test_arquivo_alterado_e_recusado(self):
        arq = config.AMOSTRAS / "gsm8k.json"
        d = json.loads(arq.read_text("utf-8"))
        d["itens"][0]["resposta"] = "999999"          # alguém mexeu num gabarito
        arq.write_text(json.dumps(d), "utf-8")
        with self.assertRaises(amostras.AmostraIndisponivel) as cm:
            amostras.carregar("gsm8k")
        self.assertIn("sha256", str(cm.exception))

    def test_versao_errada_e_recusada(self):
        arq = config.AMOSTRAS / "gsm8k.json"
        d = json.loads(arq.read_text("utf-8"))
        d["versao"] = "1999-01-a"
        arq.write_text(json.dumps(d), "utf-8")
        with self.assertRaises(amostras.AmostraIndisponivel):
            amostras.carregar("gsm8k")

    def test_hash_e_o_do_arquivo_e_estavel(self):
        d = json.loads((config.AMOSTRAS / "gsm8k.json").read_text("utf-8"))
        self.assertEqual(amostras.hash_da_suite("gsm8k", "rapido"), d["sha256"][:16])
        self.assertEqual(amostras.hash_da_suite("gsm8k", "padrao"), amostras.hash_da_suite("gsm8k", "rapido"))


class TestHashesDoRepositorio(unittest.TestCase):
    def test_todas_as_amostras_do_repositorio_conferem(self):
        amostras._CACHE.clear()
        for arq in sorted(config.AMOSTRAS.glob("*.json")):
            with self.subTest(arq.name):
                amostras.carregar(arq.stem)          # levanta se o hash não confere

    def test_visao_leve_tem_hash_deterministico(self):
        self.assertEqual(amostras.hash_da_suite("visao_leve", "rapido"), amostras.hash_da_suite("visao_leve", "rapido"))


class TestRaciocinio(unittest.TestCase):
    def test_rotulos(self):
        self.assertEqual(suites.rotulo_raciocinio("base", False), "desligado")
        self.assertEqual(suites.rotulo_raciocinio("base", "low"), "nao_desliga")
        self.assertEqual(suites.rotulo_raciocinio("think", False), "ligado")


class BaseResultados(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._ant = config.RESULTADOS
        config.RESULTADOS = Path(self.tmp.name) / "resultados.jsonl"

    def tearDown(self):
        config.RESULTADOS = self._ant
        self.tmp.cleanup()

    def gravar(self, modelo, suite, acertos, total, amostra="h1", raciocinio="desligado", digest=None):
        with open(config.RESULTADOS, "a", encoding="utf-8") as f:
            for i in range(total):
                f.write(json.dumps({"modelo": modelo, "digest": digest or modelo + "-d", "suite": suite, "item": str(i), "modo": "base",
                                    "valido": True, "ok": i < acertos, "protocolo": PROTOCOLO, "amostra": amostra,
                                    "raciocinio": raciocinio, "ts": "2026-12-08T10:00:00"}) + "\n")


class TestResumoEComparacao(BaseResultados):
    def test_resumo_mostra_modo_e_hash(self):
        self.gravar("a", "gsm8k", 30, 40, raciocinio="nao_desliga")
        r = resultados.resumo("a", "a-d")
        self.assertEqual(r["raciocinio"], "nao_desliga")
        self.assertEqual(r["amostras"]["gsm8k"], "h1")
        self.assertEqual(r["suites"]["gsm8k"]["amostra"], "h1")

    def test_comparacao_avisa_raciocinio_diferente(self):
        for s in ("gsm8k", "mmlu_pro", "mmlu_pt"):
            self.gravar("a", s, 30, 40, raciocinio="nao_desliga")
            self.gravar("b", s, 20, 40)
        c = resultados.comparar(("a", "a-d"), ("b", "b-d"), "raciocinio")
        self.assertEqual(c["raciocinio"], {"a": "nao_desliga", "b": "desligado"})
        self.assertIn("raciocínio diferente", c["aviso"])

    def test_suite_com_amostra_diferente_fica_fora(self):
        for s in ("gsm8k", "mmlu_pro", "mmlu_pt"):
            self.gravar("a", s, 30, 40)
        self.gravar("b", "gsm8k", 30, 40, amostra="OUTRA")
        self.gravar("b", "mmlu_pro", 30, 40)
        self.gravar("b", "mmlu_pt", 30, 40)
        c = resultados.comparar(("a", "a-d"), ("b", "b-d"), "raciocinio")
        self.assertEqual(c["amostras_diferentes"], ["gsm8k"])
        self.assertNotIn("gsm8k", c["suites"])

    def test_retomada_so_reaproveita_mesmos_itens(self):
        self.gravar("a", "gsm8k", 1, 2, amostra="h1")
        feitos = resultados.chaves_feitas("a", "a-d", "base")
        self.assertIn(("gsm8k", "0", "h1"), feitos)
        self.assertNotIn(("gsm8k", "0", "h2"), feitos)


class TestEmpateComOLider(BaseResultados):
    def _inst(self, mid):
        return {"id": mid, "digest": mid + "-d", "bytes": 5_000_000_000, "caps": ["completion"],
                "medido": resultados.resumo(mid, mid + "-d")}

    def test_quem_empata_com_o_primeiro_e_marcado(self):
        # A e B praticamente iguais; C bem abaixo. Ordenar A > B por décimos seria ruído.
        for s in ("gsm8k", "mmlu_pro", "mmlu_pt"):
            self.gravar("a", s, 30, 40)
            self.gravar("b", s, 29, 40)
            self.gravar("c", s, 6, 40)
        inst = [self._inst(x) for x in ("a", "b", "c")]
        decide._RANK_CACHE.clear()
        rank = decide.ranking_por_papel(inst, {"raciocinio": "a"})["raciocinio"]
        por = {x["modelo"]: x for x in rank}
        self.assertTrue(por["a"].get("lider"))
        self.assertTrue(por["b"]["empate_lider"])
        self.assertFalse(por["c"]["empate_lider"])
        self.assertEqual(por["a"]["raciocinio"], "desligado")


if __name__ == "__main__":
    unittest.main()
