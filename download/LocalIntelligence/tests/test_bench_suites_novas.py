"""Etapa 3c do benchmark: agente com ferramentas reais, contexto longo e prático PT-BR.

Cada item tem de ter resposta certa possível (o gabarito confere com o próprio enunciado) e a resposta errada plausível
tem de falhar. A pasta do agente não deixa escapar para fora dela.

    python -m unittest tests.test_bench_suites_novas -v
"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from li.bench import agente, amostras, itens_pt, longo_gerador, suites, verificar  # noqa: E402

# ------------------------------------------------------------------ prático PT-BR: certo passa, errado plausível falha

CERTAS = {
    "pt-nota-json": '```json\n{"cnpj_emitente": "12.345.678/0001-90", "data_emissao": "2026-03-05", "valor_total": 1234.56}\n```',
    "pt-extenso": "Mil, duzentos e cinquenta reais e cinquenta centavos.",
    "pt-email-sindico": "Prezado senhor,\n\nSolicito, por gentileza, a troca da lâmpada queimada da garagem, que está deixando o local escuro.\n\nAtenciosamente,\nCarla",
    "pt-classificar": '{"1": "reclamacao", "2": "duvida", "3": "cancelamento", "4": "elogio"}',
    "pt-soma-reais": "R$ 2.038,66",
    "pt-datas": "07/03/2026\n05/12/2025\n31/12/2024",
    "pt-resumo-topicos": "- Bandeiras mostram se a conta de luz ficará mais cara.\n- Verde não tem acréscimo; amarela cobra extra por 100 kWh.\n- Vermelhas custam mais, comuns na seca com termelétricas ligadas.",
    "pt-cep-json": '{"cep": "22240-003", "cidade": "Rio de Janeiro", "uf": "RJ"}',
    "pt-linguagem-simples": "O inquilino deve pagar o aluguel e as taxas até o quinto dia útil do mês seguinte. Se atrasar, paga multa de 10%.",
    "pt-boleto-juros": "R$ 204,33",
}
ERRADAS = {
    "pt-nota-json": '{"cnpj_emitente": "12.345.678/0001-90", "data_emissao": "05/03/2026", "valor_total": 1234.56}',
    "pt-extenso": "mil duzentos e cinquenta reais",
    "pt-email-sindico": "Olá síndico, troca a lâmpada da garagem? Valeu, Carla",
    "pt-classificar": '{"1": "reclamacao", "2": "duvida", "3": "reclamacao", "4": "elogio"}',
    "pt-soma-reais": "R$ 2,038.66",
    "pt-datas": "03/07/2026\n05/12/2025\n12/31/2024",
    "pt-resumo-topicos": "- A energia fica mais cara.\n- Verde sem extra.\n- Vermelha é a mais cara.",
    "pt-cep-json": '{"cep": "22240003", "cidade": "Rio de Janeiro", "uf": "RJ"}',
    "pt-linguagem-simples": "O locatário deve fazer o adimplemento até o quinto dia útil, ou paga multa de 10%.",
    "pt-boleto-juros": "R$ 204,00",
}


class TestPraticoPT(unittest.TestCase):
    def test_todo_item_tem_resposta_certa_e_errada_conferidas(self):
        self.assertEqual({it["id"] for it in itens_pt.ITENS}, set(CERTAS))
        for it in itens_pt.ITENS:
            with self.subTest(it["id"]):
                ok, falhas = verificar.checar_todas(it["verificacoes"], CERTAS[it["id"]])
                self.assertTrue(ok, falhas)
                self.assertFalse(verificar.checar_todas(it["verificacoes"], ERRADAS[it["id"]])[0])

    def test_amostra_congelada_e_a_do_codigo(self):
        self.assertEqual(amostras.carregar("pratico_pt")["itens"], itens_pt.itens(len(itens_pt.ITENS)))


class TestVerificar(unittest.TestCase):
    def test_regras(self):
        self.assertTrue(verificar.checar({"regra": "contem", "valor": "Laboratório"}, "Setor: laboratorio.")[0])
        self.assertFalse(verificar.checar({"regra": "nao_contem", "valor": "energia"}, "a Energia elétrica")[0])
        self.assertTrue(verificar.checar({"regra": "nao_contem", "valor": "energia"}, "sinergia")[0])
        self.assertTrue(verificar.checar({"regra": "n_topicos", "n": 2}, "texto\n- a\n1. b")[0])
        self.assertTrue(verificar.checar({"regra": "json", "campos": {"v": 1234.56}}, 'ok {"v": "1.234,56"}')[0])
        self.assertFalse(verificar.checar({"regra": "json", "exato": True, "campos": {"a": 1}}, '{"a": 1, "b": 2}')[0])
        self.assertTrue(verificar.checar({"regra": "max_frases", "n": 2}, "Uma. Duas!")[0])
        self.assertFalse(verificar.checar({"regra": "max_frases", "n": 2}, "Uma. Duas. Três.")[0])


# ------------------------------------------------------------------ agente

class OllamaRoteiro:
    """Devolve, turno a turno, as chamadas de ferramenta de um roteiro; depois responde 'pronto'."""

    def __init__(self, roteiro):
        self.roteiro, self.turnos = list(roteiro), []

    def chat(self, modelo, msgs, **kw):
        self.turnos.append(msgs[-1])
        if self.roteiro:
            calls = [{"function": {"name": n, "arguments": a}} for n, a in self.roteiro.pop(0)]
            return {"message": {"role": "assistant", "content": "", "tool_calls": calls}, "eval_count": 20, "eval_duration": 1e8, "done_reason": "stop"}
        return {"message": {"role": "assistant", "content": "Concluído."}, "eval_count": 3, "eval_duration": 1e7, "done_reason": "stop"}


# estado final certo de cada tarefa (escrito por um "agente perfeito")
SOLUCOES = {
    "ag-soma": [[("read_file", {"path": "notas.txt"})], [("write_file", {"path": "total.txt", "content": "50"})]],
    "ag-config": [[("write_file", {"path": "config.json", "content": '{"nome": "loja", "porta": 8081, "debug": true}'})]],
    "ag-contar-csv": [[("list_files", {"folder": "dados"})],
                      [("write_file", {"path": "resumo.json", "content": '{"vendas_jan.csv": 3, "vendas_fev.csv": 5, "vendas_mar.csv": 2}'})]],
    "ag-renomear": [[("read_file", {"path": "rascunho.md"})],
                    [("write_file", {"path": "final.md", "content": "# Ata da reunião\n\n- Orçamento aprovado.\n- Próxima reunião: 12/09.\n"}),
                     ("delete_file", {"path": "rascunho.md"})]],
    "ag-achar": [[("write_file", {"path": "achado.txt", "content": "b.txt"})]],
    "ag-corrigir-lote": [[("write_file", {"path": "textos/1.txt", "content": "Please receive the package.\nWe receive mail daily.\n"}),
                          ("write_file", {"path": "textos/2.txt", "content": "Did you receive it?\n"})]],
    "ag-pedido-json": [[("write_file", {"path": "pedido.json", "content": json.dumps({"cliente": "Joana Prado", "itens": ["3 cadernos", "2 canetas azuis"], "total": 47.5})})]],
    "ag-leiame": [[("write_file", {"path": "relatorio/LEIAME.md", "content": "# Relatório\n\nO arquivo notas.txt tem 4 linhas.\n"})]],
}


class TestAgente(unittest.TestCase):
    def test_toda_tarefa_tem_solucao_que_passa(self):
        self.assertEqual({t["id"] for t in agente.TAREFAS}, set(SOLUCOES))
        for t in agente.TAREFAS:
            with self.subTest(t["id"]):
                ok, det, _ = agente.executar(OllamaRoteiro(SOLUCOES[t["id"]]), "m", t, 8192, False, 512, 60)
                self.assertTrue(ok, det)

    def test_dizer_que_fez_sem_fazer_nao_conta(self):
        for t in agente.TAREFAS:
            with self.subTest(t["id"]):
                ok, det, _ = agente.executar(OllamaRoteiro([]), "m", t, 8192, False, 512, 60)
                self.assertFalse(ok)
                self.assertTrue(det["sem_ferramenta"])

    def test_resultado_da_ferramenta_volta_ao_modelo(self):
        oll = OllamaRoteiro([[("read_file", {"path": "notas.txt"})]])
        agente.executar(oll, "m", agente.TAREFAS[0], 8192, False, 512, 60)
        self.assertEqual(oll.turnos[1]["role"], "tool")
        self.assertIn("30", oll.turnos[1]["content"])

    def test_pasta_nao_deixa_escapar(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp) / "w"
            raiz.mkdir()
            (Path(tmp) / "fora.txt").write_text("segredo")
            p = agente.Pasta(raiz)
            for caminho in ("../fora.txt", "/etc/passwd", "C:/Windows/win.ini", "a/../../fora.txt"):
                self.assertTrue(p.executar("read_file", {"path": caminho}).startswith("ERRO"), caminho)
                self.assertTrue(p.executar("write_file", {"path": caminho, "content": "x"}).startswith("ERRO"), caminho)
            try:
                (raiz / "link").symlink_to(Path(tmp) / "fora.txt")
            except OSError:
                return
            self.assertTrue(p.executar("read_file", {"path": "link"}).startswith("ERRO"))
            self.assertEqual((Path(tmp) / "fora.txt").read_text(), "segredo")

    def test_argumentos_em_texto_json_e_limite_de_tamanho(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = agente.Pasta(Path(tmp))
            self.assertTrue(p.executar("write_file", '{"path": "a.txt", "content": "oi"}').startswith("ok"))
            self.assertTrue(p.executar("write_file", {"path": "b.txt", "content": "x" * (agente.MAX_BYTES + 1)}).startswith("ERRO"))

    def test_turnos_limitados(self):
        infinito = [[("list_files", {})]] * 50
        ok, det, _ = agente.executar(OllamaRoteiro(infinito), "m", agente.TAREFAS[0], 8192, False, 512, 60)
        self.assertEqual(det["passos"], agente.MAX_PASSOS)


# ------------------------------------------------------------------ contexto longo

def _resposta_certa(doc, item):
    """Lê o documento como um leitor perfeito e responde."""
    q = item["pergunta"]
    linhas = doc.splitlines()
    if "valor do lançamento" in q:
        num = re.search(r"nº (\d+)", q).group(1)
        linha = next(l for l in linhas if f"nº {num} " in l)
        return re.search(r"Valor: (R\$ [\d.,]+)", linha).group(1)
    if "Vidraçaria" in q:
        linha = next(l for l in linhas if "Vidraçaria Horizonte" in l)
        return re.search(r"aprovação: ([^—]+?) —", linha).group(1)
    if "cancelado" in q:
        forn = re.search(r"fornecedor (.+?) estão", q).group(1)
        return str(sum(1 for l in linhas if f"Fornecedor: {forn} " in l and "Situação: cancelado" in l))
    linha = next(l for l in linhas if "gerador a diesel" in l)
    pessoa = re.search(r"aprovação: ([^—]+?) —", linha).group(1)
    return next(l for l in linhas if l.startswith(f"- {pessoa}:")).split("setor de ")[1]


class TestContextoLongo(unittest.TestCase):
    def setUp(self):
        self.d = amostras.carregar("contexto_longo")

    def test_congelado_e_deterministico(self):
        docs, itens = longo_gerador.construir(12)
        self.assertEqual(docs, self.d["docs"])
        self.assertEqual(itens, self.d["itens"])

    def test_leitor_perfeito_acerta_tudo_e_chute_erra(self):
        for it in self.d["itens"]:
            with self.subTest(it["id"]):
                doc = self.d["docs"][it["doc"]]
                self.assertTrue(verificar.checar_todas(it["verificacoes"], _resposta_certa(doc, it))[0])
                self.assertFalse(verificar.checar_todas(it["verificacoes"], "Não encontrei essa informação no documento.")[0])

    def test_tamanhos_e_contexto_com_folga(self):
        for it in self.d["itens"]:
            n_chars = len(self.d["docs"][it["doc"]])
            self.assertGreater(it["ctx"], n_chars / 2.6)   # mesmo com 2,6 caracteres por token, o documento cabe
        self.assertEqual([it["doc"] for it in amostras.itens_do_nivel("contexto_longo", "padrao")], ["8k"] * 4 + ["16k"] * 4)

    def test_documento_alterado_e_recusado(self):
        import shutil
        from li import config
        with tempfile.TemporaryDirectory() as tmp:
            ant = config.AMOSTRAS
            try:
                config.AMOSTRAS = Path(tmp)
                d = json.loads((ant / "contexto_longo.json").read_text("utf-8"))
                d["docs"]["8k"] = d["docs"]["8k"].replace("Situação: cancelado", "Situação: pago", 1)
                (Path(tmp) / "contexto_longo.json").write_text(json.dumps(d), "utf-8")
                amostras._CACHE.pop("contexto_longo", None)
                with self.assertRaises(amostras.AmostraIndisponivel):
                    amostras.carregar("contexto_longo")
            finally:
                config.AMOSTRAS = ant
                amostras._CACHE.pop("contexto_longo", None)

    def test_contexto_do_item_vale_para_truncado(self):
        item = self.d["itens"][0]

        class Oll:
            def chat(self, modelo, msgs, **kw):
                self.ctx = kw["ctx"]
                return {"message": {"content": "R$ 1,00"}, "prompt_eval_count": 8500, "eval_count": 5, "eval_duration": 1e8, "done_reason": "stop"}
        o = Oll()
        r = suites.executar_item(o, "contexto_longo", "m", item, 8192)
        self.assertEqual(o.ctx, item["ctx"])
        self.assertTrue(r["valido"])   # 8.500 tokens de prompt num contexto de 8k seria "truncado"; no contexto do item, não

    def test_suites_registradas_e_niveis(self):
        for s in ("agente", "pratico_pt", "contexto_longo"):
            self.assertIn(s, suites.ORDEM)
            self.assertIn(s, suites.EXECUTORES)
            for nv, cont in amostras.NIVEIS.items():
                self.assertLessEqual(cont[s], amostras.carregar(s)["n"], f"{s}/{nv}")
        self.assertEqual(suites.EXIGE["agente"], ["tools"])
        self.assertEqual(amostras.NIVEIS["minimo"]["contexto_longo"], 0)


if __name__ == "__main__":
    unittest.main()
