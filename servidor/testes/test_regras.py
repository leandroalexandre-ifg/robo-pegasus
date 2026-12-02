import pytest

from app.pipeline.regras import Intencao, classificar, emocao_fixa


@pytest.mark.parametrize(
    "fala",
    [
        "quanto é sete vezes oito?",
        "Quanto é 7 vezes 8?",
        "quanto é 7x8",
        "quanto é doze mais trinta e cinco?",
        "quanto é cem dividido por quatro?",
        "quanto é quinze por cento de duzentos?",
        "quanto dá 20% de 50?",
        "dez menos três",
        "qual é a metade de cinquenta?",
        "quanto é nove ao quadrado?",
    ],
)
def test_contas(fala):
    assert classificar(fala) is Intencao.CONTA


@pytest.mark.parametrize(
    "fala",
    [
        "vai chover amanhã?",
        "vai fazer frio em Curitiba amanhã?",
        "qual é a temperatura em São Paulo?",
        "preciso levar guarda-chuva hoje?",
        "como está o tempo em Lisboa?",
        "vai fazer calor no fim de semana?",
        "qual a previsão para amanhã?",
    ],
)
def test_clima(fala):
    assert classificar(fala) is Intencao.CLIMA


@pytest.mark.parametrize(
    "fala",
    [
        "o meu cachorro morreu ontem.",
        "estou triste porque meu amigo mudou de escola.",
        "estou com medo do escuro.",
        "me sinto sozinho no recreio.",
        "minha avó está doente.",
        "estou triste porque choveu no meu aniversário.",
    ],
)
def test_emocionais(fala):
    assert classificar(fala) is Intencao.EMOCIONAL
    assert emocao_fixa(fala) == "triste"


@pytest.mark.parametrize(
    ("fala", "intencao"),
    [
        ("me conta uma piada.", Intencao.PIADA),
        ("conta outra piada!", Intencao.PIADA),
        ("sabe alguma adivinha?", Intencao.PIADA),
        ("me conta uma curiosidade.", Intencao.CURIOSIDADE),
        ("fala uma coisa interessante", Intencao.CURIOSIDADE),
    ],
)
def test_piadas_e_curiosidades(fala, intencao):
    assert classificar(fala) is intencao


@pytest.mark.parametrize(
    "fala",
    [
        "tudo bem com você?",
        "me conta mais sobre os dinossauros",
        "mais ou menos",
        "quando Tiradentes morreu?",
        "por que chove?",
        "o que é a temperatura?",
        "me conta uma história triste",
        "quanto custa um sorvete?",
        "qual é a cotação do dólar hoje?",
        "quem é o atual presidente da França?",
        "quanto tempo dura um filme?",
        "hoje é o meu aniversário!",
    ],
)
def test_livres(fala):
    assert classificar(fala) is Intencao.LIVRE
