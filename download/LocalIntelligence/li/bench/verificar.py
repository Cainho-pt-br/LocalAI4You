"""Verificações declarativas de texto (e de arquivos, na suíte de agente).

Cada item traz uma lista de regras; o item só conta acerto se TODAS passarem. Assim o gabarito fica no arquivo congelado
(e entra no hash), não espalhado em código. Regras:

  contem / nao_contem      valor (ou lista de valores; contem = qualquer um), sem diferenciar maiúsculas nem acentos
  regex                    padrao (re.search, ignorando maiúsculas, multilinha)
  igual                    valor (ou lista): igual depois de normalizar (maiúsculas, espaços, pontuação)
  max_palavras / min_palavras / max_frases   n
  n_topicos                n linhas de lista (-, *, •, 1. 1))
  comeca_com               valor (primeira linha não vazia, normalizada)
  json                     campos {chave: valor} conferidos no 1º objeto JSON do texto (números com tolerância,
                           textos normalizados); "exato": true exige o objeto inteiro igual
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, List, Optional, Tuple

from . import pontuacao as P


def normalizar(t: Any) -> str:
    t = str(t).casefold().replace(" ", " ")
    t = re.sub(r"[^\w\s%$/@.,:-]", " ", t)        # tira aspas, travessões, asteriscos do markdown…
    t = re.sub(r"[.,;:!?]+(\s|$)", r"\1", t)       # pontuação final de palavra (vírgula decimal no meio do número fica)
    return re.sub(r"\s+", " ", t).strip()


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _lista(v: Any) -> List[Any]:
    return v if isinstance(v, list) else [v]


def extrair_json(texto: str) -> Optional[Any]:
    t = P.limpar(texto)
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1)
    for abre, fecha in (("{", "}"), ("[", "]")):
        i, j = t.find(abre), t.rfind(fecha)
        if i >= 0 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except ValueError:
                continue
    return None


def _valor_igual(obtido: Any, esperado: Any) -> bool:
    if isinstance(esperado, bool) or isinstance(obtido, bool):
        return obtido == esperado
    if isinstance(esperado, (int, float)):
        try:
            v = obtido
            if isinstance(v, str):
                v = v.replace("R$", "").strip()
                v = v.replace(".", "").replace(",", ".") if "," in v else v
            return abs(float(v) - float(esperado)) <= 1e-6 * max(1.0, abs(float(esperado))) + 1e-9
        except (TypeError, ValueError):
            return False
    if isinstance(esperado, dict):
        return isinstance(obtido, dict) and set(obtido) == set(esperado) and all(_valor_igual(obtido[k], v) for k, v in esperado.items())
    if isinstance(esperado, list):
        return isinstance(obtido, list) and len(obtido) == len(esperado) and all(_valor_igual(a, b) for a, b in zip(obtido, esperado))
    return _sem_acento(normalizar(obtido)) == _sem_acento(normalizar(esperado))


def _topicos(t: str) -> int:
    return sum(1 for l in t.splitlines() if re.match(r"\s*(?:[-*•]|\d+[.)])\s+\S", l))


def checar(regra: dict, texto: str) -> Tuple[bool, str]:
    """Uma regra contra um texto. Devolve (passou, motivo curto)."""
    t = P.limpar(texto or "")
    nome = regra["regra"]
    if nome == "contem":
        ok = any(_sem_acento(normalizar(v)) in _sem_acento(normalizar(t)) for v in _lista(regra["valor"]))
    elif nome == "nao_contem":
        ok = not any(re.search(rf"(?<!\w){re.escape(_sem_acento(normalizar(v)))}", _sem_acento(normalizar(t))) for v in _lista(regra["valor"]))
    elif nome == "regex":
        ok = re.search(regra["padrao"], t, re.I | re.M) is not None
    elif nome == "igual":
        ok = any(_sem_acento(normalizar(t)) == _sem_acento(normalizar(v)) for v in _lista(regra["valor"]))
    elif nome == "max_palavras":
        ok = len(t.split()) <= regra["n"]
    elif nome == "min_palavras":
        ok = len(t.split()) >= regra["n"]
    elif nome == "max_frases":
        ok = len([f for f in re.split(r"(?<=[.!?])\s+", t.strip()) if f.strip()]) <= regra["n"]
    elif nome == "n_topicos":
        ok = _topicos(t) == regra["n"]
    elif nome == "comeca_com":
        primeira = next((l for l in t.splitlines() if l.strip()), "")
        ok = normalizar(primeira).startswith(normalizar(regra["valor"]))
    elif nome == "json":
        obj = extrair_json(t)
        if obj is None:
            return False, "json: não achou JSON"
        if regra.get("exato"):
            ok = _valor_igual(obj, regra["campos"])
        else:
            ok = isinstance(obj, dict) and all(k in obj and _valor_igual(obj[k], v) for k, v in regra["campos"].items())
    else:
        raise ValueError(f"regra desconhecida: {nome}")
    return ok, ("ok" if ok else nome)


def checar_todas(regras: List[dict], texto: str) -> Tuple[bool, List[str]]:
    falhas = [m for ok, m in (checar(r, texto) for r in regras) if not ok]
    return not falhas, falhas
