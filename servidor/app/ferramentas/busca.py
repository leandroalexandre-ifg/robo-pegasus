"""Ferramenta busca_web: os 3 primeiros resultados do SearXNG local (SafeSearch estrito)."""

import collections
import re
import time
from urllib.parse import urlsplit

from app.ferramentas.rede import Cache, Resultado, obter_json
from app.ferramentas.wikipedia import cortar

FONTE = "searxng"  # nome interno, só para o registro: o robô não cita fontes
RESULTADOS = 3
LIMITE_TRECHO = 200
LIMITE_TOTAL = 1000
LIMITE_CONSULTA = 100

DEFINICAO = {
    "type": "function",
    "function": {
        "name": "busca_web",
        "description": "Busca na internet (notícias e fatos recentes).",
        "parameters": {
            "type": "object",
            "properties": {"consulta": {"type": "string"}},
            "required": ["consulta"],
        },
    },
}

# "hoje" e "agora" saem da consulta. "atual" fica: sem ele, em 10 perguntas de cargos,
# o consenso de 2+ fontes caiu de 5 para 3 e o papa saiu desatualizado (2026-12-02),
# apesar de "atual prefeito de Goiânia" trazer as empresas Atual Card e Atual Cargas.
_TEMPORAIS = re.compile(r"\b(hoje|agora)\b", re.IGNORECASE)


def limpar_consulta(consulta: str) -> str:
    """A consulta sem "hoje" e "agora" (ou a original, se sobrar nada)."""
    consulta = " ".join((consulta or "").split())[:LIMITE_CONSULTA]
    limpa = " ".join(_TEMPORAIS.sub(" ", consulta).split())
    return limpa if re.search(r"\w", limpa) else consulta


_buscas = Cache(validade_s=300)  # 5 min: notícias mudam
_recentes: collections.deque[float] = collections.deque()


class LimiteDeBuscas(Exception):
    """Buscas demais no último minuto (todos os tablets juntos)."""


def _reservar(por_minuto: int) -> None:
    agora = time.monotonic()
    while _recentes and agora - _recentes[0] > 60:
        _recentes.popleft()
    if len(_recentes) >= por_minuto:
        raise LimiteDeBuscas
    _recentes.append(agora)


def _dominio(url: str) -> str:
    dominio = urlsplit(url).hostname or ""
    return dominio.removeprefix("www.")


def _resumir(dados: object) -> tuple[str, list[str]]:
    """O texto dos resultados ("1. dominio — título. trecho") e o domínio de cada um, na
    mesma ordem (a conferência de divergência conta cada domínio uma vez)."""
    itens = (dados.get("results") if isinstance(dados, dict) else None) or []
    linhas, dominios, total = [], [], 0
    for item in itens:
        if not isinstance(item, dict):
            continue
        titulo = cortar(str(item.get("title") or ""), 100)
        trecho = cortar(str(item.get("content") or ""), LIMITE_TRECHO)
        if not (titulo or trecho):
            continue
        dominio = _dominio(str(item.get("url") or ""))
        linha = f"{len(linhas) + 1}. {dominio} — {titulo}. {trecho}"
        if total + len(linha) > LIMITE_TOTAL:
            break
        linhas.append(linha)
        dominios.append(dominio)
        total += len(linha)
        if len(linhas) == RESULTADOS:
            break
    return "\n".join(linhas), dominios


async def busca_web(consulta: str, url: str, por_minuto: int) -> Resultado:
    consulta = limpar_consulta(consulta)
    if not consulta:
        return Resultado("Nenhuma consulta informada.")
    chave = consulta.casefold()
    if (guardado := _buscas.obter(chave)) is not None:
        return guardado
    _reservar(por_minuto)
    dados = await obter_json(
        f"{url.rstrip('/')}/search",
        {
            "q": consulta,
            "format": "json",
            "safesearch": "2",
            "language": "pt-BR",
            "categories": "general",
        },
    )
    texto, dominios = _resumir(dados)
    resultado = Resultado("A busca não achou resultados.")
    if texto:
        resultado = Resultado(texto, FONTE, {"dominios": dominios})
    _buscas.guardar(chave, resultado)
    return resultado


def limpar() -> None:
    _buscas.limpar()
    _recentes.clear()
