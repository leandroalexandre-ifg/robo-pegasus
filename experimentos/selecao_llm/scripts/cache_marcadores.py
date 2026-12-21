"""Verificação empírica dos marcadores de cache (E2, §11; bloco 3b da janela principal,
**só com nova autorização expressa**).

Com a B1 isolada (API experimental parada, sem aquecimento nem outro tráfego):

- **frios:** 20 pedidos seguidos, cada um com um marcador diferente de exatamente 16
  tokens no começo do prompt de sistema e o mesmo prompt de resto;
- **controle positivo:** 20 pedidos com o mesmo marcador.

Para cada pedido, a variação de `vllm:prefix_cache_hits_total` e o `cached_tokens` do
pedido, se houver. **Critério:** zero tokens reaproveitados em todos os frios, e
reaproveitamento (> 0) em todos os do controle depois do primeiro.

Os marcadores são sequências de palavras comuns de uma lista fixa, sorteadas com uma
semente fixa e ajustadas pelo `/tokenize` do próprio vLLM até darem 16 tokens.

Uso: python -m scripts.cache_marcadores --saida DIR [--url http://127.0.0.1:8111]
"""

import argparse
import json
import random
import sys
from collections.abc import Callable
from pathlib import Path

import httpx

from scripts.coletor import ler_prometheus

MODELO = "RedHatAI/Qwen3.5-9B-FP8-dynamic"
TOKENS_DO_MARCADOR = 16
SEMENTE = 2026
PALAVRAS = (
    "casa mesa porta janela livro caneta escola rua cidade campo rio pedra árvore folha "
    "flor céu sol lua chuva vento manhã tarde noite dia semana mês ano hora tempo água "
    "fogo terra barco carro trem ponte praça feira festa música dança jogo bola time "
    "amigo vizinho família pão leite café fruta"
).split()
SISTEMA = (
    "Você é o Pegasus, um robô conversador do IFG. Responda em português do Brasil, em "
    "no máximo duas frases curtas, com linguagem simples e gentil. "
) * 12


def marcador(contar: Callable[[str], int], sorteio: random.Random) -> str:
    """Palavras sorteadas até o texto dar exatamente 16 tokens no tokenizador do modelo."""
    for _ in range(200):
        palavras: list[str] = []
        while True:
            palavras.append(sorteio.choice(PALAVRAS))
            n = contar(" ".join(palavras))
            if n >= TOKENS_DO_MARCADOR:
                break
        if n == TOKENS_DO_MARCADOR:
            return " ".join(palavras)
    raise RuntimeError("não achei um marcador de 16 tokens em 200 tentativas")


def avaliar(frios: list[dict], quentes: list[dict]) -> dict:
    """Critério da E2, §11, sobre as medidas de cada pedido (`hits` do /metrics e
    `cached_tokens`, None se o pedido não informou)."""

    def reaproveitou(m: dict) -> bool:
        return m["hits"] > 0 or (m.get("cached_tokens") or 0) > 0

    frios_ok = all(not reaproveitou(m) for m in frios)
    quentes_ok = all(reaproveitou(m) for m in quentes[1:])
    return {
        "ok": len(frios) == 20 and len(quentes) == 20 and frios_ok and quentes_ok,
        "frios_com_reaproveitamento": [i for i, m in enumerate(frios) if reaproveitou(m)],
        "quentes_sem_reaproveitamento": [
            i for i, m in enumerate(quentes) if i > 0 and not reaproveitou(m)
        ],
    }


class Cliente:
    def __init__(self, url: str, transporte: httpx.BaseTransport | None = None):
        self.http = httpx.Client(base_url=url, timeout=60, transport=transporte)

    def contar(self, texto: str) -> int:
        r = self.http.post(
            "/tokenize", json={"model": MODELO, "prompt": texto, "add_special_tokens": False}
        )
        r.raise_for_status()
        return int(r.json()["count"])

    def hits(self) -> float:
        valores = ler_prometheus(self.http.get("/metrics").text, ("vllm:prefix_cache_hits_total",))
        return sum(valores.values())

    def pedir(self, marca: str) -> dict:
        antes = self.hits()
        corpo = {
            "model": MODELO,
            "messages": [
                {"role": "system", "content": f"{marca}\n{SISTEMA}"},
                {"role": "user", "content": "Oi, tudo bem?"},
            ],
            "max_tokens": 1,
            "temperature": 0,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        r = self.http.post("/v1/chat/completions", json=corpo)
        r.raise_for_status()
        uso = r.json().get("usage") or {}
        detalhes = uso.get("prompt_tokens_details") or {}
        return {
            "hits": self.hits() - antes,
            "cached_tokens": detalhes.get("cached_tokens"),
            "prompt_tokens": uso.get("prompt_tokens"),
        }


def executar(cliente: Cliente) -> dict:
    sorteio = random.Random(SEMENTE)
    marcas = [marcador(cliente.contar, sorteio) for _ in range(21)]
    frios = [cliente.pedir(m) for m in marcas[:20]]
    quentes = [cliente.pedir(marcas[20]) for _ in range(20)]
    return {"frios": frios, "quentes": quentes, **avaliar(frios, quentes)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--url", default="http://127.0.0.1:8111")
    args = parser.parse_args()
    args.saida.mkdir(parents=True, exist_ok=False)
    resultado = executar(Cliente(args.url))
    (args.saida / "resultado.json").write_text(json.dumps(resultado, indent=1))
    print(json.dumps({"ok": resultado["ok"]}))
    sys.exit(0 if resultado["ok"] else 1)


if __name__ == "__main__":
    main()
