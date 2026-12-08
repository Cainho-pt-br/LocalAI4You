"""Nota pública (Epoch AI): casamento de nomes local→público, comparação justa (empate por intervalo), sem nota ≠ 0,
dados embutidos, atualização automática sem chave e regra das duas fontes."""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from li import config, publico  # noqa: E402
from li.util import gravar_json  # noqa: E402

CSV = """Model,Display name,eci,eci_ci_low,eci_ci_high,date,Organization,Country (of organization),Model accessibility,Accessibility group,model_versions
Claude Haiku 5.5,Claude Haiku 5.5,160.08,157.93,162.45,2026-10-07,Anthropic,USA,API access,Closed weights,
Claude Haiku 4.5,Claude Haiku 4.5,142.68,140.97,144.35,2025-10-15,Anthropic,USA,API access,Closed weights,
Claude 3.5 Sonnet (October 2024),Claude 3.5 Sonnet (October 2024),133.28,131.07,135.41,2024-10-22,Anthropic,USA,API access,Closed weights,
Qwen3.5-9B,Qwen3.5-9B,139.52,137.3,141.69,2026-02-24,Alibaba,China,Open weights (restricted use),Open weights,
Qwen3-30B-A3B,Qwen3-30B-A3B,134.26,131.46,136.85,2025-04-29,Alibaba,China,Open weights (unrestricted),Open weights,
Qwen3-30B-A3B-Instruct (Jul 2025),Qwen3-30B-A3B-Instruct (Jul 2025),134.89,132.07,137.57,2025-07-29,Alibaba,China,Open weights,Open weights,
Qwen3-235B-A22B-Thinking (Jul 2025),Qwen3-235B-A22B-Thinking (Jul 2025),143.27,141.37,145.13,2025-07-25,Alibaba,China,Open weights,Open weights,
Qwen3-8B,Qwen3-8B,132.2,129.17,135.04,2025-04-28,Alibaba,China,Open weights (unrestricted),Open weights,
gpt-oss-20b,gpt-oss-20b,134.97,132.48,137.29,2025-08-05,OpenAI,USA,Open weights (unrestricted),Open weights,
Gemma 4 26B A4B,Gemma 4 26B A4B,141.57,139.15,143.95,2026-04-02,Google DeepMind,USA,Open weights,Open weights,
Gemma 4 31B IT,Gemma 4 31B IT,144.09,141.72,146.55,2026-04-02,Google DeepMind,USA,Open weights,Open weights,
Llama 3.1-8B,Llama 3.1-8B,110.97,,,2024-07-23,Meta AI,USA,Open weights,Open weights,
Phi-4,Phi-4,129.29,126.27,132.05,2024-12-12,Microsoft Research,USA,Open weights,Open weights,
Qwen2.5-Coder (7B),Qwen2.5-Coder (7B),107.74,104.0,111.0,2024-09-19,Alibaba,China,Open weights,Open weights,
Sem nota,Sem nota,,,,2024-01-01,X,USA,API access,Closed weights,
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.orig = (config.ESTADO, config.CACHE, config.CONFIG_ARQ, config.RAIZ)
        config.ESTADO, config.CACHE, config.CONFIG_ARQ = base / "estado", base / "cache", base / "estado" / "config.json"
        config.RAIZ = base / "app"
        (config.RAIZ / "data").mkdir(parents=True)
        config.ESTADO.mkdir()
        self.snap = publico.converter_csv(CSV, "2026-12-01")
        gravar_json(publico._arq_embutido(), self.snap)
        publico._ultima_tentativa.update(t=0.0, erro=None)

    def tearDown(self):
        config.ESTADO, config.CACHE, config.CONFIG_ARQ, config.RAIZ = self.orig
        self.tmp.cleanup()

    def mods(self):
        return publico._preparar(self.snap)


class TestCasamento(Base):
    def nome(self, mid, apelidos=None):
        m = publico.casar(mid, self.mods(), apelidos if apelidos is not None else {})["modelo"]
        return m["nome"] if m else None

    def test_familia_e_tamanho(self):
        for mid, esperado in [("qwen3.5:9b", "Qwen3.5-9B"), ("qwen3.5:9b-q4_K_M", "Qwen3.5-9B"),
                              ("hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M", "Qwen3.5-9B"), ("qwen3:8b", "Qwen3-8B"),
                              ("gpt-oss:20b", "gpt-oss-20b"), ("gemma4:26b", "Gemma 4 26B A4B"),
                              ("gemma4:31b", "Gemma 4 31B IT"), ("llama3.1:8b", "Llama 3.1-8B"),
                              ("qwen2.5-coder:7b", "Qwen2.5-Coder (7B)")]:
            self.assertEqual(self.nome(mid), esperado, mid)

    def test_parente_nao_casa(self):
        self.assertEqual(self.nome("qwen3:30b"), "Qwen3-30B-A3B")   # a versão de jul/2025 é outro modelo
        self.assertIsNone(self.nome("qwen3:235b"))                  # só existe a 'Thinking (Jul 2025)'
        c = publico.casar("qwen3:235b", self.mods(), {})
        self.assertIn("parecidas", c["motivo"])

    def test_sem_nota(self):
        for mid in ("gemma3:4b", "llama3.2:latest", "deepseek-r1:14b", "qwen3.5:4b"):
            self.assertIsNone(self.nome(mid), mid)

    def test_apelidos(self):
        self.assertIsNone(self.nome("phi4:14b"))
        self.assertEqual(self.nome("phi4:14b", {"phi4:14b": "Phi-4"}), "Phi-4")
        self.assertIsNone(self.nome("qwen3:8b", {"qwen3:8b": ""}))
        self.assertIn("não está", publico.casar("x:7b", self.mods(), {"x:7b": "Nada"})["motivo"])

    def test_apelidos_padrao_da_config(self):
        self.assertEqual(publico.casar("phi4:14b", self.mods())["modelo"]["nome"], "Phi-4")


class TestDados(Base):
    def test_csv(self):
        m = {x["nome"]: x for x in self.snap["modelos"]}
        self.assertNotIn("Sem nota", m)                      # sem nota: fora, nunca 0
        self.assertIs(m["Claude Haiku 5.5"]["aberto"], False)
        self.assertEqual(m["Claude Haiku 5.5"]["ic"], [157.9, 162.4])
        self.assertIsNone(m["Llama 3.1-8B"]["ic"])
        self.assertEqual((self.snap["fonte"], self.snap["licenca"]), ("Epoch AI", "CC BY 4.0"))

    def test_atualiza_sozinho_e_guarda(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(publico.CSV_ECI, CSV * 1)
        pedidos = []

        def falso(req, timeout=0):
            pedidos.append(req.full_url)
            self.assertIsNone(req.get_header("X-api-key"))   # sem chave nenhuma
            r = mock.MagicMock()
            r.__enter__.return_value.read.return_value = buf.getvalue()
            return r
        with mock.patch.object(publico, "MIN_MODELOS", 5), mock.patch("urllib.request.urlopen", falso):
            self.assertTrue(publico.atualizar()["atualizado"])            # embutido de 2026-12-01: velho
            self.assertFalse(publico.atualizar()["atualizado"])           # agora novo: não baixa de novo
        self.assertEqual(len(pedidos), 1)
        self.assertEqual(publico.snapshot()["coletado"], publico.date.today().isoformat())

    def test_sem_internet_mantem_o_embutido(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sem rede")):
            r = publico.atualizar()
        self.assertFalse(r["ok"])
        self.assertEqual(publico.snapshot()["coletado"], "2026-12-01")
        with mock.patch("urllib.request.urlopen") as u:   # espera 6 h antes de tentar de novo
            publico.atualizar()
            u.assert_not_called()

    def test_formato_estranho_nao_substitui(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(publico.CSV_ECI, "Model,eci\nA,1\n")
        r = mock.MagicMock()
        r.__enter__.return_value.read.return_value = buf.getvalue()
        with mock.patch("urllib.request.urlopen", return_value=r):
            self.assertFalse(publico.atualizar(forcar=True)["ok"])
        self.assertEqual(len(publico.snapshot()["modelos"]), 14)


class TestComparacao(Base):
    def test_veredito_por_intervalo(self):
        m = {x["nome"]: x for x in self.mods()}
        self.assertEqual(publico.veredito(m["Claude Haiku 5.5"], m["Qwen3.5-9B"]), "a")
        self.assertEqual(publico.veredito(m["Qwen3-8B"], m["gpt-oss-20b"]), "empate")   # faixas se encostam
        self.assertEqual(publico.veredito(m["Qwen3-30B-A3B"], m["Claude 3.5 Sonnet (October 2024)"]), "empate")

    def test_tela_seu_x_nuvem(self):
        r = publico.comparar(None, None, [{"id": "qwen3.5:9b"}, {"id": "gemma3:4b"}])
        c = r["comparacao"]
        self.assertEqual(c["a"]["chave"], "seu:qwen3.5:9b")                 # padrão: o seu melhor com nota
        self.assertEqual(c["b"]["chave"], "pub:Claude Haiku 5.5")           # padrão: a nuvem "de entrada" mais nova
        self.assertEqual(c["veredito"], "b")
        self.assertIn("melhor", c["frase"])
        self.assertEqual(c["equivale_a"]["nome"], "Claude Haiku 4.5")       # 139,5 ≈ 142,7
        self.assertEqual(len(c["avisos"]), 3)
        self.assertFalse(c["dica_local"])
        self.assertEqual([x["rotulo"] for x in r["nuvem"]][0], "Claude Haiku 5.5")
        self.assertNotIn("Qwen3.5-9B", [x["rotulo"] for x in r["nuvem"]])
        self.assertIsNone(r["seus"][1].get("eci"))

    def test_tela_local_x_local_e_nuvem_x_nuvem(self):
        r = publico.comparar("seu:qwen3:8b", "seu:gpt-oss:20b", [{"id": "qwen3:8b"}, {"id": "gpt-oss:20b"}])
        self.assertEqual(r["comparacao"]["veredito"], "empate")
        self.assertTrue(r["comparacao"]["dica_local"])
        r = publico.comparar("pub:Claude Haiku 4.5", "pub:Claude Haiku 5.5", [])
        self.assertEqual(r["comparacao"]["veredito"], "b")

    def test_sem_nota_nao_vira_zero(self):
        r = publico.comparar("seu:gemma3:4b", None, [{"id": "gemma3:4b"}])
        self.assertIsNone(r["comparacao"]["a"].get("eci"))
        self.assertNotIn("veredito", r["comparacao"])

    def test_duas_fontes(self):
        self.assertTrue(publico.segunda_fonte("llama3.1:8b", "qwen3.5:9b")["concorda"])    # 139,5 > 111
        self.assertFalse(publico.segunda_fonte("qwen3.5:9b", "llama3.1:8b")["concorda"])
        self.assertTrue(publico.segunda_fonte("gpt-oss:20b", "qwen3:8b")["concorda"])      # empate: troca não piora
        self.assertIsNone(publico.segunda_fonte("gemma3:4b", "qwen3:8b")["concorda"])
        self.assertIsNone(publico.segunda_fonte("qwen3:8b", None)["concorda"])


class TestEmbutido(unittest.TestCase):
    def test_arquivo_do_pacote(self):
        s = json.loads((Path(__file__).resolve().parent.parent / "data" / "referencias_publicas.json").read_text("utf-8"))
        self.assertGreaterEqual(len(s["modelos"]), publico.MIN_MODELOS)
        self.assertEqual(s["licenca"], "CC BY 4.0")
        self.assertTrue(any(m["aberto"] is False for m in s["modelos"]) and any(m["aberto"] for m in s["modelos"]))


if __name__ == "__main__":
    unittest.main()
