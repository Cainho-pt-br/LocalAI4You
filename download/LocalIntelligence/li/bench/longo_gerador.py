"""Suíte `contexto_longo`: documentos longos gerados de forma determinística (semente fixa) e congelados.

Um registro de lançamentos de uma cooperativa fictícia, com quadro de pessoal no início, centenas de lançamentos e atas
curtas no meio. Os fatos das perguntas são PLANTADOS em posições conhecidas, então a resposta é única por construção:

  1. agulha no meio do documento: valor de um lançamento pelo número;
  2. agulha no fim: responsável por um lançamento com fornecedor que só aparece uma vez;
  3. contagem: quantos lançamentos de um fornecedor foram cancelados (2 a 4, espalhados);
  4. dois saltos: setor da pessoa que aprovou uma compra única (lançamento no fim, setor no quadro do início).

Tamanhos: ~8k, ~16k e ~24k tokens (estimativa de ~3,3 caracteres por token em português com números; o contexto pedido
ao Ollama tem folga e o resultado é descartado se o prompt chegar no limite).
"""
from __future__ import annotations

import random
from typing import Dict, List, Tuple

from ..util import sha256_texto

TAMANHOS = {"8k": 8000, "16k": 16000, "24k": 24000}
CHARS_POR_TOKEN = 3.3
SEMENTE = 20261208

NOMES = ["Marta Silveira", "Joaquim Prates", "Luíza Andrade", "Renato Falcão", "Beatriz Moura", "Otávio Lins", "Carla Teixeira",
         "Fernando Queiroz", "Helena Vasques", "Rodrigo Pimentel", "Sueli Barros", "Tiago Medeiros", "Patrícia Rocha", "Valter Siqueira",
         "Aline Cordeiro", "Gustavo Brandão", "Irene Fontes", "Mauro Leal", "Nádia Correia", "Paulo Hasegawa"]
SETORES = ["Almoxarifado", "Financeiro", "Manutenção", "Compras", "Recursos Humanos", "Logística", "Laboratório", "Comercial"]
FORNECEDORES = ["Agroquímica Serrana", "Ferragens Rio Claro", "Transportadora Bom Caminho", "Papelaria Central", "Sementes Vale Fértil",
                "Elétrica Dois Irmãos", "Posto Estrela", "Mecânica Alvorada", "Distribuidora Norte Sul", "Gráfica Expressa"]
DESCRICOES = ["adubo NPK", "sacos de ráfia", "óleo diesel", "peças de reposição", "material de escritório", "frete de grãos",
              "cabos e disjuntores", "sementes de milho", "manutenção de trator", "impressão de folhetos", "lonas", "luvas de proteção"]
SITUACOES = ["pago", "pago", "pago", "aguardando aprovação", "pago", "em análise"]
FRASES_ATA = [
    "A diretoria lembrou que as notas devem ser lançadas em até cinco dias úteis.",
    "Foi discutida a possibilidade de renegociar os contratos de frete para a próxima safra.",
    "O conselho fiscal pediu relatórios mensais mais detalhados sobre o estoque.",
    "Ficou decidido que compras acima de vinte mil reais exigem três orçamentos.",
    "A equipe de manutenção relatou atraso na entrega de peças importadas.",
    "Os cooperados aprovaram o calendário de assembleias do semestre.",
    "O setor comercial apresentou a previsão de vendas para os próximos meses.",
    "Foi registrada a necessidade de treinamento sobre segurança no armazém.",
]


def _moeda(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def _data(r: random.Random) -> str:
    return f"{r.randint(1, 28):02d}/{r.randint(1, 12):02d}/2025"


def gerar(chave: str) -> Tuple[str, List[dict]]:
    """Documento e as 4 perguntas (com verificações) para o tamanho `chave`."""
    r = random.Random(f"{SEMENTE}-{chave}")
    alvo = int(TAMANHOS[chave] * CHARS_POR_TOKEN)
    pessoas = r.sample(NOMES, 14)
    setor_de = {p: SETORES[i % len(SETORES)] for i, p in enumerate(pessoas)}
    quadro = "QUADRO DE PESSOAL\n" + "\n".join(f"- {p}: setor de {setor_de[p]}" for p in pessoas) + "\n"

    forn_unico = "Vidraçaria Horizonte"            # aparece uma única vez (pergunta 2)
    forn_conta = r.choice(FORNECEDORES)            # pergunta 3: tem lançamentos cancelados
    n_cancel = r.randint(2, 4)
    aprovador = r.choice(pessoas[:7])              # pergunta 4: setor dele está no quadro
    responsavel_unico = r.choice([p for p in pessoas if p != aprovador])

    # quantos lançamentos cabem no alvo (≈ 190 caracteres cada, mais atas)
    n_lanc = max(40, int((alvo - len(quadro)) / 215))
    pos_agulha = n_lanc // 2
    pos_unico = n_lanc - 6
    pos_compra = n_lanc - 3
    pos_cancel = sorted(r.sample([i for i in range(5, n_lanc - 8) if i not in (pos_agulha,)], n_cancel))
    numeros = r.sample(range(1000, 9999), n_lanc)
    valor_agulha = round(r.uniform(1200, 9800), 2)

    linhas = ["REGISTRO DE LANÇAMENTOS — COOPERATIVA AGRÍCOLA VALE VERDE — EXERCÍCIO 2025", "", quadro, "LANÇAMENTOS", ""]
    for i in range(n_lanc):
        num = numeros[i]
        forn = r.choice([f for f in FORNECEDORES if f != forn_conta]) if r.random() < 0.85 else forn_conta
        sit = r.choice(SITUACOES)
        resp = r.choice(pessoas)
        desc = r.choice(DESCRICOES)
        valor = round(r.uniform(150, 25000), 2)
        if i in pos_cancel:
            forn, sit = forn_conta, "cancelado"
        elif forn == forn_conta and sit == "cancelado":
            sit = "pago"
        if i == pos_agulha:
            valor = valor_agulha
        if i == pos_unico:
            forn, resp = forn_unico, responsavel_unico
        if i == pos_compra:
            desc, resp, forn = "compra de um gerador a diesel de 50 kVA", aprovador, r.choice(FORNECEDORES[:-1])
            sit = "pago" if forn != forn_conta else "pago"
        linhas.append(f"Lançamento nº {num} — {_data(r)} — Fornecedor: {forn} — Descrição: {desc} — Valor: {_moeda(valor)} — "
                      f"Responsável pela aprovação: {resp} — Situação: {sit}.")
        if i % 12 == 11:
            linhas += ["", f"Ata breve ({_data(r)}): " + " ".join(r.sample(FRASES_ATA, 3)), ""]
    doc = "\n".join(linhas) + "\n"
    # garantias da construção
    assert doc.count(forn_unico) == 1
    assert sum(1 for l in linhas if f"Fornecedor: {forn_conta}" in l and "Situação: cancelado" in l) == n_cancel
    assert sum(1 for l in linhas if "Situação: cancelado" in l) == n_cancel

    num_agulha = numeros[pos_agulha]
    perguntas = [
        {"pergunta": f"Qual é o valor do lançamento nº {num_agulha}?",
         "verificacoes": [{"regra": "regex", "padrao": _regex_valor(valor_agulha)}]},
        {"pergunta": f"Quem foi o responsável pela aprovação do lançamento do fornecedor {forn_unico}?",
         "verificacoes": [{"regra": "contem", "valor": responsavel_unico}]},
        {"pergunta": f"Quantos lançamentos do fornecedor {forn_conta} estão com a situação \"cancelado\"? Responda só o número.",
         "verificacoes": [{"regra": "regex", "padrao": rf"\A\D*\b({n_cancel}|{_extenso(n_cancel)})\b\D*\Z"}]},
        {"pergunta": "Em qual setor trabalha a pessoa que aprovou a compra do gerador a diesel?",
         "verificacoes": [{"regra": "contem", "valor": setor_de[aprovador]}]},
    ]
    return doc, perguntas


def _regex_valor(v: float) -> str:
    inteiro, cent = f"{v:.2f}".split(".")
    com_ponto = f"{int(inteiro):,}".replace(",", r"\.?")
    return rf"{com_ponto}[,.]{cent}\b"


def _extenso(n: int) -> str:
    return {2: "dois", 3: "três", 4: "quatro"}[n]


def construir(maximo: int) -> Tuple[Dict[str, str], List[dict]]:
    """Documentos (por tamanho) e itens na ordem dos níveis: 4 perguntas do 8k, 4 do 16k, 4 do 24k."""
    docs: Dict[str, str] = {}
    itens: List[dict] = []
    for chave in TAMANHOS:
        doc, perguntas = gerar(chave)
        docs[chave] = doc
        ctx = int(-(-((len(doc) / 2.6) + 1024) // 1024) * 1024)   # folga: arredonda para cima em blocos de 1k
        for i, p in enumerate(perguntas, 1):
            itens.append({"id": f"longo-{chave}-{i}", "doc": chave, "doc_sha": sha256_texto(doc)[:16], "ctx": ctx, **p})
    return docs, itens[:maximo]
