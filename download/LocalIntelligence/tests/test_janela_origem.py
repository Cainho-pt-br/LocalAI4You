"""Janela nativa (pywebview) e origem do painel: a interface é sempre a local e outras origens são recusadas.

    python -m unittest tests.test_janela_origem -v
"""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from li import server  # noqa: E402


class TestUrlInterface(unittest.TestCase):
    def test_interface_e_sempre_a_local(self):
        # A 1.20 abria a página do site; os navegadores atuais bloqueiam o site falando com o 127.0.0.1.
        self.assertEqual(server._url_interface(8765), "http://127.0.0.1:8765/")
        self.assertEqual(server._url_interface(8766), "http://127.0.0.1:8766/")


class TestOrigem(unittest.TestCase):
    """O painel só atende a própria página. Outra origem (qualquer site, inclusive o do projeto) é recusada."""

    @classmethod
    def setUpClass(cls):
        cls._ant = server.Handler.porta
        cls.srv = server.Servidor(("127.0.0.1", 0), server.Handler)
        cls.porta = cls.srv.server_address[1]
        server.Handler.porta = cls.porta
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.porta}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        server.Handler.porta = cls._ant

    def _req(self, metodo, caminho, headers=None, corpo=None):
        data = json.dumps(corpo).encode("utf-8") if corpo is not None else None
        req = urllib.request.Request(self.base + caminho, data=data, method=metodo, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, dict(r.headers.items()), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers.items()), e.read()

    def test_get_sem_origem_funciona(self):
        st, _, corpo = self._req("GET", "/api/jobs")
        self.assertEqual(st, 200)
        self.assertIn("jobs", json.loads(corpo.decode("utf-8")))

    def test_get_da_propria_pagina_funciona(self):
        st, _, _ = self._req("GET", "/api/jobs", {"Origin": self.base})
        self.assertEqual(st, 200)

    def test_get_de_outra_origem_e_recusado_sem_cors(self):
        for origem in ("https://localai4you.com.br", "https://evil.example"):
            st, hdr, _ = self._req("GET", "/api/jobs", {"Origin": origem})
            self.assertEqual(st, 403, origem)
            self.assertNotIn("Access-Control-Allow-Origin", hdr)

    def test_post_de_outra_origem_e_recusado(self):
        cab = {"Origin": "https://localai4you.com.br", "X-LI": "1", "Content-Type": "application/json"}
        st, _, _ = self._req("POST", "/api/cancelar", cab, {"id": "nao-existe"})
        self.assertEqual(st, 403)

    def test_post_local_exige_x_li(self):
        st, _, _ = self._req("POST", "/api/cancelar", {"Content-Type": "application/json"}, {"id": "nao-existe"})
        self.assertEqual(st, 403)
        st, _, _ = self._req("POST", "/api/cancelar", {"X-LI": "1", "Content-Type": "application/json"}, {"id": "nao-existe"})
        self.assertEqual(st, 200)

    def test_sem_preflight_cors(self):
        st, hdr, _ = self._req("OPTIONS", "/api/jobs", {"Origin": "https://localai4you.com.br"})
        self.assertNotEqual(st, 204)
        self.assertNotIn("Access-Control-Allow-Origin", hdr)


class TestJanelaNativa(unittest.TestCase):
    def test_nativa_usa_pywebview_no_windows(self):
        from li import janela
        chamadas = []

        class FakeWebview:
            @staticmethod
            def create_window(titulo, url, **kw):
                chamadas.append(("create", titulo, url, kw))

            @staticmethod
            def start(**kw):
                chamadas.append(("start", kw))

        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.dict(sys.modules, {"webview": FakeWebview}), \
             mock.patch.object(janela, "_motor_webview2", return_value=True), \
             mock.patch.dict(os.environ, {"LI_JANELA": "1"}):
            self.assertTrue(janela.nativa_disponivel())
            self.assertTrue(janela.executar_nativa("http://127.0.0.1:8765/"))
        self.assertEqual(chamadas[0][0], "create")
        self.assertEqual(chamadas[0][1], "Local AI 4 You")
        self.assertEqual(chamadas[1][0], "start")
        self.assertFalse(chamadas[1][1]["private_mode"])

    def test_sem_webview2_nao_abre_janela_nativa(self):
        # sem WebView2 o pywebview usaria o motor do Internet Explorer: melhor cair no Edge --app / navegador
        from li import janela
        chamadas = []

        class FakeWebview:
            create_window = staticmethod(lambda *a, **k: chamadas.append("create"))
            start = staticmethod(lambda **k: chamadas.append("start"))

        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.dict(sys.modules, {"webview": FakeWebview}), \
             mock.patch.object(janela, "_motor_webview2", return_value=False), \
             mock.patch.dict(os.environ, {"LI_JANELA": "1"}):
            self.assertFalse(janela.executar_nativa("http://127.0.0.1:8765/"))
        self.assertEqual(chamadas, [])

    def test_nativa_respeita_li_janela_zero(self):
        from li import janela
        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.dict(os.environ, {"LI_JANELA": "0"}):
            self.assertFalse(janela.nativa_disponivel())


if __name__ == "__main__":
    unittest.main()
