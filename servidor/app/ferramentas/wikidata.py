"""Quem ocupa um cargo agora, pelo Wikidata, com a frase montada no servidor.

A busca na web errava os cargos ("atual prefeito de Goiânia" trazia as empresas Atual
Card e Atual Cargas; o 9B dizia "Dorival Júnior" com duas fontes dizendo Ancelotti).
Aqui a pergunta é reconhecida por regra, sem o LLM:

- prefeito → chefe de governo (P6) de um município;
- governador → chefe de governo (P6) de um estado;
- presidente, rei, rainha → chefe de Estado (P35) de um país;
- primeiro-ministro → chefe de governo (P6) de um país;
- papa → chefe de Estado (P35) do Vaticano.

Para prefeito e governador, vale antes o campo "prefeito" ou "governador" da caixa de
informações do artigo do lugar na Wikipédia em português (pelo link do item): os
editores o atualizam antes do Wikidata (em 2026-12, Daniel Vilela em Goiás e Márcio
Corrêa em Anápolis, que o Wikidata não tinha). Sem o campo, vale o Wikidata.

No Wikidata, vale a declaração vigente: sem data de fim (P582), não depreciada; entre várias, a
preferida e, empatando, a de início (P580) mais recente. Nos cargos eletivos, a
declaração só vale se começou há menos de um mandato (MANDATO_ANOS): o Wikidata
deixava Ronaldo Caiado (início em 2019, sem fim) como governador de Goiás depois da
posse de Daniel Vilela. Entre os lugares achados, valem antes os de nome igual ao dito
("Anápolis" trazia "Annapolis", nos EUA, em primeiro). Sem o dado, ou com dado velho,
devolve None e a busca na web fica de reserva. Destino fixo (www.wikidata.org); o lugar
vem da fala do usuário e vai só como texto de busca, nunca como endereço."""

import asyncio
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date

import httpx

from app.ferramentas.rede import Cache, Resultado, obter_json

API = "https://www.wikidata.org/w/api.php"
WIKIPEDIA = "https://pt.wikipedia.org/w/api.php"
CAMPOS = {"municipio": "prefeito", "estado": "governador"}  # campo da caixa de informações
FONTE = "a Wikipédia"  # nome interno (registro); o robô não cita fontes em voz

CHEFE_DE_GOVERNO, CHEFE_DE_ESTADO = "P6", "P35"
INSTANCIA, INICIO, FIM = "P31", "P580", "P582"
VATICANO = "Q237"
CANDIDATOS = 3  # resultados da busca do lugar examinados
MANDATO_ANOS = 4  # declaração de cargo eletivo mais velha que isso fica para a busca
VITALICIOS = frozenset({"rei", "rainha", "papa"})

# Tipos (P31) que decidem se o lugar serve ao cargo.
PAISES = frozenset({"Q6256", "Q3624078"})  # país, Estado soberano
ESTADOS = frozenset(
    {
        "Q20617590",  # unidade federativa do Brasil
        "Q485258",  # estado do Brasil
        "Q35657",  # estado dos Estados Unidos
        "Q107390",  # estado federado
    }
)


@dataclass(frozen=True)
class Pedido:
    cargo: str  # como será dito: "prefeito", "primeira-ministra"
    artigo: str  # "O" ou "A"
    preposicao: str  # "de", "da", "do", "dos", "das" ("" no papa)
    lugar: str  # como foi dito ("" no papa)
    propriedade: str
    tipo: str  # "municipio", "estado", "pais" ou "vaticano"


_CARGO = r"prefeit[oa]|governador(?:a)?|president[ea]|primeir[oa][\s-]+ministr[oa]|rei|rainha|papa"
_VERBO = r"(?:é|e|eh|está|esta|tá|ta|seria)"
# "quem é o prefeito de X", "qual (é) o prefeito de X", "quem (é) que é…", "qual o nome do
# prefeito de X", "…lá de X", "…de X, Goiás".
_PERGUNTA = re.compile(
    rf"\b(?:quem|qual)(?:\s+(?:é\s+)?que)?(?:\s+{_VERBO})?(?:\s+o\s+nome\s+d[oa])?"
    rf"\s+(?:(?P<artigo>[oa])\s+)?(?:atual\s+)?"
    rf"(?P<cargo>{_CARGO})(?:\s+atual)?(?:\s+(?:lá|aí|ali))?"
    r"(?:\s+(?P<prep>d[aoe]s?)\s+(?P<lugar>[^?!.;]+?))?"
    r"(?:,?\s+(?:agora|hoje|atualmente|no\s+momento|neste\s+momento))?\s*[?!.]*\s*$",
    re.IGNORECASE,
)
# "cidade de Anápolis", "estado de Goiás": fica o nome, com a preposição de dentro.
_TIPO_DO_LUGAR = re.compile(
    r"(?:cidade|munic[ií]pio|estado|pa[ií]s)\s+(?P<prep>d[aoe]s?)\s+(?P<lugar>.+)", re.I
)
# "Anápolis, Goiás", "Anápolis em Goiás": fica a cidade.
_COMPLEMENTO = re.compile(r"\s*,\s*|\s+(?:em|no|na)\s+", re.I)


def _tipo(cargo: str) -> tuple[str, str]:
    if cargo.startswith("prefeit"):
        return CHEFE_DE_GOVERNO, "municipio"
    if cargo.startswith("governador"):
        return CHEFE_DE_GOVERNO, "estado"
    if cargo.startswith("primeir"):
        return CHEFE_DE_GOVERNO, "pais"
    if cargo == "papa":
        return CHEFE_DE_ESTADO, "vaticano"
    return CHEFE_DE_ESTADO, "pais"  # presidente, rei, rainha


def pedido(texto: str) -> Pedido | None:
    """O cargo e o lugar da pergunta ("quem é o atual prefeito de Goiânia?"), ou None
    se a fala não é uma pergunta de cargo que o Wikidata responde."""
    if not (m := _PERGUNTA.search(texto or "")):
        return None
    cargo = re.sub(r"[\s-]+", "-", m["cargo"].lower())
    propriedade, tipo = _tipo(cargo)
    lugar = _COMPLEMENTO.split((m["lugar"] or "").strip())[0]
    preposicao = (m["prep"] or "").lower()
    if t := _TIPO_DO_LUGAR.fullmatch(lugar):
        preposicao, lugar = t["prep"].lower(), t["lugar"]
    if tipo != "vaticano" and not lugar:
        return None
    if tipo == "vaticano":
        lugar, preposicao = "", ""
    feminino = cargo in ("prefeita", "governadora", "presidenta", "rainha") or (
        cargo.startswith("primeira")
    )
    artigo = (m["artigo"] or ("a" if feminino else "o")).upper()
    return Pedido(cargo, artigo, preposicao, lugar[:80], propriedade, tipo)


_EM = {"de": "em", "da": "na", "do": "no", "das": "nas", "dos": "nos"}


def fala(p: Pedido, nome: str, lugar: str) -> str:
    """ "O prefeito de Goiânia é Sandro Mabel." (sem citar a fonte). Para rei e rainha,
    "Quem reina na Dinamarca é Frederico X.": o P35 não diz se é rei ou rainha, e a
    pergunta "quem é a rainha da Dinamarca?" tem rei."""
    if p.tipo == "vaticano":
        return f"{p.artigo} {p.cargo} é {nome}."
    if p.cargo in ("rei", "rainha"):
        return f"Quem reina {_EM[p.preposicao]} {lugar} é {nome}."
    return f"{p.artigo} {p.cargo} {p.preposicao} {lugar} é {nome}."


def _valor(declaracao: dict) -> str | None:
    valor = (declaracao.get("mainsnak") or {}).get("datavalue", {}).get("value")
    return valor.get("id") if isinstance(valor, dict) else None


def _inicio(declaracao: dict) -> str:
    for q in (declaracao.get("qualifiers") or {}).get(INICIO, []):
        tempo = (q.get("datavalue") or {}).get("value", {}).get("time")
        if isinstance(tempo, str):
            return tempo.lstrip("+")
    return ""


def _melhor(declaracoes: list) -> dict | None:
    """A declaração em vigor: sem data de fim e não depreciada; a preferida antes da
    normal e, empatando, a de início mais recente."""
    validas = [
        d
        for d in declaracoes or []
        if isinstance(d, dict)
        and d.get("rank") != "deprecated"
        and FIM not in (d.get("qualifiers") or {})
        and _valor(d)
    ]
    if not validas:
        return None
    return max(validas, key=lambda d: (d.get("rank") == "preferred", _inicio(d)))


def vigente(declaracoes: list) -> str | None:
    """O item (Q…) da declaração em vigor (ver _melhor)."""
    melhor = _melhor(declaracoes)
    return _valor(melhor) if melhor else None


def _hoje() -> date:
    return date.today()


def recente(declaracao: dict, hoje: date | None = None) -> bool:
    """Começou há menos de MANDATO_ANOS. Sem data de início, não dá para saber: não vale."""
    if not (m := re.match(r"(\d{4})-(\d{2})-(\d{2})", _inicio(declaracao))):
        return False
    ano, mes, dia = (int(x) for x in m.groups())
    hoje = hoje or _hoje()
    return (ano + MANDATO_ANOS, mes, dia) > (hoje.year, hoje.month, hoje.day)


def _serve(tipo: str, instancias: set[str]) -> bool:
    if tipo == "pais":
        return bool(instancias & PAISES)
    if tipo == "estado":
        return bool(instancias & ESTADOS)
    return not instancias & (PAISES | ESTADOS)  # município: nem país nem estado


async def _declaracoes(item: str, propriedade: str) -> list:
    dados = await obter_json(
        API,
        {"action": "wbgetclaims", "entity": item, "property": propriedade, "format": "json"},
    )
    return ((dados or {}).get("claims") or {}).get(propriedade) or []


def _sem_acento(texto: str) -> str:
    """ "Anápolis" e "anapolis" (o Whisper às vezes tira o acento) contam igual."""
    decomposto = unicodedata.normalize("NFD", texto.casefold())
    return "".join(c for c in decomposto if not unicodedata.combining(c))


async def _candidatos(lugar: str) -> list[tuple[str, str]]:
    dados = await obter_json(
        API,
        {
            "action": "wbsearchentities",
            "search": lugar,
            "language": "pt",
            "uselang": "pt",
            "type": "item",
            "limit": str(CANDIDATOS),
            "format": "json",
        },
    )
    achados = [
        (r["id"], r.get("label") or lugar)
        for r in (dados or {}).get("search") or []
        if isinstance(r, dict) and re.fullmatch(r"Q\d+", str(r.get("id", "")))
    ]
    iguais = [a for a in achados if _sem_acento(a[1]) == _sem_acento(lugar)]
    return iguais or achados


async def _nome(item: str) -> str | None:
    dados = await obter_json(
        API,
        {
            "action": "wbgetentities",
            "ids": item,
            "props": "labels",
            "languages": "pt|pt-br|en",
            "format": "json",
        },
    )
    rotulos = ((dados or {}).get("entities") or {}).get(item, {}).get("labels") or {}
    for lingua in ("pt-br", "pt", "en"):
        if valor := (rotulos.get(lingua) or {}).get("value"):
            return valor
    return None


async def _titulos(itens: list[str]) -> dict[str, str]:
    """Item → título do artigo na Wikipédia em português."""
    if not itens:
        return {}
    dados = await obter_json(
        API,
        {
            "action": "wbgetentities",
            "ids": "|".join(itens),
            "props": "sitelinks",
            "sitefilter": "ptwiki",
            "format": "json",
        },
    )
    entidades = (dados or {}).get("entities") or {}
    titulos = {}
    for item in itens:
        links = (entidades.get(item) or {}).get("sitelinks") or {}
        if isinstance(titulo := (links.get("ptwiki") or {}).get("title"), str):
            titulos[item] = titulo
    return titulos


_SUBPREDEFINICAO = re.compile(r"\{\{\s*(Info/[^{}|\n]+/[^{}|\n]+?)\s*\}\}")
_NOME = re.compile(r"[^\W\d_](?:[^\W\d_]|[ .'-])*", re.UNICODE)
_SEM_OCUPANTE = frozenset({"nenhum", "nenhuma", "vago", "vaga", "n/a"})


def campo(wikitexto: str, nome: str) -> str | None:
    """O valor cru do campo ("| prefeito = [[Sandro Mabel]]"), ou, na Info/Assentamento,
    o líder_nomeN cujo líder_títuloN fala do cargo."""
    if m := re.search(rf"^\s*\|\s*{nome}\s*=(.*)$", wikitexto, re.M | re.I):
        return m[1]
    for t in re.finditer(r"^\s*\|\s*líder_título(\d*)\s*=(.*)$", wikitexto, re.M):
        if re.search(nome, t[2], re.I):
            n = re.search(rf"^\s*\|\s*líder_nome{t[1]}\s*=(.*)$", wikitexto, re.M)
            return n[1] if n else None
    return None


def limpar_nome(valor: str) -> str | None:
    """ "[[Bruno Soares Reis|Bruno Reis]]<ref>…</ref> (PL)" → "Bruno Reis". Só fica o que
    é nome (letras, espaço, ponto, apóstrofo, hífen); o resto descarta o valor."""
    v = re.sub(r"<!--.*?-->|<ref[^>]*/>|<ref[^>]*>.*?</ref>|<ref[^>]*>.*$", "", valor, flags=re.S)
    v = re.split(r"<br\s*/?>|\(|,|;", v)[0]
    while (sem := re.sub(r"\{\{[^{}]*\}\}", "", v)) != v:
        v = sem
    v = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", v)
    v = re.sub(r"'{2,}", "", v).strip()
    if not v or v.casefold() in _SEM_OCUPANTE or not _NOME.fullmatch(v) or len(v) > 80:
        return None
    return v


async def _wikitexto(titulo: str) -> str:
    """O começo (seção 0) do artigo. Pela revisão e não pelo action=parse: ~0,2 s em vez
    de ~1,2 s em São Paulo."""
    dados = await obter_json(
        WIKIPEDIA,
        {
            "action": "query",
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "rvsection": "0",
            "titles": titulo,
            "redirects": "1",
            "format": "json",
            "formatversion": "2",
        },
    )
    for pagina in ((dados or {}).get("query") or {}).get("pages") or []:
        revisoes = pagina.get("revisions") or [{}]
        texto = ((revisoes[0].get("slots") or {}).get("main") or {}).get("content")
        if isinstance(texto, str):
            return texto
    return ""


async def _da_caixa(titulo: str, nome_campo: str) -> str | None:
    """O ocupante pelo campo da caixa de informações; None sem o campo ou com falha
    (aí vale o Wikidata). As cidades grandes guardam a caixa numa predefinição à parte
    ("{{Info/Município do Brasil/São Paulo}}")."""
    try:
        texto = await _wikitexto(titulo)
        valor = campo(texto, nome_campo)
        if valor is None and (m := _SUBPREDEFINICAO.search(texto)):
            valor = campo(await _wikitexto(f"Predefinição:{m[1]}"), nome_campo)
    except (httpx.HTTPError, ValueError):
        return None
    return limpar_nome(valor) if valor else None


async def _ocupante(p: Pedido) -> tuple[str, str] | None:
    """(nome da pessoa, nome do lugar) ou None."""
    if p.tipo == "vaticano":
        candidatos = [(VATICANO, "")]
    else:
        candidatos = await _candidatos(p.lugar)
    nome_campo = CAMPOS.get(p.tipo)
    # O cargo e o tipo de cada candidato, todos em paralelo (só as duas propriedades),
    # e, para prefeito e governador, os títulos dos artigos.
    pedidos = [
        asyncio.gather(_declaracoes(item, p.propriedade), _declaracoes(item, INSTANCIA))
        for item, _ in candidatos
    ]
    titulos, *respostas = await asyncio.gather(
        _titulos([i for i, _ in candidatos] if nome_campo else []), *pedidos
    )
    for (item, rotulo), (cargo, instancias) in zip(candidatos, respostas, strict=True):
        tipos = {i for d in instancias if (i := _valor(d))}
        if not (p.tipo == "vaticano" or _serve(p.tipo, tipos)):
            continue
        if nome_campo and (titulo := titulos.get(item)):
            if nome := await _da_caixa(titulo, nome_campo):
                return nome, rotulo
        if not (melhor := _melhor(cargo)):
            continue
        if p.cargo not in VITALICIOS and not recente(melhor):
            return None  # o lugar é esse, mas o dado pode estar velho: fica para a busca
        nome = await _nome(_valor(melhor))
        return (nome, rotulo) if nome else None
    return None


_respostas = Cache(validade_s=6 * 3600)


async def wikidata(p: Pedido) -> Resultado:
    """Resultado com a fala em `dados["fala"]`; sem `fonte` (e sem fala) quando o
    Wikidata não tem o dado."""
    chave = (p.propriedade, p.tipo, p.lugar.casefold())
    if (guardado := _respostas.obter(chave)) is not None:
        return guardado
    nome = None
    if achado := await _ocupante(p):
        nome, lugar = achado
    if not nome:
        resultado = Resultado(json.dumps({"erro": "sem o dado"}, ensure_ascii=False))
    else:
        texto = json.dumps({"cargo": p.cargo, "lugar": lugar, "nome": nome}, ensure_ascii=False)
        resultado = Resultado(texto, FONTE, {"fala": fala(p, nome, lugar)})
    _respostas.guardar(chave, resultado)
    return resultado


def limpar() -> None:
    _respostas.limpar()
