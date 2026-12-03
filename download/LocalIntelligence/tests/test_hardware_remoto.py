"""Catálogo de hardware atualizável pelo site (li/hardware.py): placas novas sem nova versão do app,
sem quebrar nada offline e sem aceitar dado estranho.

    python -m unittest tests.test_hardware_remoto -v
"""
import copy
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from li import calc, config, hardware, parque  # noqa: E402
from li.util import ErroHTTP  # noqa: E402

EMBUTIDO = json.loads((RAIZ / "data" / "hardware.json").read_text("utf-8"))


def remoto(data="2099-01-01", **troca):
    d = copy.deepcopy(EMBUTIDO)
    d["atualizado_em"] = data
    d["gpus"] = d["gpus"] + [{"id": "rtx-9090", "nome": "GeForce RTX 9090", "fab": "NVIDIA", "vram_gb": 48, "bw_gbs": 2400}]
    d.update(troca)
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self._ant = (config.CACHE, config.HARDWARE_ARQ)
        config.CACHE = t / "cache"
        config.HARDWARE_ARQ = t / "hardware.json"
        config.HARDWARE_ARQ.write_text(json.dumps(EMBUTIDO), "utf-8")
        hardware._memo.clear()

    def tearDown(self):
        config.CACHE, config.HARDWARE_ARQ = self._ant
        hardware._memo.clear()
        self.tmp.cleanup()

    def baixar(self, resposta, **kw):
        """atualizar() com a rede simulada: `resposta` é bytes, um dict (vira JSON) ou uma exceção."""
        def falso(url, **_):
            r = resposta(url) if callable(resposta) else resposta
            if isinstance(r, Exception):
                raise r
            return r if isinstance(r, bytes) else json.dumps(r).encode("utf-8")
        with mock.patch.object(hardware, "http_bytes", side_effect=falso) as m:
            st = hardware.atualizar(**kw)
        hardware._memo.clear()
        return st, m


class TestCarregar(Base):
    def test_embutido_passa_na_validacao(self):
        self.assertEqual(hardware.validar(EMBUTIDO), (True, ""))

    def test_sem_internet_e_sem_copia_usa_o_embutido(self):
        st, _ = self.baixar(ErroHTTP("sem rede"))
        self.assertEqual(st["status"], "falhou")
        self.assertEqual(hardware.estado()["fonte"], "embutido")
        self.assertEqual(len(calc.hardware()["gpus"]), len(EMBUTIDO["gpus"]))

    def test_copia_mais_nova_do_site_e_usada(self):
        st, _ = self.baixar(remoto())
        self.assertEqual(st["status"], "atualizado")
        ids = {g["id"] for g in calc.hardware()["gpus"]}
        self.assertIn("rtx-9090", ids)
        self.assertEqual(hardware.estado()["fonte"], "site")
        # a placa nova também vale para a placa detectada no PC
        self.assertEqual(parque._bw_catalogo("NVIDIA GeForce RTX 9090"), 2400)

    def test_copia_mais_antiga_nao_rebaixa_o_app(self):
        self.baixar(remoto(data="2000-01-01"))
        self.assertEqual(hardware.estado()["fonte"], "embutido")
        self.assertNotIn("rtx-9090", {g["id"] for g in calc.hardware()["gpus"]})

    def test_depois_de_baixar_funciona_offline(self):
        self.baixar(remoto())
        st, _ = self.baixar(ErroHTTP("sem rede"), forcar=True)
        self.assertEqual(st["status"], "falhou")
        self.assertIn("rtx-9090", {g["id"] for g in calc.hardware()["gpus"]})

    def test_copia_corrompida_no_disco_cai_no_embutido(self):
        self.baixar(remoto())
        (config.CACHE / "hardware-remoto.json").write_text("{ isto não é json", "utf-8")
        hardware._memo.clear()
        self.assertEqual(hardware.estado()["fonte"], "embutido")


class TestAtualizar(Base):
    def test_copia_recente_nao_baixa_de_novo(self):
        self.baixar(remoto())
        st, m = self.baixar(remoto())
        self.assertEqual(st["status"], "recente")
        m.assert_not_called()

    def test_copia_velha_baixa_de_novo(self):
        self.baixar(remoto())
        arq = config.CACHE / "hardware-remoto.json"
        c = json.loads(arq.read_text("utf-8"))
        c["baixado_em"] = (datetime.now(timezone.utc) - timedelta(hours=13)).isoformat()
        arq.write_text(json.dumps(c), "utf-8")
        st, m = self.baixar(remoto())
        self.assertEqual(st["status"], "atualizado")
        m.assert_called()

    def test_dominio_reserva_quando_o_principal_falha(self):
        st, _ = self.baixar(lambda url: ErroHTTP("fora do ar") if "com.br" in url else remoto())
        self.assertEqual(st["status"], "atualizado")
        self.assertIn("vercel.app", st["origem"])

    def test_arquivos_estranhos_sao_recusados(self):
        ruins = {
            "não é JSON": b"<html>erro</html>",
            "grande demais": b"x" * (hardware.LIMITE_BYTES + 1),
            "banda em texto": remoto(gpus=[{"id": "a", "nome": "A", "fab": "N", "vram_gb": 8, "bw_gbs": "muito"}]),
            "banda absurda": remoto(gpus=[{"id": "a", "nome": "A", "fab": "N", "vram_gb": 8, "bw_gbs": 9e9}]),
            "VRAM negativa": remoto(gpus=[{"id": "a", "nome": "A", "fab": "N", "vram_gb": -1, "bw_gbs": 100}]),
            "id repetido": remoto(gpus=[{"id": "a", "nome": "A", "fab": "N", "vram_gb": 8, "bw_gbs": 100}] * 2),
            "id com caracteres estranhos": remoto(gpus=[{"id": "../x", "nome": "A", "fab": "N", "vram_gb": 8, "bw_gbs": 100}]),
            "HTML no nome": remoto(gpus=[{"id": "a", "nome": "<img src=x onerror=alert(1)>", "fab": "N", "vram_gb": 8, "bw_gbs": 100}]),
            "seção faltando": {k: v for k, v in remoto().items() if k != "cpus"},
            "seção vazia": remoto(gpus=[]),
            "sem data": {k: v for k, v in remoto().items() if k != "atualizado_em"},
            "lista de opções inválida": remoto(ram_opcoes_gb=["muito"]),
        }
        for nome, resposta in ruins.items():
            with self.subTest(nome):
                st, _ = self.baixar(resposta, forcar=True)
                self.assertEqual(st["status"], "falhou", nome)
                self.assertFalse((config.CACHE / "hardware-remoto.json").exists(), nome)
                self.assertEqual(hardware.estado()["fonte"], "embutido", nome)

    def test_arquivo_estranho_nao_apaga_a_copia_boa(self):
        self.baixar(remoto())
        self.baixar(b"lixo", forcar=True)
        self.assertIn("rtx-9090", {g["id"] for g in calc.hardware()["gpus"]})


class TestDownloadDeVerdade(Base):
    """Usa o http_bytes real contra um servidor HTTP local (sem mock da rede)."""

    def test_baixa_por_http(self):
        corpo = json.dumps(remoto()).encode("utf-8")

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            st = hardware.atualizar(urls=(f"http://127.0.0.1:{srv.server_address[1]}/hardware.json",))
        finally:
            srv.shutdown()
            srv.server_close()
        hardware._memo.clear()
        self.assertEqual(st["status"], "atualizado")
        self.assertIn("rtx-9090", {g["id"] for g in calc.hardware()["gpus"]})


class TestPublicacao(unittest.TestCase):
    def test_site_publica_o_mesmo_arquivo_do_app(self):
        site = RAIZ.parent.parent / "site" / "hardware.json"
        if not site.exists():
            self.skipTest("fora do repositório completo")
        self.assertEqual(site.read_bytes(), (RAIZ / "data" / "hardware.json").read_bytes(),
                         "rode: python scripts/sincronizar-web.py")


if __name__ == "__main__":
    unittest.main()
