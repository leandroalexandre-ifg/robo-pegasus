import asyncio

import httpx
import pytest

from app.ferramentas import rede, wikidata


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        (
            "quem é o atual prefeito de Goiânia?",
            ("prefeito", "O", "de", "Goiânia", "P6", "municipio"),
        ),
        (
            "Ei, Pegasus, quem é a prefeita de Inhumas",
            ("prefeita", "A", "de", "Inhumas", "P6", "municipio"),
        ),
        ("quem é o governador de Goiás agora?", ("governador", "O", "de", "Goiás", "P6", "estado")),
        (
            "Quem é o atual presidente dos Estados Unidos?",
            ("presidente", "O", "dos", "Estados Unidos", "P35", "pais"),
        ),
        (
            "quem é o primeiro ministro do Reino Unido?",
            ("primeiro-ministro", "O", "do", "Reino Unido", "P6", "pais"),
        ),
        ("quem é a rainha da Dinamarca?", ("rainha", "A", "da", "Dinamarca", "P35", "pais")),
        ("quem é o papa?", ("papa", "O", "", "", "P35", "vaticano")),
    ],
)
def test_pedido(texto, esperado):
    assert wikidata.pedido(texto) == wikidata.Pedido(*esperado)


@pytest.mark.parametrize(
    "texto",
    [
        "quem é o atual secretário-geral da ONU?",
        "quem é o técnico da seleção?",
        "quem é o presidente?",  # sem lugar
        "o presidente da França visitou o Brasil",
        "quem foi o primeiro presidente do Brasil?",
    ],
)
def test_nao_e_pergunta_de_cargo(texto):
    assert wikidata.pedido(texto) is None


def _declaracao(item, rank="normal", inicio=None, fim=None):
    qualificadores = {}
    if inicio:
        qualificadores["P580"] = [{"datavalue": {"value": {"time": f"+{inicio}-01-01T00:00:00Z"}}}]
    if fim:
        qualificadores["P582"] = [{"datavalue": {"value": {"time": f"+{fim}-01-01T00:00:00Z"}}}]
    return {
        "rank": rank,
        "mainsnak": {"datavalue": {"value": {"id": item}}},
        "qualifiers": qualificadores,
    }


def test_vigente():
    assert (
        wikidata.vigente([_declaracao("Q1", inicio=2017, fim=2021), _declaracao("Q2", inicio=2021)])
        == "Q2"
    )
    assert (
        wikidata.vigente([_declaracao("Q1", inicio=2025), _declaracao("Q2", inicio=2021)]) == "Q1"
    )
    assert (
        wikidata.vigente([_declaracao("Q1", inicio=2025), _declaracao("Q2", "preferred")]) == "Q2"
    )
    assert wikidata.vigente([_declaracao("Q1", "deprecated")]) is None
    assert wikidata.vigente([_declaracao("Q1", fim=2020)]) is None
    assert wikidata.vigente([]) is None


@pytest.fixture
def api():
    """Wikidata falso: Goiânia (município com prefeito), Goiás (estado e município)."""
    pedidos = []
    busca = {
        "Goiânia": [("Q83189", "Goiânia")],
        "Goiás": [("Q427697", "Goiás"), ("Q41587", "Goiás")],  # o município vem antes
        "Inhumas": [("Q986245", "Inhumas")],
    }
    declaracoes = {
        ("Q83189", "P31"): [_declaracao("Q3184121")],
        ("Q83189", "P6"): [
            _declaracao("Q9", inicio=2021, fim=2025),
            _declaracao("Q10", inicio=2025),
        ],
        ("Q427697", "P31"): [_declaracao("Q3184121")],
        ("Q427697", "P6"): [_declaracao("Q11", inicio=2025)],
        ("Q41587", "P31"): [_declaracao("Q20617590")],
        ("Q41587", "P6"): [_declaracao("Q12", inicio=2019)],
        ("Q986245", "P31"): [_declaracao("Q3184121")],
    }
    nomes = {"Q10": "Sandro Mabel", "Q12": "Fulano de Tal"}

    def responder(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        assert pedido.url.host == "www.wikidata.org"
        q = pedido.url.params
        if q["action"] == "wbsearchentities":
            itens = [{"id": i, "label": r} for i, r in busca.get(q["search"], [])]
            return httpx.Response(200, json={"search": itens})
        if q["action"] == "wbgetclaims":
            lista = declaracoes.get((q["entity"], q["property"]), [])
            return httpx.Response(200, json={"claims": {q["property"]: lista}})
        item = q["ids"]
        rotulos = {"pt": {"value": nomes[item]}} if item in nomes else {}
        return httpx.Response(200, json={"entities": {item: {"labels": rotulos}}})

    rede.usar_transporte(httpx.MockTransport(responder))
    wikidata.limpar()
    yield pedidos
    asyncio.run(rede.fechar())
    rede.usar_transporte(None)


def _perguntar(texto):
    return asyncio.run(wikidata.wikidata(wikidata.pedido(texto)))


def test_prefeito_vigente_e_fala_sem_fonte(api):
    r = _perguntar("quem é o atual prefeito de Goiânia?")
    assert r.dados["fala"] == "O prefeito de Goiânia é Sandro Mabel."
    assert r.fonte == "a Wikipédia"
    assert "Segundo" not in r.dados["fala"]


def test_governador_pula_o_municipio_de_mesmo_nome(api):
    r = _perguntar("quem é o governador de Goiás?")
    assert r.dados["fala"] == "O governador de Goiás é Fulano de Tal."


def test_sem_o_dado_fica_para_a_busca(api):
    r = _perguntar("quem é o prefeito de Inhumas?")
    assert r.fonte is None and r.dados is None


def test_resposta_guardada_em_cache(api):
    _perguntar("quem é o prefeito de Goiânia?")
    n = len(api)
    _perguntar("quem é o atual prefeito de Goiânia?")
    assert len(api) == n


def test_fala_de_rei_e_rainha():
    p = wikidata.pedido("quem é a rainha da Dinamarca?")
    assert wikidata.fala(p, "Frederico X", "Dinamarca") == "Quem reina na Dinamarca é Frederico X."
