"""Notas públicas (Artificial Analysis): casamento de nomes local→AA, 'não publicado' ≠ 0, chave só lida, duas fontes."""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from li import config, publico  # noqa: E402
from li.util import gravar_json  # noqa: E402

SNAP = {
    "fonte": "Artificial Analysis", "indice_versao": "v5.0.2", "coletado": "2026-12-01",
    "metricas": {"agente": "AutomationBench-AA", "software": "Terminal-Bench 4.1", "contexto_longo": "AA-LCR v1.1"},
    "modelos": [
        {"nome": "Claude 4.5 Haiku (Non-reasoning)", "empresa": "Anthropic", "nuvem": True, "aa_slug": "claude-4-5-haiku",
         "indice": 40, "agente": 30, "software": 25, "contexto_longo": 60},
        {"nome": "Claude 4.5 Sonnet (Reasoning)", "empresa": "Anthropic", "nuvem": True, "aa_slug": "claude-4-5-sonnet-thinking",
         "indice": 60, "agente": None, "software": "N/A", "contexto_longo": 70},
        {"nome": "Qwen3.5 4B (Reasoning)", "empresa": "Alibaba", "nuvem": False, "aa_slug": "qwen3-5-4b", "indice": 27,
         "contexto_longo": 63.0},
        {"nome": "Qwen3.5 4B (Non-reasoning)", "empresa": "Alibaba", "nuvem": False, "aa_slug": "qwen3-5-4b-instruct", "indice": 18},
        {"nome": "Qwen3 30B A3B 2507 (Reasoning)", "empresa": "Alibaba", "nuvem": False, "aa_slug": "qwen3-30b-2507", "indice": 30},
        {"nome": "Gemma 4 E4B", "empresa": "Google", "nuvem": False, "aa_slug": "gemma-4-e4b", "indice": 20},
        {"nome": "Llama 3.1 Instruct 8B", "empresa": "Meta", "nuvem": False, "aa_slug": "llama-3-1-8b", "indice": 12},
        {"nome": "Llama 3.1 Nemotron 8B", "empresa": "NVIDIA", "nuvem": False, "aa_slug": "nemotron-8b", "indice": 14},
        {"nome": "Phi-4 14B", "empresa": "Microsoft", "nuvem": False, "aa_slug": "phi-4", "indice": 25},
        {"nome": "Phi 4 14B Reasoning Plus", "empresa": "Microsoft", "nuvem": False, "aa_slug": "phi-4-rp", "indice": 29},
    ],
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.orig = (config.ESTADO, config.CACHE, config.CONFIG_ARQ)
        config.ESTADO, config.CACHE, config.CONFIG_ARQ = base / "estado", base / "cache", base / "estado" / "config.json"
        config.ESTADO.mkdir()
        self.env = mock.patch.dict(os.environ, {"AA_API_KEY": ""})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        config.ESTADO, config.CACHE, config.CONFIG_ARQ = self.orig
        self.tmp.cleanup()

    def mods(self):
        return publico._preparar(SNAP)


class TestCasamento(Base):
    def casa(self, mid, apelidos=None):
        return publico.casar(mid, self.mods(), apelidos or {})

    def test_familia_e_tamanho(self):
        for mid in ("qwen3.5:4b", "qwen3.5:4b-q4_K_M", "hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M"):
            c = self.casa(mid)
            self.assertEqual(c["base"], "qwen3.5 4b", mid)
            self.assertEqual({x["aa_slug"] for x in c["aa"]}, {"qwen3-5-4b", "qwen3-5-4b-instruct"})

    def test_gemma_tamanho_efetivo(self):
        self.assertEqual(self.casa("gemma4:e4b")["base"], "gemma 4 e4b")
        self.assertEqual(self.casa("gemma4:4b")["aa"], [])   # 4b ≠ e4b: não chuta

    def test_sufixo_instruct_ignorado(self):
        self.assertEqual(self.casa("llama3.1:8b")["base"], "llama 3.1 instruct 8b")

    def test_parente_nao_casa(self):
        c = self.casa("qwen3:30b-a3b")
        self.assertEqual(c["aa"], [])
        self.assertIn("parecidas", c["motivo"])
        self.assertEqual(self.casa("phi4:14b")["base"], "phi-4 14b")   # 'Reasoning Plus' é outro modelo

    def test_sem_tamanho_ou_desconhecido(self):
        self.assertEqual(self.casa("llama3.2:latest")["aa"], [])
        self.assertEqual(self.casa("mistral:7b")["motivo"], "a AA não publicou este modelo")

    def test_apelidos(self):
        c = self.casa("qwen3:30b-a3b", {"qwen3:30b-a3b": "qwen3-30b-2507"})
        self.assertEqual(c["regra"], "apelido")
        self.assertEqual(c["base"], "qwen3 30b a3b 2507")
        c = self.casa("qwen3.5:4b", {"qwen35:4b": ""})   # familia:tamanho vazio = sem nota de propósito
        self.assertEqual(c["aa"], [])
        self.assertIn("apelidos", c["motivo"])
        self.assertIn("não está", self.casa("x:7b", {"x:7b": "nao-existe"})["motivo"])

    def test_variante_por_modo(self):
        g = self.casa("qwen3.5:4b")["aa"]
        self.assertEqual(publico.escolher_variante(g, True)["aa_slug"], "qwen3-5-4b")
        self.assertEqual(publico.escolher_variante(g, False)["aa_slug"], "qwen3-5-4b-instruct")
        self.assertIsNone(publico.escolher_variante(g, None))   # não escolhe por nós
        self.assertEqual(publico.escolher_variante(self.casa("gemma4:e4b")["aa"], None)["aa_slug"], "gemma-4-e4b")


class TestDadosEChave(Base):
    def test_nao_publicado_nunca_zero(self):
        m = {x["aa_slug"]: x for x in self.mods()}
        self.assertIsNone(m["claude-4-5-sonnet-thinking"]["software"])   # "N/A"
        self.assertIsNone(m["claude-4-5-sonnet-thinking"]["agente"])
        self.assertIsNone(m["gemma-4-e4b"]["agente"])

    def test_conversao_api(self):
        env = {"tier": "free", "intelligence_index_version": 5, "data": [
            {"name": "Claude 4.5 Haiku (Non-reasoning)", "slug": "claude-4-5-haiku", "model_creator": {"name": "Anthropic"},
             "evaluations": {"artificial_analysis_intelligence_index": 40.2, "aa_lcr": 0.63, "terminalbench_v4_1": None}}]}
        s = publico.converter_api(env, "free")
        m = s["modelos"][0]
        self.assertEqual((s["indice_versao"], m["indice"], m["contexto_longo"], m["software"]), ("v5", 40.2, 63.0, None))
        self.assertEqual((m["variante"], m["url"]), ("Non-reasoning", "https://artificialanalysis.ai/models/claude-4-5-haiku"))

    def test_chave_so_lida_de_config(self):
        self.assertIsNone(publico.chave())
        r = publico.buscar()
        self.assertEqual(r["erro"], "sem_chave")
        (config.ESTADO / publico.ARQ_CHAVE).write_text("  aa-xyz\n", encoding="utf-8")
        self.assertEqual(publico.chave(), "aa-xyz")
        with mock.patch.dict(os.environ, {"AA_API_KEY": "env-key"}):
            self.assertEqual(publico.chave(), "env-key")
        self.assertNotIn("aa-xyz", json.dumps(publico.estado()))   # a chave nunca volta para a tela

    def test_busca_cai_no_plano_gratis_e_guarda(self):
        (config.ESTADO / publico.ARQ_CHAVE).write_text("k", encoding="utf-8")
        pedidos = []

        def falso(req, timeout=0):
            pedidos.append(req.full_url)
            self.assertEqual(req.get_header("X-api-key"), "k")
            if "/free" not in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 403, "pro", {}, io.BytesIO(b"{}"))
            corpo = {"tier": "free", "intelligence_index_version": 5, "pagination": {"has_more": False},
                     "data": [{"name": "Gemma 4 E4B", "slug": "gemma-4-e4b", "evaluations": {"artificial_analysis_intelligence_index": 20}}]}
            r = mock.MagicMock()
            r.__enter__.return_value.read.return_value = json.dumps(corpo).encode()
            r.__enter__.return_value.headers = {}
            return r
        with mock.patch("urllib.request.urlopen", falso):
            r = publico.buscar()
            self.assertTrue(r["ok"])
            self.assertEqual((r["plano"], r["indice_versao"]), ("free", "v5"))
            n = len(pedidos)
            self.assertTrue(publico.buscar()["do_cache"])   # 1×/semana: não pede de novo
            self.assertEqual(len(pedidos), n)

    def test_snapshot_do_usuario_sem_chave(self):
        gravar_json(config.ESTADO / publico.ARQ_SNAPSHOT_USUARIO, SNAP)
        self.assertEqual(publico.estado()["origem"], "arquivo do usuário")


class TestComparacao(Base):
    def setUp(self):
        super().setUp()
        gravar_json(config.ESTADO / publico.ARQ_SNAPSHOT_USUARIO, SNAP)

    def test_tela(self):
        r = publico.comparar("qwen3.5:4b", "claude-4-5-haiku", [{"id": "qwen3.5:4b", "raciocinio": True}, {"id": "llama3.2:latest"}])
        self.assertTrue(all(x.get("nuvem") is not False for x in [r["comparacao"]["nuvem"]]))
        self.assertNotIn("qwen3-5-4b", [x["slug"] for x in r["modelos_nuvem"]])   # só nuvem no seletor
        met = {x["chave"]: x for x in r["comparacao"]["metricas"]}
        self.assertEqual((met["indice"]["nuvem"], met["indice"]["local"]), (40, 27))
        self.assertIsNone(met["agente"]["local"])
        self.assertIn("não foi publicada", met["agente"]["frase"])
        self.assertEqual(len(r["comparacao"]["avisos"]), 3)
        self.assertIn("2026-12-01", r["comparacao"]["avisos"][2])
        self.assertEqual(r["locais"][1]["variantes"], [])

    def test_sem_snapshot(self):
        (config.ESTADO / publico.ARQ_SNAPSHOT_USUARIO).unlink()
        r = publico.comparar(None, None, [{"id": "qwen3.5:4b"}])
        self.assertIsNone(r["comparacao"])
        self.assertFalse(r["estado"]["tem_dados"])

    def test_duas_fontes(self):
        rac = {"qwen3.5:4b": True}
        self.assertTrue(publico.segunda_fonte("llama3.1:8b", "qwen3.5:4b", rac)["concorda"])    # 27 ≥ 12
        self.assertFalse(publico.segunda_fonte("qwen3.5:4b", "llama3.1:8b", rac)["concorda"])   # 12 < 27
        self.assertIsNone(publico.segunda_fonte("mistral:7b", "qwen3.5:4b", rac)["concorda"])    # sem nota
        # modo desconhecido com 2 variantes (18..27) contra 25: inconclusivo, não decide
        self.assertIsNone(publico.segunda_fonte("phi4:14b", "qwen3.5:4b", {})["concorda"])


if __name__ == "__main__":
    unittest.main()
