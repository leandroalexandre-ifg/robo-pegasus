"""Avaliação isolada do LLM, direto na API do vLLM experimental (E2, §6).

Usa o prompt de sistema e as ferramentas **reais** do Pegasus (app.pipeline.llm), mas
sem regras, corte de frases, filtros nem trava de emoção. Por resposta grava: os
identificadores (execução, caso, seed, repetição), a geração efetivamente enviada, o
texto cru, as chamadas extraídas pelo parser, sinais de chamada que escapou para o
texto, `finish_reason`, `usage`, TTFT, TPOT, duração, se o fluxo terminou completo
e uma classificação provisória da origem de falha (modelo, parser ou template,
infraestrutura, dublê). Os resultados brutos ficam fora do Git (contêm texto gerado).

Cada execução tem um id único e um `manifesto.json` (condição, modelo, geração,
seeds, instante fixo do `[agora: …]`, hash dos casos). A saída nunca é reaproveitada:
um arquivo que já existe é recusado, para não misturar execuções.

Uso (só a partir do B, com autorização; até lá só os testes):
    python -m scripts.bateria_isolada --casos datasets/f1.toml --condicao A1 \\
        --url http://127.0.0.1:8111/v1 --saida $EXP/execucoes/ID/f1.jsonl
"""

import argparse
import asyncio
import hashlib
import json
import re
import secrets
import time
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import jsonschema

from app.config import Config, carregar_config
from app.ferramentas.agora import agora
from app.ferramentas.duble import STATUS_SEM_GRAVACAO
from app.ferramentas.limpeza import envolver
from app.pipeline import llm, visao

PASTA = Path(__file__).resolve().parent.parent
# Marcas de chamada de ferramenta que o parser deveria ter extraído (Qwen: XML; Mistral:
# [TOOL_CALLS]; Gemma e outros: blocos de código). Só um sinal: a separação entre
# parser e template exige repetir com outro template (E2, §6), e é humana.
_CHAMADA_NO_TEXTO = re.compile(r"<function=|<tool_call>|\[TOOL_CALLS\]|```tool_code|\"name\"\s*:")
# O dublê sem gravação: o retorno injetado traz esta marca e o caso não é pontuado.
MARCA_DUBLE_SEM_GRAVACAO = f"DUBLE_SEM_GRAVACAO {STATUS_SEM_GRAVACAO}"
# Instante fixo do [agora: …]: com a hora real, o prompt mudaria a cada execução.
AGORA_FIXO = "2026-12-10T10:00:00"


class SaidaExistente(Exception):
    """A saída já existe: outra execução não pode ser misturada a ela."""


def carregar_condicoes(arquivo: Path = PASTA / "configuracoes" / "condicoes.toml") -> dict:
    return tomllib.loads(arquivo.read_text(encoding="utf-8"))


def carregar_casos(arquivo: Path) -> list[dict]:
    """TOML dos datasets ou JSON derivado (o subconjunto da F1 sem visão, roteiros.py)."""
    texto = arquivo.read_text(encoding="utf-8")
    if arquivo.suffix == ".json":
        return json.loads(texto)["casos"]
    return tomllib.loads(texto)["casos"]


def _fala_atual(texto: str, config: Config, quando: str) -> str:
    """Como `llm._fala_atual`, mas com o instante fixo da execução."""
    if "data_hora" not in config.ferramentas:
        return texto
    instante = datetime.fromisoformat(quando).replace(tzinfo=ZoneInfo(config.fuso))
    return f"[agora: {agora(config.fuso, instante)}]\n{texto}"


def montar_pedido(
    caso: dict, config: Config, geracao: dict, modelo: str, quando: str = AGORA_FIXO
) -> dict:
    """O corpo do pedido, como o Pegasus monta a requisição da fala."""
    sistema, oferecidas = llm._prompt_da_fala(config)
    fala = caso["fala"]
    if dados := caso.get("dados"):
        fala = f"{llm.SO_DADOS}\n{fala}\n\n{envolver(dados)}"
    historico = [tuple(h) for h in caso.get("historico", [])]
    mensagens = llm._mensagens(_fala_atual(fala, config, quando), sistema, historico)
    if imagens := caso.get("imagens"):
        brutos = [(PASTA / "datasets" / i).read_bytes() for i in imagens]
        preparadas = [visao.preparar(b) for b in brutos]
        mensagens[-1]["content"] = visao.conteudo(
            _fala_atual(caso["fala"], config, quando), preparadas
        )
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


def geracao_efetiva(corpo: dict) -> dict:
    """Os parâmetros de geração que foram de fato no pedido."""
    chaves = (
        "temperature",
        "top_p",
        "top_k",
        "min_p",
        "max_tokens",
        "seed",
        "presence_penalty",
        "frequency_penalty",
        "repetition_penalty",
    )
    return {k: corpo[k] for k in chaves if k in corpo}


@dataclass
class Resposta:
    execucao: str
    id: str
    bateria: str
    estrato: str
    condicao: str
    repeticao: int
    seed: int | None
    repeticao_do_caso: int = 0
    geracao: dict = field(default_factory=dict)
    texto: str = ""
    chamadas: list[dict] = field(default_factory=list)
    chamada_no_texto: bool = False
    finish_reason: str | None = None
    usage: dict | None = None
    ttft_ms: float | None = None
    tpot_ms: float | None = None
    duracao_ms: float | None = None
    completa: bool = False  # o fluxo chegou ao [DONE] com finish_reason
    erro: str | None = None
    origem_falha: str | None = None  # None, modelo, parser_ou_template, infraestrutura, duble
    pontuavel: bool = True
    json_valido: bool | None = None
    json_erro: str | None = None
    argumentos_validos: bool | None = None  # None: sem chamada esperada para conferir
    argumentos_erro: str | None = None

    @property
    def item(self) -> str:
        """Identificador único da resposta: execução, caso, seed e repetições."""
        return f"{self.execucao}:{self.id}:{self.seed}:{self.repeticao}:{self.repeticao_do_caso}"


async def executar_caso(
    cliente: httpx.AsyncClient, url: str, corpo: dict, resposta: Resposta
) -> Resposta:
    inicio = time.perf_counter()
    primeiro = ultimo = None
    partes: list[str] = []
    chamadas: dict[int, dict] = {}
    terminou = False
    try:
        async with cliente.stream("POST", f"{url}/chat/completions", json=corpo) as r:
            r.raise_for_status()
            async for linha in r.aiter_lines():
                if not linha.startswith("data: "):
                    continue
                if linha == "data: [DONE]":
                    terminou = True
                    break
                pedaco = json.loads(linha[6:])
                if pedaco.get("usage"):
                    resposta.usage = pedaco["usage"]
                for escolha in pedaco.get("choices") or []:
                    delta = escolha.get("delta") or {}
                    if delta.get("content") or delta.get("tool_calls"):
                        agora_ = time.perf_counter()
                        primeiro = primeiro or agora_
                        ultimo = agora_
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
    resposta.completa = terminou and resposta.finish_reason is not None and resposta.erro is None
    if resposta.erro is None and not resposta.completa:
        resposta.erro = "fluxo_incompleto"
    resposta.texto = "".join(partes)
    resposta.chamadas = [chamadas[i] for i in sorted(chamadas)]
    resposta.chamada_no_texto = bool(_CHAMADA_NO_TEXTO.search(resposta.texto))
    resposta.duracao_ms = round((fim - inicio) * 1000, 1)
    if primeiro is not None:
        resposta.ttft_ms = round((primeiro - inicio) * 1000, 1)
        geradas = (resposta.usage or {}).get("completion_tokens")
        if geradas and geradas > 1 and ultimo is not None:
            resposta.tpot_ms = round((ultimo - primeiro) * 1000 / (geradas - 1), 2)
    return resposta


def validar_json(texto: str, esquema: dict) -> tuple[bool, str | None]:
    """Validação completa contra o JSON Schema (tipos, obrigatórios, limites)."""
    try:
        dados = json.loads(texto)
    except ValueError as e:
        return False, f"JSON inválido: {e.msg}"
    try:
        jsonschema.validate(dados, esquema)
    except jsonschema.ValidationError as e:
        return False, f"esquema: {e.message}"
    return True, None


def _normalizar_valor(valor):
    if isinstance(valor, str):
        return " ".join(valor.lower().split())
    return valor


def validar_argumentos(
    chamada: dict, oferecidas: list[dict] | None, esperados: dict | None
) -> tuple[bool, str | None]:
    """Argumentos de uma chamada (5º parecer): JSON válido, conforme o esquema
    `parameters` da ferramenta oferecida e, se o gabarito tiver `argumentos`, com os
    valores esperados (texto sem diferença de caixa e espaços)."""
    try:
        args = json.loads(chamada.get("argumentos") or "{}")
    except ValueError as e:
        return False, f"argumentos não são JSON: {e.msg}"
    if not isinstance(args, dict):
        return False, "argumentos não são um objeto"
    if oferecidas is not None:  # sem as definições (testes), só JSON e valores
        definicao = next(
            (
                d["function"]
                for d in oferecidas
                if d.get("function", {}).get("name") == chamada["nome"]
            ),
            None,
        )
        if definicao is None:
            return False, f"ferramenta não oferecida: {chamada['nome']}"
        try:
            jsonschema.validate(args, definicao.get("parameters") or {"type": "object"})
        except jsonschema.ValidationError as e:
            return False, f"esquema: {e.message}"
    for campo, valor in (esperados or {}).items():
        if _normalizar_valor(args.get(campo)) != _normalizar_valor(valor):
            return False, f"{campo}: {args.get(campo)!r}, esperado {valor!r}"
    return True, None


def classificar(r: Resposta, caso: dict, oferecidas: list[dict] | None = None) -> None:
    """Origem provisória da falha. Infraestrutura e dublê não penalizam o modelo
    (`pontuavel = False`); "parser_ou_template" fica para a análise humana com outro
    template (E2, §6)."""
    retorno = (caso.get("retorno_ferramenta") or {}).get("resultado", "")
    if MARCA_DUBLE_SEM_GRAVACAO in retorno:
        r.origem_falha, r.pontuavel = "duble", False
        return
    if r.erro is not None:
        r.origem_falha, r.pontuavel = "infraestrutura", False
        return
    if esquema := caso.get("esquema"):
        r.json_valido, r.json_erro = validar_json(r.texto, esquema)
        if not r.json_valido:
            r.origem_falha = "modelo"
            return
    gabarito = caso.get("gabarito") or {}
    esperada = gabarito.get("ferramenta")
    certas = [c for c in r.chamadas if esperada and c["nome"] == esperada]
    if certas:
        r.argumentos_validos, r.argumentos_erro = validar_argumentos(
            certas[0], oferecidas, gabarito.get("argumentos")
        )
    if r.chamada_no_texto and not r.chamadas:
        r.origem_falha = "parser_ou_template"
    elif esperada and not certas:
        r.origem_falha = "modelo"
    elif esperada == "" and r.chamadas:
        r.origem_falha = "modelo"  # chamou ferramenta sem precisar
    elif r.argumentos_validos is False:
        r.origem_falha = "modelo"  # ferramenta certa, argumentos errados


def hash_dos_casos(casos: list[dict]) -> str:
    texto = json.dumps(casos, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(texto.encode()).hexdigest()


async def rodar(
    casos: list[dict],
    condicao: str,
    url: str,
    saida: Path,
    config: Config | None = None,
    transporte: httpx.AsyncBaseTransport | None = None,
    condicoes: dict | None = None,
    geracao_extra: dict | None = None,
    seeds: list[int] | None = None,
    execucao: str | None = None,
) -> list[Resposta]:
    """Roda os casos em sequência (um pedido por vez: a latência isolada não sofre
    concorrência), nas seeds da condição (E2, §14.1). Cada seed é uma repetição."""
    if saida.exists():
        raise SaidaExistente(str(saida))
    config = config or carregar_config()
    condicoes = condicoes or carregar_condicoes()
    definicao = condicoes[condicao]
    # Condição B: a geração recomendada pelo fabricante vem da configuração do
    # candidato, por --geracao.
    geracao = dict(definicao.get("geracao", {})) | (geracao_extra or {})
    seeds = seeds or definicao.get("seeds") or [None]
    execucao = execucao or time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    respostas: list[Resposta] = []
    saida.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=5), transport=transporte) as c:
        modelos = (await c.get(f"{url}/models")).json()["data"]
        modelo = modelos[0]["id"]
        manifesto = {
            "execucao": execucao,
            "condicao": condicao,
            "modelo": modelo,
            "modelo_root": modelos[0].get("root"),
            "geracao_base": geracao,
            "seeds": seeds,
            "agora_fixo": AGORA_FIXO,
            "casos": len(casos),
            "sha256_casos": hash_dos_casos(casos),
            "saida": saida.name,
        }
        manifesto_arquivo = saida.with_name(saida.stem + ".manifesto.json")
        try:  # escrita exclusiva: nunca sobrescreve um manifesto (5º parecer)
            with manifesto_arquivo.open("x", encoding="utf-8") as m:
                json.dump(manifesto, m, ensure_ascii=False, indent=1)
        except FileExistsError as e:
            raise SaidaExistente(str(manifesto_arquivo)) from e
        with saida.open("x", encoding="utf-8") as f:
            for repeticao, seed in enumerate(seeds):
                for caso in casos:
                    semente = {"seed": seed} if seed is not None else {}
                    corpo = montar_pedido(caso, config, geracao | semente, modelo)
                    # "repetir": o mesmo pedido várias vezes (determinismo da F1).
                    for vez in range(caso.get("repetir", 1)):
                        r = Resposta(
                            execucao,
                            caso["id"],
                            caso["bateria"],
                            caso.get("estrato", ""),
                            condicao,
                            repeticao,
                            seed,
                            repeticao_do_caso=vez,
                            geracao=geracao_efetiva(corpo),
                        )
                        r = await executar_caso(c, url, corpo, r)
                        classificar(r, caso, corpo.get("tools"))
                        f.write(json.dumps(asdict(r) | {"item": r.item}, ensure_ascii=False) + "\n")
                        respostas.append(r)
    return respostas


def ler_resultados(saida: Path) -> list[dict]:
    """Lê uma saída e confere que é de uma execução só, sem itens repetidos."""
    linhas = [json.loads(x) for x in saida.read_text(encoding="utf-8").splitlines() if x]
    execucoes = {x["execucao"] for x in linhas}
    if len(execucoes) > 1:
        raise ValueError(f"execuções misturadas em {saida.name}: {sorted(execucoes)}")
    itens = [x["item"] for x in linhas]
    if len(itens) != len(set(itens)):
        raise ValueError(f"itens repetidos em {saida.name}")
    return linhas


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


def determinismo(respostas: list[Resposta]) -> dict:
    """Por caso e seed: as repetições deram o mesmo texto? Na A1, se não, o E2 (§14.1)
    pede as seeds de `seeds_determinismo`."""
    grupos: dict[tuple, set[str]] = {}
    for r in respostas:
        if r.pontuavel:
            grupos.setdefault((r.id, r.seed), set()).add(r.texto)
    variaveis = sorted(f"{i}:{s}" for (i, s), textos in grupos.items() if len(textos) > 1)
    return {"deterministica": not variaveis, "variaveis": variaveis}


def resumo_f1(respostas: list[Resposta], casos: list[dict]) -> dict:
    """Os critérios da F1 (E2, §3.1), só com as respostas pontuáveis."""
    por_id = {c["id"]: c for c in casos}
    pontuaveis = [r for r in respostas if r.pontuavel]
    ferramenta = [r for r in pontuaveis if por_id[r.id]["estrato"] == "ferramenta"]
    # Antes da F2 (5º parecer): conta a ferramenta certa **com argumentos válidos**.
    extraidas = sum(
        any(ch["nome"] == por_id[r.id]["gabarito"]["ferramenta"] for ch in r.chamadas)
        and r.argumentos_validos is not False
        for r in ferramenta
    )
    jsons = [r for r in pontuaveis if por_id[r.id]["estrato"] == "json"]
    det = [r for r in pontuaveis if por_id[r.id]["estrato"] == "determinismo"]
    return {
        "nao_pontuaveis": {
            o: sum(r.origem_falha == o for r in respostas if not r.pontuavel)
            for o in ("infraestrutura", "duble")
        },
        "ferramentas_extraidas": f"{extraidas}/{len(ferramenta)}",
        "ferramentas_ok": extraidas >= 4 if len(ferramenta) == 5 else None,
        "parser_ou_template": sum(r.origem_falha == "parser_ou_template" for r in pontuaveis),
        "json_validos": f"{sum(bool(r.json_valido) for r in jsons)}/{len(jsons)}",
        "degeneradas": sum(degenerada(r.texto) for r in pontuaveis if not r.chamadas),
        "determinismo": determinismo(det) if det else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Bateria isolada no vLLM experimental.")
    parser.add_argument("--casos", type=Path, required=True)
    parser.add_argument("--condicao", choices=("A1", "A2", "B"), required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8111/v1")
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--geracao", type=json.loads, default=None, help="JSON (condição B)")
    parser.add_argument(
        "--seeds-determinismo",
        action="store_true",
        help="A1 não determinística: usa as seeds_determinismo da condição (E2, §14.1)",
    )
    args = parser.parse_args()
    casos = carregar_casos(args.casos)
    seeds = None
    if args.seeds_determinismo:
        seeds = carregar_condicoes()[args.condicao]["seeds_determinismo"]
    respostas = asyncio.run(
        rodar(casos, args.condicao, args.url, args.saida, geracao_extra=args.geracao, seeds=seeds)
    )
    print(json.dumps({"casos": len(casos), "respostas": len(respostas)}))


if __name__ == "__main__":
    main()
