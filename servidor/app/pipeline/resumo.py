"""Resumo de um câmpus e os cursos: "o que você sabe do câmpus Anápolis?", "me fala do câmpus".

Isonomia (2026-12-17): nenhum câmpus é o padrão. Sem o nome do câmpus (e sem um câmpus
na conversa), o robô pergunta "De qual câmpus?" e segue com a resposta. Os textos vêm
de dados/cursos (fatos por câmpus, aprovados; os manuais valem sobre os coletados):
o resumo é curto e termina com "Quer saber quais?". Na janela de conversa,
"sim"/"quais?"/"quero" pergunta os níveis que o câmpus tem ("Técnicos, jovens e adultos
ou graduação?"), e a escolha dá a lista; "não" encerra a conversa como uma despedida
(sessao.py). "Quais os cursos técnicos do câmpus X?" dá a lista a qualquer momento.
Câmpus sem dados: "Ainda não tenho informações sobre o câmpus X." Tudo dito pelo
servidor, sem o LLM e sem gastos.

"O que você sabe sobre o IFG?" tem resposta própria (o fato aprovado ifg-apresentacao,
"…Sobre qual câmpus você quer saber?"); o nome do câmpus, em seguida, dá o resumo dele.
"""

import asyncio
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app import campi, conhecimento, transparencia
from app.campi import DE_QUAL
from app.config import Config
from app.persona import bloqueio

PASTA = Path(__file__).resolve().parents[2] / "dados" / "cursos"
LISTAS = ("tecnicos", "eja", "graduacao", "pos")
# Como cada nível entra na pergunta do menu, na ordem.
_ROTULOS = {
    "tecnicos": "técnicos",
    "eja": "jovens e adultos",
    "graduacao": "graduação",
    "pos": "pós-graduação",
}
# Como o nível é dito quando o câmpus ainda não tem a lista dele.
_NIVEIS = {
    "tecnicos": "os cursos técnicos",
    "eja": "a Educação de Jovens e Adultos",
    "graduacao": "as graduações",
    "pos": "a pós-graduação",
}


def _id(chave: str, nivel: str) -> str:
    return f"cursos-{chave.replace(' ', '-')}-{nivel}"


@cache
def _base(pasta: Path = PASTA) -> dict[str, str]:
    """id → texto dos fatos aprovados de dados/cursos (o manual vale sobre o coletado)."""
    fatos: dict[str, str] = {}
    for nome in conhecimento.ARQUIVOS:
        if (caminho := pasta / nome).exists():
            lidos, _ = conhecimento._ler_arquivo(caminho, "cursos")
            fatos.update({f.id: f.texto for f in lidos if f.revisado and f.texto})
    return fatos


def textos(chave: str, pasta: Path = PASTA) -> dict[str, str]:
    """Os textos de um câmpus: resumo, as listas que ele tem e a pergunta do menu; vazio
    se o câmpus não tem resumo aprovado."""
    base = _base(pasta)
    if not (resumo := base.get(_id(chave, "resumo"))):
        return {}
    t = {"resumo": resumo}
    t.update({n: base[_id(chave, n)] for n in LISTAS if _id(chave, n) in base})
    niveis = [_ROTULOS[n] for n in LISTAS if n in t]
    if len(niveis) > 1:  # um nível só: o "sim" dá a lista direto
        pergunta = ", ".join(niveis[:-1]) + " ou " + niveis[-1]
        t["pergunta"] = pergunta[0].upper() + pergunta[1:] + "?"
    return t


def com_dados() -> list[str]:
    """As chaves dos câmpus com resumo aprovado."""
    return [u.chave for u in campi.todas() if textos(u.chave)]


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


def _nomes() -> str:
    nomes = {*bloqueio.campus_ifg(), *(u.chave for u in campi.todas())}
    nomes |= {a for u in transparencia.definicoes().unidades for a in u.apelidos}
    return "|".join(re.escape(n) for n in sorted(nomes, key=len, reverse=True))


@cache
def _padrao() -> re.Pattern:
    nome = _nomes()
    campus = r"(campus|campos|campi)"
    alvo = (
        rf"((ifg|instituto federal)( {campus})?( (de |do )?({nome}|daqui))"
        rf"|{campus}( do ifg)?( (de |do )?({nome}|daqui))?( do ifg)?"
        rf"|campo (de |do )?({nome})"  # o Whisper ouve "campo" ("me fala do campo, Formosa")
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
@cache
def _quais_cursos_geral() -> re.Pattern:
    return re.compile(
        r"^(pegasus )?(quais|que) (sao )?(os )?cursos( que)?"
        r" (tem|ha|existem|oferece|voces tem|o campus tem|o campus oferece|o ifg tem)"
        rf"( (no|neste|nesse|do|aqui no) (campus|ifg)( (de |do )?({_nomes()}))?| aqui)?"
        r"( pegasus)?$"
    )


def pede(simples: str) -> bool:
    """A fala (já normalizada) é a pergunta ampla sobre o câmpus ou outra unidade."""
    return bool(_padrao().match(simples) or _quais_cursos_geral().match(simples))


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
_POS = re.compile(r"\b(pos( graduac\w*)?|especializac\w*|mestrados?|doutorados?)\b")
_PERGUNTA_ESPECIFICA = re.compile(r"\b(quanto|dura|tempo|onde|quando|como|horario|turno)\b")
# "Quais (são) os cursos técnicos?", a qualquer momento.
_QUAIS_CURSOS = re.compile(
    r"^(pegasus )?(quais|que|qual)\b.*\b(cursos?|graduac\w*|especializac\w*|mestrados?)\b"
)


def _escolha(simples: str) -> str | None:
    if _PERGUNTA_ESPECIFICA.search(simples):
        return None
    if _EJA.search(simples):
        return "eja"
    if _POS.search(simples):
        return "pos"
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


def campus_do_menu(anterior: str) -> str | None:
    """O câmpus cujo resumo ou pergunta dos cursos foi a última resposta do robô."""
    n = bloqueio.normalizar(anterior)
    if not n:
        return None
    for chave in com_dados():
        t = textos(chave)
        if n in {bloqueio.normalizar(t["resumo"]), bloqueio.normalizar(t.get("pergunta", ""))}:
            return chave
    return None


def _no_menu(anterior: str) -> bool:
    """A última resposta do robô foi o resumo ou a pergunta dos cursos ("Técnicos, …?")."""
    return campus_do_menu(anterior) is not None


def lista(simples: str, anterior: str = "", na_conversa: bool = False) -> str | None:
    """O que dizer sobre os cursos ("pergunta", "tecnicos", "eja", "graduacao", "pos");
    None se a fala não é sobre eles. A continuação ("sim", "técnicos") só vale na janela
    de conversa, logo depois do resumo ou da pergunta."""
    if _QUAIS_CURSOS.match(simples):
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
    """Uma resposta curta ao resumo ou à pergunta dos cursos que não bate com nenhuma
    opção: o robô repete a pergunta, uma vez só (`ja_repetiu`). Só para o que as outras
    regras não reconheceram (regras.classificar chama por último)."""
    return (
        na_conversa
        and not ja_repetiu
        and _no_menu(anterior)
        and 0 < len(simples.split()) <= 3
        and not _PERGUNTA_ESPECIFICA.search(simples)
    )


def pergunta_do_robo(anterior: str) -> bool:
    """A última resposta foi uma pergunta de sim/não ou de escolha do robô ("Quer saber
    quais?", "Técnicos, jovens e adultos ou graduação?", "De qual câmpus?", "Sobre qual
    câmpus você quer saber?")."""
    return _no_menu(anterior) or _depois_do_ifg(anterior) or pede_o_campus(anterior)


def pede_o_campus(anterior: str) -> bool:
    """A última resposta do robô perguntou o câmpus ("De qual câmpus?" ou a apresentação
    do IFG)."""
    return bloqueio.normalizar(anterior) == bloqueio.normalizar(DE_QUAL) or _depois_do_ifg(anterior)


def _depois_do_ifg(anterior: str) -> bool:
    ifg = texto_ifg()
    return bool(ifg) and bloqueio.normalizar(anterior) == bloqueio.normalizar(ifg)


def aceita_o_campus(simples: str, anterior: str, na_conversa: bool) -> bool:
    """ "Sim" logo depois da apresentação do IFG ("…Sobre qual câmpus você quer
    saber?"), na janela de conversa: vai ao resumo, que pergunta "De qual câmpus?"."""
    return na_conversa and _aceite(simples) and _depois_do_ifg(anterior)


def recusa(texto: str, anterior: str) -> bool:
    """ "Não" logo depois de "Quer saber quais?", da pergunta dos cursos ou da
    apresentação do IFG: encerra a conversa."""
    palavras = bloqueio.normalizar(texto).split()
    return (
        "nao" in palavras
        and all(p in _RECUSA for p in palavras)
        and (_no_menu(anterior) or _depois_do_ifg(anterior))
    )


@dataclass(frozen=True)
class Resposta:
    texto: str
    ok: bool  # havia algo para dizer (não só "De qual câmpus?" ou o aviso)
    campus: str = ""  # a chave do câmpus de que a resposta fala


def _unidade(simples: str, campus: str) -> campi.Unidade | None:
    """A unidade dita na fala ou, sem nome, a da conversa (`campus`)."""
    return campi.encontrar(simples) or (campi.por_chave(campus) if campus else None)


def resumo(texto: str, campus: str = "") -> Resposta:
    """O resumo do câmpus dito (ou o da conversa); sem câmpus, "De qual câmpus?"."""
    unidade = _unidade(bloqueio.normalizar(texto), campus)
    if unidade is None:
        return Resposta(DE_QUAL, False)
    if not (t := textos(unidade.chave)):
        return Resposta(campi.sem_informacao(unidade), False, unidade.chave)
    return Resposta(t["resumo"], True, unidade.chave)


def cursos(texto: str, anterior: str = "", campus: str = "") -> Resposta:
    """A lista de cursos (ou a pergunta do menu) do câmpus dito, do câmpus do menu que o
    robô acabou de dizer ou do da conversa; sem câmpus, "De qual câmpus?"."""
    simples = bloqueio.normalizar(texto)
    chave = lista(simples, anterior, True) or "pergunta"
    unidade = campi.encontrar(simples)
    if unidade is None and (do_menu := campus_do_menu(anterior)):
        unidade = campi.por_chave(do_menu)
    if unidade is None and campus:
        unidade = campi.por_chave(campus)
    if unidade is None:
        return Resposta(DE_QUAL, False)
    if not (t := textos(unidade.chave)):
        return Resposta(campi.sem_informacao(unidade), False, unidade.chave)
    if chave == "pergunta":
        if "pergunta" in t:
            return Resposta(t["pergunta"], True, unidade.chave)
        chave = next(n for n in LISTAS if n in t)  # um nível só: a lista direto
    if chave not in t:
        frase = f"Ainda não tenho informações sobre {_NIVEIS[chave]} {unidade.do}."
        return Resposta(frase, False, unidade.chave)
    return Resposta(t[chave], True, unidade.chave)


async def responder(texto: str, config: Config, campus: str = "") -> Resposta:
    """O resumo, com a leitura dos arquivos fora do loop de eventos."""
    return await asyncio.to_thread(resumo, texto, campus)
