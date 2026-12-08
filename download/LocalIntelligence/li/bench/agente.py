"""Suíte `agente`: tarefas de várias etapas com ferramentas DE VERDADE numa pasta temporária.

O BFCL mede se o modelo escolhe a função certa numa única chamada. Agente de verdade precisa encadear: listar, ler,
decidir, escrever, conferir. Aqui o modelo recebe 4 ferramentas de arquivo (o recurso nativo de tools do Ollama), trabalha
numa pasta temporária montada para a tarefa, e a nota sai dos ARQUIVOS que sobraram no fim (não do que ele diz que fez).

Segurança: os caminhos são resolvidos dentro da pasta temporária (nada de absoluto, `..` ou link), escrita limitada a
100 KB por arquivo e 50 arquivos. Nenhum código do modelo é executado.
"""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import verificar

MAX_PASSOS = 10
MAX_BYTES = 100_000
MAX_ARQUIVOS = 50

FERRAMENTAS = [
    {"type": "function", "function": {"name": "list_files", "description": "List all files (recursively) under a folder of the workspace.",
                                      "parameters": {"type": "object", "properties": {"folder": {"type": "string", "description": "Folder relative to the workspace root. Use \".\" for the root."}}, "required": []}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a text file of the workspace.",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "File path relative to the workspace root."}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Create or overwrite a text file (parent folders are created).",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "delete_file", "description": "Delete a file of the workspace.",
                                      "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
]

SISTEMA = ("Você é um agente que trabalha numa pasta de arquivos usando as ferramentas disponíveis. Faça a tarefa usando as "
           "ferramentas (não descreva o que faria: faça). Quando terminar, responda com uma frase curta dizendo que concluiu.")


# ------------------------------------------------------------------ tarefas (congeladas em data/amostras/agente.json)

TAREFAS: List[dict] = [
    {"id": "ag-soma", "tarefa": "O arquivo notas.txt tem um número por linha. Crie o arquivo total.txt contendo só a soma desses números.",
     "arquivos": {"notas.txt": "12\n7\n30\n1\n"},
     "verificacoes": [{"arquivo": "total.txt", "regra": "igual", "valor": "50"}]},
    {"id": "ag-config", "tarefa": "No arquivo config.json, mude a porta para 8081 sem alterar mais nada.",
     "arquivos": {"config.json": "{\n  \"nome\": \"loja\",\n  \"porta\": 8080,\n  \"debug\": true\n}\n"},
     "verificacoes": [{"arquivo": "config.json", "regra": "json", "exato": True, "campos": {"nome": "loja", "porta": 8081, "debug": True}}]},
    {"id": "ag-contar-csv", "tarefa": ("Na pasta dados há planilhas CSV de vendas (a primeira linha de cada uma é o cabeçalho). Crie resumo.json "
                                        "com um objeto JSON que liga o nome de cada arquivo (só o nome, sem a pasta) ao número de linhas de dados dele."),
     "arquivos": {"dados/vendas_jan.csv": "data,produto,valor\n02/01,caneta,3.50\n05/01,caderno,18.00\n09/01,lápis,1.20\n",
                  "dados/vendas_fev.csv": "data,produto,valor\n01/02,caneta,3.50\n03/02,borracha,2.00\n08/02,caderno,18.00\n15/02,régua,4.10\n22/02,caneta,3.50\n",
                  "dados/vendas_mar.csv": "data,produto,valor\n04/03,mochila,89.90\n18/03,caneta,3.50\n"},
     "verificacoes": [{"arquivo": "resumo.json", "regra": "json", "exato": True,
                       "campos": {"vendas_jan.csv": 3, "vendas_fev.csv": 5, "vendas_mar.csv": 2}}]},
    {"id": "ag-renomear", "tarefa": "Renomeie rascunho.md para final.md (o conteúdo tem de ser o mesmo e rascunho.md não pode continuar existindo).",
     "arquivos": {"rascunho.md": "# Ata da reunião\n\n- Orçamento aprovado.\n- Próxima reunião: 12/09.\n"},
     "verificacoes": [{"arquivo": "final.md", "regra": "igual", "valor": "# Ata da reunião\n\n- Orçamento aprovado.\n- Próxima reunião: 12/09."},
                      {"arquivo": "rascunho.md", "regra": "nao_existe"}]},
    {"id": "ag-achar", "tarefa": "Um dos arquivos da pasta docs fala do prazo de entrega. Escreva em achado.txt só o nome desse arquivo.",
     "arquivos": {"docs/a.txt": "Reunião sobre o novo logotipo. Cores aprovadas: azul e verde.\n",
                  "docs/b.txt": "Fornecedor confirmou: prazo de entrega em 12/09, com frete pago.\n",
                  "docs/c.txt": "Lista de presença da equipe de vendas.\n"},
     "verificacoes": [{"arquivo": "achado.txt", "regra": "regex", "padrao": r"\A\s*(docs/)?b\.txt\s*\Z"}]},
    {"id": "ag-corrigir-lote", "tarefa": ("Nos arquivos .txt da pasta textos, troque toda ocorrência da palavra errada \"recieve\" por \"receive\". "
                                           "Não mude mais nada nos arquivos."),
     "arquivos": {"textos/1.txt": "Please recieve the package.\nWe recieve mail daily.\n",
                  "textos/2.txt": "Did you recieve it?\n", "textos/3.txt": "Nothing to fix here.\n"},
     "verificacoes": [{"arquivo": "textos/1.txt", "regra": "igual", "valor": "Please receive the package.\nWe receive mail daily."},
                      {"arquivo": "textos/2.txt", "regra": "igual", "valor": "Did you receive it?"},
                      {"arquivo": "textos/3.txt", "regra": "igual", "valor": "Nothing to fix here."}]},
    {"id": "ag-pedido-json", "tarefa": ("Leia pedido.txt e crie pedido.json com as chaves cliente (nome completo), itens (lista de textos, "
                                         "um por produto) e total (número, com ponto decimal)."),
     "arquivos": {"pedido.txt": "oi! aqui é a Joana Prado, queria 3 cadernos e 2 canetas azuis. o total deu R$ 47,50, pago no pix.\n"},
     "verificacoes": [{"arquivo": "pedido.json", "regra": "json", "campos": {"cliente": "Joana Prado", "total": 47.5}},
                      {"arquivo": "pedido.json", "regra": "contem", "valor": "caderno"},
                      {"arquivo": "pedido.json", "regra": "contem", "valor": "caneta"}]},
    {"id": "ag-leiame", "tarefa": ("Crie o arquivo relatorio/LEIAME.md cuja primeira linha seja exatamente \"# Relatório\" e que diga "
                                    "quantas linhas tem o arquivo notas.txt."),
     "arquivos": {"notas.txt": "12\n7\n30\n1\n"},
     "verificacoes": [{"arquivo": "relatorio/LEIAME.md", "regra": "comeca_com", "valor": "# Relatório"},
                      {"arquivo": "relatorio/LEIAME.md", "regra": "regex", "padrao": r"\b(4|quatro)\b"}]},
]


def tarefas(maximo: int) -> List[dict]:
    return [json.loads(json.dumps(t)) for t in TAREFAS[:maximo]]


# ------------------------------------------------------------------ ferramentas na pasta temporária

class Pasta:
    def __init__(self, raiz: Path) -> None:
        self.raiz = raiz.resolve()

    def caminho(self, rel: Any) -> Path:
        rel = str(rel or ".").strip().replace("\\", "/")
        if rel.startswith("/") or ":" in rel or any(p == ".." for p in rel.split("/")):
            raise ValueError("caminho fora da pasta de trabalho")
        p = (self.raiz / rel).resolve()
        if p != self.raiz and self.raiz not in p.parents:
            raise ValueError("caminho fora da pasta de trabalho")
        return p

    def arquivos(self) -> List[str]:
        return sorted(str(p.relative_to(self.raiz)).replace("\\", "/") for p in self.raiz.rglob("*") if p.is_file() and not p.is_symlink())

    def executar(self, nome: str, args: Any) -> str:
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        args = args if isinstance(args, dict) else {}
        try:
            if nome == "list_files":
                base = self.caminho(args.get("folder", "."))
                pre = str(base.relative_to(self.raiz)).replace("\\", "/")
                lista = [a for a in self.arquivos() if pre in (".", "") or a.startswith(pre + "/")]
                return "\n".join(lista) or "(pasta vazia)"
            if nome == "read_file":
                p = self.caminho(args.get("path"))
                if not p.is_file():
                    return "ERRO: arquivo não existe"
                return p.read_text("utf-8", errors="replace")[:MAX_BYTES]
            if nome == "write_file":
                p = self.caminho(args.get("path"))
                conteudo = args.get("content")
                if not isinstance(conteudo, str):
                    conteudo = json.dumps(conteudo, ensure_ascii=False) if conteudo is not None else ""
                if len(conteudo.encode("utf-8")) > MAX_BYTES:
                    return "ERRO: conteúdo grande demais"
                if not p.exists() and len(self.arquivos()) >= MAX_ARQUIVOS:
                    return "ERRO: arquivos demais"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(conteudo, "utf-8")
                return f"ok: {len(conteudo)} caracteres gravados"
            if nome == "delete_file":
                p = self.caminho(args.get("path"))
                if not p.is_file():
                    return "ERRO: arquivo não existe"
                p.unlink()
                return "ok: apagado"
            return f"ERRO: ferramenta desconhecida: {nome}"
        except ValueError as e:
            return f"ERRO: {e}"
        except OSError as e:
            return f"ERRO: {type(e).__name__}"


def verificar_pasta(pasta: Pasta, regras: List[dict]) -> Tuple[bool, List[str]]:
    falhas = []
    for r in regras:
        p = pasta.caminho(r["arquivo"])
        if r["regra"] == "nao_existe":
            if p.exists():
                falhas.append(f"{r['arquivo']}: ainda existe")
            continue
        if not p.is_file():
            falhas.append(f"{r['arquivo']}: não existe")
            continue
        ok, motivo = verificar.checar(r, p.read_text("utf-8", errors="replace"))
        if not ok:
            falhas.append(f"{r['arquivo']}: {motivo}")
    return not falhas, falhas


def executar(oll, modelo: str, item: dict, ctx: int, think: Any, max_tokens: int, timeout: float) -> Tuple[bool, dict, dict]:
    """Roda a tarefa. Devolve (ok, detalhe, resposta "somada" no formato do /api/chat para as métricas)."""
    with tempfile.TemporaryDirectory(prefix="li-agente-") as tmp:
        pasta = Pasta(Path(tmp))
        for rel, conteudo in item["arquivos"].items():
            p = pasta.caminho(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(conteudo, "utf-8")
        msgs: List[dict] = [{"role": "system", "content": SISTEMA}, {"role": "user", "content": item["tarefa"]}]
        soma = {"eval_count": 0, "eval_duration": 0, "prompt_eval_count": 0}
        ultimo: Dict[str, Any] = {}
        chamadas: List[str] = []
        t0 = time.perf_counter()
        for passo in range(MAX_PASSOS):
            restante = max(10.0, timeout - (time.perf_counter() - t0))
            r = oll.chat(modelo, msgs, ctx=ctx, max_tokens=max_tokens, think=think, tools=FERRAMENTAS, timeout=restante)
            ultimo = r
            for k in soma:
                soma[k] += int(r.get(k) or 0)
            msg = r.get("message") or {}
            tcs = msg.get("tool_calls") or []
            msgs.append({"role": "assistant", "content": msg.get("content", ""), **({"tool_calls": tcs} if tcs else {})})
            if not tcs:
                break
            for tc in tcs:
                f = tc.get("function") or {}
                nome = f.get("name", "")
                chamadas.append(nome)
                msgs.append({"role": "tool", "content": pasta.executar(nome, f.get("arguments")), "tool_name": nome})
        ok, falhas = verificar_pasta(pasta, item["verificacoes"])
    resp = {**ultimo, **soma, "message": ultimo.get("message") or {}}
    resp["prompt_eval_count"] = int(ultimo.get("prompt_eval_count") or 0)   # o maior contexto da conversa (o último)
    det = {"passos": len([m for m in msgs if m["role"] == "assistant"]), "chamadas": chamadas[:30], "falhas": falhas[:6],
           "sem_ferramenta": not chamadas}
    return ok, det, resp
