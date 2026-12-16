"""Revisão pelo terminal das listas que só valem depois de aprovadas.

    python -m scripts.revisar piadas
    python -m scripts.revisar curiosidades
    python -m scripts.revisar fatos               # todas as fontes
    python -m scripts.revisar fatos --fonte campus
    python -m scripts.revisar fatos --listar      # só mostra as pendências
    python -m scripts.revisar fornecedores        # empresas que o robô pode citar

Para cada entrada com revisado = false: [a]provar, [e]ditar (o texto novo já fica
aprovado), [d]escartar, [p]ular ou [s]air. O arquivo é salvo depois de cada decisão.
Um fato descartado vai para `descartados` no topo do fatos.toml e o coletor não o
traz de volta; uma piada descartada sai do arquivo. Nos fornecedores, o texto é o
nome falado: edite para tirar "LTDA" e siglas difíceis; um CNPJ descartado nunca é
citado nem volta à lista.

Piadas, curiosidades e fatos rodam onde estiver o arquivo (no Mac, antes do commit). Os
fornecedores ficam fora do Git, no servidor (~/.local/state/robo-pegasus/
fornecedores.toml ou PEGASUS_TRANSPARENCIA_FORNECEDORES): revise lá, depois da coleta
semanal, sem commit. Depois de revisar, reinicie a API para valer.
"""

import argparse
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app import toml_simples
from app.config import caminho_fornecedores

SERVIDOR = Path(__file__).resolve().parent.parent
PIADAS = SERVIDOR / "app" / "persona" / "piadas.toml"
CONHECIMENTO = SERVIDOR / "dados" / "conhecimento"
# Fora do Git (PEGASUS_TRANSPARENCIA_FORNECEDORES): a coleta semanal acrescenta empresas.
FORNECEDORES = caminho_fornecedores()
# Campos que o revisor vê, além do texto.
DETALHES = ("tema", "resumo", "url", "data_coleta", "id", "razao_social", "alerta")
# Listas em que o descartado vai para `descartados` (o coletor não o traz de volta).
COM_DESCARTADOS = ("fatos", "fornecedores")


@dataclass
class Lista:
    """Um arquivo e a lista de tabelas dele que está sendo revisada."""

    caminho: Path
    tabela: str

    def ler(self) -> dict:
        return tomllib.loads(self.caminho.read_text(encoding="utf-8"))

    def salvar(self, dados: dict) -> None:
        tabelas = {k: v for k, v in dados.items() if _e_tabela(v)}
        topo = {k: v for k, v in dados.items() if not _e_tabela(v)}
        cab = toml_simples.cabecalho(self.caminho)
        toml_simples.escrever(self.caminho, tabelas, topo, cab)


def _nome(caminho: Path) -> str:
    return str(caminho.relative_to(SERVIDOR)) if caminho.is_relative_to(SERVIDOR) else str(caminho)


def _e_tabela(valor) -> bool:
    return isinstance(valor, list) and bool(valor) and all(isinstance(x, dict) for x in valor)


def listas(alvo: str, fonte: str | None = None) -> list[Lista]:
    if alvo in ("piadas", "curiosidades"):
        return [Lista(PIADAS, alvo)]
    if alvo == "fornecedores":
        return [Lista(FORNECEDORES, "fornecedores")] if FORNECEDORES.exists() else []
    pastas = (
        [CONHECIMENTO / fonte] if fonte else sorted(p for p in CONHECIMENTO.iterdir() if p.is_dir())
    )
    return [
        Lista(pasta / nome, "fatos")
        for pasta in pastas
        for nome in ("fatos_manuais.toml", "fatos.toml")
        if (pasta / nome).exists()
    ]


def pendentes(dados: dict, tabela: str) -> list[int]:
    return [
        i
        for i, item in enumerate(dados.get(tabela, []))
        if not item.get("revisado") and str(item.get("texto", "")).strip()
    ]


def revisar(lista: Lista, perguntar: Callable[[str], str] = input, mostrar=print) -> bool:
    """Revisa as pendências de uma lista; devolve False se o revisor pediu para sair."""
    dados = lista.ler()
    fila = pendentes(dados, lista.tabela)
    if not fila:
        return True
    mostrar(f"\n{_nome(lista.caminho)} [{lista.tabela}]: {len(fila)} pendentes")
    removidos = 0
    for n, i in enumerate(fila, 1):
        item = dados[lista.tabela][i - removidos]
        detalhes = ", ".join(f"{k}: {item[k]}" for k in DETALHES if item.get(k))
        mostrar(f"\n({n}/{len(fila)}) {item['texto']}")
        if detalhes:
            mostrar(f"    {detalhes}")
        while True:
            escolha = perguntar("[a]provar, [e]ditar, [d]escartar, [p]ular, [s]air: ").strip()
            escolha = escolha[:1].lower()
            if escolha in ("a", "e", "d", "p", "s"):
                break
        if escolha == "s":
            return False
        if escolha == "p":
            continue
        if escolha == "a":
            item["revisado"] = True
        elif escolha == "e":
            novo = perguntar("Texto novo (vazio mantém): ").strip()
            if novo:
                item["texto"] = novo
            item["revisado"] = True
        elif escolha == "d":
            del dados[lista.tabela][i - removidos]
            removidos += 1
            if lista.tabela in COM_DESCARTADOS and item.get("id"):
                dados["descartados"] = [*dados.get("descartados", []), item["id"]]
        lista.salvar(dados)
    return True


def main() -> None:
    p = argparse.ArgumentParser(
        description="Revisa piadas, curiosidades, fatos e fornecedores pendentes."
    )
    p.add_argument("alvo", choices=("piadas", "curiosidades", "fatos", "fornecedores"))
    p.add_argument("--fonte", help="só esta fonte (pasta em dados/conhecimento/)")
    p.add_argument("--listar", action="store_true", help="só lista as pendências")
    args = p.parse_args()
    alvos = listas(args.alvo, args.fonte)
    if args.listar:
        total = 0
        for lista in alvos:
            dados = lista.ler()
            fila = pendentes(dados, lista.tabela)
            total += len(fila)
            for i in fila:
                print(f"{_nome(lista.caminho)}: {dados[lista.tabela][i]['texto']}")
        print(f"{total} pendentes", file=sys.stderr)
        return
    for lista in alvos:
        if not revisar(lista):
            break


if __name__ == "__main__":
    main()
