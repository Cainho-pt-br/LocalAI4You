"""Suíte `pratico_pt`: tarefas do dia a dia no Brasil, com verificação automática (ver verificar.py).

O que mede e as outras não: formato brasileiro (R$ 1.234,56, dd/mm/aaaa, CEP, CNPJ), valor por extenso, redação formal
com restrições, extração para JSON de documentos brasileiros e linguagem simples. Itens autorais (não estão em nenhum
conjunto público, então não há como terem sido decorados). A ordem intercala os tipos: qualquer prefixo é balanceado.
"""
from __future__ import annotations

from typing import List

ITENS: List[dict] = [
    {"id": "pt-nota-json", "tipo": "extracao",
     "prompt": ("Extraia os dados da nota fiscal abaixo e responda SOMENTE com um JSON com as chaves cnpj_emitente "
                "(no formato 00.000.000/0000-00), data_emissao (formato AAAA-MM-DD) e valor_total (número, com ponto decimal).\n\n"
                "DANFE — Documento Auxiliar da Nota Fiscal Eletrônica\nEMITENTE: Papelaria Boa Letra Ltda\n"
                "CNPJ: 12.345.678/0001-90   IE: 123.456.789.110\nDESTINATÁRIO: Escola Municipal Rui Barbosa — CNPJ 98.765.432/0001-10\n"
                "DATA DA EMISSÃO: 05/03/2026   DATA DA SAÍDA: 06/03/2026\nVALOR DOS PRODUTOS: R$ 1.180,00   FRETE: R$ 54,56\n"
                "VALOR TOTAL DA NOTA: R$ 1.234,56"),
     "verificacoes": [{"regra": "json", "campos": {"cnpj_emitente": "12.345.678/0001-90", "data_emissao": "2026-03-05", "valor_total": 1234.56}}]},
    {"id": "pt-extenso", "tipo": "formato",
     "prompt": "Escreva por extenso, como no preenchimento de um cheque, o valor R$ 1.250,50. Responda só com o valor por extenso.",
     "verificacoes": [{"regra": "igual", "valor": ["mil duzentos e cinquenta reais e cinquenta centavos",
                                                    "um mil duzentos e cinquenta reais e cinquenta centavos"]}]},
    {"id": "pt-email-sindico", "tipo": "redacao",
     "prompt": ("Escreva um e-mail curto e formal para o síndico pedindo a troca da lâmpada queimada da garagem. "
                "Comece com \"Prezado senhor,\", use no máximo 80 palavras e termine com \"Atenciosamente,\" e, na linha de baixo, o nome Carla. "
                "Não escreva assunto."),
     "verificacoes": [{"regra": "comeca_com", "valor": "Prezado senhor"}, {"regra": "max_palavras", "n": 80},
                      {"regra": "regex", "padrao": r"Atenciosamente,?\s*\n+\s*\**Carla\**\s*\Z"}, {"regra": "contem", "valor": "garagem"}]},
    {"id": "pt-classificar", "tipo": "extracao",
     "prompt": ("Classifique cada mensagem de cliente em uma destas categorias: reclamacao, elogio, duvida, cancelamento. "
                "Responda SOMENTE com um JSON no formato {\"1\": \"categoria\", \"2\": \"categoria\", ...}.\n\n"
                "1. Pedi a pizza às 20h e chegou fria às 21h40. Que descaso!\n"
                "2. Vocês entregam no sábado à tarde no bairro Jardim América?\n"
                "3. Quero encerrar minha assinatura a partir do mês que vem, por favor.\n"
                "4. O entregador foi super educado e a comida veio quentinha, parabéns!"),
     "verificacoes": [{"regra": "json", "exato": True, "campos": {"1": "reclamacao", "2": "duvida", "3": "cancelamento", "4": "elogio"}}]},
    {"id": "pt-soma-reais", "tipo": "formato",
     "prompt": ("Some R$ 1.234,56 + R$ 789,10 + R$ 15,00 e responda só o total no formato brasileiro, como em R$ 1.000,00."),
     "verificacoes": [{"regra": "regex", "padrao": r"R\$\s?2\.038,66"}, {"regra": "nao_contem", "valor": "2,038.66"}]},
    {"id": "pt-datas", "tipo": "formato",
     "prompt": ("Converta cada data para o formato dd/mm/aaaa e responda uma por linha, na mesma ordem, sem mais nada:\n"
                "2026-03-07\n5 de dezembro de 2025\n12/31/2024 (está no formato americano, mês/dia/ano)"),
     "verificacoes": [{"regra": "regex", "padrao": r"07/03/2026[\s\S]*05/12/2025[\s\S]*31/12/2024"}]},
    {"id": "pt-resumo-topicos", "tipo": "redacao",
     "prompt": ("Resuma o texto em exatamente 3 tópicos (linhas começando com \"- \"), cada um com no máximo 12 palavras, "
                "sem usar a palavra \"energia\".\n\nTEXTO: As bandeiras tarifárias indicam se a conta de luz vai ficar mais cara no mês. "
                "Na bandeira verde não há acréscimo. Na amarela, o consumidor paga um valor extra a cada 100 kWh consumidos, "
                "porque as condições de geração estão menos favoráveis. Nas bandeiras vermelhas, patamar 1 e patamar 2, o acréscimo "
                "é maior, e costuma acontecer em períodos de seca, quando as usinas termelétricas, mais caras, são acionadas."),
     "verificacoes": [{"regra": "n_topicos", "n": 3}, {"regra": "nao_contem", "valor": "energia"}, {"regra": "max_palavras", "n": 45}]},
    {"id": "pt-cep-json", "tipo": "extracao",
     "prompt": ("Do texto abaixo, extraia o CEP, a cidade e a UF. Responda SOMENTE com um JSON com as chaves cep (formato 00000-000), "
                "cidade e uf.\n\nFavor entregar na Rua das Laranjeiras, 120, apto 31, bairro Laranjeiras, Rio de Janeiro - RJ, "
                "CEP 22240003, aos cuidados do porteiro Sr. Antônio."),
     "verificacoes": [{"regra": "json", "campos": {"cep": "22240-003", "cidade": "Rio de Janeiro", "uf": "RJ"}}]},
    {"id": "pt-linguagem-simples", "tipo": "redacao",
     "prompt": ("Reescreva em linguagem simples, para um inquilino leigo, em no máximo 2 frases: \"Fica o locatário obrigado ao "
                "adimplemento dos encargos locatícios até o quinto dia útil do mês subsequente ao vencido, sob pena de incidência "
                "de multa moratória de 10%.\""),
     "verificacoes": [{"regra": "nao_contem", "valor": ["adimplemento", "locatício", "locaticios", "subsequente", "moratória"]},
                      {"regra": "regex", "padrao": r"(quinto|5º|5°|5o)\s+dia\s+útil"}, {"regra": "contem", "valor": "10%"},
                      {"regra": "max_frases", "n": 2}]},
    {"id": "pt-boleto-juros", "tipo": "formato",
     "prompt": ("Um boleto de R$ 200,00 venceu no dia 10 e foi pago no dia 15 do mesmo mês. Há multa de 2% e juros de mora de 1% ao mês, "
                "proporcionais aos dias de atraso (mês de 30 dias), sobre o valor original. Qual o valor total pago? "
                "Responda só o valor no formato R$ 0,00."),
     "verificacoes": [{"regra": "regex", "padrao": r"R\$\s?204,33"}]},
]


def itens(maximo: int) -> List[dict]:
    return [dict(it) for it in ITENS[:maximo]]
