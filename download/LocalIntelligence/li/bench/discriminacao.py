"""Quais itens servem para separar modelos?

Para cada item medido em vários modelos (régua atual, modo sem raciocínio, resposta válida):
  • p = fração de modelos que acertam;
  • r = discriminação: correlação ponto-bisserial entre acertar o item e a nota do modelo no RESTO da suíte
    (sem o próprio item). r alto = quem é melhor na suíte acerta este item, quem é pior erra.

Classificação:
  saturado  p ≥ 0,90   quase todo modelo acerta: não separa ninguém, só gasta tempo
  impossível p ≤ 0,05  quase ninguém acerta: ou é difícil demais para modelos locais, ou o gabarito/corretor está errado
  invertido r < −0,10  os modelos piores acertam mais: suspeito (gabarito ambíguo, corretor frágil)
  fraco     |r| < 0,10 acerto parece sorte
  bom       o resto

`python cli.py discriminacao` imprime o relatório; `--json arq` grava os números por item.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Tuple

from .. import PROTOCOLO, resultados

LIM_SATURADO, LIM_IMPOSSIVEL, LIM_INVERTIDO, LIM_FRACO = 0.90, 0.05, -0.10, 0.10


def _matriz(rows: List[dict], modo: str = "base", todas_reguas: bool = False) -> Dict[str, Dict[Tuple[str, str], Dict[str, int]]]:
    """suite → (modelo, digest) → item → 0/1. A última resposta válida de cada item é a que vale."""
    m: Dict[str, Dict[Tuple[str, str], Dict[str, int]]] = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        if r.get("suite") == "_meta" or not r.get("valido") or r.get("modo", "base") != modo:
            continue
        if not todas_reguas and (r.get("protocolo") or "v1") != PROTOCOLO:
            continue
        m[r["suite"]][(r["modelo"], r.get("digest", ""))][str(r["item"])] = 1 if r.get("ok") else 0
    return m


def _pearson(x: List[float], y: List[float]) -> Optional[float]:
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if not sxx or not syy:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sxx * syy) ** 0.5


def classificar(p: float, r: Optional[float]) -> str:
    if p >= LIM_SATURADO:
        return "saturado"
    if p <= LIM_IMPOSSIVEL:
        return "impossivel"
    if r is None:
        return "fraco"
    if r < LIM_INVERTIDO:
        return "invertido"
    if abs(r) < LIM_FRACO:
        return "fraco"
    return "bom"


def analisar(rows: Optional[List[dict]] = None, min_modelos: int = 4, min_itens_modelo: int = 5, modo: str = "base",
             todas_reguas: bool = False) -> dict:
    """`todas_reguas`: usa também medições de réguas anteriores. Serve para saturação (os itens do GSM8K/HumanEval são os
    mesmos desde a v2; mudou a correção), mas a letra lida errada na v2 distorce as suítes de múltipla escolha."""
    rows = rows if rows is not None else resultados.carregar(None if todas_reguas else PROTOCOLO)
    saida: dict = {"protocolo": "todas" if todas_reguas else PROTOCOLO, "min_modelos": min_modelos, "suites": {}}
    for suite, por_modelo in sorted(_matriz(rows, modo, todas_reguas).items()):
        modelos = {k: v for k, v in por_modelo.items() if len(v) >= min_itens_modelo}
        contagem: Dict[str, List[Tuple[Tuple[str, str], int]]] = defaultdict(list)
        for k, itens in modelos.items():
            for it, v in itens.items():
                contagem[it].append((k, v))
        itens_out = []
        for it, pares in contagem.items():
            if len(pares) < min_modelos:
                continue
            x, y = [], []
            for k, v in pares:
                resto = [w for j, w in modelos[k].items() if j != it]
                if resto:
                    x.append(v)
                    y.append(sum(resto) / len(resto))
            p = sum(v for _, v in pares) / len(pares)
            r = _pearson(x, y)
            itens_out.append({"item": it, "n": len(pares), "p": round(p, 3), "r": None if r is None else round(r, 3),
                              "classe": classificar(p, r)})
        if not itens_out:
            continue
        itens_out.sort(key=lambda d: (d["classe"] != "saturado", -d["p"]))
        cls = defaultdict(int)
        for d in itens_out:
            cls[d["classe"]] += 1
        rs = [d["r"] for d in itens_out if d["r"] is not None]
        n = len(itens_out)
        saida["suites"][suite] = {
            "modelos": len(modelos), "itens": n, "classes": dict(cls),
            "pct_saturado": round(100 * cls["saturado"] / n, 1), "pct_util": round(100 * cls["bom"] / n, 1),
            "r_medio": round(sum(rs) / len(rs), 3) if rs else None, "itens_detalhe": itens_out,
        }
    return saida


def relatorio(a: dict) -> str:
    """Texto curto, números primeiro: o que trocar em cada suíte."""
    if not a["suites"]:
        onde = "em nenhuma régua" if a["protocolo"] == "todas" else f"na régua {a['protocolo']}"
        return (f"Nenhuma suíte com itens medidos em ≥ {a['min_modelos']} modelos {onde}. "
                "Meça mais modelos (nível Padrão) e rode de novo.")
    linhas = [f"Discriminação dos itens — régua {a['protocolo']}, itens medidos em ≥ {a['min_modelos']} modelos", ""]
    if a["protocolo"] == "todas":
        linhas += ["(inclui réguas anteriores: confiável para saturação; nas de múltipla escolha a régua v2 lia letras errado)", ""]
    linhas += [
              f"{'suíte':<13}{'modelos':>8}{'itens':>7}{'saturado':>10}{'impossível':>12}{'invertido':>11}{'bom':>6}{'r médio':>9}"]
    for s, d in a["suites"].items():
        c = d["classes"]
        linhas.append(f"{s:<13}{d['modelos']:>8}{d['itens']:>7}{c.get('saturado', 0):>10}{c.get('impossivel', 0):>12}"
                      f"{c.get('invertido', 0):>11}{c.get('bom', 0):>6}{(d['r_medio'] if d['r_medio'] is not None else float('nan')):>9.2f}")
    linhas += ["", "Recomendação:"]
    for s, d in a["suites"].items():
        c = d["classes"]
        if d["pct_saturado"] >= 50:
            linhas.append(f"  • {s}: {d['pct_saturado']:.0f}% saturado — trocar por itens mais difíceis ou reduzir a suíte.")
        elif c.get("saturado", 0):
            linhas.append(f"  • {s}: tirar {c['saturado']} item(ns) saturado(s) do início da amostra (os níveis usam prefixos).")
        if c.get("invertido", 0):
            linhas.append(f"  • {s}: conferir gabarito/corretor de {c['invertido']} item(ns) invertido(s): "
                          + ", ".join(x["item"] for x in d["itens_detalhe"] if x["classe"] == "invertido")[:200])
        if c.get("impossivel", 0) >= max(3, d["itens"] // 4):
            linhas.append(f"  • {s}: {c['impossivel']} itens que quase ninguém acerta — conferir o corretor antes de culpar os modelos.")
    return "\n".join(linhas)
