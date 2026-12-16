"""Resumo do câmpus: "o que você sabe do câmpus Inhumas?", "me fala do câmpus".

Exceção ao limite de 2 frases: até 4 frases curtas, montadas pelo servidor, sem o
LLM (meta: até 16,5 s de áudio). Na ordem:

1. o que é o câmpus e onde fica (fato com tema "apresentação");
2. os cursos, em resumo (tema "cursos");
3. um fato prático (biblioteca, horário, setor: qualquer outro tema);
4. o gasto do ano pela transparência ("sem contar salários", com o mês);

e fecha com o convite "Pode me perguntar sobre cursos, setores ou gastos.".

Só entram fatos revisados com `resumo = true` (fatos.toml ou fatos_manuais.toml); tema
sem fato aprovado é pulado, sem inventar. O convite conta nas 4 frases. A apresentação
e o gasto nunca saem; se faltar espaço (frases ou tempo de áudio), sai primeiro o fato
prático, depois o convite, depois os cursos (num fato à parte). Sem fato nem gasto, fica
a frase de "ainda não sei".

A mesma pergunta para outra unidade com dados de transparência (Reitoria, outro
câmpus em unidades.toml) tem só o gasto e o aviso de que os fatos gerais são só do
câmpus padrão; para uma unidade sem dados, só o aviso.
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
from app.pipeline.frases import _FIM, _TEM_TEXTO
from app.pipeline.voz import para_voz

MAX_FRASES = 4
CONVITE = "Pode me perguntar sobre cursos, setores ou gastos."
SEM_FATO = "Isso eu ainda não sei. Você pode perguntar na recepção do câmpus."
# Teto de caracteres do texto falado (já com números por extenso) para caber em ~16,5 s
# (meta do resumo desde 2026-12-16): no turno, com a voz faber-medium no ritmo normal e o
# silêncio do Piper em cada frase, sai ~16 caracteres por segundo (251 caracteres: 15,5 a
# 15,8 s; 261: 16,0 a 16,3 s).
MAX_CARACTERES_VOZ = 265

# A ordem da fala é a dos números acima. A apresentação e o gasto nunca saem; faltando
# espaço (frases ou caracteres), sai primeiro o fato prático, depois o convite, depois os
# cursos (quando vêm num fato à parte).
_APRESENTACAO, _CURSOS, _PRATICO, _GASTO = range(4)
_CONVITE = 4
_SEMPRE = (_APRESENTACAO, _GASTO)
_OPCIONAIS = (_CURSOS, _CONVITE, _PRATICO)  # da que fica por último à que sai primeiro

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


def _slot(fato: conhecimento.Fato) -> int:
    tema = bloqueio.normalizar(fato.tema)
    if "apresentacao" in tema:
        return _APRESENTACAO
    if "curso" in tema:
        return _CURSOS
    return _PRATICO


def fatos_do_resumo(pasta: Path | None = None) -> dict[int, str]:
    """O primeiro fato revisado com `resumo = true` de cada parte (ordem dos arquivos)."""
    partes: dict[int, str] = {}
    for fato in conhecimento.ler(pasta):
        if fato.resumo:
            partes.setdefault(_slot(fato), fato.texto)
    return partes


def _frases(texto: str) -> int:
    """Quantas frases o servidor conta no texto (o mesmo corte de frases.py)."""
    return len([p for p in _FIM.split(f"{texto} ") if _TEM_TEXTO.search(p)])


def _cabe(texto: str) -> bool:
    return _frases(texto) <= MAX_FRASES and len(para_voz(texto)) <= MAX_CARACTERES_VOZ


def montar(partes: dict[int, str]) -> str:
    """O resumo com as partes que existem, na ordem da fala, dentro do limite. A
    apresentação e o gasto entram sempre; o resto, enquanto couber."""
    partes = {**partes, _CONVITE: CONVITE}
    escolhidas = [p for p in _SEMPRE if p in partes]
    for p in _OPCIONAIS:
        if p in partes and _cabe(" ".join(partes[i] for i in sorted([*escolhidas, p]))):
            escolhidas.append(p)
    if not set(escolhidas) - {_CONVITE}:
        return SEM_FATO
    return " ".join(partes[i] for i in sorted(escolhidas))


@dataclass(frozen=True)
class Resposta:
    texto: str
    ok: bool  # havia algo para dizer além do aviso


def _responder(texto: str, config: Config, pasta: Path | None = None) -> Resposta:
    simples = bloqueio.normalizar(texto)
    padrao = transparencia.definicoes(config.transparencia_pasta).padrao
    partes = fatos_do_resumo(pasta)
    # Depois da apresentação, o gasto não repete o nome: "Até novembro, pagou…".
    unidade, gasto = gastos.gasto_para_resumo(simples, config, _APRESENTACAO in partes)
    if unidade is not None and unidade.codigo == padrao.codigo:
        if gasto:
            partes[_GASTO] = gasto
        texto = montar(partes)
        return Resposta(texto, texto != SEM_FATO)
    if gasto:
        return Resposta(f"{gasto} Informações gerais eu tenho só do {padrao.nome}.", True)
    return Resposta(f"Por enquanto eu tenho informações só do {padrao.nome}.", False)


async def responder(texto: str, config: Config) -> Resposta:
    """O resumo, com a leitura da base e do SQLite fora do loop de eventos."""
    return await asyncio.to_thread(_responder, texto, config)
