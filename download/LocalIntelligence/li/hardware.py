"""Catálogo de hardware (placas de vídeo, chips com memória unificada, memórias, processadores, sistemas).

Atualiza sem nova versão do app: o site publica o mesmo arquivo em https://localai4you.com.br/hardware.json.
Ordem de leitura:
  1. a cópia baixada do site (estado/cache/hardware-remoto.json), se for válida e não for mais antiga que a embutida;
  2. a embutida no app (data/hardware.json), que sempre existe e funciona sem internet.
Ao abrir, o painel tenta baixar a versão do site em segundo plano, no máximo a cada 12 h. Qualquer falha (sem
internet, site fora do ar, arquivo estranho) é silenciosa: o app segue com o que já tem.
O que vem de fora é só dado e passa por validação estrita (seções, tipos, faixas numéricas, ids) antes de ser usado.
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple

from . import config
from .util import ErroHTTP, gravar_json, http_bytes, ler_json

URLS = ("https://localai4you.com.br/hardware.json", "https://localai4you.vercel.app/hardware.json")
INTERVALO_S = 12 * 3600
LIMITE_BYTES = 512_000
VAZIO = {"gpus": [], "unificadas": [], "memorias_ram": [], "cpus": [], "sistemas": []}

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# seções com itens {id, ...} que o app usa; todas precisam vir no arquivo remoto, não vazias
_SECOES = ("gpus", "unificadas", "memorias_ram", "cpus", "sistemas")
_LISTAS_NUMERICAS = ("canais_opcoes", "ram_opcoes_gb")
# faixas plausíveis dos campos numéricos conhecidos (o resto dos números: 0 a 100 000)
_FAIXAS = {"vram_gb": (0.5, 512), "bw_gbs": (10, 20000), "mts": (100, 20000), "frac_gpu": (0.1, 1),
           "reserva_vram_gb": (0, 64), "reserva_ram_gb": (0, 256), "canais": (1, 16)}

_lock = threading.Lock()
_memo: Dict[str, Any] = {}


def _CACHE_ARQ():
    return config.CACHE / "hardware-remoto.json"


def _numero_ok(chave: str, v: Any) -> bool:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return False
    lo, hi = _FAIXAS.get(chave, (0, 100_000))
    return lo <= v <= hi


def _escalar_ok(chave: str, v: Any) -> bool:
    if isinstance(v, str):
        return len(v) <= 200 and "<" not in v and ">" not in v
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return _numero_ok(chave, v)
    return isinstance(v, bool) or v is None


def validar(d: Any) -> Tuple[bool, str]:
    """(True, '') se o catálogo pode ser usado; senão (False, motivo)."""
    if not isinstance(d, dict):
        return False, "não é um objeto"
    if not isinstance(d.get("atualizado_em"), str) or not _DATA.match(d["atualizado_em"]):
        return False, "atualizado_em ausente ou fora do formato AAAA-MM-DD"
    for secao in _SECOES:
        itens = d.get(secao)
        if not isinstance(itens, list) or not itens or len(itens) > 2000:
            return False, f"seção {secao} ausente, vazia ou grande demais"
        vistos = set()
        for it in itens:
            if not isinstance(it, dict) or not isinstance(it.get("id"), str) or not _ID.match(it["id"]):
                return False, f"{secao}: item sem id válido"
            if it["id"] in vistos:
                return False, f"{secao}: id repetido {it['id']}"
            vistos.add(it["id"])
            if not isinstance(it.get("nome"), str) or not 1 <= len(it["nome"]) <= 120:
                return False, f"{secao}/{it['id']}: nome inválido"
            for k, v in it.items():
                if not isinstance(k, str) or len(k) > 40:
                    return False, f"{secao}/{it['id']}: campo inválido"
                if isinstance(v, list):
                    if len(v) > 50 or not all(_escalar_ok(k, x) for x in v):
                        return False, f"{secao}/{it['id']}.{k}: lista inválida"
                elif not _escalar_ok(k, v):
                    return False, f"{secao}/{it['id']}.{k}: valor fora da faixa"
    for g in d["gpus"]:
        if not _numero_ok("vram_gb", g.get("vram_gb")) or not _numero_ok("bw_gbs", g.get("bw_gbs")):
            return False, f"gpus/{g['id']}: vram_gb ou bw_gbs ausente"
    for secao in _LISTAS_NUMERICAS:
        v = d.get(secao)
        if v is not None and (not isinstance(v, list) or len(v) > 100 or not all(_numero_ok(secao, x) for x in v)):
            return False, f"{secao} inválida"
    return True, ""


def embutido() -> dict:
    return ler_json(config.HARDWARE_ARQ, None) or dict(VAZIO)


def _cache_valido() -> Optional[dict]:
    c = ler_json(_CACHE_ARQ(), None)
    if isinstance(c, dict) and isinstance(c.get("dados"), dict) and validar(c["dados"])[0]:
        return c
    return None


def carregar() -> dict:
    """O catálogo em uso: a cópia do site se for válida e não mais antiga que a embutida; senão, a embutida."""
    arq = _CACHE_ARQ()
    try:
        chave = (arq.stat().st_mtime_ns, config.HARDWARE_ARQ.stat().st_mtime_ns)
    except OSError:
        chave = (None, None)
    with _lock:
        if _memo.get("chave") == chave and "dados" in _memo:
            return _memo["dados"]
    emb = embutido()
    c = _cache_valido()
    usar_site = bool(c) and c["dados"]["atualizado_em"] >= str(emb.get("atualizado_em") or "")
    dados = c["dados"] if usar_site else emb
    with _lock:
        _memo.update(chave=chave, dados=dados, fonte="site" if usar_site else "embutido")
    return dados


def estado() -> dict:
    """Para o /api/saude: de onde vem o catálogo e de quando é."""
    d = carregar()
    c = ler_json(_CACHE_ARQ(), None) if _memo.get("fonte") == "site" else None
    return {"fonte": _memo.get("fonte", "embutido"), "atualizado_em": d.get("atualizado_em"),
            "baixado_em": (c or {}).get("baixado_em"), "placas": len(d.get("gpus") or [])}


def _idade_s(iso: Optional[str]) -> float:
    try:
        return time.time() - datetime.fromisoformat(str(iso)).timestamp()
    except Exception:
        return float("inf")


def atualizar(forcar: bool = False, urls=URLS, timeout: float = 6) -> dict:
    """Baixa o catálogo do site e guarda a cópia se for válida. Nunca levanta exceção."""
    c = ler_json(_CACHE_ARQ(), None)
    if not forcar and isinstance(c, dict) and _idade_s(c.get("baixado_em")) < INTERVALO_S:
        return {"status": "recente"}
    motivos = []
    for url in urls:
        try:
            bruto = http_bytes(url, timeout=timeout, tentativas=1)
            if len(bruto) > LIMITE_BYTES:
                motivos.append(f"{url}: grande demais")
                continue
            d = json.loads(bruto.decode("utf-8"))
        except (ErroHTTP, ValueError, UnicodeDecodeError) as e:
            motivos.append(f"{url}: {e}")
            continue
        except Exception as e:  # noqa: BLE001 — rede imprevisível: nunca derruba o painel
            motivos.append(f"{url}: {e}")
            continue
        ok, motivo = validar(d)
        if not ok:
            motivos.append(f"{url}: {motivo}")
            continue
        try:
            gravar_json(_CACHE_ARQ(), {"baixado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "origem": url, "dados": d})
        except Exception as e:  # noqa: BLE001 — disco cheio/sem permissão: segue com o embutido
            return {"status": "falhou", "motivos": [f"gravar: {e}"]}
        with _lock:
            _memo.clear()
        return {"status": "atualizado", "origem": url, "atualizado_em": d["atualizado_em"], "placas": len(d["gpus"])}
    return {"status": "falhou", "motivos": motivos}


def atualizar_em_segundo_plano() -> None:
    threading.Thread(target=atualizar, name="hardware-remoto", daemon=True).start()
