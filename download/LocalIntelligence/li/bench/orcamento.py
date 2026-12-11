"""Orçamento de tempo POR SUÍTE.

Um orçamento só para a rodada inteira deixava uma suíte lenta (raciocínio longo, código que não termina) comer o tempo
das outras. Aqui cada suíte recebe o seu, calculado na hora pela velocidade medida DESTE modelo nesta máquina:

    orçamento = itens × (tokens esperados por item × FOLGA ÷ tok/s + PISO_S)

Como o orçamento acompanha a velocidade, um modelo lento não é punido por ser lento: o corte pega o caso patológico
(resposta que não acaba, raciocínio que se perde). Quando a suíte estoura, os itens que faltam são gravados como
"sem_tempo": não entram na nota (a margem de erro da suíte cresce e aparece) e voltam na próxima rodada.

Referência (estimada): um modelo de ~4B numa GPU de 16 GB (~90 tok/s) faz o texto do nível Padrão em ~9–10 min; o teto
somado dos orçamentos fica perto de 20 min, e só é atingido se várias suítes saírem do esperado ao mesmo tempo.
"""
from __future__ import annotations

from typing import Any, Optional

# tokens equivalentes por item (resposta + leitura do prompt) no modo sem raciocínio. ESTIMATIVA: a única medição é a da
# máquina principal (~3 s por item a ~35 tok/s, ~65 tokens/item na média). Cada resultado grava os tokens gerados ("gt"):
# depois de uma rodada real numa GPU de 16 GB, recalibrar com a mediana por suíte.
TOKENS_ITEM = {
    "mmlu_pt": 40, "mmlu_pro": 40, "capitu": 250, "ifeval": 200, "bfcl_prompt": 60, "bfcl_native": 60,
    "humaneval": 200, "gsm8k": 200, "math": 700, "lcb": 650,   # math/lcb: teto de 3072 tokens (dez/2026); o qwen 4B gastava ~900 tokens por conta
    # agente: vários turnos; contexto longo: ler 8–24k tokens custa ~1/30 do gerar, por token, mais a resposta curta
    "agente": 600, "pratico_pt": 250, "contexto_longo": 450, "visao": 120, "visao_leve": 100, "visao_fotos": 100,
}
TOKENS_PADRAO = 150
FOLGA = 2.5          # quanto além do esperado a suíte pode ir antes de cortar
PISO_S = 0.5         # latência fixa por item (ler o prompt, rede local)
MIN_SUITE_S = 20.0   # suíte pequena (nível mínimo) não fica com orçamento ridículo
TETO_ITEM_S = 900.0  # nenhum item espera mais que isso (o mesmo timeout de antes)
# raciocínio multiplica a resposta: ligado (modo think) ou o modelo que não desliga (gpt-oss com esforço low)
MULT_RACIOCINIO = {"ligado": 6, "nao_desliga": 4, "desligado": 1}


def _tokens(suite: str, raciocinio: str) -> float:
    return TOKENS_ITEM.get(suite, TOKENS_PADRAO) * MULT_RACIOCINIO.get(raciocinio, 1)


def seg_item(suite: str, tps: Optional[float], raciocinio: str = "desligado") -> Optional[float]:
    """Tempo esperado (sem folga) de um item desta suíte. None sem velocidade medida."""
    if not tps or tps <= 0:
        return None
    return _tokens(suite, raciocinio) / tps + PISO_S


def da_suite(suite: str, n_itens: int, tps: Optional[float], raciocinio: str = "desligado") -> Optional[float]:
    """Segundos que a suíte inteira pode gastar. None = sem orçamento (velocidade desconhecida: não corta nada)."""
    esp = seg_item(suite, tps, raciocinio)
    if esp is None or n_itens <= 0:
        return None
    return max(MIN_SUITE_S, n_itens * (esp - PISO_S) * FOLGA + n_itens * PISO_S)


def timeout_item(suite: str, tps: Optional[float], raciocinio: str, restante: Optional[float]) -> float:
    """Timeout da chamada: o que resta do orçamento, mas nunca menos que o dobro do esperado com folga (o último item da
    suíte também merece uma chance justa) nem mais que o teto de sempre."""
    esp = seg_item(suite, tps, raciocinio)
    if esp is None:
        return TETO_ITEM_S
    piso = max(30.0, 2 * FOLGA * esp)
    return min(TETO_ITEM_S, max(piso, restante or 0.0))


class Relogio:
    """Gasto por (modelo, suíte) durante a rodada."""

    def __init__(self) -> None:
        self.gasto: dict = {}
        self.orc: dict = {}
        self.avisado: set = set()

    def definir(self, chave: Any, orcamento: Optional[float]) -> None:
        self.orc.setdefault(chave, orcamento)

    def somar(self, chave: Any, seg: float) -> None:
        self.gasto[chave] = self.gasto.get(chave, 0.0) + max(0.0, seg)

    def restante(self, chave: Any) -> Optional[float]:
        orc = self.orc.get(chave)
        return None if orc is None else orc - self.gasto.get(chave, 0.0)

    def estourou(self, chave: Any) -> bool:
        r = self.restante(chave)
        return r is not None and r <= 0
