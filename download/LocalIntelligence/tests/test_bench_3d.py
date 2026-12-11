"""3d: suítes novas nas notas, saturadas com menos peso, teto maior no MATH/LiveCodeBench e remedição só do que foi cortado."""
import unittest
from unittest import mock

from li import papeis, resultados
from li.bench import suites

NOVAS = {"lcb", "math", "pratico_pt", "agente", "contexto_longo"}
SATURADAS = {"mmlu_pt", "humaneval", "gsm8k"}


class TestPesos(unittest.TestCase):
    def test_somam_1_e_usam_as_suites_novas(self):
        usadas = set()
        for p in papeis.PAPEIS:
            self.assertAlmostEqual(sum(p["pesos"].values()), 1.0, places=6, msg=p["id"])
            usadas |= set(p["pesos"])
        self.assertTrue(NOVAS <= usadas, NOVAS - usadas)

    def test_quem_foi_medido_antes_das_novas_continua_com_nota(self):
        for p in papeis.PAPEIS:
            antigas = sum(v for k, v in p["pesos"].items() if k not in NOVAS)
            self.assertGreaterEqual(antigas, 0.5, p["id"])   # a nota exige 50% de cobertura

    def test_saturadas_nao_dominam(self):
        for p in papeis.PAPEIS:
            if p["id"] == "visao":
                continue
            self.assertLessEqual(sum(v for k, v in p["pesos"].items() if k in SATURADAS), 0.40, p["id"])


class TestTetoECortados(unittest.TestCase):
    def test_teto_longo(self):
        self.assertGreaterEqual(suites.TETO_LONGO, 3072)
        self.assertEqual(resultados.REMEDIR_CORTADOS, {"math": suites.TETO_LONGO, "lcb": suites.TETO_LONGO})

    def test_so_o_cortado_com_teto_antigo_volta_para_a_fila(self):
        base = {"modelo": "m", "digest": "d", "modo": "base", "valido": True, "amostra": "h", "protocolo": "v3"}
        linhas = [
            dict(base, suite="math", item="math-1", ok=False, falha="cortado"),               # teto antigo: volta
            dict(base, suite="math", item="math-2", ok=True),                                # acertou: fica
            dict(base, suite="lcb", item="lcb-1", ok=False, falha="cortado", teto=3072),      # já no teto novo: fica
            dict(base, suite="humaneval", item="he-1", ok=False, falha="cortado"),           # outra suíte: fica
        ]
        with mock.patch.object(resultados, "carregar", return_value=linhas):
            feitos = resultados.chaves_feitas("m", "d", "base")
        self.assertNotIn(("math", "math-1", "h"), feitos)
        self.assertIn(("math", "math-2", "h"), feitos)
        self.assertIn(("lcb", "lcb-1", "h"), feitos)
        self.assertIn(("humaneval", "he-1", "h"), feitos)

    def test_remedido_substitui_o_cortado(self):
        base = {"modelo": "m", "digest": "d", "modo": "base", "valido": True, "amostra": "h", "protocolo": "v3"}
        linhas = [dict(base, suite="math", item="math-1", ok=False, falha="cortado"),
                  dict(base, suite="math", item="math-1", ok=True, teto=3072)]
        with mock.patch.object(resultados, "carregar", return_value=linhas):
            self.assertIn(("math", "math-1", "h"), resultados.chaves_feitas("m", "d", "base"))
        self.assertEqual(resultados._construir_indice(linhas)[("m", "d", "base")]["suites"]["math"]["math-1"], 1)


if __name__ == "__main__":
    unittest.main()
