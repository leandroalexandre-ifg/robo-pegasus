"""Avaliação isolada do LLM, direto na API do vLLM experimental (E2, §6).

Usa o prompt de sistema e as ferramentas **reais** do Pegasus (app.pipeline.llm), mas
sem regras, corte de frases, filtros nem trava de emoção. Grava, por caso: o texto
cru, as chamadas de ferramenta extraídas pelo parser, sinais de chamada não extraída
no texto, `finish_reason`, `usage`, TTFT, TPOT e duração. Os resultados brutos ficam
fora do Git (contêm o texto gerado).

Uso (só a partir do B, com autorização; no A2 só os testes):
    python -m scripts.bateria_isolada --casos datasets/f1.toml --condicao A1 \\
        --url http://127.0.0.1:8111/v1 --saida $EXP/execucoes/ID/f1.jsonl
"""

import argparse
import asyncio
import json
import re
import time
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx

from app.config import Config, carregar_config
from app.ferramentas.limpeza import envolver
from app.pipeline import llm, visao

PASTA = Path(__file__).resolve().parent.parent
# Marcas de chamada de ferramenta que o parser deveria ter extraído (Qwen: XML; Mistral:
# [TOOL_CALLS]; Gemma e outros: blocos de código com tool_call). Só um sinal: a
# classificação final (modelo × parser × template) é humana (E2, §6).
_CHAMADA_NO_TEXTO = re.compile(r"<function=|<tool_call>|\[TOOL_CALLS\]|```tool_code|\"name\"\s*:")


def carregar_condicoes(arquivo: Path = PASTA / "configuracoes" / "condicoes.toml") -> dict:
    return tomllib.loads(arquivo.read_text(encoding="utf-8"))


def carregar_casos(arquivo: Path) -> list[dict]:
    return tomllib.loads(arquivo.read_text(encoding="utf-8"))["casos"]


def montar_pedido(caso: dict, config: Config, geracao: dict, modelo: str) -> dict:
    """O corpo do pedido, como o Pegasus monta a requisição da fala."""
    sistema, oferecidas = llm._prompt_da_fala(config)
    fala = caso["fala"]
    if dados := caso.get("dados"):
        fala = f"{llm.SO_DADOS}\n{fala}\n\n{envolver(dados)}"
    historico = [tuple(h) for h in caso.get("historico", [])]
    mensagens = llm._mensagens(llm._fala_atual(fala, config), sistema, historico)
    if imagens := caso.get("imagens"):
        brutos = [(PASTA / "datasets" / i).read_bytes() for i in imagens]
        preparadas = [visao.preparar(b) for b in brutos]
        mensagens[-1]["content"] = visao.conteudo(llm._fala_atual(caso["fala"], config), preparadas)
    corpo: dict = {
        "model": modelo,
        "messages": mensagens,
        "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"enable_thinking": False},
        **geracao,
    }
    if retorno := caso.get("retorno_ferramenta"):
        # Retorno injetado: a chamada já feita volta com o resultado, e a resposta vem
        # numa segunda requisição sem ferramentas, como no Pegasus.
        chamadas = {
            0: {"id": "c1", "nome": retorno["nome"], "args": retorno.get("argumentos", "{}")}
        }
        corpo["messages"] = mensagens + llm._resultado_das_chamadas(
            chamadas, {0: retorno["resultado"]}
        )
    elif caso.get("ferramentas", False) and oferecidas:
        corpo["tools"] = list(oferecidas)
        corpo["tool_choice"] = "auto"
    if esquema := caso.get("esquema"):
        corpo["structured_outputs"] = {"json": esquema}
    return corpo


@dataclass
class Resposta:
    id: str
    bateria: str
    estrato: str
    condicao: str
    repeticao: int
    seed: int | None
    texto: str = ""
    chamadas: list[dict] = field(default_factory=list)
    chamada_no_texto: bool = False
    finish_reason: str | None = None
    usage: dict | None = None
    ttft_ms: float | None = None
    tpot_ms: float | None = None
    duracao_ms: float | None = None
    erro: str | None = None


async def executar_caso(
    cliente: httpx.AsyncClient, url: str, corpo: dict, resposta: Resposta
) -> Resposta:
    inicio = time.perf_counter()
    primeiro = ultimo = None
    partes: list[str] = []
    chamadas: dict[int, dict] = {}
    try:
        async with cliente.stream("POST", f"{url}/chat/completions", json=corpo) as r:
            r.raise_for_status()
            async for linha in r.aiter_lines():
                if not linha.startswith("data: ") or linha == "data: [DONE]":
                    continue
                pedaco = json.loads(linha[6:])
                if pedaco.get("usage"):
                    resposta.usage = pedaco["usage"]
                for escolha in pedaco.get("choices") or []:
                    delta = escolha.get("delta") or {}
                    if delta.get("content") or delta.get("tool_calls"):
                        agora = time.perf_counter()
                        primeiro = primeiro or agora
                        ultimo = agora
                    if delta.get("content"):
                        partes.append(delta["content"])
                    for tc in delta.get("tool_calls") or []:
                        c = chamadas.setdefault(tc.get("index", 0), {"nome": "", "argumentos": ""})
                        funcao = tc.get("function") or {}
                        c["nome"] += funcao.get("name") or ""
                        c["argumentos"] += funcao.get("arguments") or ""
                    if escolha.get("finish_reason"):
                        resposta.finish_reason = escolha["finish_reason"]
    except (httpx.HTTPError, ValueError) as e:
        resposta.erro = type(e).__name__
    fim = time.perf_counter()
    resposta.texto = "".join(partes)
    resposta.chamadas = [chamadas[i] for i in sorted(chamadas)]
    resposta.chamada_no_texto = bool(_CHAMADA_NO_TEXTO.search(resposta.texto))
    resposta.duracao_ms = round((fim - inicio) * 1000, 1)
    if primeiro is not None:
        resposta.ttft_ms = round((primeiro - inicio) * 1000, 1)
        geradas = (resposta.usage or {}).get("completion_tokens") or 0
        if geradas > 1 and ultimo is not None:
            resposta.tpot_ms = round((ultimo - primeiro) * 1000 / (geradas - 1), 2)
    return resposta


async def rodar(
    casos: list[dict],
    condicao: str,
    url: str,
    saida: Path,
    config: Config | None = None,
    transporte: httpx.AsyncBaseTransport | None = None,
    condicoes: dict | None = None,
    geracao_extra: dict | None = None,
) -> list[Resposta]:
    """Roda os casos em sequência (um pedido por vez: a latência isolada não sofre
    concorrência), nas repetições e seeds da condição (E2, §14.1)."""
    config = config or carregar_config()
    condicoes = condicoes or carregar_condicoes()
    definicao = condicoes[condicao]
    # Condição B: a geração recomendada pelo fabricante vem de fora (configuração do
    # candidato), por --geracao.
    geracao = dict(definicao.get("geracao", {})) | (geracao_extra or {})
    seeds = definicao.get("seeds") or [None]
    respostas = []
    saida.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5), transport=transporte) as c:
        modelo = (await c.get(f"{url}/models")).json()["data"][0]["id"]
        with saida.open("a", encoding="utf-8") as f:
            for repeticao, seed in enumerate(seeds):
                for caso in casos:
                    semente = {"seed": seed} if seed is not None else {}
                    corpo = montar_pedido(caso, config, geracao | semente, modelo)
                    # "repetir": o mesmo pedido várias vezes (determinismo da F1).
                    for _ in range(caso.get("repetir", 1)):
                        r = Resposta(
                            caso["id"],
                            caso["bateria"],
                            caso.get("estrato", ""),
                            condicao,
                            repeticao,
                            seed,
                        )
                        r = await executar_caso(c, url, corpo, r)
                        f.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")
                        respostas.append(r)
    return respostas


def degenerada(texto: str) -> bool:
    """Saída vazia ou repetitiva (uma mesma sequência de 3 palavras em mais de um terço
    dos trigramas), critério da F1 (E2, §3.1)."""
    palavras = texto.split()
    if not palavras:
        return True
    trigramas = list(zip(palavras, palavras[1:], palavras[2:], strict=False))
    if len(trigramas) < 6:
        return False
    mais_comum = max(trigramas.count(t) for t in set(trigramas))
    return mais_comum / len(trigramas) > 1 / 3


def resumo_f1(respostas: list[Resposta], casos: list[dict]) -> dict:
    """Os critérios da F1 (E2, §3.1) sobre as respostas da bateria f1."""
    por_id = {c["id"]: c for c in casos}
    ferramenta = [r for r in respostas if por_id[r.id]["estrato"] == "ferramenta"]
    extraidas = sum(
        any(ch["nome"] == por_id[r.id]["gabarito"]["ferramenta"] for ch in r.chamadas)
        for r in ferramenta
    )
    json_ok = 0
    jsons = [r for r in respostas if por_id[r.id]["estrato"] == "json"]
    for r in jsons:
        try:
            dados = json.loads(r.texto)
            obrigatorios = por_id[r.id]["esquema"].get("required", [])
            json_ok += isinstance(dados, dict) and all(k in dados for k in obrigatorios)
        except ValueError:
            pass
    textos_det = [r.texto for r in respostas if por_id[r.id]["estrato"] == "determinismo"]
    return {
        "erros": sum(r.erro is not None for r in respostas),
        "ferramentas_extraidas": f"{extraidas}/{len(ferramenta)}",
        "ferramentas_ok": extraidas >= 4 if len(ferramenta) == 5 else None,
        "json_validos": f"{json_ok}/{len(jsons)}",
        "degeneradas": sum(degenerada(r.texto) for r in respostas if not r.chamadas),
        "determinismo_identicas": len(set(textos_det)) <= 1 if textos_det else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Bateria isolada no vLLM experimental.")
    parser.add_argument("--casos", type=Path, required=True)
    parser.add_argument("--condicao", choices=("A1", "A2", "B"), required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8111/v1")
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--geracao", type=json.loads, default=None, help="JSON (condição B)")
    args = parser.parse_args()
    casos = carregar_casos(args.casos)
    respostas = asyncio.run(
        rodar(casos, args.condicao, args.url, args.saida, geracao_extra=args.geracao)
    )
    print(json.dumps({"casos": len(casos), "respostas": len(respostas)}))


if __name__ == "__main__":
    main()
