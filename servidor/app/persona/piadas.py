"""Piadas e curiosidades curadas (piadas.toml), escolhidas pelo servidor, sem o LLM."""

import random
import tomllib
from collections.abc import Iterable
from pathlib import Path

ARQUIVO = Path(__file__).parent / "piadas.toml"
TIPOS = ("piadas", "curiosidades")
LIMITE = 300

_listas: dict[str, tuple[str, ...]] | None = None


class ListaInvalida(ValueError):
    pass


def ler(caminho: Path = ARQUIVO) -> dict[str, tuple[str, ...]]:
    """Lê e valida o arquivo: cada tipo é uma lista não vazia de textos curtos."""
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ListaInvalida(f"{caminho}: TOML inválido: {e}") from None
    listas = {}
    for tipo in TIPOS:
        itens = dados.get(tipo)
        if not isinstance(itens, list) or not itens:
            raise ListaInvalida(f"{caminho}: {tipo!r} deve ser uma lista não vazia")
        for item in itens:
            if not isinstance(item, str) or not item.strip() or len(item) > LIMITE:
                raise ListaInvalida(f"{caminho}: {tipo}: cada item é um texto de até {LIMITE}")
        listas[tipo] = tuple(i.strip() for i in itens)
    return listas


def escolher(tipo: str, ja_ditas: Iterable[str] = ()) -> str:
    """Uma piada ou curiosidade ao acaso, evitando as que aparecem em `ja_ditas`
    (as respostas do robô na memória da sessão). Se todas já saíram, repete."""
    global _listas
    if _listas is None:
        _listas = ler()
    ditas = " ".join(ja_ditas)
    itens = _listas[tipo]
    novas = [i for i in itens if i not in ditas]
    return random.choice(novas or itens)
