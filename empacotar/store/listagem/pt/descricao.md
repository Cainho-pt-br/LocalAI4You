# Listagem da Microsoft Store — Local AI 4 You (pt-BR)

Copie cada bloco para o campo de mesmo nome em Partner Center → seu app → Envio → Listagens da Store → Português (Brasil).

## Descrição (até 10.000 caracteres)

Descubra qual inteligência artificial roda de verdade no seu computador — e use a melhor.

O Local AI 4 You olha para a sua placa de vídeo, a memória e o processador e mostra, em segundos, quais modelos de IA local cabem na sua máquina: do mais inteligente ao mais leve, com o comando pronto para baixar no Ollama. Nada de baixar 20 GB para descobrir que trava.

RADAR
Mais de 300 modelos do Ollama e do Hugging Face, atualizados todo dia, ordenados para o seu hardware. Os 5 melhores ganham pódio. Filtre por uso: conversa em português, código, agentes, extrair dados, raciocínio, imagens e documentos longos.

CALCULADORA
Quanto de memória cada modelo usa, quanto contexto cabe na placa e quão rápido ele responde. Simule uma placa nova e veja se o upgrade vale a pena antes de gastar.

DUELOS E MEDIÇÕES
Ficou em dúvida entre dois modelos? O duelo mede os dois no seu computador, com as mesmas perguntas de testes públicos (MMLU-Pro, IFEval, HumanEval, GSM8K e outros), mostra a margem de erro e diz quando é empate.

DECIDIR
Veja o melhor modelo instalado para cada uso e quais dá para apagar sem perder nada.

PRIMEIROS PASSOS
Um guia de 3 passos: ligar o Ollama, instalar o primeiro modelo e fazer o primeiro duelo.

PRIVADO
Tudo roda no seu computador. Sem conta, sem cadastro. O app não envia nada sem você pedir.

Gratuito e de código aberto. Disponível em português, inglês e espanhol.

Requer o Ollama (gratuito, ollama.com) para baixar e rodar os modelos. Sem ele, o Radar e a Calculadora funcionam normalmente.

## Descrição curta (até 1.000 caracteres)

Descubra quais modelos de IA local rodam bem no seu PC, do mais inteligente ao mais leve, com o comando pronto para o Ollama. Meça e compare modelos no seu próprio hardware. Gratuito, privado e de código aberto.

## Novidades desta versão

Mais placas de vídeo de notebook (GeForce MX e GTX 1050 de 2 GB), com a velocidade estimada certa, e a lista de placas agora se atualiza sozinha pela internet; sem internet, o app usa a lista que já tem. Calculadora mais simples: o botão Calcular mostra o resultado de uma vez, e a jornada do iniciante ficou mais guiada. Os testes de desempenho agora têm 3 níveis, do rápido ao completo. No Radar, o comando do Ollama fica dentro de "Mais sobre este modelo", e a seção "Trocar a placa?" mostra links de loja atualizados. Telas novas totalmente traduzidas para inglês e espanhol. Efeito de fundo original restaurado. No Windows, o app abre numa janela própria, mais rápido e sem depender de internet. Suas notas continuam ao atualizar.

## Recursos do produto (até 20, 200 caracteres cada)

- Ranking de mais de 300 modelos de IA local para o seu hardware
- Pódio com os 5 melhores modelos para cada uso
- Comando do Ollama pronto, na versão certa para a sua memória
- Calculadora de memória, contexto e velocidade
- Simulação de upgrade de placa de vídeo
- Duelo entre dois modelos com testes públicos
- Notas medidas com margem de erro
- Guia de primeiros passos
- Funciona sem conta e sem cadastro
- Gratuito e de código aberto

## Palavras-chave (até 7)

IA local, Ollama, LLM, modelos de IA, benchmark, placa de vídeo, inteligência artificial

## Capturas de tela (1920×1080, nesta ordem; envie as 5) e legendas

1. `pt/1-seu-modelo.png` — A melhor IA para o seu computador, com o passo a passo para começar
2. `pt/2-duelo.png` — Duelo: dois modelos, as mesmas perguntas, um vencedor (ou empate)
3. `pt/3-placar.png` — Seus modelos num placar: nota por uso, velocidade e memória
4. `pt/4-trocar-placa.png` — Vale trocar de placa? Veja o que muda antes de gastar
5. `pt/5-decidir.png` — O que manter, testar ou apagar, a partir das suas medições

## Outros campos

- Categoria: Ferramentas de desenvolvedor (subcategoria: Outras ferramentas de desenvolvedor) — alternativa: Produtividade
- Site: https://localai4you.com.br
- Contato de suporte: https://github.com/Cainho-pt-br/LocalAI4You/issues
- Política de privacidade: https://localai4you.com.br/privacidade.html
- Direitos autorais: © 2026 Cainho Labs. Código sob licença Apache-2.0.
- Requisitos adicionais: Ollama (gratuito) para baixar e rodar modelos. Recomendado: 16 GB de RAM ou placa de vídeo com 8 GB ou mais.

## Justificativa da capacidade runFullTrust

O app é um painel local: inicia o Ollama, roda um servidor só em 127.0.0.1 para a interface e abre o navegador padrão. Precisa de confiança total para executar esses processos locais e medir o hardware (placa de vídeo e memória).

## Notas para a certificação

O app abre um painel no navegador padrão (http://127.0.0.1:8765). Para medir modelos é necessário o Ollama (gratuito, ollama.com); sem ele, o Radar e a Calculadora funcionam normalmente, e o quadro "Primeiros passos" mostra como instalar. Para fechar o app, use "Fechar o app" na barra lateral.
