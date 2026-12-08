"""Local Intelligence — ajuda a decidir quais modelos locais baixar, manter ou trocar.

Só biblioteca padrão do Python: nada de pip.
"""
__version__ = "3.0.0"
# Muda quando amostras, prompts ou critérios de nota mudam. Resultados de réguas anteriores ficam no arquivo e aparecem
# como "versão anterior da régua" (resultados.resumo_anterior), nunca misturados com os atuais.
# v3: letra de múltipla escolha ignora artigo ("é a C" → C); tempo esgotado/erro do modelo contam 0; resposta cortada
#     no limite de tokens conta como erro.
PROTOCOLO = "v3"
