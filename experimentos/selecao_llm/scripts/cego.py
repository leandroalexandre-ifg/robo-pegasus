"""Cegamento das respostas para a avaliação humana (E2, §18).

Entrada: JSONL com {"caso", "configuracao", "resposta"} (e opcionalmente
"repeticao"). Saída: `itens.jsonl` embaralhado, com um id aleatório por item e sem
nenhuma marca da configuração, e `chave.json` (id → configuração e repetição), que
fica só com o coordenador.

Uso: python -m scripts.cego entrada.jsonl --itens itens.jsonl --chave chave.json
"""

import argparse
import json
import random
import secrets
from pathlib import Path


def cegar(registros: list[dict], sorteio: random.Random | None = None) -> tuple[list, dict]:
    sorteio = sorteio or random.SystemRandom()
    ids: set[str] = set()
    itens, chave = [], {}
    for r in registros:
        while (item_id := secrets.token_hex(6)) in ids:
            pass
        ids.add(item_id)
        itens.append({"item": item_id, "caso": r["caso"], "resposta": r["resposta"]})
        chave[item_id] = {"configuracao": r["configuracao"], "repeticao": r.get("repeticao", 0)}
    sorteio.shuffle(itens)
    return itens, chave


def main() -> None:
    parser = argparse.ArgumentParser(description="Cegamento para a avaliação humana.")
    parser.add_argument("entrada", type=Path)
    parser.add_argument("--itens", type=Path, required=True)
    parser.add_argument("--chave", type=Path, required=True)
    args = parser.parse_args()
    linhas = args.entrada.read_text(encoding="utf-8").splitlines()
    itens, chave = cegar([json.loads(linha) for linha in linhas if linha.strip()])
    args.itens.write_text(
        "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in itens), encoding="utf-8"
    )
    args.chave.write_text(json.dumps(chave, ensure_ascii=False, indent=1), encoding="utf-8")
    args.chave.chmod(0o600)
    print(json.dumps({"itens": len(itens)}))


if __name__ == "__main__":
    main()
