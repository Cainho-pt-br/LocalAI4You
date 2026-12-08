"""Etapa 3b do benchmark: menos saturação.

  • MATH níveis 3–4 e LiveCodeBench congelados (resposta inteira / testes do juiz), no lugar de parte do GSM8K e HumanEval;
  • corretor do LiveCodeBench: compara a saída, libera só o stdin, barra fuga pelo `sys`;
  • ferramenta de discriminação: acha itens saturados, impossíveis e invertidos.

    python -m unittest tests.test_bench_dificeis -v
"""
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from li import PROTOCOLO  # noqa: E402
from li.bench import amostras, discriminacao, orcamento, pontuacao as P, suites  # noqa: E402


class TestAmostrasNovas(unittest.TestCase):
    def test_math_respostas_inteiras_e_areas_balanceadas(self):
        itens = amostras.carregar("math")["itens"]
        self.assertTrue(all(re.fullmatch(r"-?\d+", it["resposta"]) for it in itens))
        self.assertEqual(len({it["tipo"] for it in itens[:7]}), 7)   # o prefixo do nível mínimo/rápido cobre as 7 áreas
        self.assertEqual({it["nivel"] for it in itens}, {3, 4})

    def test_lcb_tem_testes_suficientes_e_intercala_dificuldade(self):
        itens = amostras.carregar("lcb")["itens"]
        self.assertTrue(all(len(it["testes"]) >= 5 for it in itens))
        self.assertEqual([it["dificuldade"] for it in itens[:4]], ["easy", "medium", "easy", "medium"])

    def test_niveis_cabem_nos_arquivos_e_suites_registradas(self):
        for s in ("math", "lcb"):
            n = amostras.carregar(s)["n"]
            for nv, cont in amostras.NIVEIS.items():
                self.assertLessEqual(cont[s], n, f"{s}/{nv}")
            self.assertIn(s, suites.ORDEM)
            self.assertIn(s, suites.EXECUTORES)
            self.assertIn(s, orcamento.TOKENS_ITEM)


ITEM = {"testes": [{"entrada": "3\n1 2 3\n", "saida": "6\n"}, {"entrada": "2\n5 5\n", "saida": "10"}]}


class TestCorretorLCB(unittest.TestCase):
    def test_certo(self):
        ok, why = P.lcb(ITEM, "```python\nn=int(input())\nprint(sum(map(int,input().split())))\n```")
        self.assertTrue(ok, why)

    def test_sys_stdin_permitido(self):
        ok, why = P.lcb(ITEM, "```python\nimport sys\nd=sys.stdin.read().split()\nprint(sum(map(int,d[1:])))\n```")
        self.assertTrue(ok, why)

    def test_errado_no_segundo_teste(self):
        ok, why = P.lcb(ITEM, "```python\ninput()\nprint(6)\n```")
        self.assertFalse(ok)
        self.assertIn("teste 2", why)

    def test_barra_disco_rede_e_fuga_pelo_sys(self):
        for c in ("import os\nprint(1)", "import socket", "import sys\nsys.modules['os']", "from sys import modules",
                  "open('x','w')", "__import__('os')"):
            ok, why = P.lcb(ITEM, f"```python\n{c}\n```")
            self.assertFalse(ok, c)
            self.assertIn("bloqueado", why, c)

    def test_humaneval_continua_sem_input(self):
        self.assertIsNotNone(P.bloqueado("x = input()"))
        self.assertIsNotNone(P.bloqueado("import sys"))

    def test_comparacao_por_tokens_e_tolerancia(self):
        self.assertTrue(P._mesma_saida("1 2\n3\n", "1 2 3"))
        self.assertTrue(P._mesma_saida("0.3333333333", "0.333333333333"))
        self.assertFalse(P._mesma_saida("Yes", "No"))
        self.assertFalse(P._mesma_saida("1 2", "1 2 3"))

    def test_loop_infinito_esgota_tempo(self):
        ok, why = P.lcb(ITEM, "```python\nwhile True:\n    pass\n```", timeout=1)
        self.assertFalse(ok)
        self.assertIn("tempo", why)


def _rows(tabela):
    """tabela: modelo → {item: 0/1} (suíte gsm8k)."""
    return [{"modelo": m, "digest": m, "suite": "gsm8k", "item": it, "modo": "base", "valido": True, "ok": bool(v), "protocolo": PROTOCOLO}
            for m, itens in tabela.items() for it, v in itens.items()]


class TestDiscriminacao(unittest.TestCase):
    def test_classifica(self):
        # 6 modelos do pior (m0) ao melhor (m5); "facil" todos acertam; "bom" só os melhores; "inv" só os piores; "imp" ninguém
        tab = {}
        for i in range(6):
            base = {f"x{j}": int(j < i + 2) for j in range(8)}   # nota cresce com i
            tab[f"m{i}"] = {**base, "facil": 1, "bom": int(i >= 3), "inv": int(i < 3), "imp": 0}
        a = discriminacao.analisar(_rows(tab), min_modelos=4)
        cls = {d["item"]: d["classe"] for d in a["suites"]["gsm8k"]["itens_detalhe"]}
        self.assertEqual(cls["facil"], "saturado")
        self.assertEqual(cls["bom"], "bom")
        self.assertEqual(cls["inv"], "invertido")
        self.assertEqual(cls["imp"], "impossivel")
        txt = discriminacao.relatorio(a)
        self.assertIn("gsm8k", txt)
        self.assertIn("invertido", txt)

    def test_poucos_modelos_nao_conclui(self):
        tab = {f"m{i}": {f"x{j}": 1 for j in range(6)} for i in range(2)}
        a = discriminacao.analisar(_rows(tab), min_modelos=4)
        self.assertEqual(a["suites"], {})
        self.assertIn("Meça mais modelos", discriminacao.relatorio(a))

    def test_regua_anterior_so_com_opcao(self):
        tab = {f"m{i}": {f"x{j}": int(j <= i) for j in range(6)} for i in range(5)}
        rows = [dict(r, protocolo="v2") for r in _rows(tab)]
        self.assertEqual(discriminacao.analisar(rows, min_modelos=4)["suites"], {})
        self.assertIn("gsm8k", discriminacao.analisar(rows, min_modelos=4, todas_reguas=True)["suites"])


if __name__ == "__main__":
    unittest.main()
