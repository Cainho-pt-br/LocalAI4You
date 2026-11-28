"""Interface híbrida (UI em produção + fallback offline local): CORS, token de sessão e escolha da URL.

    python -m unittest tests.test_ui_remota -v
"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from li import config, server  # noqa: E402


class TestUrlInterface(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ant_cfg = config.CONFIG_ARQ
        config.CONFIG_ARQ = Path(self.tmp.name) / "config.json"
        self.ant_env = os.environ.pop("LI_UI_LOCAL", None)

    def tearDown(self):
        config.CONFIG_ARQ = self.ant_cfg
        if self.ant_env is not None:
            os.environ["LI_UI_LOCAL"] = self.ant_env
        else:
            os.environ.pop("LI_UI_LOCAL", None)
        self.tmp.cleanup()

    def test_online_abre_ui_remota_com_hash_e_token(self):
        with mock.patch.object(server, "_ui_remota_alcancavel", return_value=True):
            u = server._url_interface(8765, "tok_sessao_1234567890")
        self.assertEqual(u, "https://localai4you.com.br/app.html#local=8765&token=tok_sessao_1234567890")

    def test_sem_internet_cai_para_local(self):
        with mock.patch.object(server, "_ui_remota_alcancavel", return_value=False):
            u = server._url_interface(8765, "tok_sessao_1234567890")
        self.assertEqual(u, "http://127.0.0.1:8765/")

    def test_desligado_na_config_usa_local_sem_testar_rede(self):
        config.salvar({"ui_remota": False})
        with mock.patch.object(server, "_ui_remota_alcancavel") as ping:
            u = server._url_interface(8765, "tok_sessao_1234567890")
        self.assertEqual(u, "http://127.0.0.1:8765/")
        ping.assert_not_called()

    def test_variavel_ambiente_forca_local(self):
        os.environ["LI_UI_LOCAL"] = "1"
        with mock.patch.object(server, "_ui_remota_alcancavel") as ping:
            u = server._url_interface(8765, "tok_sessao_1234567890")
        self.assertEqual(u, "http://127.0.0.1:8765/")
        ping.assert_not_called()

    def test_url_nao_https_rejeitada_e_cai_para_local(self):
        config.salvar({"ui_remota": True, "ui_remota_url": "http://inseguro.example/app.html"})
        with mock.patch.object(server, "_ui_remota_alcancavel") as ping:
            u = server._url_interface(8765, "tok_sessao_1234567890")
        self.assertEqual(u, "http://127.0.0.1:8765/")
        ping.assert_not_called()


class TestCorsETokenSessao(unittest.TestCase):
    TOKEN = "sessao_teste_super_segura_123456"

    @classmethod
    def setUpClass(cls):
        cls._ant = (server.Handler.porta, server.Handler.token_sessao, server.Handler.origens_ui_remota)
        cls.srv = server.Servidor(("127.0.0.1", 0), server.Handler)
        cls.porta = cls.srv.server_address[1]
        server.Handler.porta = cls.porta
        server.Handler.token_sessao = cls.TOKEN
        server.Handler.origens_ui_remota = server.ORIGENS_UI_REMOTA
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.porta}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        server.Handler.porta, server.Handler.token_sessao, server.Handler.origens_ui_remota = cls._ant

    def _req(self, metodo, caminho, headers=None, corpo=None):
        data = json.dumps(corpo).encode("utf-8") if corpo is not None else None
        req = urllib.request.Request(self.base + caminho, data=data, method=metodo, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, dict(r.headers.items()), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers.items()), e.read()

    def test_preflight_options_origem_permitida_e_bloqueada(self):
        st, hdr, _ = self._req("OPTIONS", "/api/jobs", {"Origin": "https://localai4you.com.br"})
        self.assertEqual(st, 204)
        self.assertEqual(hdr.get("Access-Control-Allow-Origin"), "https://localai4you.com.br")
        self.assertEqual(hdr.get("Access-Control-Allow-Private-Network"), "true")
        self.assertIn("X-LI-Token", hdr.get("Access-Control-Allow-Headers", ""))

        st2, _, _ = self._req("OPTIONS", "/api/jobs", {"Origin": "https://evil.example"})
        self.assertEqual(st2, 403)

    def test_get_remoto_exige_token_e_bloqueia_estaticos(self):
        # sem token → bloqueado
        st, _, _ = self._req("GET", "/api/jobs", {"Origin": "https://localai4you.com.br"})
        self.assertEqual(st, 403)

        # token errado → bloqueado
        st, _, _ = self._req("GET", "/api/jobs", {"Origin": "https://localai4you.com.br", "X-LI-Token": "errado"})
        self.assertEqual(st, 403)

        # origem maliciosa mesmo com token → bloqueado
        st, _, _ = self._req("GET", "/api/jobs", {"Origin": "https://evil.example", "X-LI-Token": self.TOKEN})
        self.assertEqual(st, 403)

        # origem permitida + token válido em rota /api/ → permitido com CORS
        st, hdr, corpo = self._req("GET", "/api/jobs", {"Origin": "https://localai4you.com.br", "X-LI-Token": self.TOKEN})
        self.assertEqual(st, 200)
        self.assertEqual(hdr.get("Access-Control-Allow-Origin"), "https://localai4you.com.br")
        self.assertIn("jobs", json.loads(corpo.decode("utf-8")))

        # arquivo estático cross-origin → bloqueado mesmo com token
        st, _, _ = self._req("GET", "/index.html", {"Origin": "https://localai4you.com.br", "X-LI-Token": self.TOKEN})
        self.assertEqual(st, 403)

    def test_post_remoto_exige_token_e_x_li(self):
        # sem token → 403
        st, _, _ = self._req("POST", "/api/cancelar", {"Origin": "https://localai4you.com.br", "X-LI": "1", "Content-Type": "application/json"}, {"id": "nao-existe"})
        self.assertEqual(st, 403)

        # com token mas sem X-LI → 403
        st, _, _ = self._req("POST", "/api/cancelar", {"Origin": "https://localai4you.com.br", "X-LI-Token": self.TOKEN, "Content-Type": "application/json"}, {"id": "nao-existe"})
        self.assertEqual(st, 403)

        # com origem permitida + token + X-LI → aceito
        st, hdr, _ = self._req("POST", "/api/cancelar", {"Origin": "https://localai4you.com.br", "X-LI-Token": self.TOKEN, "X-LI": "1", "Content-Type": "application/json"}, {"id": "nao-existe"})
        self.assertEqual(st, 200)
        self.assertEqual(hdr.get("Access-Control-Allow-Origin"), "https://localai4you.com.br")

    def test_acesso_local_offline_continua_funcionando_sem_token(self):
        st, _, corpo = self._req("GET", "/api/jobs")
        self.assertEqual(st, 200)
        self.assertIn("jobs", json.loads(corpo.decode("utf-8")))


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
             mock.patch.dict(os.environ, {"LI_JANELA": "1"}):
            self.assertTrue(janela.nativa_disponivel())
            self.assertTrue(janela.executar_nativa("https://localai4you.com.br/app.html#local=8765&token=abc"))
        self.assertEqual(chamadas[0][0], "create")
        self.assertEqual(chamadas[0][1], "Local AI 4 You")
        self.assertEqual(chamadas[1][0], "start")
        self.assertFalse(chamadas[1][1]["private_mode"])

    def test_nativa_respeita_li_janela_zero(self):
        from li import janela
        with mock.patch.object(sys, "platform", "win32"), \
             mock.patch.dict(os.environ, {"LI_JANELA": "0"}):
            self.assertFalse(janela.nativa_disponivel())


if __name__ == "__main__":
    unittest.main()
