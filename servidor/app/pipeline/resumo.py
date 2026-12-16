"""Resumo do câmpus e os cursos: "o que você sabe do câmpus Inhumas?", "me fala do câmpus".

O resumo é curto (~6 s de áudio) e termina com "Quer saber quais?". Na janela de
conversa, "sim"/"quais?"/"quero" pergunta "Técnicos, EJA ou graduação?", e a escolha dá
a lista (até ~8 s); "não" encerra a conversa como uma despedida (sessao.py). "Quais os
cursos técnicos?" dá a lista a qualquer momento. Tudo dito pelo servidor, sem o LLM e
sem gastos (o gasto só quando a pergunta é sobre dinheiro), com as frases aprovadas de
persona/cursos.toml.

A mesma pergunta para outra unidade (Reitoria, Anápolis, outro câmpus) recebe o aviso de
que as informações são só do câmpus padrão.
"""

import asyncio
import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app import transparencia
from app.config import Config
from app.persona import bloqueio
from app.pipeline import transparencia as gastos

ARQUIVO = Path(__file__).resolve().parent.parent / "persona" / "cursos.toml"
LISTAS = ("tecnicos", "eja", "graduacao")


@cache
def textos(arquivo: Path = ARQUIVO) -> dict[str, str]:
    dados = tomllib.loads(arquivo.read_text(encoding="utf-8"))
    faltam = [c for c in ("resumo", "pergunta", *LISTAS) if not str(dados.get(c, "")).strip()]
    if faltam:
        raise ValueError(f"{arquivo}: faltam {', '.join(faltam)}")
    return {c: str(v) for c, v in dados.items()}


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


# Continuação depois do resumo: aceitar, recusar ou escolher a lista.
_ACEITE = frozenset(
    "pegasus sim quais sao eles quero saber pode ser falar fala claro manda conta ok "
    "beleza uhum aham isso por favor me diz diga pra mim la entao".split()
)
_RECUSA = frozenset("pegasus nao quero precisa agora obrigado obrigada brigado valeu".split())
_EJA = re.compile(r"\b(eja|e ja|jovens e adultos|panificacao)\b")
_TECNICOS = re.compile(r"\btecnicos?\b|\bintegrados?\b|\bensino medio\b")
_GRADUACAO = re.compile(r"\b(graduac\w*|superior(es)?|faculdades?|bacharelados?)\b")
_PERGUNTA_ESPECIFICA = re.compile(r"\b(quanto|dura|tempo|onde|quando|como|horario|turno)\b")
# "Quais (são) os cursos técnicos?", a qualquer momento.
_QUAIS_CURSOS = re.compile(r"^(pegasus )?(quais|que|qual)\b.*\b(cursos?|graduac\w*)\b")


def _escolha(simples: str) -> str | None:
    if _PERGUNTA_ESPECIFICA.search(simples):
        return None
    if _EJA.search(simples):
        return "eja"
    if _GRADUACAO.search(simples):
        return "graduacao"
    if _TECNICOS.search(simples):
        return "tecnicos"
    return None


def _no_menu(anterior: str) -> bool:
    """A última resposta do robô foi o resumo ou a pergunta "Técnicos, EJA ou graduação?"."""
    t = textos()
    return bloqueio.normalizar(anterior) in {
        bloqueio.normalizar(t["resumo"]),
        bloqueio.normalizar(t["pergunta"]),
    }


def _so_inhumas(simples: str) -> bool:
    return gastos.escopo(simples, transparencia.definicoes()) == transparencia.definicoes().padrao


def lista(simples: str, anterior: str = "", na_conversa: bool = False) -> str | None:
    """O que dizer sobre os cursos ("pergunta", "tecnicos", "eja", "graduacao"); None se
    a fala não é sobre eles. A continuação ("sim", "técnicos") só vale na janela de
    conversa, logo depois do resumo ou da pergunta."""
    if _QUAIS_CURSOS.match(simples) and _so_inhumas(simples):
        if (escolha := _escolha(simples)) is not None:
            return escolha
    if not (na_conversa and _no_menu(anterior)) or len(simples.split()) > 6:
        return None
    if (escolha := _escolha(simples)) is not None:
        return escolha
    palavras = simples.split()
    if palavras and all(p in _ACEITE for p in palavras):
        return "pergunta"
    return None


def recusa(texto: str, anterior: str) -> bool:
    """ "Não" logo depois de "Quer saber quais?" (ou da pergunta): encerra a conversa."""
    palavras = bloqueio.normalizar(texto).split()
    return "nao" in palavras and all(p in _RECUSA for p in palavras) and _no_menu(anterior)


@dataclass(frozen=True)
class Resposta:
    texto: str
    ok: bool  # havia algo para dizer além do aviso


def _responder(texto: str, config: Config) -> Resposta:
    simples = bloqueio.normalizar(texto)
    definicoes = transparencia.definicoes(config.transparencia_pasta)
    unidade = gastos.escopo(simples, definicoes)
    padrao = definicoes.padrao
    if unidade is not None and unidade.codigo == padrao.codigo:
        return Resposta(textos()["resumo"], True)
    return Resposta(f"Por enquanto eu tenho informações só do {padrao.nome}.", False)


async def responder(texto: str, config: Config) -> Resposta:
    """O resumo, com a leitura da configuração fora do loop de eventos."""
    return await asyncio.to_thread(_responder, texto, config)
