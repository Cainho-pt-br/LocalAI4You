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



class TestSondaNaoTrava(unittest.TestCase):
    ARCH = {"camadas": 48, "kv_heads": 8, "key_len": 128, "val_len": 128, "ctx_max": 1048576}

    def test_pedir_1m_numa_placa_pequena_nao_passa_do_limite(self):
        from li.bench import sonda
        from li import fit
        for vram, gb in ((4, 3.4), (6, 5.5), (8, 4.5), (16, 11.2)):
            m = {"bytes": int(gb * 1e9), "arch": self.ARCH}
            deg = sonda.degraus_sonda(m, vram, ate_ctx=1048576)
            teto = fit.ctx_maximo(m["bytes"], self.ARCH, int(vram * 1.25 * fit.GIB), "q8_0")
            self.assertTrue(all(c <= max(teto, 4096) for c in deg), (vram, gb, deg))
            self.assertNotIn(1048576, deg)

    def test_placa_grande_e_modelo_leve_ainda_testa_contexto_longo(self):
        from li.bench import sonda
        self.assertIn(131072, sonda.degraus_sonda({"bytes": int(3.4e9), "arch": self.ARCH}, 16, ate_ctx=1048576))

    def test_le_ram_livre(self):
        from li.bench import sonda
        livre = sonda.ram_livre_gb()
        self.assertTrue(livre is None or livre > 0)


if __name__ == "__main__":
    unittest.main()
