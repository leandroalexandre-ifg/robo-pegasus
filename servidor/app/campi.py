"""As unidades do IFG que o robô reconhece na fala: os 14 câmpus e a Reitoria.

Isonomia (2026-12-17): nenhum câmpus é o padrão. Pergunta sobre "o câmpus" sem nome
(cursos ou gastos) recebe "De qual câmpus?"; a unidade dita fica como a da conversa
(as continuações seguem com ela). Toda lista de câmpus falada vai em ordem alfabética.
"""

import re
from dataclasses import dataclass
from functools import cache

from app.persona import bloqueio

DE_QUAL = "De qual câmpus?"


@dataclass(frozen=True)
class Unidade:
    chave: str  # nome normalizado ("goiania oeste"), como vem na fala
    nome: str  # como é dito ("câmpus Goiânia Oeste", "Reitoria")
    artigo: str = "o"

    @property
    def o(self) -> str:
        """ "o câmpus Anápolis", "a Reitoria"."""
        return f"{self.artigo} {self.nome}"

    @property
    def do(self) -> str:
        """ "do câmpus Anápolis", "da Reitoria"."""
        return f"d{self.artigo} {self.nome}"

    @property
    def campus(self) -> bool:
        return self.nome.startswith("câmpus ")

    @property
    def curto(self) -> str:
        """O nome sem "câmpus" ("Goiânia Oeste")."""
        return self.nome.removeprefix("câmpus ")


# Os 14 câmpus, como são ditos (os mesmos de persona/bloqueio.toml, [excecoes]
# campus_ifg; o teste confere).
NOMES = (
    "Águas Lindas",
    "Anápolis",
    "Aparecida de Goiânia",
    "Cidade de Goiás",
    "Formosa",
    "Goiânia",
    "Goiânia Oeste",
    "Inhumas",
    "Itumbiara",
    "Jataí",
    "Luziânia",
    "Senador Canedo",
    "Uruaçu",
    "Valparaíso",
)
REITORIA = Unidade("reitoria", "Reitoria", "a")
# Outras formas de dizer (normalizadas) → chave.
_APELIDOS = {"campos inhumas": "inhumas", "valparaiso de goias": "valparaiso"}


@cache
def todas() -> tuple[Unidade, ...]:
    campus = tuple(Unidade(bloqueio.normalizar(n), f"câmpus {n}") for n in NOMES)
    return (*campus, REITORIA)


@cache
def _padrao() -> re.Pattern:
    formas = {u.chave for u in todas()} | set(_APELIDOS)
    alternativas = "|".join(re.escape(f) for f in sorted(formas, key=len, reverse=True))
    return re.compile(rf"\b({alternativas})\b")


def por_chave(chave: str) -> Unidade | None:
    return next((u for u in todas() if u.chave == chave), None)


def encontrar(simples: str) -> Unidade | None:
    """A unidade dita na fala já normalizada ("goiania oeste" antes de "goiania"), ou
    None se ela não diz nenhuma."""
    if m := _padrao().search(simples):
        return por_chave(_APELIDOS.get(m[1], m[1]))
    return None


# "Aqui", "daqui", "neste câmpus", "nesse câmpus": o câmpus onde o robô está.
_DAQUI = re.compile(
    r"\b(?:aqui|daqui|(?:neste|nesse|deste|desse|este|esse|nesta|nessa) (?:campus|campos))\b"
)


def e_daqui(simples: str) -> bool:
    """A fala (normalizada) aponta o câmpus onde o robô está."""
    return _DAQUI.search(simples) is not None


def do_nome(valor: str) -> "Unidade | None":
    """A unidade pelo nome ("Goiânia Oeste", "câmpus Inhumas") ou pela chave."""
    simples = bloqueio.normalizar(valor)
    return por_chave(simples) or encontrar(simples)


def ordenar(unidades) -> list:
    """Em ordem alfabética, sem diferenciar acentos (Águas Lindas antes de Anápolis)."""
    return sorted(unidades, key=lambda u: bloqueio.normalizar(getattr(u, "nome", u)))


def lista_falada(itens: list[str]) -> str:
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def sem_informacao(unidade: Unidade) -> str:
    """ "Ainda não tenho informações sobre o câmpus Formosa." """
    return f"Ainda não tenho informações sobre {unidade.o}."
