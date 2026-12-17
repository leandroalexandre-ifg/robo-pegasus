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


# Problema com a própria bolsa ou auxílio ("por que eu não recebi minha bolsa?",
# "Porque cortar o meu auxílio", como o Whisper ouve): bolsa ou auxílio, alguém (eu,
# meu, minha…) e um verbo de problema, em qualquer ordem; vai sempre para a CAE com o
# nome completo, sem o LLM. "Bolsa" sozinha também é a de carregar coisas.
CAE_BOLSA = "a Coordenação de Assistência Estudantil (CAE)"
_BOLSA = re.compile(r"\b(bolsas?|auxili\w*|ausili\w*)\b")
_DA_PESSOA = re.compile(
    r"\b(eu|meu|minha|meus|minhas|mim|me|recebi|recebo|ganhei|ganho|vou receber)\b"
)
_PROBLEMA = re.compile(
    r"\b(receb\w*|pag\w*|caiu|cai|caem|atras\w*|deposit\w*|cort\w*|sumi\w*|"
    r"suspens\w*|suspend\w*|cancel\w*|parou|parad\w*|veio|vem|quando)\b"
)


def problema_de_bolsa(simples: str) -> bool:
    """ "Por que eu não recebi minha bolsa?", "meu auxílio está atrasado"."""
    return bool(_BOLSA.search(simples) and _DA_PESSOA.search(simples) and _PROBLEMA.search(simples))


def setor(texto: str) -> str | None:
    t = normalizar(texto)
    if problema_de_bolsa(t):
        return CAE_BOLSA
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
