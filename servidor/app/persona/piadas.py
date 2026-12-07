"""Piadas e curiosidades curadas (piadas.toml), escolhidas pelo servidor, sem o LLM.

Só as entradas com revisado = true entram na conversa (aprovadas pelo script
scripts/revisar.py). Sem nenhuma revisada, o robô diz que ainda está separando."""

import random
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

ARQUIVO = Path(__file__).parent / "piadas.toml"
TIPOS = ("piadas", "curiosidades")
LIMITE = 300
# Ditas quando ainda não há nenhuma revisada do tipo pedido.
SEM_REVISADAS = {
    "piadas": "Ainda estou escolhendo as minhas piadas. Daqui a pouco eu conto uma!",
    "curiosidades": "Ainda estou escolhendo as minhas curiosidades. Daqui a pouco eu conto uma!",
}

_listas: dict[str, tuple["Item", ...]] | None = None


class ListaInvalida(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    texto: str
    revisado: bool = False


def ler(caminho: Path = ARQUIVO) -> dict[str, tuple[Item, ...]]:
    """Lê e valida o arquivo: cada tipo é uma lista não vazia de [[tipo]] com texto
    curto e revisado (true ou false)."""
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ListaInvalida(f"{caminho}: TOML inválido: {e}") from None
    listas = {}
    for tipo in TIPOS:
        itens = dados.get(tipo)
        if not isinstance(itens, list) or not itens:
            raise ListaInvalida(f"{caminho}: [[{tipo}]] deve ter pelo menos uma entrada")
        validos = []
        for item in itens:
            texto = item.get("texto") if isinstance(item, dict) else None
            if not isinstance(texto, str) or not texto.strip() or len(texto) > LIMITE:
                raise ListaInvalida(f"{caminho}: {tipo}: cada texto deve ter até {LIMITE}")
            if not isinstance(item.get("revisado", False), bool):
                raise ListaInvalida(f"{caminho}: {tipo}: revisado deve ser true ou false")
            validos.append(Item(texto.strip(), item.get("revisado", False)))
        listas[tipo] = tuple(validos)
    return listas


def revisadas(tipo: str) -> list[str]:
    global _listas
    if _listas is None:
        _listas = ler()
    return [i.texto for i in _listas[tipo] if i.revisado]


def escolher(tipo: str, ja_ditas: Iterable[str] = ()) -> str:
    """Uma piada ou curiosidade revisada ao acaso, evitando as que aparecem em
    `ja_ditas` (as já contadas na sessão). Se todas já saíram, repete."""
    itens = revisadas(tipo)
    if not itens:
        return SEM_REVISADAS[tipo]
    ditas = " ".join(ja_ditas)
    novas = [i for i in itens if i not in ditas]
    return random.choice(novas or itens)
