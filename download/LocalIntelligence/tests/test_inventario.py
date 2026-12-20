"""Inventário: modelos espalhados pelo PC (LM Studio, cache do HF, Downloads, sobras do Ollama) numa lista só."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from li import inventario

MB = 1_000_000


def _arq(p: Path, tam: int) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "wb") as f:
        f.truncate(tam)          # arquivo esparso: tamanho real no stat sem ocupar disco
    return p


class TestInventario(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.h = Path(self.tmp.name)
        self.oll = self.h / ".ollama" / "models"
        # Ollama: um modelo (pesos de 300 MB) e uma sobra antiga de download interrompido
        man = self.oll / "manifests" / "registry.ollama.ai" / "library" / "qwen3" / "8b"
        man.parent.mkdir(parents=True)
        man.write_text(json.dumps({"config": {"digest": "sha256:cfg", "size": 10},
                                   "layers": [{"digest": "sha256:peso", "size": 300 * MB, "mediaType": "application/vnd.ollama.image.model"}]}))
        _arq(self.oll / "blobs" / "sha256-peso", 300 * MB)
        _arq(self.oll / "blobs" / "sha256-cfg", 10)
        velho = _arq(self.oll / "blobs" / "sha256-orfao-partial", 120 * MB)
        os.utime(velho, (time.time() - 3600, time.time() - 3600))
        _arq(self.oll / "blobs" / "sha256-recente-partial", 90 * MB)          # pode ser download em andamento
        # LM Studio: cópia do mesmo modelo, um só lá, um dividido e um com visão
        lm = self.h / ".lmstudio" / "models"
        _arq(lm / "Qwen" / "Qwen3-8B-GGUF" / "Qwen3-8B-Q4_K_M.gguf", 300 * MB)
        _arq(lm / "unsloth" / "gemma-GGUF" / "gemma-4-26B-IQ3_S.gguf", 200 * MB)
        _arq(lm / "big" / "m-GGUF" / "m-Q8_0-00001-of-00002.gguf", 100 * MB)
        _arq(lm / "big" / "m-GGUF" / "m-Q8_0-00002-of-00002.gguf", 100 * MB)
        _arq(lm / "vis" / "v-GGUF" / "v-Q4_K_M.gguf", 80 * MB)
        _arq(lm / "vis" / "v-GGUF" / "mmproj-v-f16.gguf", 60 * MB)
        # cache do Hugging Face: .gguf é link para blobs/<hash>; outro repositório só com safetensors
        repo = self.h / ".cache" / "huggingface" / "hub" / "models--bartowski--Llama-GGUF"
        blob = _arq(repo / "blobs" / "abc", 150 * MB)
        snap = repo / "snapshots" / "123"
        snap.mkdir(parents=True)
        (snap / "Llama-Q4_K_M.gguf").symlink_to(blob)
        st = self.h / ".cache" / "huggingface" / "hub" / "models--meta--Llama-3"
        _arq(st / "blobs" / "x", 70 * MB)
        (st / "snapshots" / "1").mkdir(parents=True)
        self.p = [mock.patch.object(inventario, "_home", return_value=self.h),
                  mock.patch.object(inventario, "pasta_modelos", return_value=self.oll),
                  mock.patch("li.ollama.pasta_modelos", return_value=self.oll),
                  mock.patch.dict(os.environ, {"HF_HUB_CACHE": "", "HF_HOME": "", "OLLAMA_MODELS": ""})]
        for x in self.p:
            x.start()
        for k in ("HF_HUB_CACHE", "HF_HOME", "OLLAMA_MODELS"):
            os.environ.pop(k, None)
        inventario.esquecer_cache()
        self.inst = [{"id": "qwen3:8b", "bytes": 300 * MB}]

    def tearDown(self):
        for x in reversed(self.p):
            x.stop()
        self.tmp.cleanup()

    def _por_nome(self, r):
        return {i["nome"]: i for i in r["itens"]}

    def test_lista_tudo_e_classifica(self):
        r = inventario.listar(self.inst, forcar=True)
        it = self._por_nome(r)
        self.assertEqual(it["Qwen3-8B-Q4_K_M"]["situacao"], "duplicado")
        self.assertEqual(it["Qwen3-8B-Q4_K_M"]["no_ollama"], "qwen3:8b")
        self.assertFalse(it["Qwen3-8B-Q4_K_M"]["importavel"])
        self.assertTrue(it["gemma-4-26B-IQ3_S"]["importavel"])
        self.assertEqual(it["gemma-4-26B-IQ3_S"]["quant"], "IQ3_S")
        self.assertEqual(it["m-Q8_0"]["bytes"], 200 * MB)                  # partes somadas num item só
        self.assertFalse(it["m-Q8_0"]["importavel"])
        self.assertTrue(it["v-Q4_K_M"]["visao"])
        self.assertNotIn("mmproj-v-f16", it)
        self.assertEqual(it["Llama-Q4_K_M"]["bytes"], 150 * MB)            # segue o link do cache do HF
        self.assertEqual(it["meta/Llama-3"]["formato"], "safetensors")
        sobra = it["Sobras de downloads interrompidos"]
        self.assertEqual(sobra["bytes"], 120 * MB)                         # a recente fica de fora
        self.assertEqual(r["duplicado_bytes"], 300 * MB)
        self.assertEqual(r["sobra_bytes"], 120 * MB)
        self.assertEqual(r["itens"][0]["situacao"], "sobra")               # o que mais libera espaço vem antes

    def test_sem_os_manifests_na_pasta_nao_acusa_sobra(self):
        # o servidor do Ollama usa outra pasta: tudo aqui pareceria sobra; não pode aparecer (nem ser apagado)
        r = inventario.listar([{"id": "outro:1b", "bytes": 1}], forcar=True)
        self.assertEqual(r["sobra_bytes"], 0)

    def test_apagar_copia_lmstudio_e_pasta_vazia(self):
        it = self._por_nome(inventario.listar(self.inst, forcar=True))["Qwen3-8B-Q4_K_M"]
        self.assertEqual(inventario.apagar(it), 300 * MB)
        self.assertFalse(Path(it["caminho"]).exists())
        self.assertFalse(Path(it["pasta"]).exists())
        self.assertTrue((self.oll / "blobs" / "sha256-peso").exists())     # o do Ollama fica

    def test_apagar_gguf_do_hf_apaga_link_e_blob(self):
        it = self._por_nome(inventario.listar(self.inst, forcar=True))["Llama-Q4_K_M"]
        inventario.apagar(it)
        self.assertFalse(Path(it["caminho"]).is_symlink())
        self.assertFalse((Path(it["pasta_repo"]) / "blobs" / "abc").exists())

    def test_apagar_sobras_so_as_orfas(self):
        it = self._por_nome(inventario.listar(self.inst, forcar=True))["Sobras de downloads interrompidos"]
        inventario.apagar(it)
        self.assertFalse((self.oll / "blobs" / "sha256-orfao-partial").exists())
        self.assertTrue((self.oll / "blobs" / "sha256-recente-partial").exists())
        self.assertTrue((self.oll / "blobs" / "sha256-peso").exists())

    def test_nao_apaga_fora_das_pastas(self):
        falso = {"tipo": "downloads", "formato": "gguf", "caminho": str(self.h / "documento.gguf"), "bytes": 1}
        _arq(Path(falso["caminho"]), 10)
        with self.assertRaises(PermissionError):
            inventario.apagar(falso)

    def test_achar_so_aceita_id_da_lista(self):
        with self.assertRaises(KeyError):
            inventario.achar("caminho/qualquer", self.inst)

    def test_nome_no_ollama(self):
        self.assertEqual(inventario.nome_no_ollama({"nome": "gemma-4-26B-IQ3_S", "quant": "IQ3_S"}), "local/gemma-4-26b:iq3_s")
        self.assertEqual(inventario.nome_no_ollama({"nome": "Meu Modelo!", "quant": None}), "local/meu-modelo:latest")


if __name__ == "__main__":
    unittest.main()
