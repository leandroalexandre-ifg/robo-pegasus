"""Perguntas sobre o próprio Pegasus e as respostas fixas de identidade.toml.

`tipo` diz qual resposta a fala pede: criadores, nome (de onde vem o nome), quem_sou
(quem é, como se chama), menu (o que sabe fazer) ou privacidade (gravação e voz)."""

import re
import tomllib
from functools import cache
from pathlib import Path

from app.persona.bloqueio import normalizar

ARQUIVO = Path(__file__).parent / "identidade.toml"
TIPOS = ("criadores", "nome", "quem_sou", "menu", "privacidade")
_VOCE = r"(?:voce|vc|tu|ce)"
_CRIAR = (
    r"(?:criou|criaram|fez|fizeram|construiu|construiram|programou|programaram|inventou|"
    r"inventaram|desenvolveu|desenvolveram|montou|montaram|projetou|projetaram)"
)
# "gravidade", "grave" e "gravata" não são gravação.
_GRAVAR = r"grav(?:ando|a|ar|ou|ada|ado|adas|ados|acao|acoes|am|ei|o|aram)"
# Na ordem em que são testados: "qual é o seu nome?" é quem_sou; "por que você se
# chama Pegasus?" é nome.
_PADROES = {
    "criadores": (
        rf"\bquem\b.*\b(?:te|o|lhe)\s+{_CRIAR}\b",
        rf"\bquem\b.*\b{_CRIAR}\s+(?:{_VOCE}|o pegasus|esse robo|este robo)\b",
        r"\b(?:seus?|teus?)\s+criador(?:es|a|as)?\b",
        r"\bcriador(?:es)?\s+(?:do pegasus|desse robo|deste robo)\b",
        r"\b(?:seu|teu)\s+dono\b",
        # "vc foi feito por quem", "você foi criado por quem?", "te criou quem?"
        r"\b(?:feit|criad|construid|programad|inventad|desenvolvid|montad|projetad)[oa]s?\s+"
        r"(?:por|pelo|pela)\s+quem\b",
        rf"\b(?:te|o)\s+{_CRIAR}\s+quem\b",
    ),
    "nome": (
        rf"\b(?:por que|porque|pq)\b.*\b(?:{_VOCE} se chama|te chama\w*|te deram (?:esse|o) nome|"
        r"(?:seu|teu) nome|esse nome)\b",
        r"\bde onde (?:vem|veio)\s+(?:o\s+)?(?:seu|teu|esse)\s+nome\b",
        r"\bsignifica\w*\s+(?:o\s+)?(?:pegasus|pegaso|seu nome|teu nome)\b",
        r"\bsignificado do (?:seu|teu) nome\b",
        r"\b(?:o que|quem)\s+(?:e|eh|foi)\s+(?:o\s+|um\s+)?pegaso\b",
    ),
    "quem_sou": (
        rf"\b(?:quem|o que)\s+(?:e|eh|es)\s+{_VOCE}\b",
        rf"\b{_VOCE}\s+e\s+o\s+que\b",
        rf"\b{_VOCE}\s+e\s+(?:um|uma)\s+robo\b",
        # "você é uma pessoa de verdade?", "vc é humano?", "você é real?": a resposta
        # fixa diz que é um robô. "Você é uma pessoa legal" não entra (fim da fala).
        rf"\b{_VOCE}\s+(?:e|eh|es)\s+(?:(?:um|uma)\s+)?(?:pessoa|gente|humano|humana|"
        r"ser humano|menino|menina|homem|mulher)(?:\s+(?:de verdade|real|mesmo|ou robo|"
        r"ou um robo|ou maquina|ou uma maquina))?$",
        rf"\b{_VOCE}\s+(?:e|eh|es)\s+(?:de verdade|real|vivo|viva)$",
        rf"\b{_VOCE}\s+(?:esta|ta)\s+viv[oa]$",
        r"\b(?:robo|maquina)\s+ou\s+(?:uma\s+)?(?:pessoa|gente|humano|humana)\b",
        r"\b(?:pessoa|gente|humano|humana)\s+ou\s+(?:um\s+|uma\s+)?(?:robo|maquina)\b",
        r"\bse apresent\w*\b",
        r"\bqual\s+(?:e\s+)?(?:o\s+)?(?:seu|teu)\s+nome\b",
        rf"\bcomo\s+(?:{_VOCE}\s+)?se\s+chama\b",
        r"\b(?:quem|o que)\s+(?:e|eh)\s+(?:o\s+)?pegasus\b",
        rf"\bde onde\s+{_VOCE}\s+(?:e|eh|veio|vem)\b",
    ),
    "menu": (
        rf"\bo que\s+{_VOCE}\s+(?:sabe|consegue|pode)\s+fazer\b",
        rf"\b{_VOCE}\s+sabe\s+fazer\s+o\s+que\b",
        rf"\bo que\s+{_VOCE}\s+faz$",
        r"^(?:pegasus\s+)?(?:me\s+)?ajud[ae](?:\s+(?:por favor|pegasus|ai|aqui))*$",
        rf"\b(?:como|em que|no que)\s+(?:{_VOCE}\s+)?(?:pode|consegue)\s+me\s+ajudar\b",
        rf"^(?:pegasus\s+)?(?:{_VOCE}\s+)?(?:pode|consegue)\s+me\s+ajudar(?:\s+pegasus)?$",
        r"\bquais\s+(?:sao\s+)?(?:as\s+)?(?:suas|tuas)\s+(?:funcoes|habilidades|funcionalidades)\b",
        rf"\bo que\s+da\s+(?:pra|para)\s+fazer\s+com\s+{_VOCE}\b",
        r"\bo que\s+(?:eu\s+)?(?:posso|da pra|da para)\s+(?:te\s+)?pergunt\w*\b",
        rf"\b(?:pra|para)\s+que\s+{_VOCE}\s+serve\b",
        rf"\bquais\s+coisas\s+{_VOCE}\s+sabe\s+fazer\b",
    ),
    "privacidade": (
        rf"\b(?:{_VOCE}|a gente|minha voz|conversa|eu falo)\b.*\b{_GRAVAR}\b",
        rf"\b{_GRAVAR}\b.*\b(?:{_VOCE}|minha voz|conversa|eu falo|a gente)\b",
        rf"^(?:{_VOCE}\s+)?(?:esta|ta)\s+{_GRAVAR}$",
        rf"\bo que\s+{_VOCE}\s+faz\s+com\s+(?:a\s+)?minha\s+voz\b",
        r"\bminha voz\b.*\b(?:salva|guardada|gravada|vai|fica|e salva)\b",
        r"\bpara onde vai\s+(?:a\s+)?minha voz\b",
        rf"\b{_VOCE}\s+(?:guarda|salva|armazena|manda|envia)\b.*"
        r"\b(?:voz|conversa\w*|que eu falo|que eu digo)\b",
        r"\b(?:me\s+)?espion\w*\b",
        r"\bprivacidade\b",
        r"\b(?:ouvindo|escutando|escuta|ouve)\b.*\b(?:tempo todo|tudo|o que a gente)\b",
        r"\balguem\s+(?:ouve|escuta)\b.*\b(?:falo|digo|voce)\b",
    ),
}
_COMPILADOS = {tipo: [re.compile(p) for p in padroes] for tipo, padroes in _PADROES.items()}


class IdentidadeInvalida(ValueError):
    pass


def ler(caminho: Path = ARQUIVO) -> dict[str, str]:
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise IdentidadeInvalida(f"{caminho}: TOML inválido: {e}") from None
    for tipo in TIPOS:
        if not isinstance(dados.get(tipo), str) or not dados[tipo].strip():
            raise IdentidadeInvalida(f"{caminho}: o texto {tipo!r} é obrigatório")
    return {tipo: dados[tipo].strip() for tipo in TIPOS}


@cache
def textos() -> dict[str, str]:
    return ler()


def tipo(texto: str) -> str | None:
    """Qual resposta de identidade a fala pede, ou None."""
    t = normalizar(texto)
    for nome, padroes in _COMPILADOS.items():
        if any(p.search(t) for p in padroes):
            return nome
    return None


def resposta(texto: str) -> str | None:
    if (nome := tipo(texto)) is None:
        return None
    return textos()[nome]
