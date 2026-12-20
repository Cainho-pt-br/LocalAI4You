"""Varredura rápida: o app baixa o catálogo que o projeto varre todo dia (segundos) e só faz a completa se ele não vier."""
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from li import config, scout
from li.util import ErroHTTP


def _catalogo(n=30, criado="2026-12-19T08:30:00Z"):
    return {"criado": criado, "total": n, "fontes": {"ollama": True, "hf": True}, "candidatos": [
        {"id": f"ollama:m{i}:4b", "nome": f"m{i} 4B", "origem": "ollama", "caps": [], "params_b": 4,
         "lancamento": "2026-12-01T00:00:00Z", "dias": 999, "novo": False,
         "variantes": [{"tag": "q4", "pull": f"m{i}:4b", "quant": "Q4_K_M", "bytes": 2_500_000_000}]} for i in range(n)]}


class TestVarreduraRapida(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ant = config.SNAPSHOTS
        config.SNAPSHOTS = Path(self.tmp.name) / "snapshots"
        config.SNAPSHOTS.mkdir()

    def tearDown(self):
        config.SNAPSHOTS = self.ant
        self.tmp.cleanup()

    def test_baixa_gzip_grava_como_varredura_local_e_recalcula_idades(self):
        bruto = gzip.compress(json.dumps(_catalogo()).encode())
        with mock.patch.object(scout, "http_bytes", return_value=bruto) as get:
            snap = scout.baixar_catalogo()
        self.assertEqual(get.call_count, 1)                       # a primeira fonte respondeu: não tenta as outras
        self.assertEqual(snap["total"], 30)
        self.assertEqual(snap["origem_catalogo"], "online")
        self.assertLess(snap["candidatos"][0]["dias"], 999)       # idade recalculada para hoje
        salvo = scout.ultimo()
        self.assertEqual(len(salvo["candidatos"]), 30)
        self.assertFalse(salvo.get("embutido"))                   # conta como varredura desta máquina
        self.assertEqual(len(scout.snapshots_anteriores()), 1)    # entra no histórico de "novidades"

    def test_aceita_json_sem_gzip_e_pula_fonte_que_falha(self):
        bruto = json.dumps(_catalogo()).encode()
        with mock.patch.object(scout, "http_bytes", side_effect=[ErroHTTP("HTTP 404"), b"<html>erro</html>", bruto]) as get:
            snap = scout.baixar_catalogo()
        self.assertEqual(get.call_count, 3)
        self.assertEqual(snap["total"], 30)

    def test_sem_nenhuma_fonte_devolve_none_e_nao_grava(self):
        with mock.patch.object(scout, "http_bytes", side_effect=ErroHTTP("sem rede")):
            self.assertIsNone(scout.baixar_catalogo())
        self.assertEqual(scout.snapshots_anteriores(), [])

    def test_recusa_catalogo_vazio_ou_estranho(self):
        for ruim in ({"criado": "x", "candidatos": []}, {"candidatos": _catalogo()["candidatos"]},
                     {"criado": "x", "candidatos": [{"id": 1}] * 30}, [1, 2, 3]):
            with self.assertRaises(ValueError):
                scout._ler_catalogo(json.dumps(ruim).encode())


class TestServidorVarredura(unittest.TestCase):
    def _rodar(self, corpo):
        from li import server
        capt = {}

        def iniciar(tipo, titulo, fn):
            capt["titulo"] = titulo
            ctx = mock.Mock()
            ctx.cancelar = None
            capt["res"] = fn(ctx)
            return {}
        with mock.patch.object(server, "_iniciar", iniciar), mock.patch.object(server, "_invalidar"), \
                mock.patch.object(scout, "novidades", return_value={"apareceram": []}):
            server.p_varrer(corpo)
        return capt

    def test_rapida_usa_o_catalogo(self):
        with mock.patch.object(scout, "baixar_catalogo", return_value={"total": 30, "origem_catalogo": "online"}), \
                mock.patch.object(scout, "varrer", side_effect=AssertionError("não devia varrer tudo")):
            c = self._rodar({"forcar": True, "rapida": True})
        self.assertTrue(c["res"]["rapida"])

    def test_rapida_sem_catalogo_cai_na_completa(self):
        with mock.patch.object(scout, "baixar_catalogo", return_value=None), \
                mock.patch.object(scout, "varrer", return_value={"total": 5}) as v:
            c = self._rodar({"forcar": True, "rapida": True})
        v.assert_called_once()
        self.assertFalse(c["res"]["rapida"])

    def test_painel_antigo_sem_rapida_faz_a_completa(self):
        with mock.patch.object(scout, "baixar_catalogo", side_effect=AssertionError("painel antigo não pediu")), \
                mock.patch.object(scout, "varrer", return_value={"total": 5}):
            self._rodar({"forcar": True})


if __name__ == "__main__":
    unittest.main()
