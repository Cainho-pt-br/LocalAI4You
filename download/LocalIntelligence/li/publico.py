"""Notas públicas da Artificial Analysis (AA): comparar a IA do PC com modelos de fronteira na nuvem.

Regras (combinadas com o dono do projeto):
- Os termos de uso da AA proíbem raspar o site (3.3(b)(vi)) e redistribuir o conteúdo (2.2(d)). Por isso o app NÃO
  traz números embutidos e NÃO lê as páginas do site: usa só a API oficial, com a chave do próprio usuário, e guarda
  o resultado no PC dele. A lista inteira vem em 1–3 pedidos; a busca se repete no máximo 1×/semana (limite grátis: 100/dia).
- A chave é cadastrada pelo usuário: variável de ambiente AA_API_KEY ou o arquivo estado/chave_artificial_analysis.txt.
  O app só lê; nunca pede senha, nunca grava a chave e nunca a devolve ao navegador.
- Alternativa sem chave: o usuário pode pôr um snapshot próprio em estado/referencias_fronteira.json (mesmo formato).
- Nota ausente = "não publicado" (None), nunca 0 e nunca estimada. Versões de índice não se misturam: cada snapshot tem
  uma só `indice_versao` e as métricas trazem a versão no nome.
- Casamento local→AA explícito: tabela `apelidos_aa` na configuração (editável) + regra família+tamanho. Sem casamento
  único → "sem nota pública" (nunca chuta um parente: 'Qwen3 30B' ≠ 'Qwen3 30B 2507').
- Crédito obrigatório: toda tela que mostra estes números mostra "Fonte: Artificial Analysis" com o link.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import date
from typing import Dict, List, Optional, Tuple

from . import config
from .util import UA, ler_json, gravar_json

API = "https://artificialanalysis.ai/api/v2"
SITE = "https://artificialanalysis.ai/"
FONTE = "Artificial Analysis"
VALIDADE_DIAS = 7
ARQ_CHAVE = "chave_artificial_analysis.txt"
ARQ_SNAPSHOT_USUARIO = "referencias_fronteira.json"

# Métrica → chaves aceitas no campo `evaluations` da API (a primeira que existir). Só o índice vem no plano grátis;
# as outras só aparecem com chave Pro (ou num snapshot do usuário). Nome com a versão: nunca misturar versões.
METRICAS: Dict[str, dict] = {
    "indice": {"nome": "Índice de Inteligência AA", "chaves": ["artificial_analysis_intelligence_index"],
               "explica": "média de vários testes difíceis (raciocínio, conhecimento, código, agentes)"},
    "agente": {"nome": "AutomationBench-AA", "chaves": ["automationbench_aa", "automation_bench_aa"],
               "explica": "executar tarefas de várias etapas usando ferramentas, como um assistente que age sozinho"},
    "software": {"nome": "Terminal-Bench 4.1", "chaves": ["terminalbench_v4_1", "terminal_bench_v4_1"],
                 "explica": "resolver tarefas de programação no terminal"},
    "contexto_longo": {"nome": "AA-LCR v1.1", "chaves": ["aa_lcr", "lcr"],
                       "explica": "achar e cruzar informação em documentos muito longos"},
}
EMPRESAS_FRONTEIRA = ("anthropic", "openai", "google", "xai", "x.ai")

_VARIANTE = re.compile(r"\s*\(([^)]*)\)\s*")
_TAM = re.compile(r"(?<![a-z0-9.])(e?\d+(?:\.\d+)?[bm])(?:-?(a\d+(?:\.\d+)?b))?(?![a-z0-9])")
_SUFIXOS = re.compile(r"(instruct|it|chat|gguf|preview)$")


# ------------------------------------------------------------------ chave (só leitura)

def _arq_chave():
    return config.ESTADO / ARQ_CHAVE


def chave() -> Optional[str]:
    k = (os.environ.get("AA_API_KEY") or "").strip()
    if not k:
        try:
            k = _arq_chave().read_text("utf-8").strip().splitlines()[0].strip()
        except (OSError, IndexError):
            k = ""
    return k or None


def onde_por_chave() -> str:
    return str(_arq_chave())


# ------------------------------------------------------------------ nomes

def _sep(s: str) -> str:
    return re.sub(r"[\s_]+", "-", s.strip().lower())


def partes_nome_aa(nome: str) -> dict:
    """'Qwen3 30B A3B 2507 (Reasoning)' → {base:'qwen3 30b a3b 2507', variante:'Reasoning', familia:'qwen3', tamanho:'30b', ...}."""
    variantes = _VARIANTE.findall(nome or "")
    base = _VARIANTE.sub(" ", nome or "").strip()
    s = _sep(base)
    m = _TAM.search(s)
    if not m:
        return {"base": base.lower(), "variante": ", ".join(variantes) or None, "familia": None, "tamanho": None, "resto": None}
    fam = re.sub(r"[^a-z0-9]", "", s[:m.start()])
    resto = [t for t in s[m.end():].split("-") if t and t not in ("instruct", "it", "chat", "gguf")]
    return {"base": re.sub(r"\s+", " ", base.lower()), "variante": ", ".join(variantes) or None,
            "familia": _SUFIXOS.sub("", fam) or None, "tamanho": m.group(1), "resto": "-".join(resto) or None}


def partes_nome_local(mid: str) -> dict:
    """'qwen3.5:4b-q4_K_M' → familia 'qwen35', tamanho '4b'; 'hf.co/unsloth/Qwen3.8-27B-GGUF:Q3_K_M' → 'qwen38', '27b'."""
    s = (mid or "").strip()
    if s.lower().startswith(("hf.co/", "huggingface.co/")):
        repo = s.split("/")[-1].split(":")[0]
        p = partes_nome_aa(re.sub(r"(?i)[-_]gguf$", "", repo).replace("-", " "))
        return {"familia": p["familia"], "tamanho": p["tamanho"]}
    s = s.split("/")[-1]
    fam, _, tag = s.partition(":")
    tam = None
    m = _TAM.match(_sep(tag)) if tag else None
    if m:
        tam = m.group(1)
    else:   # 'llama3.2-3b' sem tag de tamanho
        p = partes_nome_aa(fam.replace("-", " "))
        if p["tamanho"]:
            return {"familia": p["familia"], "tamanho": p["tamanho"]}
    fam = _SUFIXOS.sub("", re.sub(r"[^a-z0-9]", "", fam.lower()))
    return {"familia": fam or None, "tamanho": tam}


def _chave_familia_tam(mid: str) -> Optional[str]:
    p = partes_nome_local(mid)
    return f"{p['familia']}:{p['tamanho']}" if p["familia"] and p["tamanho"] else None


def casar(mid: str, modelos: List[dict], apelidos: Optional[Dict[str, str]] = None) -> dict:
    """Modelo local → grupo de entradas AA (todas as variantes do MESMO modelo base). Sem casamento único → vazio.

    Devolve {"aa": [entradas], "base": str|None, "motivo": str, "regra": "apelido"|"familia"|None}.
    """
    apelidos = apelidos if apelidos is not None else (config.carregar().get("apelidos_aa") or {})
    ft = _chave_familia_tam(mid)
    for k in (mid, mid.split(":")[0] + ":" + (mid.split(":")[1] if ":" in mid else "latest"), ft):
        if k and k in apelidos:
            slug = (apelidos[k] or "").strip()
            if not slug:
                return {"aa": [], "base": None, "motivo": "marcado como sem nota pública na tabela de apelidos", "regra": "apelido"}
            alvo = next((x for x in modelos if x.get("aa_slug") == slug), None)
            if not alvo:
                return {"aa": [], "base": None, "motivo": f"apelido aponta para '{slug}', que não está no snapshot", "regra": "apelido"}
            grupo = [x for x in modelos if x.get("_base") == alvo.get("_base")]
            return {"aa": grupo, "base": alvo.get("_base"), "motivo": "tabela de apelidos", "regra": "apelido"}
    p = partes_nome_local(mid)
    if not p["familia"] or not p["tamanho"]:
        return {"aa": [], "base": None, "motivo": "nome sem família/tamanho reconhecível", "regra": None}
    tam_base = p["tamanho"].split("-")[0]
    mesmos = [x for x in modelos if x.get("_familia") == p["familia"] and (x.get("_tamanho") or "").split("-")[0] == tam_base]
    achados = [x for x in mesmos if not x.get("_resto")]   # 'Qwen3 30B A3B 2507' é parente de 'qwen3:30b', não ele
    bases = sorted({x["_base"] for x in achados})
    if not bases:
        parentes = sorted({x["_base"] for x in mesmos})
        if parentes:
            return {"aa": [], "base": None, "regra": None,
                    "motivo": "só há versões parecidas (" + "; ".join(parentes[:4]) + ") — se for a mesma, ligue na tabela de apelidos"}
        return {"aa": [], "base": None, "motivo": "a AA não publicou este modelo", "regra": None}
    if len(bases) > 1:
        return {"aa": [], "base": None, "regra": None,
                "motivo": "mais de um modelo público com esse nome (" + "; ".join(bases[:4]) + ") — escolha um na tabela de apelidos"}
    return {"aa": achados, "base": bases[0], "motivo": "família e tamanho", "regra": "familia"}


def escolher_variante(grupo: List[dict], raciocinio: Optional[bool]) -> Optional[dict]:
    """Variante que corresponde ao modo local (com/sem raciocínio). Só uma variante → ela, rotulada. Sem como saber → None
    se houver mais de uma (não escolhe por nós; a tela mostra todas)."""
    if not grupo:
        return None
    if len(grupo) == 1:
        return grupo[0]
    def eh_rac(x):
        v = (x.get("variante") or "").lower()
        if "non-reasoning" in v or "non reasoning" in v or "sem raciocínio" in v:
            return False
        if "reasoning" in v or "thinking" in v or x.get("raciocinio"):
            return True
        return None
    if raciocinio is None:
        return None
    cands = [x for x in grupo if eh_rac(x) is raciocinio]
    return cands[0] if len(cands) == 1 else None


# ------------------------------------------------------------------ busca na API (com a chave do usuário)

def _get(caminho: str, k: str, timeout: float = 20) -> Tuple[dict, dict]:
    req = urllib.request.Request(API + caminho, headers={"x-api-key": k, "User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8")), dict(r.headers)


def _todas_paginas(caminho: str, k: str) -> dict:
    pag, dados, env = 1, [], {}
    while pag <= 10:
        env, _ = _get(f"{caminho}?page={pag}", k)
        dados += env.get("data") or []
        if not (env.get("pagination") or {}).get("has_more"):
            break
        pag += 1
    env["data"] = dados
    return env


def _num(v) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _metrica(ev: dict, chaves: List[str], eh_indice: bool) -> Optional[float]:
    for c in chaves:
        v = _num((ev or {}).get(c))
        if v is not None:
            return round(v * 100, 1) if (not eh_indice and 0 <= v <= 1) else round(v, 1)   # frações viram %
    return None


def _versao(v) -> Optional[str]:
    if v is None:
        return None
    s = str(v)
    return s if s.startswith("v") else "v" + s


def converter_api(env: dict, tier: str) -> dict:
    """Resposta da API → snapshot no formato de referencias_fronteira.json."""
    modelos = []
    for x in env.get("data") or []:
        ev = x.get("evaluations") or {}
        cri = x.get("model_creator") or {}
        lic = x.get("licensing") or {}
        p = partes_nome_aa(x.get("name") or "")
        reg = {
            "nome": x.get("name"), "empresa": cri.get("name"), "aa_slug": x.get("slug"),
            "url": SITE + "models/" + (x.get("slug") or ""),
            "variante": p["variante"], "raciocinio": x.get("reasoning_model"),
            "nuvem": (not lic.get("is_open_weights")) if "is_open_weights" in lic else None,
            "lancamento": x.get("release_date"),
        }
        for mk, md in METRICAS.items():
            reg[mk] = _metrica(ev, md["chaves"], mk == "indice")
        modelos.append(reg)
    return {"fonte": FONTE, "fonte_url": SITE, "indice_versao": _versao(env.get("intelligence_index_version")),
            "coletado": date.today().isoformat(), "plano": tier, "origem": "api",
            "metricas": {k: v["nome"] for k, v in METRICAS.items()}, "modelos": modelos}


def _arq_cache():
    return config.CACHE / "artificial_analysis.json"


def buscar(forcar: bool = False) -> dict:
    """Busca na API (só se houver chave e o cache tiver mais de 7 dias, ou `forcar`). Devolve o estado."""
    k = chave()
    if not k:
        return {"ok": False, "erro": "sem_chave", **estado()}
    atual = ler_json(_arq_cache())
    if atual and not forcar and (time.time() - (atual.get("_t") or 0)) < VALIDADE_DIAS * 86400:
        return {"ok": True, "do_cache": True, **estado()}
    try:
        try:   # chave Pro: lista com as notas por teste
            env = _todas_paginas("/language/models", k)
            tier = env.get("tier") or "pro"
        except urllib.error.HTTPError as e:
            if e.code != 403:
                raise
            env = _todas_paginas("/language/models/free", k)
            tier = env.get("tier") or "free"
    except urllib.error.HTTPError as e:
        msg = {401: "chave inválida ou revogada (confira o arquivo da chave)", 429: "limite diário da API atingido — tente amanhã"}.get(e.code, f"HTTP {e.code}")
        return {"ok": False, "erro": msg, **estado()}
    except Exception as e:   # sem internet, DNS, timeout
        return {"ok": False, "erro": f"sem conexão com a Artificial Analysis ({type(e).__name__})", **estado()}
    snap = converter_api(env, tier)
    snap["_t"] = time.time()
    config.CACHE.mkdir(parents=True, exist_ok=True)
    gravar_json(_arq_cache(), snap, indent=0)
    return {"ok": True, "do_cache": False, **estado()}


def snapshot() -> Optional[dict]:
    """Snapshot em uso: o da API (cache local) ou, se não houver, o que o usuário colocou em estado/."""
    s = ler_json(_arq_cache())
    if s and s.get("modelos"):
        return s
    u = ler_json(config.ESTADO / ARQ_SNAPSHOT_USUARIO)
    if u and isinstance(u.get("modelos"), list):
        u = dict(u)
        u.setdefault("origem", "arquivo do usuário")
        return u
    return None


def _preparar(snap: dict) -> List[dict]:
    out = []
    for x in snap.get("modelos") or []:
        if not isinstance(x, dict) or not x.get("nome"):
            continue
        p = partes_nome_aa(x["nome"])
        y = dict(x)
        y.setdefault("variante", p["variante"])
        y["_base"], y["_familia"], y["_tamanho"], y["_resto"] = p["base"], p["familia"], p["tamanho"], p["resto"]
        for mk in METRICAS:
            y[mk] = _num(y.get(mk))   # ausente/'N/A' → None ("não publicado"), nunca 0
        out.append(y)
    return out


def estado() -> dict:
    s = snapshot()
    idade = None
    if s and s.get("coletado"):
        try:
            idade = (date.today() - date.fromisoformat(s["coletado"][:10])).days
        except ValueError:
            pass
    return {"tem_chave": bool(chave()), "onde_chave": onde_por_chave(), "variavel_chave": "AA_API_KEY",
            "tem_dados": bool(s), "coletado": (s or {}).get("coletado"), "idade_dias": idade,
            "indice_versao": (s or {}).get("indice_versao"), "plano": (s or {}).get("plano"),
            "origem": (s or {}).get("origem"), "fonte": FONTE, "fonte_url": SITE,
            "snapshot_usuario": str(config.ESTADO / ARQ_SNAPSHOT_USUARIO)}


# ------------------------------------------------------------------ comparação

def _limpo(x: Optional[dict]) -> Optional[dict]:
    return {k: v for k, v in x.items() if not k.startswith("_")} if x else None


def _frase(md: dict, nome_nuvem: str, vn: Optional[float], nome_local: str, vl: Optional[float]) -> str:
    if vn is None and vl is None:
        return f"A AA não publicou {md['nome']} para nenhum dos dois."
    if vl is None:
        return f"{nome_nuvem} fez {vn:g} em {md['nome']} ({md['explica']}); para o seu modelo a nota não foi publicada."
    if vn is None:
        return f"O seu modelo (versão completa) fez {vl:g} em {md['nome']}; para {nome_nuvem} a nota não foi publicada."
    if vn <= 0:
        return f"{nome_nuvem} fez {vn:g} e o seu modelo {vl:g} em {md['nome']}."
    r = vl / vn
    if 0.97 <= r <= 1.03:
        rel = "fica praticamente no mesmo nível"
    elif r > 1.03:
        rel = "fica acima"
    elif r >= 0.8:
        rel = "fica um pouco abaixo"
    elif r >= 0.55:
        rel = f"chega a cerca de {round(r * 100)}% da nota"
    else:
        rel = "fica bem abaixo" + (f" (≈{round(r * 100)}% da nota)" if r > 0 else "")
    return f"No {md['nome']} ({md['explica']}), o seu modelo {rel}: {vl:g} contra {vn:g} do {nome_nuvem}."


def comparar(local_id: Optional[str], nuvem_slug: Optional[str], locais: List[dict]) -> dict:
    """Monta a tela: lista de modelos de nuvem, casamento de cada modelo local e a comparação escolhida.

    `locais`: [{"id":..., "raciocinio": True|False|None}]. Não acessa a rede.
    """
    est = estado()
    snap = snapshot()
    if not snap:
        return {"estado": est, "modelos_nuvem": [], "locais": [], "comparacao": None}
    mods = _preparar(snap)
    apel = config.carregar().get("apelidos_aa") or {}
    nuvem = [x for x in mods if x.get("nuvem") is not False]
    if any(x.get("nuvem") is None for x in nuvem):   # plano grátis não diz se é aberto: mostra as empresas de fronteira primeiro
        nuvem.sort(key=lambda x: (not any(e in (x.get("empresa") or "").lower() for e in EMPRESAS_FRONTEIRA), -(x.get("indice") or -1)))
    else:
        nuvem.sort(key=lambda x: -(x.get("indice") or -1))
    lista_nuvem = [{"slug": x.get("aa_slug"), "nome": x["nome"], "empresa": x.get("empresa"), "indice": x.get("indice"),
                    "variante": x.get("variante")} for x in nuvem if x.get("aa_slug")]
    out_locais = []
    for l in locais:
        c = casar(l["id"], mods, apel)
        esc = escolher_variante(c["aa"], l.get("raciocinio"))
        out_locais.append({"id": l["id"], "base": c["base"], "motivo": c["motivo"], "regra": c["regra"],
                           "variantes": [_limpo(x) for x in c["aa"]], "escolhida": _limpo(esc)})
    comp = None
    alvo_n = next((x for x in mods if x.get("aa_slug") == nuvem_slug), None) if nuvem_slug else (nuvem[0] if nuvem else None)
    alvo_l = next((x for x in out_locais if x["id"] == local_id), None) if local_id else (out_locais[0] if out_locais else None)
    if alvo_n and alvo_l:
        pub = alvo_l["escolhida"] or (alvo_l["variantes"][0] if len(alvo_l["variantes"]) == 1 else None)
        nome_n = alvo_n["nome"]
        metr = []
        for mk, md in METRICAS.items():
            vn, vl = alvo_n.get(mk), (pub or {}).get(mk)
            metr.append({"chave": mk, "nome": md["nome"], "explica": md["explica"], "nuvem": vn, "local": vl,
                         "frase": _frase(md, nome_n, vn, alvo_l["id"], vl)})
        comp = {"nuvem": _limpo(alvo_n), "local": alvo_l, "publico_local": pub, "metricas": metr,
                "avisos": [
                    "A nota pública é do modelo completo, rodando no servidor do fabricante; no seu PC ele roda quantizado "
                    "(comprimido), que costuma perder um pouco.",
                    "Estes testes são da Artificial Analysis, diferentes da régua do LocalAI4You: não compare estes números "
                    "com as notas medidas aqui; cada gráfico usa uma escala só.",
                    f"Notas coletadas em {snap.get('coletado') or 'data desconhecida'}"
                    + (f" (índice {snap['indice_versao']})" if snap.get("indice_versao") else "") + "; modelos novos e versões mudam.",
                ]}
    return {"estado": est, "modelos_nuvem": lista_nuvem, "locais": out_locais, "comparacao": comp}


# ------------------------------------------------------------------ regra das duas fontes

def segunda_fonte(sai: str, fica: Optional[str], raciocinio: Optional[Dict[str, Optional[bool]]] = None,
                  tolerancia: float = 2.0) -> dict:
    """Só recomenda apagar/trocar quando ≥2 fontes concordam: a régua local já disse que `fica` cobre `sai`; aqui a nota
    pública (índice AA) confirma, contradiz ou falta. Sem rede: usa só o snapshot salvo."""
    snap = snapshot()
    if not snap or not fica:
        return {"concorda": None, "texto": "só a régua local — rode a medição de novo para ter uma 2ª fonte antes de apagar"}
    mods = _preparar(snap)
    apel = config.carregar().get("apelidos_aa") or {}
    rac = raciocinio or {}
    def indice(mid):
        c = casar(mid, mods, apel)
        v = escolher_variante(c["aa"], rac.get(mid))
        if v is None and c["aa"]:   # variantes sem saber o modo: usa a faixa (menor e maior)
            vals = [x["indice"] for x in c["aa"] if x.get("indice") is not None]
            return (min(vals), max(vals)) if vals else None
        return (v["indice"], v["indice"]) if v and v.get("indice") is not None else None
    a, b = indice(sai), indice(fica)
    if not a or not b:
        return {"concorda": None, "texto": "sem nota pública para os dois — só a régua local; confirme com outra rodada antes de apagar"}
    if b[0] >= a[1] - tolerancia:
        return {"concorda": True, "texto": f"a nota pública concorda ({FONTE}: {b[0]:g} × {a[1]:g})"}
    if b[1] < a[0] - tolerancia:
        return {"concorda": False, "texto": f"a nota pública discorda ({FONTE}: {b[1]:g} × {a[0]:g}) — mantenha até outra rodada confirmar"}
    return {"concorda": None, "texto": "nota pública inconclusiva — confirme com outra rodada antes de apagar"}
