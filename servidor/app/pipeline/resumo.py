"""Resumo do câmpus e os cursos: "o que você sabe do câmpus Inhumas?", "me fala do câmpus".

O resumo é curto (~6 s de áudio) e termina com "Quer saber quais?". Na janela de
conversa, "sim"/"quais?"/"quero" pergunta "Técnicos, jovens e adultos ou graduação?", e a escolha dá
a lista (até ~8 s); "não" encerra a conversa como uma despedida (sessao.py). "Quais os
cursos técnicos?" dá a lista a qualquer momento. Tudo dito pelo servidor, sem o LLM e
sem gastos (o gasto só quando a pergunta é sobre dinheiro), com as frases aprovadas de
persona/cursos.toml.

"O que você sabe sobre o IFG?" tem resposta própria (o fato aprovado ifg-apresentacao,
"…Quer saber de Inhumas?"); com "sim", segue para o resumo do câmpus.

A mesma pergunta para outra unidade (Reitoria, Anápolis, outro câmpus) recebe o aviso de
que as informações são só do câmpus padrão.
"""

import asyncio
import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app import conhecimento, transparencia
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
    # Até 2 palavras curtas a mais antes do câmpus: um tropeço da transcrição ("o que
    # você sabe só li o câmpus Inhumas") não tira a pergunta do resumo.
    return re.compile(rf"^(pegasus )?{_PEDIDO}{_TROPECO} {alvo}( pegasus)?$")


# Palavras de tropeço: curtas e sem "do/da/de" (assim "a sala do câmpus" não vira o
# resumo).
_TROPECO = r"( (?!(do|da|de|dos|das)\b)[a-z]{1,4}){0,2}?( (o|a))?"

# "Quais cursos tem no câmpus?": a pergunta geral dos cursos também recebe o resumo, que
# diz as três categorias e pergunta qual a pessoa quer (as listas vêm na continuação).
_QUAIS_CURSOS_GERAL = re.compile(
    r"^(pegasus )?(quais|que) (sao )?(os )?cursos( que)?"
    r" (tem|ha|existem|oferece|voces tem|o campus tem|o campus oferece|o ifg tem)"
    r"( (no|neste|nesse|do|aqui no) (campus|ifg)( (de |do )?inhumas)?| aqui)?( pegasus)?$"
)


def pede(simples: str) -> bool:
    """A fala (já normalizada) é a pergunta ampla sobre o câmpus ou outra unidade."""
    return bool(_padrao().match(simples) or _QUAIS_CURSOS_GERAL.match(simples))


# "O que você sabe sobre o IFG?", "me fala do IFG": o IFG inteiro, sem câmpus.
_IFG = re.compile(
    rf"^(pegasus )?({_PEDIDO}|o que (e|significa)|quem e){_TROPECO}"
    r" (ifg|instituto federal( de goias)?)( pegasus)?$"
)
IFG_ID = "ifg-apresentacao"


def pede_ifg(simples: str) -> bool:
    return bool(_IFG.match(simples))


def texto_ifg(pasta: Path | None = None) -> str | None:
    """A apresentação do IFG: o fato manual aprovado `ifg-apresentacao`."""
    for fato in conhecimento.ler(pasta):
        if fato.id == IFG_ID:
            return fato.texto
    return None


# Continuação depois do resumo: aceitar, recusar ou escolher a lista.
_ACEITE = frozenset(
    "pegasus sim quais sao eles quero saber pode ser falar fala claro manda conta ok "
    "beleza uhum aham isso por favor me diz diga pra mim la entao".split()
)
_RECUSA = frozenset("pegasus nao quero precisa agora obrigado obrigada brigado valeu".split())
# Como o Whisper ouve as respostas curtas (bateria em voz, 2026-12-16): "Sim." → "Seem", "Seen",
# "Sin"; "quero" → "Cora", "Corae", "Quer". Só valem na janela de conversa, logo depois de uma
# pergunta de sim/não do robô.
_ACEITE_OUVIDO = frozenset("seem seen sin si cora corae quer".split())
# "EJA" ouvido como "E eu", "Eja", "É já", "E aí, já", "Ejar", "Eje", "Eia", "IJA".
_EJA_OUVIDO = re.compile(
    r"^(pegasus )?(e eu|eja|e ja|e ai ja|ejar|eje|eia|ija"
    r"|((a |o |os |as )?(jovem|jovens|adultos?)( e (adultos?|jovem|jovens))?))( pegasus)?$"
)
# "técnicos" e "graduação" com 1 ou 2 letras erradas ("Tecnicus", "graduaçam").
_OPCOES_APROXIMADAS = {"tecnicos": "tecnicos", "tecnico": "tecnicos", "graduacao": "graduacao"}
_EJA = re.compile(r"\b(eja|e ja|(jovem|jovens) e adultos?|panificacao)\b")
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


def _distancia(a: str, b: str) -> int:
    """Distância de edição (Levenshtein) entre duas palavras curtas."""
    linha = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        nova = [i]
        for j, cb in enumerate(b, 1):
            nova.append(min(linha[j] + 1, nova[j - 1] + 1, linha[j - 1] + (ca != cb)))
        linha = nova
    return linha[-1]


def _escolha_ouvida(simples: str) -> str | None:
    """A escolha com os erros de transcrição das respostas curtas (só na continuação)."""
    if _EJA_OUVIDO.match(simples):
        return "eja"
    palavras = [p for p in simples.split() if p != "pegasus"]
    if len(palavras) > 2:
        return None
    for palavra in palavras:
        if len(palavra) < 6:
            continue
        for opcao, chave in _OPCOES_APROXIMADAS.items():
            if _distancia(palavra, opcao) <= 2:
                return chave
    return None


def _aceite(simples: str) -> bool:
    """ "Sim", "quero", "quais?" e como o Whisper costuma ouvi-los ("Seem", "Cora")."""
    palavras = simples.split()
    return bool(palavras) and all(p in _ACEITE or p in _ACEITE_OUVIDO for p in palavras)


def _no_menu(anterior: str) -> bool:
    """A última resposta do robô foi o resumo ou a pergunta dos cursos ("Técnicos, …?")."""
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
    if (escolha := _escolha(simples) or _escolha_ouvida(simples)) is not None:
        return escolha
    if _aceite(simples):
        return "pergunta"
    return None


def repergunta(simples: str, anterior: str, na_conversa: bool, ja_repetiu: bool) -> bool:
    """Uma resposta curta ao resumo ou a "Técnicos, jovens e adultos ou graduação?" que não bate com
    nenhuma opção: o robô repete a pergunta, uma vez só (`ja_repetiu`). Só para o que
    as outras regras não reconheceram (regras.classificar chama por último)."""
    return (
        na_conversa
        and not ja_repetiu
        and _no_menu(anterior)
        and 0 < len(simples.split()) <= 3
        and not _PERGUNTA_ESPECIFICA.search(simples)
    )


def pergunta_do_robo(anterior: str) -> bool:
    """A última resposta foi uma pergunta de sim/não ou de escolha do robô ("Quer saber
    quais?", "Técnicos, jovens e adultos ou graduação?", "Quer saber de Inhumas?")."""
    return _no_menu(anterior) or _depois_do_ifg(anterior)


def _depois_do_ifg(anterior: str) -> bool:
    ifg = texto_ifg()
    return bool(ifg) and bloqueio.normalizar(anterior) == bloqueio.normalizar(ifg)


def aceita_o_campus(simples: str, anterior: str, na_conversa: bool) -> bool:
    """ "Sim" logo depois de "Quer saber de Inhumas?" (apresentação do IFG), na janela
    de conversa: segue para o resumo do câmpus."""
    return na_conversa and _aceite(simples) and _depois_do_ifg(anterior)


def recusa(texto: str, anterior: str) -> bool:
    """ "Não" logo depois de "Quer saber quais?", da pergunta dos cursos ou de "Quer
    saber de Inhumas?": encerra a conversa."""
    palavras = bloqueio.normalizar(texto).split()
    return (
        "nao" in palavras
        and all(p in _RECUSA for p in palavras)
        and (_no_menu(anterior) or _depois_do_ifg(anterior))
    )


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
