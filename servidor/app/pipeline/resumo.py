"""Resumo do câmpus: "o que você sabe do câmpus Inhumas?", "me fala do câmpus".

Fala só dos cursos (desde 2026-12-16), montada pelo servidor, sem o LLM: os fatos
revisados com `resumo = true` (fatos.toml ou fatos_manuais.toml), na ordem dos arquivos.
Sem gastos: o gasto só aparece quando a pergunta é sobre dinheiro (transparência). É a
exceção ao limite de 2 frases (até MAX_FRASES) e pode passar dos 16,5 s de áudio.

Sem fato aprovado, fica a frase de "ainda não sei", sem inventar. A mesma pergunta para
outra unidade (Reitoria, Anápolis, outro câmpus) recebe o aviso de que as informações são
só do câmpus padrão.
"""

import asyncio
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app import conhecimento, transparencia
from app.config import Config
from app.persona import bloqueio
from app.pipeline import transparencia as gastos

MAX_FRASES = 4
SEM_FATO = "Isso eu ainda não sei. Você pode perguntar na recepção do câmpus."

_PEDIDO = (
    r"(o que (voce|vc|ce|tu) (sabe|conhece|pode me (falar|contar|dizer))"
    r"|o que (voce|vc|ce) (me )?(fala|conta|diz)"
    r"|(me )?(fala|fale|conta|conte|diz|diga|explica|explique|apresenta|apresente)"
    r"( pra mim| para mim)?"
    r"|quero (saber|conhecer))"
    r"( um pouco| mais| tudo)?"
    r"( (sobre|do|da|de|desse|deste|dessa|desta|no|na))?"
    r"( (o|a|esse|este|essa|esta|nosso|nossa))?"
)


@cache
def _padrao() -> re.Pattern:
    nomes = {*bloqueio.campus_ifg()}
    nomes |= {a for u in transparencia.definicoes().unidades for a in u.apelidos}
    nome = "|".join(re.escape(n) for n in sorted(nomes, key=len, reverse=True))
    campus = r"(campus|campos|campi)"
    alvo = (
        rf"((ifg|instituto federal)( {campus})?( (de |do )?({nome}|daqui))"
        rf"|{campus}( do ifg)?( (de |do )?({nome}|daqui))?( do ifg)?"
        r"|reitoria( do ifg)?)"
    )
    return re.compile(rf"^(pegasus )?{_PEDIDO} {alvo}( pegasus)?$")


def pede(simples: str) -> bool:
    """A fala (já normalizada) é a pergunta ampla sobre o câmpus ou outra unidade."""
    return bool(_padrao().match(simples))


def fatos_do_resumo(pasta: Path | None = None) -> list[str]:
    """Os fatos revisados com `resumo = true`, na ordem dos arquivos."""
    return [f.texto for f in conhecimento.ler(pasta) if f.resumo]


def montar(fatos: list[str]) -> str:
    return " ".join(fatos) if fatos else SEM_FATO


@dataclass(frozen=True)
class Resposta:
    texto: str
    ok: bool  # havia algo para dizer além do aviso


def _responder(texto: str, config: Config, pasta: Path | None = None) -> Resposta:
    simples = bloqueio.normalizar(texto)
    definicoes = transparencia.definicoes(config.transparencia_pasta)
    unidade = gastos.escopo(simples, definicoes)
    padrao = definicoes.padrao
    if unidade is not None and unidade.codigo == padrao.codigo:
        texto = montar(fatos_do_resumo(pasta))
        return Resposta(texto, texto != SEM_FATO)
    return Resposta(f"Por enquanto eu tenho informações só do {padrao.nome}.", False)


async def responder(texto: str, config: Config) -> Resposta:
    """O resumo, com a leitura da base fora do loop de eventos."""
    return await asyncio.to_thread(_responder, texto, config)
