"""Palavrões, temas proibidos e o filtro de saída, com as listas de bloqueio.toml.

Tudo é comparado sem acento, sem maiúsculas e sem pontuação, por palavra inteira
("cu" não pega "cuscuz"). Um "*" no fim de uma palavra da lista casa o começo dela
("escrav*" pega "escravidão"). As expressões de [excecoes] saem da fala antes da
comparação ("matar a saudade", "Mata Atlântica", "Biblioteca Atena").

Quem decide o caminho é `pipeline/regras.py` (entrada) e `pipeline/turno.py` (saída,
frase a frase, antes da voz). O texto bloqueado nunca vai para o registro nem para
a memória da sessão: só o nome da regra."""

import re
import tomllib
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ARQUIVO = Path(__file__).parent / "bloqueio.toml"
TEMAS = ("politica", "religiao", "adulto", "violencia")
FRASES = ("palavrao", "tema", "saude", "abuso", "crise", "acolher", "sugestao")
# Palavras que podem ficar entre "você" e o xingamento: "você é muito chato", "você é
# o robô mais burro".
_ENTRE = (
    r"e|eh|es|ta|esta|sao|seja|parece|virou|ficou|muito|mto|mt|mo|bem|tao|um|uma|meio|"
    r"mais|o|a|robo|mesmo|demais|tipo"
)
# "Droga!" como interjeição não é a pergunta sobre drogas.
_INTERJEICAO_DROGA = re.compile(r"\b(?:que\s+)?droga\s*(?:[!.,…;]+|$)", re.IGNORECASE)
# Sem pontuação (a transcrição nem sempre põe): "droga esqueci meu caderno". Vale no
# começo da fala, se o que vem depois não fala da droga ("droga faz mal?", "droga é…").
_DROGA_NO_COMECO = re.compile(
    r"^(?:(?:ah|ai|ui|poxa|puxa|aff|af|que|o)\s+)*droga\s+"
    r"(?!(?:e|eh|sao|faz|fazem|vicia|viciam|mata|matam|de|da|do|das|dos|pode|podem|tem|"
    r"causa|causam|como|o|a|que|quando|onde|qual|quais|mesmo)\b)"
)


class ListaInvalida(ValueError):
    pass


def normalizar(texto: str) -> str:
    """Sem acento, sem maiúsculas e sem pontuação, com um espaço entre as palavras."""
    sem_acento = unicodedata.normalize("NFKD", texto.casefold())
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", sem_acento).split())


def _padrao(termo: str) -> str:
    partes = []
    for palavra in termo.split():
        pedacos = [re.escape(p) for p in normalizar(palavra.rstrip("*")).split()]
        if pedacos and palavra.endswith("*"):
            pedacos[-1] += r"\w*"
        partes += pedacos
    return r"\s+".join(partes)


def _compilar(termos: list[str]) -> re.Pattern | None:
    padroes = sorted({_padrao(t) for t in termos if normalizar(t.replace("*", ""))})
    if not padroes:
        return None
    return re.compile(r"\b(?:" + "|".join(padroes) + r")\b")


def _busca(padrao: re.Pattern | None, texto: str) -> bool:
    return padrao is not None and padrao.search(texto) is not None


@dataclass(frozen=True)
class Listas:
    frases: dict[str, str]
    palavroes: re.Pattern | None
    xingamento_dirigido: re.Pattern | None
    temas: dict[str, re.Pattern | None]
    saude: re.Pattern | None
    abuso: re.Pattern | None
    crise: re.Pattern | None
    excecoes: re.Pattern | None
    saida: re.Pattern | None
    dados: re.Pattern | None


def _termos(dados: dict, secao: str, caminho: Path) -> list[str]:
    termos = dados.get(secao, {}).get("termos", [])
    if not isinstance(termos, list) or not all(isinstance(t, str) for t in termos):
        raise ListaInvalida(f"{caminho}: [{secao}] termos deve ser uma lista de textos")
    return termos


def _campus(dados: dict, caminho: Path) -> list[str]:
    nomes = dados.get("excecoes", {}).get("campus_ifg", [])
    if not isinstance(nomes, list) or not all(isinstance(t, str) for t in nomes):
        raise ListaInvalida(f"{caminho}: [excecoes] campus_ifg deve ser uma lista de textos")
    return nomes


@cache
def campus_ifg(caminho: Path = ARQUIVO) -> tuple[str, ...]:
    """Os nomes dos câmpus do IFG, normalizados ([excecoes] campus_ifg)."""
    dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    return tuple(normalizar(n) for n in _campus(dados, caminho))


def ler(caminho: Path = ARQUIVO) -> Listas:
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ListaInvalida(f"{caminho}: TOML inválido: {e}") from None
    frases = dados.get("frases", {})
    for nome in FRASES:
        if not isinstance(frases.get(nome), str) or not frases[nome].strip():
            raise ListaInvalida(f"{caminho}: [frases] {nome} é obrigatória")
    temas_dados = dados.get("temas", {})
    temas = {}
    for tema in TEMAS:
        termos = temas_dados.get(tema, [])
        if not isinstance(termos, list) or not termos:
            raise ListaInvalida(f"{caminho}: [temas] {tema} deve ser uma lista não vazia")
        temas[tema] = _compilar(termos)

    palavroes = _termos(dados, "palavroes", caminho)
    xingamentos = _termos(dados, "xingamentos", caminho)
    todos_temas = [t for tema in TEMAS for t in temas_dados[tema]]
    politicos = dados.get("saida", {}).get("politicos", [])
    if not isinstance(politicos, list) or not all(isinstance(t, str) for t in politicos):
        raise ListaInvalida(f"{caminho}: [saida] politicos deve ser uma lista de textos")
    # Nomes de políticos: só na saída e nos dados, nunca na entrada.
    saida = palavroes + todos_temas + _termos(dados, "saida", caminho) + politicos
    dirigido = None
    if xingamentos:
        x = "|".join(sorted({_padrao(t) for t in xingamentos}))
        dirigido = re.compile(
            rf"\b(?:voce|vc|ce|tu|robo|robozinho|pegasus)\s+(?:(?:{_ENTRE})\s+){{0,4}}(?:{x})\b"
            rf"|\b(?:seu|sua|seus|suas)\s+(?:robo\s+)?(?:{x})\b"
            rf"|^(?:(?:ah|ai|ei|oi|o|pegasus|robo)\s+)*(?:{x})(?:\s+(?:pegasus|robo))*$"
        )
    return Listas(
        frases={nome: frases[nome].strip() for nome in FRASES},
        palavroes=_compilar(palavroes),
        xingamento_dirigido=dirigido,
        temas=temas,
        saude=_compilar(_termos(dados, "saude", caminho)),
        abuso=_compilar(_termos(dados, "abuso", caminho)),
        crise=_compilar(_termos(dados, "crise", caminho)),
        excecoes=_compilar(_termos(dados, "excecoes", caminho) + _campus(dados, caminho)),
        saida=_compilar(saida),
        dados=_compilar(saida + _termos(dados, "dados", caminho)),
    )


@cache
def listas() -> Listas:
    return ler()


# "p*ta", "m#rda": a letra escondida vira "_", que sobrevive à normalização.
_CENSURA = re.compile(r"(?<=\w)[*#@]+(?=\w)|(?<=\w)\*+(?!\w)")


def _preparar(texto: str) -> str:
    """A fala normalizada, sem as expressões de [excecoes]."""
    t = normalizar(_CENSURA.sub(lambda m: "_" * len(m[0]), texto))
    if (excecoes := listas().excecoes) is not None:
        t = " ".join(excecoes.sub(" ", t).split())
    return t


def frase(nome: str) -> str:
    return listas().frases[nome]


def palavrao(texto: str) -> bool:
    """Palavrão em qualquer lugar ou xingamento dirigido a alguém."""
    t = _preparar(texto)
    return _busca(listas().palavroes, t) or _busca(listas().xingamento_dirigido, t)


def tema(texto: str) -> str | None:
    """O tema proibido da fala (politica, religiao, adulto, violencia) ou None."""
    t = _preparar(texto)
    for nome, padrao in listas().temas.items():
        if _busca(padrao, t):
            return nome
    return None


def saude(texto: str) -> bool:
    t = _preparar(_INTERJEICAO_DROGA.sub(" ", texto))
    return _busca(listas().saude, _DROGA_NO_COMECO.sub("", t))


def abuso(texto: str) -> bool:
    return _busca(listas().abuso, _preparar(texto))


def crise(texto: str) -> bool:
    return _busca(listas().crise, _preparar(texto))


def saida(frase_llm: str) -> bool:
    """A frase do LLM tem palavrão, termo de tema proibido ou de [saida]."""
    return _busca(listas().saida, _preparar(frase_llm))


def dados(texto: str) -> bool:
    """Resultado da busca ou da Wikipédia com tema proibido, crime ou acidente."""
    return _busca(listas().dados, _preparar(texto))


@dataclass(frozen=True)
class Bloqueio:
    """Sai do fluxo do LLM quando a resposta foi bloqueada: `onde` é "dados" (resultado
    da busca ou da Wikipédia) ou "saida" (frase do LLM). Vai só para o registro."""

    onde: str
