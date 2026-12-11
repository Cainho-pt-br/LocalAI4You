"""Amostras congeladas dos conjuntos públicos.

Regras: (1) determinísticas — o mesmo item vai para todo modelo, hoje e daqui a dois meses;
(2) ordenadas de forma balanceada — qualquer prefixo da lista (nível "rápido" ⊂ "padrão" ⊂ "profundo")
mantém o equilíbrio entre domínios/dificuldades, então resultados de níveis diferentes são comparáveis
nos itens em comum; (3) congeladas em data/amostras/ e versionadas no repositório, com sha256.

Na hora de medir, os itens vêm SÓ do arquivo congelado (conferido pelo sha256): nada é buscado na rede, então os itens
são idênticos em qualquer máquina e o hash vai junto de cada resultado. Reconstruir a partir dos conjuntos públicos é
comando de desenvolvimento (`python cli.py amostras --reconstruir <suite>`), e muda o hash: exige nova régua (PROTOCOLO).
"""
from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any, Dict, List

from .. import config
from ..util import agora_iso, gravar_json, http_json, ler_json, sha256_texto
from . import visao_gerador

DADOS = config.DADOS
VERSAO_AMOSTRAS = "2026-10-a"

NIVEIS = {
    # "minimo": para CPU/Raspberry (cada item leva minutos). Mesmos itens congelados, só menos deles: a margem de erro é grande e o painel mostra.
    # HumanEval e GSM8K saturam (modelos de 4B já acertam quase tudo): perderam itens para o LiveCodeBench e o MATH 3–4.
    # Os níveis continuam prefixos dos mesmos arquivos, então medições antigas com mais itens seguem valendo.
    # 3c: agente com ferramentas, contexto longo e prático PT-BR. Para o Padrão continuar em ~10 min, as suítes mais caras
    # e redundantes cederam itens (CAPITU e IFEval medem o mesmo "seguir instruções" que o prático PT-BR agora cobre).
    # Contexto longo fica fora do Mínimo: ler 8k tokens numa CPU leva minutos por pergunta.
    "minimo":   {"mmlu_pt": 6, "mmlu_pro": 4, "capitu": 2, "ifeval": 3, "bfcl_prompt": 3, "bfcl_native": 3, "humaneval": 3, "lcb": 2, "gsm8k": 3, "math": 3,
                 "agente": 2, "pratico_pt": 3, "contexto_longo": 0, "visao": 0, "visao_leve": 5, "visao_fotos": 3},
    "rapido":   {"mmlu_pt": 16, "mmlu_pro": 14, "capitu": 12, "ifeval": 9, "bfcl_prompt": 12, "bfcl_native": 12, "humaneval": 10, "lcb": 8, "gsm8k": 10, "math": 10,
                 "agente": 4, "pratico_pt": 5, "contexto_longo": 4, "visao": 6, "visao_leve": 10, "visao_fotos": 8},
    # 3d: MMLU-PT, HumanEval e GSM8K passaram de 90% nos 3 modelos medidos (dez/2026): cedem itens para pagar o teto maior
    # de tokens do MATH e do LiveCodeBench. Medições antigas com mais itens continuam valendo (níveis são prefixos).
    "padrao":   {"mmlu_pt": 20, "mmlu_pro": 42, "capitu": 18, "ifeval": 12, "bfcl_prompt": 16, "bfcl_native": 16, "humaneval": 10, "lcb": 16, "gsm8k": 10, "math": 20,
                 "agente": 8, "pratico_pt": 8, "contexto_longo": 8, "visao": 12, "visao_leve": 20, "visao_fotos": 20},
    "profundo": {"mmlu_pt": 96, "mmlu_pro": 98, "capitu": 72, "ifeval": 45, "bfcl_prompt": 48, "bfcl_native": 48, "humaneval": 40, "lcb": 40, "gsm8k": 40, "math": 70,
                 "agente": 8, "pratico_pt": 10, "contexto_longo": 12, "visao": 18, "visao_leve": 30, "visao_fotos": 60},
}
IFEVAL_REGRAS = ['punctuation:no_comma', 'change_case:english_lowercase', 'change_case:english_capital',
                 'keywords:existence', 'keywords:forbidden_words', 'keywords:frequency',
                 'detectable_format:json_format', 'detectable_format:number_bullet_lists', 'startend:end_checker']
DS = "https://datasets-server.huggingface.co/rows?dataset={ds}&config={cfg}&split={split}&offset={off}&length={n}"


def _jsonl(path: Path) -> List[dict]:
    return [json.loads(x) for x in path.read_text("utf-8").splitlines() if x.strip()]


def _intercalar(grupos: List[List[Any]]) -> List[Any]:
    """[[a1,a2],[b1,b2]] → [a1,b1,a2,b2] (rodízio: mantém o balanço em qualquer prefixo)."""
    out, i = [], 0
    while any(i < len(g) for g in grupos):
        for g in grupos:
            if i < len(g):
                out.append(g[i])
        i += 1
    return out


def _espacado(itens: List[Any], n: int) -> List[Any]:
    if len(itens) <= n:
        return list(itens)
    return [itens[round(i * (len(itens) - 1) / (n - 1))] for i in range(n)] if n > 1 else [itens[0]]


def _linhas_ds(ds: str, cfg: str, split: str, offset: int, n: int) -> List[dict]:
    url = DS.format(ds=ds.replace("/", "%2F"), cfg=cfg, split=split, off=offset, n=n)
    return [r["row"] for r in http_json(url, timeout=40)["rows"]]


# ------------------------------------------------------------------ construtores

def _mmlu_pt(maximo: int) -> List[dict]:
    por_dom: Dict[str, List[dict]] = {}
    antigo = ler_json(DADOS / "mmlu_pt_sample.json", []) or []
    for r in antigo:
        por_dom.setdefault(r.get("_domain", "?"), []).append(r)
    dominios = ["health_and_biological_sciences", "humanities", "languages", "stem"]
    falta = max(maximo // 4, 8)
    for d in dominios:
        if len(por_dom.get(d, [])) < falta:
            try:
                rows = _linhas_ds("mmlu-pt/mmlu-pt-high-school-hard", "default", d, 0, falta)
                for r in rows:
                    r["_domain"] = d
                por_dom[d] = rows
            except Exception:
                pass  # sem internet: fica com o que já existe
    itens = []
    for dom, rows in por_dom.items():
        for r in rows:
            alt = r["alternatives"]
            if isinstance(alt, str):
                alt = ast.literal_eval(alt)
            itens.append((dom, {"id": f"{dom}:{r.get('num')}", "dominio": dom, "enunciado": r["statement"],
                                "rotulos": alt.get("label", []), "textos": alt.get("text", []), "resposta": r["answer"].strip().upper()}))
    grupos = [[it for d, it in itens if d == dom] for dom in dominios]
    return _intercalar(grupos)


def _mmlu_pro(maximo: int) -> List[dict]:
    antigos = ler_json(DADOS / "mmlu_pro_sample.json", []) or []
    pool: Dict[str, List[dict]] = {}
    for r in antigos:
        pool.setdefault(r["category"], []).append(r)
    por_cat = max(maximo // 14, 2)
    if len(pool) < 14 or min(len(v) for v in pool.values()) < por_cat:
        import time
        for off in list(range(0, 12000, 400)) + list(range(200, 12000, 400)):
            if len(pool) >= 14 and min(len(v) for v in pool.values()) >= por_cat:
                break
            try:
                rows = _linhas_ds("TIGER-Lab/MMLU-Pro", "default", "test", off, 100)
            except Exception:
                continue
            for r in rows:
                lista = pool.setdefault(r["category"], [])
                if len(lista) < 40 and all(x["question_id"] != r["question_id"] for x in lista):
                    lista.append(r)
            time.sleep(0.5)
    ids_antigos = {r["question_id"] for r in antigos}
    grupos = []
    for c in sorted(pool):
        rows = sorted(pool[c], key=lambda r: r["question_id"])
        rows = [r for r in rows if r["question_id"] in ids_antigos] + [r for r in rows if r["question_id"] not in ids_antigos]
        grupos.append([{"id": str(r["question_id"]), "categoria": c, "pergunta": r["question"], "opcoes": r["options"],
                        "resposta": r["answer"].strip().upper()} for r in rows[:por_cat]])
    return _intercalar(grupos)


def _capitu(maximo: int) -> List[dict]:
    def parse(v):
        return ast.literal_eval(v) if isinstance(v, str) else v
    todos = _jsonl(DADOS / "capitu" / "input_questions.jsonl")
    antigos = {str(x["key"]) for x in (ler_json(DADOS / "capitu_sample.json", []) or [])}
    grupos = []
    for dif in ("easy", "medium", "hard"):
        rows = [r for r in todos if r.get("difficulty") == dif]
        rows.sort(key=lambda r: (str(r["key"]) not in antigos, int(r["key"])))
        grupos.append([{"id": str(r["key"]), "dificuldade": dif, "prompt": r["prompt"],
                        "instrucoes": parse(r["instruction_id_list"]), "kwargs": parse(r["kwargs"])} for r in rows[: maximo // 3]])
    return _intercalar(grupos)


def _ifeval(maximo: int) -> List[dict]:
    por_regra: Dict[str, List[dict]] = {r: [] for r in IFEVAL_REGRAS}
    for x in _jsonl(DADOS / "ifeval_input_data.jsonl"):
        ids, kw = x.get("instruction_id_list", []), x.get("kwargs", {})
        if len(ids) != 1 or ids[0] not in por_regra:
            continue
        kw = kw[0] if isinstance(kw, list) and kw else (kw if isinstance(kw, dict) else {})
        if ids[0] == "keywords:frequency" and int(kw.get("frequency", 0) or 0) > 5:
            continue
        if ids[0] == "detectable_format:number_bullet_lists" and int(kw.get("num_bullets", 0) or 0) > 5:
            continue
        por_regra[ids[0]].append({"id": str(x["key"]), "regra": ids[0], "prompt": x["prompt"], "kwargs": kw})
    return _intercalar([v[: maximo // len(IFEVAL_REGRAS) + 1] for v in por_regra.values()])


def _bfcl(maximo: int) -> List[dict]:
    out = []
    for nome, arq, resp in (("simple", "bfcl_v4_live_simple.jsonl", "bfcl_v4_live_simple_answers.jsonl"),
                            ("multiple", "bfcl_v4_live_multiple.jsonl", "bfcl_v4_live_multiple_answers.jsonl")):
        itens = {x["id"]: x for x in _jsonl(DADOS / arq)}
        gt = {x["id"]: x["ground_truth"] for x in _jsonl(DADOS / resp)}
        ids = sorted(itens)
        out.append([{"id": i, "tipo": nome, "pergunta": itens[i]["question"], "funcoes": itens[i]["function"], "gt": gt[i]}
                    for i in _espacado(ids, maximo // 2) if i in gt])
    return _intercalar(out)


def _humaneval(maximo: int) -> List[dict]:
    try:
        rows = _linhas_ds("openai/openai_humaneval", "openai_humaneval", "test", 0, 100) + \
               _linhas_ds("openai/openai_humaneval", "openai_humaneval", "test", 100, 100)
    except Exception:
        rows = ler_json(DADOS / "humaneval_sample.json", []) or []
    rows.sort(key=lambda r: int(r["task_id"].split("/")[1]))
    sel = _espacado(rows, maximo)
    return [{"id": r["task_id"], "prompt": r["prompt"], "teste": r["test"], "entrada": r["entry_point"]} for r in sel]


def _gsm8k(maximo: int) -> List[dict]:
    rows: List[dict] = []
    try:
        for off in range(0, 1319, 100):
            rows += _linhas_ds("openai/gsm8k", "main", "test", off, min(100, 1319 - off))
    except Exception:
        rows = [{"question": r["question"], "answer": r["answer"]} for r in (ler_json(DADOS / "gsm8k_sample.json", []) or [])]
    sel = _espacado(rows, maximo)
    return [{"id": f"gsm8k-{i}", "pergunta": r["question"], "resposta": r["answer"].split("####")[-1].strip().replace(",", "")}
            for i, r in enumerate(sel)]


MATH_TIPOS = ["algebra", "counting_and_probability", "geometry", "intermediate_algebra", "number_theory", "prealgebra", "precalculus"]


def _boxed(sol: str) -> str:
    """Conteúdo do último \\boxed{...} (com chaves aninhadas)."""
    i = sol.rfind("\\boxed{")
    if i < 0:
        return ""
    j = k = i + 7
    prof = 1
    while k < len(sol) and prof:
        prof += {"{": 1, "}": -1}.get(sol[k], 0)
        k += 1
    return sol[j:k - 1].strip()


def _math(maximo: int) -> List[dict]:
    """MATH (Hendrycks) níveis 3–4, só respostas inteiras (corrigível sem ambiguidade), rodízio entre as 7 áreas e os dois níveis.
    Substitui parte do GSM8K, que satura: modelos de 4B já acertam quase tudo."""
    import re
    grupos = []
    por_tipo = -(-maximo // len(MATH_TIPOS))
    for t in MATH_TIPOS:
        rows: List[dict] = []
        for off in (0, 100, 200):
            rows += [dict(r, _idx=off + i) for i, r in enumerate(_linhas_ds("EleutherAI/hendrycks_math", t, "test", off, 100))]
        n3, n4 = [], []
        for r in rows:
            resp = _boxed(r["solution"]).replace("{,}", "").replace(",", "")
            if r["level"] in ("Level 3", "Level 4") and re.fullmatch(r"-?\d+", resp):
                (n3 if r["level"] == "Level 3" else n4).append({"id": f"math:{t}:{r['_idx']}", "tipo": t, "nivel": int(r["level"][-1]),
                                                                "pergunta": r["problem"], "resposta": resp})
        grupos.append(_intercalar([n3, n4])[:por_tipo])
    return _intercalar(grupos)[:maximo]


LCB_URL = "https://huggingface.co/datasets/livecodebench/code_generation_lite/resolve/main/test6.jsonl"


def _lcb(maximo: int) -> List[dict]:
    """LiveCodeBench v6 (AtCoder, jan–abr/2025): problemas fáceis e médios de entrada/saída padrão, com os testes públicos e
    até 8 privados. Recentes de propósito (menos chance de estarem no treino) e mais difíceis que o HumanEval.
    Os testes privados vêm em pickle: lidos com um Unpickler que recusa QUALQUER classe/função (só str/list/dict)."""
    import base64
    import io
    import pickle
    import urllib.request
    import zlib

    class _SemGlobais(pickle.Unpickler):
        def find_class(self, mod, nome):
            raise pickle.UnpicklingError(f"proibido: {mod}.{nome}")

    def privados(txt: str) -> list:
        try:
            v = _SemGlobais(io.BytesIO(zlib.decompress(base64.b64decode(txt)))).load()
            return json.loads(v) if isinstance(v, str) else list(v)
        except Exception:
            return []

    por_dif: Dict[str, List[dict]] = {"easy": [], "medium": []}
    with urllib.request.urlopen(LCB_URL, timeout=120) as resp:
        for linha in resp:
            try:
                r = json.loads(linha)
            except ValueError:
                continue
            pub = json.loads(r.get("public_test_cases") or "[]")
            texto = r.get("question_content") or ""
            if r.get("difficulty") not in por_dif or not pub or any(t.get("testtype") != "stdin" for t in pub):
                continue
            if "absolute or relative error" in texto.lower():
                continue   # saída com tolerância numérica: a comparação exata seria injusta
            priv = [t for t in privados(r.get("private_test_cases") or "")
                    if t.get("testtype") == "stdin" and len(t["input"]) + len(t["output"]) < 4000][:8]
            testes = [{"entrada": t["input"], "saida": t["output"]} for t in pub + priv]
            if len(testes) < 5:
                continue
            por_dif[r["difficulty"]].append({"id": r["question_id"], "titulo": r["question_title"], "dificuldade": r["difficulty"],
                                             "enunciado": texto, "testes": testes})
    for v in por_dif.values():
        v.sort(key=lambda x: x["id"])
    return _intercalar([por_dif["easy"], por_dif["medium"]])[:maximo]


def _visao(maximo: int) -> List[dict]:
    return visao_gerador.construir_itens(maximo)


def _agente(maximo: int) -> List[dict]:
    from . import agente
    return agente.tarefas(maximo)


def _pratico_pt(maximo: int) -> List[dict]:
    from . import itens_pt
    return itens_pt.itens(maximo)


def _contexto_longo(maximo: int) -> dict:
    """Os documentos vão à parte (em "docs"); cada item leva o sha do seu documento, então o hash dos itens cobre o texto."""
    from . import longo_gerador
    docs, itens = longo_gerador.construir(maximo)
    return {"docs": docs, "itens": itens}


CONSTRUTORES = {"mmlu_pt": _mmlu_pt, "mmlu_pro": _mmlu_pro, "capitu": _capitu, "ifeval": _ifeval,
                "bfcl": _bfcl, "humaneval": _humaneval, "gsm8k": _gsm8k, "visao": _visao, "math": _math, "lcb": _lcb,
                "agente": _agente, "pratico_pt": _pratico_pt, "contexto_longo": _contexto_longo,
                "visao_leve": visao_gerador.construir_itens_leve}
_ARQUIVO = {"bfcl_prompt": "bfcl", "bfcl_native": "bfcl"}


class AmostraIndisponivel(Exception):
    """O arquivo congelado da suíte falta, é de outra versão ou não confere com o próprio sha256."""


_CACHE: Dict[str, dict] = {}


def _hash_itens(itens: List[dict]) -> str:
    return sha256_texto(json.dumps(itens, sort_keys=True, ensure_ascii=False))


def reconstruir(suite: str) -> dict:
    """DESENVOLVIMENTO: refaz a amostra a partir dos conjuntos públicos (rede) e grava o arquivo congelado."""
    base = _ARQUIVO.get(suite, suite)
    maximo = max(n[suite] for n in NIVEIS.values())
    res = CONSTRUTORES[base](maximo)
    extras = {k: v for k, v in res.items() if k != "itens"} if isinstance(res, dict) else {}
    itens = res["itens"] if isinstance(res, dict) else res
    dado = {"suite": base, "versao": VERSAO_AMOSTRAS, "gerado_em": agora_iso(), "n": len(itens), "sha256": _hash_itens(itens),
            **extras, "itens": itens}
    gravar_json(config.AMOSTRAS / f"{base}.json", dado, indent=0)
    _CACHE.pop(base, None)
    return dado


def carregar(suite: str) -> dict:
    """Amostra congelada da suíte, conferida pelo sha256. Nunca vai à rede."""
    base = _ARQUIVO.get(suite, suite)
    if base not in _CACHE:
        arq = config.AMOSTRAS / f"{base}.json"
        dado = ler_json(arq)
        if not dado or not dado.get("itens"):
            raise AmostraIndisponivel(f"amostra congelada de {base} não encontrada ({arq.name})")
        if dado.get("versao") != VERSAO_AMOSTRAS:
            raise AmostraIndisponivel(f"amostra de {base} é da versão {dado.get('versao')}, esperada {VERSAO_AMOSTRAS}")
        if _hash_itens(dado["itens"]) != dado.get("sha256"):
            raise AmostraIndisponivel(f"amostra de {base} não confere com o próprio sha256 (arquivo alterado ou corrompido)")
        docs = dado.get("docs") or {}
        for it in dado["itens"]:   # documentos longos ficam fora dos itens: cada item traz o sha do seu
            if "doc_sha" in it and sha256_texto(docs.get(it["doc"], ""))[:16] != it["doc_sha"]:
                raise AmostraIndisponivel(f"documento {it['doc']} de {base} não confere com o sha256 do item {it['id']}")
        _CACHE[base] = _ids_unicos(dado)
    return _CACHE[base]


def _ids_unicos(dado: dict) -> dict:
    """O MMLU-PT repete `exame:número` entre edições da prova (10 colisões em 96 itens): o 2º, 3º… ganha sufixo `#n`.
    Feito na leitura, na ordem congelada — determinístico, sem mexer no arquivo nem no hash da amostra."""
    vistos: Dict[str, int] = {}
    for it in dado["itens"]:
        vistos[it["id"]] = vistos.get(it["id"], 0) + 1
        if vistos[it["id"]] > 1:
            it["id"] = f"{it['id']}#{vistos[it['id']]}"
    return dado


FOTOS = DADOS / "fotos-visao"   # fotos reais (opcionais) + gabarito.json (ver visao_gerador.itens_fotos)


def hash_da_suite(suite: str, nivel: str) -> str:
    """Identidade dos itens de uma suíte num nível (16 hex). Vai em cada resultado: só se comparam/reaproveitam
    respostas dadas aos MESMOS itens. Suítes congeladas: o sha256 do arquivo (os níveis são prefixos dele)."""
    if suite in ("visao_leve", "visao_fotos"):
        itens = itens_do_nivel(suite, nivel)
        chave = [{k: v for k, v in it.items() if k not in ("imagem", "detector")} for it in itens]
        return ("fotos:" if suite == "visao_fotos" else "") + _hash_itens(chave)[:16]
    return carregar(suite)["sha256"][:16]


def itens_do_nivel(suite: str, nivel: str) -> List[dict]:
    n = NIVEIS[nivel][suite]
    if suite == "visao_fotos":
        return visao_gerador.itens_fotos(FOTOS, n)
    if suite == "visao_leve":   # gerado na hora (determinístico): sem arquivo congelado, assim mudar uma pergunta não fica preso num cache velho
        return visao_gerador.construir_itens_leve(n)
    return carregar(suite)["itens"][:n]


def resumo() -> Dict[str, dict]:
    out = {}
    for s in NIVEIS["padrao"]:
        if s == "visao_fotos":
            out[s] = {"n_total": len(visao_gerador.itens_fotos(FOTOS)), "sha": "suas fotos"}
            continue
        if s == "visao_leve":
            out[s] = {"n_total": len(visao_gerador.construir_itens_leve(30)), "sha": "gerado"}
            continue
        try:
            d = carregar(s)
            out[s] = {"n_total": d["n"], "sha": d["sha256"][:12]}
        except Exception as e:
            out[s] = {"erro": str(e)[:120]}
    return out
