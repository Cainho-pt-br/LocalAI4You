"""Inventário de modelos espalhados pelo PC.

O app usa o Ollama, mas quem experimenta IA local costuma ter cópias em vários lugares: LM Studio, cache do Hugging Face,
GPT4All, arquivos .gguf soltos em Downloads, uma pasta antiga do Ollama (quando OLLAMA_MODELS mudou) e sobras de
downloads interrompidos dentro do próprio Ollama. Aqui isso vira uma lista só, com o tamanho de cada item e o que fazer:

- "já está no Ollama": o arquivo é o mesmo (mesmo tamanho em bytes do peso de um modelo do Ollama). A cópia é só disco
  ocupado em dobro, a não ser que você ainda use aquele outro programa.
- "só lá": dá para trazer para o Ollama sem baixar de novo (`ollama create` a partir do .gguf).
- "sobra": blobs do Ollama que nenhum modelo usa.

Só lê pastas conhecidas, com limite de profundidade e de arquivos; nada aqui sai da máquina.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import fit
from .ollama import _exe, pasta_modelos

MIN_BYTES = 50_000_000          # menor que isso não é peso de modelo (tokenizer, config, imagem…)
MAX_ARQUIVOS = 20_000           # por raiz: protege contra uma pasta Downloads gigante
_PARTE = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
_SOBRA_IDADE_S = 15 * 60        # blob mexido há menos que isso pode ser download em andamento


def _home() -> Path:
    return Path.home()


def raizes() -> List[dict]:
    """Pastas onde programas comuns guardam modelos. Só entram as que existem."""
    h = _home()
    local = Path(os.environ.get("LOCALAPPDATA") or h / "AppData" / "Local")
    hf = os.environ.get("HF_HUB_CACHE") or (Path(os.environ["HF_HOME"]) / "hub" if os.environ.get("HF_HOME") else h / ".cache" / "huggingface" / "hub")
    cands = [
        ("lmstudio", "LM Studio", h / ".lmstudio" / "models", 4),
        ("lmstudio", "LM Studio", h / ".cache" / "lm-studio" / "models", 4),     # versões antigas do LM Studio
        ("hf", "Hugging Face (cache)", Path(hf), 0),                              # tratado à parte
        ("gpt4all", "GPT4All", local / "nomic.ai" / "GPT4All", 2),
        ("gpt4all", "GPT4All", h / ".local" / "share" / "nomic.ai" / "GPT4All", 2),
        ("gpt4all", "GPT4All", h / "Library" / "Application Support" / "nomic.ai" / "GPT4All", 2),
        ("downloads", "Downloads", h / "Downloads", 2),
    ]
    vistos, out = set(), []
    for tipo, rotulo, p, prof in cands:
        try:
            rp = p.resolve()
            if not p.is_dir() or rp in vistos:
                continue
        except OSError:
            continue
        vistos.add(rp)
        out.append({"tipo": tipo, "rotulo": rotulo, "pasta": p, "prof": prof})
    return out


def _id(caminho: str) -> str:
    return hashlib.sha1(caminho.encode("utf-8", "replace")).hexdigest()[:16]


def _arquivos(raiz: Path, prof: int, exts=(".gguf",)) -> List[Path]:
    out, n = [], 0
    base = len(raiz.parts)
    for dirpath, dirnames, filenames in os.walk(raiz):
        d = Path(dirpath)
        if len(d.parts) - base >= prof:
            dirnames[:] = []
        dirnames[:] = [x for x in dirnames if not x.startswith(".")]
        for f in filenames:
            n += 1
            if n > MAX_ARQUIVOS:
                return out
            if f.lower().endswith(exts):
                out.append(d / f)
    return out


def _nome_legivel(arquivo: str) -> str:
    base = _PARTE.sub("", arquivo)
    base = re.sub(r"\.gguf$", "", base, flags=re.I)
    return base


def _item(tipo: str, rotulo: str, p: Path, tamanho: int, **extra) -> dict:
    nome = p.name
    it = {"id": _id(str(p)), "tipo": tipo, "onde": rotulo, "caminho": str(p), "pasta": str(p.parent), "nome": _nome_legivel(nome),
          "arquivo": nome, "bytes": int(tamanho), "formato": "gguf" if nome.lower().endswith(".gguf") else "outro",
          "quant": fit.quant_de_nome(nome), "partes": 1, "visao": False}
    it.update(extra)
    return it


def _ggufs(raiz: dict) -> List[dict]:
    """Um item por modelo .gguf; arquivos divididos (-00001-of-00003) viram um item só; mmproj marca o vizinho como visão."""
    itens: Dict[str, dict] = {}
    mmproj_pastas = set()
    for p in _arquivos(raiz["pasta"], raiz["prof"]):
        try:
            tam = p.stat().st_size
        except OSError:
            continue
        if "mmproj" in p.name.lower():
            mmproj_pastas.add(str(p.parent))
            continue
        if tam < MIN_BYTES:
            continue
        m = _PARTE.search(p.name)
        chave = str(p.parent / _PARTE.sub("", p.name)) if m else str(p)
        if chave in itens:
            itens[chave]["bytes"] += tam
            itens[chave]["partes"] += 1
            continue
        it = _item(raiz["tipo"], raiz["rotulo"], p, tam)
        if m:
            it["partes"] = 1
            it["dividido"] = True
        itens[chave] = it
    for it in itens.values():
        it["visao"] = it["pasta"] in mmproj_pastas
    return list(itens.values())


def _hf(raiz: dict) -> List[dict]:
    """Cache do Hugging Face: models--dono--nome/blobs guarda os bytes; snapshots/ tem os nomes (links)."""
    out = []
    try:
        repos = [d for d in raiz["pasta"].iterdir() if d.is_dir() and d.name.startswith("models--")]
    except OSError:
        return out
    for repo in repos:
        nome_repo = repo.name[len("models--"):].replace("--", "/")
        ggufs, total = [], 0
        try:
            for b in (repo / "blobs").iterdir():
                try:
                    total += b.stat().st_size
                except OSError:
                    pass
            for snap in (repo / "snapshots").glob("*"):
                for f in snap.rglob("*.gguf"):
                    if "mmproj" in f.name.lower():
                        continue
                    try:
                        tam = f.stat().st_size   # segue o link até o blob
                    except OSError:
                        continue
                    if tam >= MIN_BYTES:
                        ggufs.append((f, tam))
        except OSError:
            continue
        if total < MIN_BYTES:
            continue
        if ggufs:
            for f, tam in ggufs:
                out.append(_item("hf", raiz["rotulo"], f, tam, repo=nome_repo, pasta_repo=str(repo)))
        else:
            # safetensors e afins: formato de treino/servidor (transformers, vLLM). Não roda no Ollama direto.
            out.append(_item("hf", raiz["rotulo"], repo, total, nome=nome_repo, arquivo=nome_repo, formato="safetensors",
                             repo=nome_repo, pasta_repo=str(repo), quant=None))
    return out


def _pastas_ollama() -> List[Path]:
    atual = pasta_modelos()
    out = [atual]
    padrao = _home() / ".ollama" / "models"
    try:
        if padrao.resolve() != atual.resolve() and (padrao / "blobs").is_dir():
            out.append(padrao)
    except OSError:
        pass
    return out


def _referenciados(base: Path) -> set:
    refs = set()
    for man in (base / "manifests").rglob("*"):
        if not man.is_file():
            continue
        try:
            m = json.loads(man.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        for c in list(m.get("layers", [])) + ([m["config"]] if m.get("config") else []):
            if c.get("digest"):
                refs.add(c["digest"].replace(":", "-"))
    return refs


def _ollama(instalados: List[dict]) -> List[dict]:
    """Pasta antiga e sobras. Só quando os modelos que o Ollama diz ter estão MESMO na pasta que achamos: se o servidor
    usa outra pasta (OLLAMA_MODELS só no ambiente dele), tudo aqui pareceria sobra, e apagar seria um desastre."""
    from .ollama import caminho_manifest
    out = []
    pastas = _pastas_ollama()
    if not instalados or not all(caminho_manifest(m["id"], pastas[0]).is_file() for m in instalados):
        return out
    for i, base in enumerate(pastas):
        blobs = base / "blobs"
        if not blobs.is_dir():
            continue
        if i > 0:
            # pasta antiga: OLLAMA_MODELS aponta para outro lugar e esta ficou para trás com GBs dentro
            tam = sum(f.stat().st_size for f in blobs.iterdir() if f.is_file())
            if tam >= MIN_BYTES:
                out.append(_item("ollama_antiga", "Ollama (pasta antiga)", base, tam, nome="Pasta antiga do Ollama",
                                 arquivo=str(base), formato="ollama", quant=None))
            continue
        refs = _referenciados(base)
        agora = time.time()
        sobras, tam = [], 0
        for f in blobs.iterdir():
            try:
                st = f.stat()
            except OSError:
                continue
            nome = f.name.split("-partial")[0]
            if f.is_file() and nome not in refs and agora - st.st_mtime > _SOBRA_IDADE_S:
                sobras.append(str(f))
                tam += st.st_size
        if tam >= MIN_BYTES:
            out.append(_item("ollama_sobra", "Ollama (sobras)", blobs, tam, nome="Sobras de downloads interrompidos",
                             arquivo=f"{len(sobras)} arquivo(s)", formato="ollama", quant=None, arquivos=sobras))
    return out


def pesos_ollama(instalados: List[dict]) -> Dict[int, str]:
    """{tamanho exato do arquivo de pesos: modelo do Ollama}. O blob de pesos do Ollama é o .gguf sem mudança nenhuma,
    então o mesmo tamanho em bytes é o mesmo arquivo na prática (comparar o SHA-256 de GBs levaria minutos)."""
    from .ollama import blobs_do_modelo
    out = {}
    for m in instalados:
        for b in blobs_do_modelo(m["id"]):
            if b.get("tipo") == "model" and b.get("size", 0) >= MIN_BYTES:
                out.setdefault(int(b["size"]), m["id"])
    return out


_memo: Dict[str, object] = {}
_lock = threading.Lock()


def listar(instalados: List[dict], forcar: bool = False) -> dict:
    with _lock:
        if not forcar and _memo.get("t", 0) > time.time() - 60:
            return _memo["v"]  # type: ignore[return-value]
    pesos = pesos_ollama(instalados)
    itens: List[dict] = []
    for r in raizes():
        itens += _hf(r) if r["tipo"] == "hf" else _ggufs(r)
    for it in itens:
        if it["formato"] == "gguf" and it["bytes"] in pesos and not it.get("dividido"):
            it["no_ollama"] = pesos[it["bytes"]]
        it["importavel"] = it["formato"] == "gguf" and not it.get("no_ollama") and not it.get("dividido") and not it["visao"]
        it["situacao"] = ("duplicado" if it.get("no_ollama") else "fora")
    itens += _ollama(instalados)
    for it in itens:
        if it["tipo"] in ("ollama_sobra", "ollama_antiga"):
            it["situacao"] = "sobra"
            it["importavel"] = False
    itens.sort(key=lambda x: ({"sobra": 0, "duplicado": 1, "fora": 2}[x["situacao"]], -x["bytes"]))
    tot_ollama = sum(int(m.get("bytes") or 0) for m in instalados)
    res = {
        "itens": itens,
        "ollama": {"modelos": len(instalados), "bytes": tot_ollama, "pasta": str(pasta_modelos())},
        "fora_bytes": sum(i["bytes"] for i in itens if i["situacao"] == "fora"),
        "duplicado_bytes": sum(i["bytes"] for i in itens if i["situacao"] == "duplicado"),
        "sobra_bytes": sum(i["bytes"] for i in itens if i["situacao"] == "sobra"),
        "pastas": [{"onde": r["rotulo"], "pasta": str(r["pasta"])} for r in raizes()],
    }
    with _lock:
        _memo.update(t=time.time(), v=res)
    return res


def esquecer_cache() -> None:
    with _lock:
        _memo.clear()


def achar(item_id: str, instalados: List[dict]) -> dict:
    """O item precisa estar na lista feita AGORA: o painel nunca manda um caminho, só o id que o servidor deu."""
    for it in listar(instalados, forcar=True)["itens"]:
        if it["id"] == item_id:
            return it
    raise KeyError("Esse item não está mais na lista. Atualize a página.")


def _dentro(p: Path, raiz: Path) -> bool:
    try:
        p.resolve().relative_to(raiz.resolve())
        return True
    except (OSError, ValueError):
        return False


def apagar(it: dict) -> int:
    """Apaga de vez (não vai para a lixeira). Devolve os bytes liberados. Só mexe dentro das pastas conhecidas."""
    raizes_ok = [r["pasta"] for r in raizes()] + _pastas_ollama()
    if it["tipo"] == "ollama_sobra":
        livres = 0
        for f in it.get("arquivos", []):
            p = Path(f)
            if _dentro(p, pasta_modelos() / "blobs") and p.is_file():
                livres += p.stat().st_size
                p.unlink()
        return livres
    alvo = Path(it["pasta_repo"]) if it["tipo"] == "hf" and it["formato"] != "gguf" else Path(it["caminho"])
    if not any(_dentro(alvo, r) for r in raizes_ok) or any(alvo.resolve() == r.resolve() for r in raizes_ok if it["tipo"] != "ollama_antiga"):
        raise PermissionError("Fora das pastas de modelos conhecidas: não apago.")
    if it["tipo"] == "ollama_antiga":
        if alvo.resolve() == pasta_modelos().resolve():
            raise PermissionError("Essa é a pasta que o Ollama usa agora.")
        shutil.rmtree(alvo)
        return it["bytes"]
    if it["tipo"] == "hf" and it["formato"] == "gguf":
        # no cache do HF o nome é um link para blobs/<hash>: apaga os dois (os outros arquivos do repositório ficam)
        real = alvo.resolve()
        alvo.unlink()
        if real != alvo and real.is_file() and _dentro(real, Path(it["pasta_repo"])):
            real.unlink()
        return it["bytes"]
    if alvo.is_dir():
        shutil.rmtree(alvo)
    elif it.get("dividido"):
        for p in alvo.parent.glob(_PARTE.sub("", alvo.name).replace(".gguf", "") + "-*-of-*.gguf"):
            p.unlink()
    else:
        alvo.unlink()
    # pasta do modelo vazia (LM Studio: dono/repo/arquivo.gguf) não serve para nada
    pai = alvo.parent
    try:
        if it["tipo"] != "hf" and pai.is_dir() and not any(pai.iterdir()) and any(_dentro(pai, r) and pai.resolve() != r.resolve() for r in raizes_ok):
            pai.rmdir()
    except OSError:
        pass
    return it["bytes"]


def nome_no_ollama(it: dict) -> str:
    base = re.sub(r"[^a-z0-9._-]+", "-", it["nome"].lower()).strip("-.")[:60] or "modelo"
    q = (it.get("quant") or "").lower()
    if q and base.endswith("-" + q):
        base = base[: -len(q) - 1]
    tag = re.sub(r"[^a-z0-9._-]+", "-", q) or "latest"
    return f"local/{base}:{tag}"


def importar(it: dict, ao_progredir: Callable[[str], None], cancelar: Optional[threading.Event] = None) -> str:
    """Traz um .gguf para o Ollama sem baixar de novo (`ollama create`). O Ollama copia o arquivo para a pasta dele:
    precisa de espaço livre igual ao tamanho do arquivo; depois a cópia original pode ser apagada."""
    exe = _exe()
    if not exe:
        raise RuntimeError("Não achei o programa do Ollama nesta máquina.")
    livre = shutil.disk_usage(pasta_modelos() if pasta_modelos().exists() else _home()).free
    if livre < it["bytes"] * 1.05:
        raise RuntimeError(f"Falta espaço: o Ollama precisa de {it['bytes'] / 1e9:.1f} GB livres para guardar a cópia.")
    nome = nome_no_ollama(it)
    with tempfile.TemporaryDirectory() as tmp:
        mf = Path(tmp) / "Modelfile"
        mf.write_text(f'FROM "{it["caminho"]}"\n', encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen([exe, "create", nome, "-f", str(mf)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, creationflags=flags, text=True, encoding="utf-8", errors="replace")
        ultima = ""
        assert proc.stdout is not None
        for linha in proc.stdout:
            if cancelar is not None and cancelar.is_set():
                proc.kill()
                raise RuntimeError("Importação cancelada")
            linha = linha.strip()
            if linha:
                ultima = linha
                ao_progredir(f"Copiando para o Ollama: {linha[:120]}")
        if proc.wait() != 0:
            raise RuntimeError(f"O Ollama não aceitou o arquivo: {ultima or 'erro sem mensagem'}")
    esquecer_cache()
    return nome
