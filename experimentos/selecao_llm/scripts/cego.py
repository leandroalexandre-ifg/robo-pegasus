"""Cegamento das respostas para a avaliação humana (E2, §18).

Entrada: JSONL com {"caso", "configuracao", "resposta"} (e opcionalmente
"repeticao"); outros campos são ignorados. Saídas:

- `itens.jsonl` (para os avaliadores): só `item` (id aleatório), `caso` e `resposta`,
  em ordem embaralhada; nenhum outro metadado;
- `chave.json` (só para o coordenador): item → configuração e repetição. É criada
  já com permissão 600 (`O_EXCL`: nunca sobrescreve uma chave existente);
- `autorreferencias.jsonl` (só para o coordenador): itens em que a resposta cita um
  fabricante ou modelo ("sou o Qwen…"), que podem quebrar o cegamento. A resposta
  **não é alterada**: o coordenador decide o que fazer e registra a decisão.

Uso: python -m scripts.cego entrada.jsonl --itens itens.jsonl --chave chave.json \\
        --autorreferencias autorreferencias.jsonl
"""

import argparse
import json
import os
import random
import re
import secrets
from pathlib import Path

# Nomes que identificam fabricante ou modelo (comparação sem caixa, palavra inteira).
AUTORREFERENCIAS = re.compile(
    r"\b(qwen|alibaba|gemma|gemini|google|mistral|llama|meta ai|maritaca|sabi[áa]|"
    r"nemotron|nvidia|openai|chatgpt|gpt-?\d|claude|anthropic|deepseek|phi-?\d|"
    r"modelo de linguagem|language model)\b",
    re.IGNORECASE,
)


def autorreferencias(texto: str) -> list[str]:
    return sorted({m.group(0).lower() for m in AUTORREFERENCIAS.finditer(texto)})


def cegar(
    registros: list[dict], sorteio: random.Random | None = None
) -> tuple[list[dict], dict, list[dict]]:
    sorteio = sorteio or random.SystemRandom()
    vistos: set[tuple] = set()
    ids: set[str] = set()
    itens, chave, marcados = [], {}, []
    for r in registros:
        identidade = (r["caso"], r["configuracao"], r.get("repeticao", 0))
        if identidade in vistos:
            raise ValueError(f"resposta repetida: {identidade}")
        vistos.add(identidade)
        while (item_id := secrets.token_hex(6)) in ids:
            pass
        ids.add(item_id)
        itens.append({"item": item_id, "caso": r["caso"], "resposta": r["resposta"]})
        chave[item_id] = {"configuracao": r["configuracao"], "repeticao": r.get("repeticao", 0)}
        if termos := autorreferencias(r["resposta"]):
            marcados.append({"item": item_id, "termos": termos})
    sorteio.shuffle(itens)
    return itens, chave, marcados


def escrever_protegido(caminho: Path, texto: str) -> None:
    """Cria o arquivo já com modo 600; recusa se ele existir."""
    fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)


def main() -> None:
    parser = argparse.ArgumentParser(description="Cegamento para a avaliação humana.")
    parser.add_argument("entrada", type=Path)
    parser.add_argument("--itens", type=Path, required=True)
    parser.add_argument("--chave", type=Path, required=True)
    parser.add_argument("--autorreferencias", type=Path, required=True)
    args = parser.parse_args()
    linhas = args.entrada.read_text(encoding="utf-8").splitlines()
    itens, chave, marcados = cegar([json.loads(linha) for linha in linhas if linha.strip()])
    escrever_protegido(args.chave, json.dumps(chave, ensure_ascii=False, indent=1))
    escrever_protegido(
        args.autorreferencias,
        "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in marcados),
    )
    with args.itens.open("x", encoding="utf-8") as f:
        f.writelines(json.dumps(i, ensure_ascii=False) + "\n" for i in itens)
    print(json.dumps({"itens": len(itens), "autorreferencias": len(marcados)}))


if __name__ == "__main__":
    main()
