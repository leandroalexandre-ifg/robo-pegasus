"""Compara, no servidor, as respostas que cada fonte da busca dá à mesma pergunta.

O LLM só extrai de cada resultado uma resposta curta ("Emmanuel Macron", "5,41
reais"); quem decide se elas divergem é o código daqui, por regra fixa:

- respostas vazias ("", "não informa") não contam;
- duas respostas são a mesma quando, se as duas têm números, os números são os mesmos
  (5,41 e 5.41 contam igual); senão, quando as palavras de uma estão todas na outra
  ("Macron" e "Emmanuel Macron, desde 2017");
- fontes do mesmo domínio contam uma vez;
- há divergência só quando 2 ou mais fontes dão respostas diferentes (2 grupos ou mais).

Com divergência, a Wikipédia desempata quando a resposta dela coincide com um dos
grupos (llm._conferir)."""

import re
from dataclasses import dataclass

from app.ferramentas.atualidade import _normalizar

_SEM_RESPOSTA = re.compile(
    r"^(|-|nenhuma?|nada|sem resposta|nao (informa|responde|diz|menciona|sei)\w*.*)$"
)
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
_PALAVRA = re.compile(r"[a-z]+")
_VAZIAS = frozenset(
    "a o as os de da do das dos e em no na nos nas um uma uns umas que ao aos por para "
    "com sr sra atual atualmente hoje desde ate cerca aproximadamente quase mais "
    "menos".split()
)


@dataclass
class Grupo:
    resposta: str  # a primeira forma vista, para o log
    fontes: list[str]


def _numeros(texto: str) -> frozenset[str]:
    return frozenset(re.sub(r"[.,]", "", n).lstrip("0") or "0" for n in _NUMERO.findall(texto))


def _palavras(texto: str) -> frozenset[str]:
    return frozenset(p for p in _PALAVRA.findall(texto) if p not in _VAZIAS)


def sem_resposta(resposta: str) -> bool:
    return bool(_SEM_RESPOSTA.match(_normalizar(resposta).strip(" .")))


def mesma(a: str, b: str) -> bool:
    """As duas respostas dizem a mesma coisa (pela regra do módulo)."""
    a, b = _normalizar(a), _normalizar(b)
    na, nb = _numeros(a), _numeros(b)
    if na and nb:
        return na == nb
    pa, pb = _palavras(a), _palavras(b)
    return bool(pa and pb) and (pa <= pb or pb <= pa)


def agrupar(respostas: list[tuple[str, str]]) -> list[Grupo]:
    """(fonte, resposta) → grupos de respostas iguais, sem as vazias e sem repetir
    fonte (a primeira resposta de cada fonte vale)."""
    grupos: list[Grupo] = []
    vistas: set[str] = set()
    for fonte, resposta in respostas:
        if fonte in vistas or sem_resposta(resposta):
            continue
        vistas.add(fonte)
        for grupo in grupos:
            if mesma(grupo.resposta, resposta):
                grupo.fontes.append(fonte)
                break
        else:
            grupos.append(Grupo(resposta.strip(), [fonte]))
    return grupos


def divergem(grupos: list[Grupo]) -> bool:
    """2 ou mais fontes com respostas diferentes."""
    return len(grupos) >= 2


def desempate(grupos: list[Grupo], resposta_wikipedia: str) -> Grupo | None:
    """O grupo com que a Wikipédia concorda, se houver um só."""
    if sem_resposta(resposta_wikipedia):
        return None
    iguais = [g for g in grupos if mesma(g.resposta, resposta_wikipedia)]
    return iguais[0] if len(iguais) == 1 else None
