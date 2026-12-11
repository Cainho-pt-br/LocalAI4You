"""A varredura do radar para quando o usuário cancela, e modelos de uso específico ficam fora da lista de conversa."""
import threading
import unittest
from unittest import mock

from li import scout
from li.util import mapa_paralelo


class TestCancelarVarredura(unittest.TestCase):
    def test_mapa_paralelo_pula_o_que_falta_quando_cancelado(self):
        parar = threading.Event()
        feitos = []

        def fn(x):
            feitos.append(x)
            if x == 0:
                parar.set()
            return x
        res = mapa_paralelo(fn, range(50), workers=1, parar=parar)
        self.assertEqual(feitos, [0])
        self.assertEqual(res[0], 0)
        self.assertTrue(all(r is None for r in res[1:]))

    def test_varrer_para_na_proxima_etapa(self):
        parar = threading.Event()
        msgs = []

        def ollama(forcar, lim, prog):
            prog("Ollama: lendo…")
            parar.set()            # usuário clicou em Cancelar no meio
            return []

        with mock.patch.object(scout, "candidatos_ollama", ollama), \
                mock.patch.object(scout, "candidatos_hf", side_effect=AssertionError("não devia continuar")), \
                mock.patch.object(scout, "salvar_snapshot", side_effect=AssertionError("não grava catálogo pela metade")):
            with self.assertRaises(scout.Cancelada):
                scout.varrer(ao_progredir=msgs.append, cancelar=parar)
        self.assertEqual(msgs, ["Ollama: lendo…"])
        self.assertIsNone(scout._PARAR)

    def test_especializados_novos(self):
        for nome in ("medgemma-2-E4B-it", "Qwen-AgentWorld-35B-A3B"):
            self.assertTrue(scout.eh_especializado(nome, []), nome)
        for nome in ("gemma4", "qwen3.5", "MiniCPM5-15B-A2.5B", "Vanguard-7B"):
            self.assertIsNone(scout.eh_especializado(nome, []), nome)


if __name__ == "__main__":
    unittest.main()
