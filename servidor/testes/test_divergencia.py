import pytest

from app.ferramentas.divergencia import agrupar, desempate, divergem, mesma, sem_resposta


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Emmanuel Macron", "Macron"),
        ("Macron, desde 2017", "Emmanuel Macron"),
        ("R$ 5,41", "5.41 reais"),
        ("Lula", "Luiz Inácio Lula da Silva"),
        ("o atual presidente é Lula", "Lula"),
    ],
)
def test_mesma_resposta(a, b):
    assert mesma(a, b)


@pytest.mark.parametrize(
    ("a", "b"),
    [("5,41", "5,43"), ("Macron", "Hollande"), ("Elon Musk", "Jeff Bezos"), ("", "Lula")],
)
def test_respostas_diferentes(a, b):
    assert not mesma(a, b)


@pytest.mark.parametrize("r", ["", " ", "-", "nenhuma", "Não informa", "não menciona o cargo"])
def test_sem_resposta(r):
    assert sem_resposta(r)


def test_divergencia_precisa_de_duas_fontes_diferentes():
    assert not divergem(agrupar([("a", "Macron"), ("b", "Emmanuel Macron"), ("c", "")]))
    assert not divergem(agrupar([("a", "Macron"), ("a", "Hollande")]))  # mesmo domínio
    assert divergem(agrupar([("a", "Macron"), ("b", "Hollande")]))


def test_desempate():
    grupos = agrupar([("a", "Macron"), ("b", "Hollande"), ("c", "Emmanuel Macron")])
    assert desempate(grupos, "Emmanuel Macron").fontes == ["a", "c"]
    assert desempate(grupos, "Sarkozy") is None
    assert desempate(grupos, "") is None


def test_consenso_precisa_de_duas_fontes_e_nenhuma_divergencia():
    from app.ferramentas.divergencia import consenso

    assert consenso(agrupar([("a", "Macron"), ("b", "Emmanuel Macron")])).completa == (
        "Emmanuel Macron"
    )
    assert consenso(agrupar([("a", "Macron"), ("b", "")])) is None  # uma fonte só
    assert consenso(agrupar([("a", "Macron"), ("b", "Macron"), ("c", "Hollande")])) is None


@pytest.mark.parametrize(
    ("pergunta", "dita"),
    [
        (
            "quem é o atual técnico da seleção brasileira?",
            "Segundo uma busca na internet, o atual técnico da seleção brasileira é "
            "Carlo Ancelotti.",
        ),
        (
            "Qual é a cotação do dólar hoje?",
            "Segundo uma busca na internet, a cotação do dólar hoje é Carlo Ancelotti.",
        ),
        (
            "quais são os campeões?",
            "Segundo uma busca na internet, os campeões são Carlo Ancelotti.",
        ),
        ("me fala do técnico", "Segundo uma busca na internet, a resposta é Carlo Ancelotti."),
    ],
)
def test_fala_do_consenso(pergunta, dita):
    from app.ferramentas.divergencia import fala

    assert fala(pergunta, "Carlo Ancelotti.", "uma busca na internet") == dita
