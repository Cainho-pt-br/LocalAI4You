"""Nota pública dos modelos (Epoch AI): comparar a IA do PC com outras locais e com as de fronteira na nuvem.

Zero passos para o usuário:
- Os números vêm junto com o app (data/referencias_publicas.json) e se atualizam sozinhos 1×/semana baixando o arquivo
  público do Epoch AI (sem chave, sem conta). Sem internet: usa o que já tem.
- Licença: CC BY 4.0 ("free to use, distribute, and reproduce provided the source and authors are credited") — por isso
  pode vir embutido. Toda tela mostra "Fonte: Epoch AI" com o link.

Uma nota só, a mesma régua para todos: o ECI (Epoch Capabilities Index), que junta dezenas de testes e traz intervalo
de confiança. Comparação justa: se os intervalos de dois modelos se sobrepõem, é EMPATE (não se ordena).
- Nota ausente = "sem nota pública", nunca 0 e nunca estimada.
- Casamento local→público explícito: tabela `apelidos_publicos` (editável) + família e tamanho. Versões parecidas
  ('Qwen3-30B-A3B-Instruct (Jul 2025)' × 'qwen3:30b') não casam sozinhas: nunca chuta um parente.
"""
from __future__ import annotations

import csv
import io
import re
import threading
import time
import urllib.request
import zipfile
from datetime import date
from typing import Dict, List, Optional

from . import config
from .util import UA, gravar_json, ler_json

FONTE = "Epoch AI"
FONTE_URL = "https://epoch.ai/benchmarks"
LICENCA = "CC BY 4.0"
URL_ZIP = "https://epoch.ai/data/benchmark_data.zip"
CSV_ECI = "epoch_capabilities_index/eci_scores.csv"
VALIDADE_DIAS = 7
ESPERA_FALHA_S = 6 * 3600          # depois de uma falha de rede, só tenta de novo 6 h depois
MIN_MODELOS = 50                   # arquivo com menos que isto = formato mudou: mantém o anterior
MARGEM_SEM_IC = 2.5                # modelo sem intervalo publicado: ± isto

# palavras que, entre parênteses, só indicam o modo (não são outro modelo)
_MODOS = re.compile(r"(?i)^(reasoning|non-reasoning|thinking|high|medium|low|minimal|max|default)$")
_PAREN = re.compile(r"\s*\(([^)]*)\)")
_TAM = re.compile(r"(?<![a-z0-9.])(e?\d+(?:\.\d+)?[bm])(?:-?(a\d+(?:\.\d+)?b))?(?![a-z0-9])")
_SUFIXOS = re.compile(r"(instruct|it|chat|gguf|preview)$")
_IGNORAR_RESTO = {"instruct", "it", "chat", "gguf"}


def _arq_embutido():
    return config.RAIZ / "data" / "referencias_publicas.json"


def _arq_cache():
    return config.CACHE / "referencias_publicas.json"


# ------------------------------------------------------------------ nomes

def _sep(s: str) -> str:
    return re.sub(r"[\s_]+", "-", s.strip().lower())


def partes_nome_publico(nome: str) -> dict:
    """'Qwen3-30B-A3B-Instruct (Jul 2025)' → familia 'qwen3', tamanho '30b', resto 'jul-2025' (outra versão)."""
    modos = []

    def tira(m):
        t = m.group(1).strip()
        if _MODOS.match(t):
            modos.append(t)
            return ""
        return " " + t
    base = re.sub(r"\s+", " ", _PAREN.sub(tira, nome or "")).strip()
    s = _sep(base)
    m = _TAM.search(s)
    if not m:
        return {"base": base.lower(), "modo": ", ".join(modos) or None, "familia": None, "tamanho": None, "resto": None}
    fam = re.sub(r"[^a-z0-9]", "", s[:m.start()])
    resto = [t for t in re.split(r"[-.]", s[m.end():]) if t and t not in _IGNORAR_RESTO]
    return {"base": base.lower(), "modo": ", ".join(modos) or None, "familia": _SUFIXOS.sub("", fam) or None,
            "tamanho": m.group(1), "resto": "-".join(resto) or None}


def partes_nome_local(mid: str) -> dict:
    """'qwen3.5:9b-q4_K_M' → familia 'qwen35', tamanho '9b'; 'hf.co/unsloth/Qwen3.8-27B-GGUF:Q3_K_M' → 'qwen38', '27b'."""
    s = (mid or "").strip()
    if s.lower().startswith(("hf.co/", "huggingface.co/")):
        repo = s.split("/")[-1].split(":")[0]
        p = partes_nome_publico(re.sub(r"(?i)[-_]gguf$", "", repo).replace("-", " "))
        return {"familia": p["familia"], "tamanho": p["tamanho"]}
    s = s.split("/")[-1]
    fam, _, tag = s.partition(":")
    m = _TAM.match(_sep(tag)) if tag else None
    if not m:
        p = partes_nome_publico(fam.replace("-", " "))
        if p["tamanho"]:
            return {"familia": p["familia"], "tamanho": p["tamanho"]}
    fam = _SUFIXOS.sub("", re.sub(r"[^a-z0-9]", "", fam.lower()))
    return {"familia": fam or None, "tamanho": m.group(1) if m else None}


def casar(mid: str, modelos: List[dict], apelidos: Optional[Dict[str, str]] = None) -> dict:
    """Modelo local → modelo público (um só). Sem casamento único → {"modelo": None, "motivo": ...}."""
    apelidos = apelidos if apelidos is not None else (config.carregar().get("apelidos_publicos") or {})
    p = partes_nome_local(mid)
    ft = f"{p['familia']}:{p['tamanho']}" if p["familia"] and p["tamanho"] else None
    for k in (mid, ft):
        if k and k in apelidos:
            alvo = (apelidos[k] or "").strip()
            if not alvo:
                return {"modelo": None, "motivo": "marcado como sem nota pública na tabela de apelidos", "regra": "apelido"}
            x = next((x for x in modelos if x["nome"].lower() == alvo.lower()), None)
            if not x:
                return {"modelo": None, "motivo": f"o apelido aponta para '{alvo}', que não está na lista pública", "regra": "apelido"}
            return {"modelo": x, "motivo": "tabela de apelidos", "regra": "apelido"}
    if not p["familia"] or not p["tamanho"]:
        return {"modelo": None, "motivo": "o nome não diz a família e o tamanho", "regra": None}
    tb = p["tamanho"].split("-")[0]
    mesmos = [x for x in modelos if x.get("_familia") == p["familia"] and (x.get("_tamanho") or "").split("-")[0] == tb]
    exatos = [x for x in mesmos if not x.get("_resto")]
    if len(exatos) == 1:
        return {"modelo": exatos[0], "motivo": "família e tamanho", "regra": "familia"}
    if len(exatos) > 1:
        return {"modelo": None, "regra": None,
                "motivo": "mais de um modelo público com esse nome (" + "; ".join(x["nome"] for x in exatos[:4]) + ")"}
    if mesmos:
        return {"modelo": None, "regra": None,
                "motivo": "só há versões parecidas (" + "; ".join(x["nome"] for x in mesmos[:3]) + "), não o mesmo modelo"}
    return {"modelo": None, "motivo": "ainda não avaliado publicamente", "regra": None}


# ------------------------------------------------------------------ dados (embutidos + atualização automática)

def _num(v) -> Optional[float]:
    try:
        return round(float(v), 1) if v not in (None, "", "N/A") else None
    except (TypeError, ValueError):
        return None


def converter_csv(texto: str, coletado: Optional[str] = None) -> dict:
    modelos = []
    for r in csv.DictReader(io.StringIO(texto)):
        nome = (r.get("Display name") or r.get("Model") or "").strip()
        eci = _num(r.get("eci"))
        if not nome or eci is None:
            continue
        lo, hi = _num(r.get("eci_ci_low")), _num(r.get("eci_ci_high"))
        acesso = (r.get("Accessibility group") or "").lower()
        modelos.append({"nome": nome, "empresa": (r.get("Organization") or "").strip() or None, "eci": eci,
                        "ic": [lo, hi] if lo is not None and hi is not None else None,
                        "lancamento": (r.get("date") or "")[:10] or None,
                        "aberto": "open" in acesso if acesso else None})
    return {"fonte": FONTE, "fonte_url": FONTE_URL, "licenca": LICENCA, "metrica": "ECI (Epoch Capabilities Index)",
            "coletado": coletado or date.today().isoformat(), "modelos": modelos}


def baixar(timeout: float = 30) -> dict:
    req = urllib.request.Request(URL_ZIP, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        dado = r.read(40_000_000)
    with zipfile.ZipFile(io.BytesIO(dado)) as z:
        texto = z.read(CSV_ECI).decode("utf-8-sig")
    snap = converter_csv(texto)
    if len(snap["modelos"]) < MIN_MODELOS:
        raise ValueError(f"arquivo do Epoch com só {len(snap['modelos'])} modelos (formato mudou?)")
    return snap


def snapshot() -> Optional[dict]:
    """O mais recente entre o embutido no app e o baixado neste PC."""
    cands = [s for s in (ler_json(_arq_cache()), ler_json(_arq_embutido())) if s and s.get("modelos")]
    return max(cands, key=lambda s: s.get("coletado") or "") if cands else None


def _idade_dias(s: Optional[dict]) -> Optional[int]:
    try:
        return (date.today() - date.fromisoformat((s or {}).get("coletado", "")[:10])).days
    except ValueError:
        return None


_trava = threading.Lock()
_ultima_tentativa = {"t": 0.0, "erro": None}


def atualizar(forcar: bool = False) -> dict:
    """Baixa de novo se os dados têm mais de 7 dias. Silencioso: falha de rede só mantém o que já existe."""
    s = snapshot()
    idade = _idade_dias(s)
    if not forcar and idade is not None and idade < VALIDADE_DIAS:
        return {"ok": True, "atualizado": False}
    if not forcar and time.time() - _ultima_tentativa["t"] < ESPERA_FALHA_S:
        return {"ok": False, "atualizado": False, "erro": _ultima_tentativa["erro"]}
    if not _trava.acquire(blocking=False):
        return {"ok": True, "atualizado": False, "em_andamento": True}
    try:
        _ultima_tentativa["t"] = time.time()
        novo = baixar()
        config.CACHE.mkdir(parents=True, exist_ok=True)
        gravar_json(_arq_cache(), novo, indent=0)
        _ultima_tentativa["erro"] = None
        return {"ok": True, "atualizado": True}
    except Exception as e:   # sem internet, site fora, formato novo
        _ultima_tentativa["erro"] = f"{type(e).__name__}: {e}"[:200]
        return {"ok": False, "atualizado": False, "erro": _ultima_tentativa["erro"]}
    finally:
        _trava.release()


def atualizar_em_segundo_plano() -> None:
    idade = _idade_dias(snapshot())
    if idade is None or idade >= VALIDADE_DIAS:
        threading.Thread(target=atualizar, daemon=True).start()


def _preparar(snap: Optional[dict]) -> List[dict]:
    out = []
    for x in (snap or {}).get("modelos") or []:
        if not isinstance(x, dict) or not x.get("nome") or _num(x.get("eci")) is None:
            continue
        p = partes_nome_publico(x["nome"])
        y = dict(x, eci=_num(x["eci"]))
        y["_familia"], y["_tamanho"], y["_resto"] = p["familia"], p["tamanho"], p["resto"]
        out.append(y)
    return out


def _limpo(x: Optional[dict]) -> Optional[dict]:
    return {k: v for k, v in x.items() if not k.startswith("_")} if x else None


# ------------------------------------------------------------------ comparação justa

def faixa(x: dict) -> tuple:
    ic = x.get("ic")
    if ic and ic[0] is not None and ic[1] is not None:
        return float(ic[0]), float(ic[1])
    return x["eci"] - MARGEM_SEM_IC, x["eci"] + MARGEM_SEM_IC


def veredito(a: dict, b: dict) -> str:
    """'a' | 'b' | 'empate'. Intervalos que se tocam = empate: a diferença pode ser só ruído da medição."""
    la, ha = faixa(a)
    lb, hb = faixa(b)
    if la > hb:
        return "a"
    if lb > ha:
        return "b"
    return "empate"


def _equivale(x: dict, fechados: List[dict]) -> Optional[dict]:
    """Modelo de nuvem mais parecido em nota — dá noção para quem não conhece a escala."""
    if not fechados:
        return None
    viz = min(fechados, key=lambda f: (abs(f["eci"] - x["eci"]), f.get("lancamento") or ""))
    return viz if abs(viz["eci"] - x["eci"]) <= 4 else None


def _rotulo_data(s: Optional[str]) -> str:
    meses = "jan fev mar abr mai jun jul ago set out nov dez".split()
    try:
        return f"{meses[int(s[5:7]) - 1]}/{s[:4]}"
    except (TypeError, ValueError, IndexError):
        return ""


def _frase(a: dict, b: dict, v: str) -> str:
    na, nb = a["rotulo"], b["rotulo"]
    if v == "empate":
        return (f"Empate: {na} ({round(a['eci'])}) e {nb} ({round(b['eci'])}) estão tão perto que a diferença pode ser só "
                f"ruído da medição. Na prática, são do mesmo nível.")
    g, p = (a, b) if v == "a" else (b, a)
    return f"{g['rotulo']} é melhor: nota {round(g['eci'])} contra {round(p['eci'])} ({round(g['eci'] - p['eci'])} pontos de diferença)."


def _item(tipo: str, ident: str, rotulo: str, pub: Optional[dict], extra: Optional[dict] = None) -> dict:
    d = {"chave": f"{tipo}:{ident}", "tipo": tipo, "rotulo": rotulo}
    if pub:
        d.update({"publico": pub["nome"], "eci": pub["eci"], "ic": pub.get("ic"), "empresa": pub.get("empresa"),
                  "lancamento": pub.get("lancamento"), "aberto": pub.get("aberto")})
    return {**d, **(extra or {})}


def comparar(a: Optional[str], b: Optional[str], locais: List[dict]) -> dict:
    """Tela "Compare com outras IAs". `a`/`b` = "seu:<id do Ollama>" ou "pub:<nome público>". Não acessa a rede.

    `locais`: [{"id": ..., "rotulo": opcional}] — os modelos instalados neste PC.
    """
    snap = snapshot()
    mods = _preparar(snap)
    apel = config.carregar().get("apelidos_publicos") or {}
    est = {"fonte": FONTE, "fonte_url": FONTE_URL, "licenca": LICENCA, "tem_dados": bool(mods),
           "coletado": (snap or {}).get("coletado"), "idade_dias": _idade_dias(snap),
           "metrica": (snap or {}).get("metrica")}
    seus = []
    for l in locais:
        c = casar(l["id"], mods, apel)
        seus.append(_item("seu", l["id"], l.get("rotulo") or l["id"], c["modelo"], {"motivo": c["motivo"], "regra": c["regra"]}))
    fechados = sorted([x for x in mods if x.get("aberto") is False], key=lambda x: -x["eci"])
    abertos = sorted([x for x in mods if x.get("aberto") is not False], key=lambda x: -x["eci"])
    nuvem = [_item("pub", x["nome"], x["nome"], x) for x in fechados]
    outros = [_item("pub", x["nome"], x["nome"], x) for x in abertos]
    todos = {x["chave"]: x for x in seus + nuvem + outros}

    def padrao_a():
        com = [x for x in seus if x.get("eci") is not None]
        return (max(com, key=lambda x: x["eci"]) if com else (seus[0] if seus else (outros[0] if outros else None)))

    def padrao_b(ja):
        # nuvem "de entrada" mais recente (Haiku/Flash/mini): o salto mais fácil de entender; senão a melhor da nuvem
        leves = [x for x in nuvem if re.search(r"(?i)\b(haiku|flash|mini|nano|lite)\b", x["rotulo"])]
        leves.sort(key=lambda x: x.get("lancamento") or "", reverse=True)
        for x in leves + nuvem + outros:
            if not ja or x["chave"] != ja["chave"]:
                return x
        return None
    ia = todos.get(a or "") or padrao_a()
    ib = todos.get(b or "") or padrao_b(ia)
    comp = None
    if ia and ib:
        comp = {"a": ia, "b": ib}
        if ia.get("eci") is not None and ib.get("eci") is not None and ia["chave"] != ib["chave"]:
            v = veredito(ia, ib)
            comp.update({"veredito": v, "frase": _frase(ia, ib, v)})
        for lado in ("a", "b"):
            x = comp[lado]
            if x["tipo"] == "seu" and x.get("eci") is not None:
                eq = _equivale(x, fechados)
                if eq:
                    tem_ano = re.search(r"(19|20)\d\d", eq["nome"])
                    comp["equivale_" + lado] = {"nome": eq["nome"], "lancamento": None if tem_ano else _rotulo_data(eq.get("lancamento"))}
        comp["dica_local"] = (ia["tipo"] == "seu" and ib["tipo"] == "seu")
        comp["avisos"] = [
            "A nota pública é do modelo completo, no servidor do fabricante. No seu PC ele roda comprimido (quantizado) "
            "e costuma ficar um pouco abaixo.",
            "É outro teste, diferente das notas medidas aqui no app: não misture as duas escalas.",
            f"Notas de {est['coletado'] or '—'}; elas se atualizam sozinhas toda semana.",
        ]
    # régua visual: seus modelos com nota + algumas referências da nuvem para dar escala
    refs = []
    famosos = [x for x in nuvem if re.search(r"(?i)anthropic|openai|google", x.get("empresa") or "")] or nuvem
    if famosos:
        idx = sorted({0, len(famosos) // 3, (2 * len(famosos)) // 3, len(famosos) - 1})
        refs = [famosos[i] for i in idx]
    return {"estado": est, "seus": seus, "nuvem": nuvem, "outros": outros, "comparacao": comp,
            "regua": [x for x in seus if x.get("eci") is not None] + refs}


# ------------------------------------------------------------------ regra das duas fontes

def segunda_fonte(sai: str, fica: Optional[str]) -> dict:
    """Só recomenda apagar/trocar com ≥2 fontes concordando: a régua local já disse que `fica` cobre `sai`; a nota
    pública confirma (fica não é pior), contradiz (fica é claramente pior) ou falta."""
    if not fica:
        return {"concorda": None, "texto": "só uma fonte (as notas daqui): meça de novo antes de apagar"}
    mods = _preparar(snapshot())
    apel = config.carregar().get("apelidos_publicos") or {}
    ma, mb = casar(sai, mods, apel)["modelo"], casar(fica, mods, apel)["modelo"]
    if not ma or not mb:
        return {"concorda": None, "texto": "sem nota pública para os dois: só uma fonte — meça de novo antes de apagar"}
    v = veredito(mb, ma)   # 'a' = quem fica é melhor
    if v == "b":
        return {"concorda": False, "texto": f"a nota pública discorda ({FONTE}: {mb['eci']:g} × {ma['eci']:g}) — mantenha até outra medição confirmar"}
    return {"concorda": True, "texto": f"a nota pública concorda ({FONTE}: {mb['eci']:g} × {ma['eci']:g})"}
