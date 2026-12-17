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


# ---- Nome do câmpus ouvido com erro ------------------------------------------------
# Depois de "câmpus/campus/campos/campo", até 3 palavras parecidas com um nome (pela
# chave fonética abaixo, com até 1 diferença em nome curto e 2 em nome de 6 letras ou
# mais) viram "câmpus <nome>": "campus Uruaçú", "campo Lusiane", "campus ao paraíso".
# Vale só na transcrição (stt), depois do dicionário de grafias.
_PALAVRA_CAMPUS = re.compile(r"\b(?:c[aâ]mpus|c[aâ]mpos|c[aâ]mpo)\b", re.IGNORECASE)
_PALAVRA = re.compile(r"[\s,]*(\w+)")


def chave_fonetica(simples: str) -> str:
    """Uma chave grosseira de pronúncia (texto já normalizado): s/z/ç/ss iguais,
    c/qu/k iguais, h mudo, e/o finais como i/u, letras dobradas uma vez só."""
    t = simples.replace(" ", "")
    for a, b in (("ss", "s"), ("ç", "s"), ("z", "s"), ("qu", "k"), ("ch", "x"), ("h", "")):
        t = t.replace(a, b)
    t = re.sub(r"c(?=[ei])", "s", t).replace("c", "k")
    t = re.sub(r"g(?=[ei])", "j", t).replace("y", "i").replace("w", "u")
    t = re.sub(r"e$", "i", re.sub(r"o$", "u", t))
    return re.sub(r"(.)\1+", r"\1", t)


def _distancia(a: str, b: str) -> int:
    anterior = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        atual = [i]
        for j, cb in enumerate(b, 1):
            atual.append(min(anterior[j] + 1, atual[j - 1] + 1, anterior[j - 1] + (ca != cb)))
        anterior = atual
    return anterior[-1]


@cache
def _chaves() -> tuple[tuple[str, Unidade], ...]:
    return tuple((chave_fonetica(_sem_cedilha(n)), u) for n, u in zip(NOMES, todas(), strict=False))


def _sem_cedilha(texto: str) -> str:
    """Normalizado, com o ç como s antes de tirar os acentos ("Uruaçu" → "uruasu")."""
    return bloqueio.normalizar(texto.casefold().replace("ç", "s"))


def _parecido(palavras: str) -> "Unidade | None":
    """O câmpus de nome parecido com `palavras` (normalizadas), se só um é o mais
    próximo dentro do limite."""
    chave = chave_fonetica(palavras)
    if len(chave) < 4:
        return None
    melhores: list[tuple[int, Unidade]] = []
    for nome, u in _chaves():
        limite = 1 if len(nome) <= 5 else 2
        if (d := _distancia(chave, nome)) <= limite:
            melhores.append((d, u))
    if not melhores:
        return None
    melhores.sort(key=lambda x: x[0])
    if len(melhores) > 1 and melhores[1][0] == melhores[0][0]:
        return None
    return melhores[0][1]


def corrigir_nome(texto: str) -> str:
    """A transcrição com o nome do câmpus corrigido depois de "câmpus" (ver acima).
    Um nome já certo, ou palavras sem nome parecido, ficam como estão."""
    pedacos = []
    pos = 0
    for m in _PALAVRA_CAMPUS.finditer(texto):
        if m.start() < pos:
            continue
        palavras = []
        fim = m.end()
        for _ in range(3):
            p = _PALAVRA.match(texto, fim)
            if p is None:
                break
            palavras.append((p.group(1), p.end()))
            fim = p.end()
        seguinte = bloqueio.normalizar(" ".join(w for w, _ in palavras))
        if encontrar(seguinte) is not None:
            continue  # o nome já veio certo
        for k in range(len(palavras), 0, -1):
            simples = _sem_cedilha(" ".join(w for w, _ in palavras[:k]))
            if (u := _parecido(simples)) is not None:
                pedacos.append(texto[pos : m.start()] + u.nome)
                pos = palavras[k - 1][1]
                break
    return "".join(pedacos) + texto[pos:]


def ordenar(unidades) -> list:
    """Em ordem alfabética, sem diferenciar acentos (Águas Lindas antes de Anápolis)."""
    return sorted(unidades, key=lambda u: bloqueio.normalizar(getattr(u, "nome", u)))


def lista_falada(itens: list[str]) -> str:
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def sem_informacao(unidade: Unidade) -> str:
    """ "Ainda não tenho informações sobre o câmpus Formosa." """
    return f"Ainda não tenho informações sobre {unidade.o}."
