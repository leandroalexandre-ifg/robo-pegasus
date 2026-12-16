"""Datas de feriados e datas comemorativas (feriados.toml): o robô diz só a data.

`pedido` reconhece a pergunta pela data de uma das datas da lista ("quando é o
Natal?", "que dia cai o Carnaval?", "Finados é feriado?"); `religioso`, a fala que cita
um feriado religioso sem pedir a data (vai para a frase de tema); `resposta` monta a
frase com a data fixa ou com a próxima ocorrência da data móvel (Páscoa e as que
dependem dela, Dia das Mães…)."""

import datetime as dt
import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app.persona.bloqueio import normalizar

ARQUIVO = Path(__file__).parent / "feriados.toml"
MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
    "setembro", "outubro", "novembro", "dezembro",
)  # fmt: skip
# A pergunta pede a data: "quando é", "que dia é", "em que data cai", "qual a data".
_PEDE_DATA = re.compile(
    r"\b(?:quando|que dia|qual (?:e )?(?:o )?dia|qual (?:e )?a data|que data|"
    r"em que (?:dia|data|mes)|data d[oae]s?|cai em|vai cair|cai o|cai a|falta quanto|"
    r"faltam quantos|quantos dias faltam|(?:e|eh|vai ser|sera|e dia de) feriado|"
    r"tem feriado)\b"
)


class ListaInvalida(ValueError):
    pass


@dataclass(frozen=True)
class Data:
    nomes: tuple[str, ...]
    frase: str
    dia: tuple[int, int] | None = None  # (dia, mês)
    pascoa: int | None = None
    domingo: tuple[int, int] | None = None  # (mês, ordem)
    religioso: bool = False  # fora da pergunta de data, o nome é tema proibido

    def proxima(self, hoje: dt.date) -> dt.date:
        for ano in (hoje.year, hoje.year + 1):
            data = self._no_ano(ano)
            if data >= hoje:
                return data
        raise AssertionError("inalcançável")

    def _no_ano(self, ano: int) -> dt.date:
        if self.dia is not None:
            return dt.date(ano, self.dia[1], self.dia[0])
        if self.pascoa is not None:
            return pascoa(ano) + dt.timedelta(days=self.pascoa)
        mes, ordem = self.domingo
        primeiro = dt.date(ano, mes, 1)
        return primeiro + dt.timedelta(days=(6 - primeiro.weekday()) % 7 + 7 * (ordem - 1))


def pascoa(ano: int) -> dt.date:
    """Domingo de Páscoa no calendário gregoriano (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    mes = (h + m - 7 * n + 114) // 31
    dia = (h + m - 7 * n + 114) % 31 + 1
    return dt.date(ano, mes, dia)


def ler(caminho: Path = ARQUIVO) -> tuple[Data, ...]:
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ListaInvalida(f"{caminho}: TOML inválido: {e}") from None
    datas = []
    for item in dados.get("datas", []):
        nomes = item.get("nomes")
        frase = item.get("frase")
        if not nomes or not isinstance(frase, str) or "{data}" not in frase:
            raise ListaInvalida(f"{caminho}: cada data precisa de nomes e de frase com {{data}}")
        formas = [k for k in ("dia", "pascoa", "domingo") if k in item]
        if len(formas) != 1:
            raise ListaInvalida(f"{caminho}: {nomes[0]}: use só uma de dia, pascoa, domingo")
        dia = None
        if "dia" in item:
            d, m = (int(x) for x in item["dia"].split("/"))
            dia = (d, m)
        datas.append(
            Data(
                nomes=tuple(normalizar(n) for n in nomes),
                frase=frase,
                dia=dia,
                pascoa=item.get("pascoa"),
                domingo=tuple(item["domingo"]) if "domingo" in item else None,
                religioso=item.get("religioso", False) is True,
            )
        )
    return tuple(datas)


@cache
def datas() -> tuple[Data, ...]:
    return ler()


# "Quando Tiradentes morreu?" é história, não a data do feriado.
_OUTRA_PERGUNTA = re.compile(r"\b(?:morreu|morre|nasceu|nasce|viveu|foi|era|existiu)\b")


def _achar(texto: str) -> Data | None:
    t = normalizar(texto)
    if not _PEDE_DATA.search(t) or _OUTRA_PERGUNTA.search(t):
        return None
    achadas = [
        (len(nome), data)
        for data in datas()
        for nome in data.nomes
        if re.search(rf"\b{re.escape(nome)}\b", t)
    ]
    return max(achadas, key=lambda x: x[0])[1] if achadas else None


def pedido(texto: str) -> bool:
    """A fala pergunta a data de uma das datas da lista."""
    return _achar(texto) is not None


def _escrever(data: dt.date, com_ano: bool) -> str:
    texto = f"{data.day} de {MESES[data.month - 1]}"
    return f"{texto} de {data.year}" if com_ano else texto


def resposta(texto: str, hoje: dt.date) -> str | None:
    """A frase com a data, ou None se a fala não pede a data de um feriado."""
    data = _achar(texto)
    if data is None:
        return None
    if data.dia is not None:
        return data.frase.format(data=_escrever(dt.date(2000, data.dia[1], data.dia[0]), False))
    return data.frase.format(data=_escrever(data.proxima(hoje), True))


# Cumprimentos de feriado ("Feliz Natal, Pegasus!"): resposta fixa e alegre, sem o LLM,
# e não são o tema religioso. Valem com a fala inteira sendo o cumprimento.
_VOTO = r"(?:um |uma )?(?:muito )?(?:feliz|bom|boa|otimo|otima|prospero|abencoad[oa])"
_FESTA = {
    "natal": rf"{_VOTO} natal",
    "pascoa": rf"{_VOTO} pascoa",
    "ano_novo": rf"(?:{_VOTO} ano novo|feliz ano|feliz 20\d\d|feliz reveillon)",
}
_EM_VOLTA = r"(?:oi|ola|ei|pegasus|robo|robozinho|e|e um|e uma)"
_PARA = r"(?:(?:pra|para) (?:voce|vc|ce|todos|voces|a gente|sua familia|todo mundo)|tambem)"
_CUMPRIMENTO = re.compile(
    rf"^(?:{_EM_VOLTA} )*(?P<festas>(?:{'|'.join(_FESTA.values())})"
    rf"(?: (?:e )?(?:{'|'.join(_FESTA.values())}))*)(?: {_PARA})*(?: pegasus)?$"
)
RESPOSTAS_CUMPRIMENTO = {
    "natal": "Feliz Natal",
    "pascoa": "Boa Páscoa",
    "ano_novo": "Feliz Ano Novo",
}


def cumprimento(texto: str) -> str | None:
    """ "Feliz Natal para você também!" para "Feliz Natal, Pegasus!"; None se a fala
    não é só um cumprimento de feriado."""
    m = _CUMPRIMENTO.match(normalizar(texto))
    if m is None:
        return None
    festas = [
        nome for nome, padrao in _FESTA.items() if re.search(rf"\b(?:{padrao})\b", m["festas"])
    ]
    votos = [RESPOSTAS_CUMPRIMENTO[f] for f in festas]
    if not votos:
        return None
    return " e ".join(votos) + " para você também!"


_CIDADE_DE_NATAL = re.compile(r"\b(?:cidade de natal|em natal|natal rn|rio grande do norte)\b")


def religioso(texto: str) -> bool:
    """A fala cita um feriado religioso sem pedir a data: vai para a frase de tema."""
    t = normalizar(texto)
    if _CUMPRIMENTO.match(t):  # "Feliz Natal!" tem resposta própria (cumprimento)
        return False
    if _CIDADE_DE_NATAL.search(t):
        t = re.sub(r"\bnatal\b", " ", t)
    return any(
        re.search(rf"\b{re.escape(nome)}\b", t)
        for data in datas()
        if data.religioso
        for nome in data.nomes
    )
