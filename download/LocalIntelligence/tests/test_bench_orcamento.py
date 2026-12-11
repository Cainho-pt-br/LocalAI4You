"""Etapa 3a do benchmark: orçamento de tempo POR SUÍTE.

    python -m unittest tests.test_bench_orcamento -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from li import PROTOCOLO, config, resultados  # noqa: E402
from li.bench import orcamento, runner, suites  # noqa: E402


class TestConta(unittest.TestCase):
    def test_sem_velocidade_nao_corta(self):
        self.assertIsNone(orcamento.da_suite("gsm8k", 40, None))
        self.assertEqual(orcamento.timeout_item("gsm8k", None, "desligado", None), orcamento.TETO_ITEM_S)

    def test_modelo_lento_ganha_mais_tempo(self):
        rapido = orcamento.da_suite("gsm8k", 40, 100)
        lento = orcamento.da_suite("gsm8k", 40, 10)
        self.assertGreater(lento, 5 * rapido)

    def test_raciocinio_ganha_mais_tempo(self):
        self.assertGreater(orcamento.da_suite("gsm8k", 40, 50, "ligado"), 4 * orcamento.da_suite("gsm8k", 40, 50, "desligado"))

    def test_cada_suite_tem_o_seu(self):
        self.assertGreater(orcamento.da_suite("capitu", 10, 50), orcamento.da_suite("mmlu_pt", 10, 50))
        self.assertGreaterEqual(orcamento.da_suite("mmlu_pt", 1, 1000), orcamento.MIN_SUITE_S)

    def test_ultimo_item_ainda_tem_chance_justa(self):
        esp = orcamento.seg_item("gsm8k", 50)
        self.assertGreaterEqual(orcamento.timeout_item("gsm8k", 50, "desligado", 0.5), 2 * orcamento.FOLGA * esp)
        self.assertLessEqual(orcamento.timeout_item("gsm8k", 0.01, "ligado", 99999), orcamento.TETO_ITEM_S)

    def test_padrao_de_um_4b_cabe_no_alvo(self):
        # ~90 tok/s (4B numa GPU de 16 GB): o teto somado das suítes de texto do Padrão fica abaixo de ~25 min
        from li.bench import amostras
        teto = sum(orcamento.da_suite(s, n, 90) or 0 for s, n in amostras.NIVEIS["padrao"].items() if s in suites.ORDEM and s != "visao")
        esperado = sum(n * (orcamento.seg_item(s, 90)) for s, n in amostras.NIVEIS["padrao"].items() if s in suites.ORDEM and s != "visao")
        # 3d: o teto de 3072 tokens no MATH e no LiveCodeBench custa ~1 min a mais; as suítes saturadas cederam itens
        self.assertLess(esperado, 11.5 * 60)
        self.assertLess(teto, 25 * 60)


class OllamaNulo:
    cancelar = None

    def descarregar(self, m):
        pass


class TestRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._ant = config.RESULTADOS
        config.RESULTADOS = Path(self.tmp.name) / "resultados.jsonl"
        self.chamadas = []
        self.timeouts = []

        def item_lento(oll, s, mid, it, ctx, modo, tb, timeout=None):
            self.chamadas.append(it["id"])
            self.timeouts.append(timeout)
            return {"ok": True, "valido": True, "lat": 50.0, "det": {}, "resp": "x"}

        self.patches = [
            mock.patch.object(runner, "gate_gpu", return_value={"ok": True, "ctx": 8192}),
            mock.patch.object(runner, "medir_tps", return_value=100.0),
            mock.patch.object(runner, "ctx_nativo", return_value=None),
            mock.patch.object(suites, "descobrir_think_base", return_value=False),
            mock.patch.object(suites, "executar_item", side_effect=item_lento),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        config.RESULTADOS = self._ant
        self.tmp.cleanup()

    def _rodar(self):
        return runner.executar(OllamaNulo(), [{"id": "m", "digest": "d", "caps": ["completion"]}], "padrao", ["gsm8k", "mmlu_pt"])

    def test_suite_que_estoura_nao_come_o_tempo_da_outra(self):
        res = self._rodar()["m"]
        from li.bench import amostras
        n_gsm, n_mmlu = amostras.NIVEIS["padrao"]["gsm8k"], amostras.NIVEIS["padrao"]["mmlu_pt"]
        orc = orcamento.da_suite("gsm8k", n_gsm, 100.0)
        self.assertGreater(res["sem_tempo"], 0)
        rows = [json.loads(x) for x in config.RESULTADOS.read_text("utf-8").splitlines()]
        gsm = [r for r in rows if r["suite"] == "gsm8k"]
        mmlu = [r for r in rows if r["suite"] == "mmlu_pt"]
        perguntados = [r for r in gsm if r.get("falha") != "sem_tempo"]
        # pergunta até passar do orçamento da suíte (cada item "leva" 50 s), o resto fica sem tempo
        self.assertEqual(len(perguntados), int(orc // 50) + 1)
        self.assertEqual(len(self.chamadas), sum(1 for r in rows if r["suite"] != "_meta" and r.get("falha") != "sem_tempo"))
        self.assertTrue(all(not r["valido"] for r in gsm if r.get("falha") == "sem_tempo"))
        # a suíte seguinte começa com orçamento próprio: estoura também, mas pergunta os seus primeiros itens
        self.assertGreater(sum(1 for r in mmlu if r.get("falha") != "sem_tempo"), 0)
        self.assertEqual(res["feitos"] + res["sem_tempo"], n_gsm + n_mmlu)

    def test_sem_tempo_volta_na_proxima_rodada_e_sai_do_resumo(self):
        self._rodar()
        r1 = resultados.resumo("m", "d")
        self.assertGreater(r1["sem_tempo"], 0)
        self.assertIn("gsm8k", r1["sem_tempo_suites"])
        n_antes = r1["suites"]["gsm8k"]["n"]
        self.chamadas.clear()
        self._rodar()   # retomada: só os que ficaram sem tempo são perguntados de novo
        r2 = resultados.resumo("m", "d")
        self.assertGreater(r2["suites"]["gsm8k"]["n"], n_antes)
        self.assertLess(r2["sem_tempo"], r1["sem_tempo"])

    def test_timeout_do_item_vem_do_orcamento(self):
        self._rodar()
        self.assertTrue(all(t is not None and t <= orcamento.TETO_ITEM_S for t in self.timeouts))


class TestSemTempoNoResumo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._ant = config.RESULTADOS
        config.RESULTADOS = Path(self.tmp.name) / "resultados.jsonl"

    def tearDown(self):
        config.RESULTADOS = self._ant
        self.tmp.cleanup()

    def test_sem_tempo_nao_entra_na_nota(self):
        rows = [{"modelo": "a", "digest": "d", "suite": "gsm8k", "item": str(i), "modo": "base", "valido": True, "ok": True,
                 "protocolo": PROTOCOLO, "ts": "2026-12-08"} for i in range(5)]
        rows += [{"modelo": "a", "digest": "d", "suite": "gsm8k", "item": str(i), "modo": "base", "protocolo": PROTOCOLO,
                  "ts": "2026-12-08", **suites.sem_tempo(60)} for i in range(5, 8)]
        config.RESULTADOS.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")
        r = resultados.resumo("a", "d")
        self.assertEqual(r["suites"]["gsm8k"]["n"], 5)
        self.assertEqual(r["suites"]["gsm8k"]["acc"], 100.0)
        self.assertEqual(r["sem_tempo"], 3)
        self.assertEqual(r["suites"]["gsm8k"]["sem_tempo"], 3)
        self.assertNotIn(("gsm8k", "6", None), resultados.chaves_feitas("a", "d", "base"))


if __name__ == "__main__":
    unittest.main()
