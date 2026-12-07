"""A quem encaminhar um pedido que o robô não resolve (encaminhamento.toml)."""

import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app.persona.bloqueio import _compilar, normalizar

ARQUIVO = Path(__file__).parent / "encaminhamento.toml"


@dataclass(frozen=True)
class Encaminhamentos:
    frases: dict[str, str]
    setores: tuple[tuple[str, re.Pattern], ...]


@cache
def ler(caminho: Path = ARQUIVO) -> Encaminhamentos:
    dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    setores = tuple((s["setor"], _compilar(s["termos"])) for s in dados["setores"])
    return Encaminhamentos(dict(dados["frases"]), setores)


def setor(texto: str) -> str | None:
    t = normalizar(texto)
    for nome, padrao in ler().setores:
        if padrao is not None and padrao.search(t):
            return nome
    return None


def frase(nome: str, **campos) -> str:
    return ler().frases[nome].format(**campos)


def resposta(texto: str) -> str | None:
    """ "Para isso, procure a CORAE." ou None se a fala não é de nenhum setor."""
    if (nome := setor(texto)) is None:
        return None
    return frase("encaminhar", setor=nome)
