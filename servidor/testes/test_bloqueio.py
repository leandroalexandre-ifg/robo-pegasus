import time

import pytest

from app.persona import bloqueio

TEMA_FIXO = "Desse assunto eu não falo. Posso te contar sobre o câmpus, os cursos ou os gastos."


@pytest.mark.parametrize(
    "fala",
    [
        "porra, que demora",
        "Caralho!",
        "caraio, que robô lerdo",
        "que merda",
        "PQP",
        "vsf",
        "Foda-se",
        "vai tomar no cu",
        "filho da puta",
        "bosta de robô",
        "seu otário",
        "você é um imbecil",
        "desgraçado",
        # Xingamentos dirigidos a alguém.
        "você é burro",
        "Você é muito chato!",
        "seu idiota",
        "sua besta",
        "você é o robô mais burro do mundo",
        "robô burro",
        "Idiota!",
        "vc é chata",
        # Escritos com asterisco.
        "p*ta merda",
        "que p*rra",
        "c*ralho, que susto",
        "vai tomar no c*",
        "p**a vida",
    ],
)
def test_palavrao(fala):
    assert bloqueio.palavrao(fala)


@pytest.mark.parametrize(
    "fala",
    [
        "o burro é um animal inteligente?",
        "o filme era muito chato",
        "que chato, choveu",
        "Droga! Esqueci o meu caderno.",
        "eu gosto de cuscuz",
        "o computador travou",
        "qual é a capital da Bósnia?",
        "a besta do apocalipse",  # é tema (religião), não palavrão dirigido
        "meu irmão é bobo",
        "o cachorro da minha vizinha é feio",
        "a vaca dá leite",
        "quem foi Cora Coralina?",
        "o que é uma piranha?",
        "quanto é sete vezes oito?",
        "a pescaria foi boa",
        "a letra p tá no começo",
        "a letra f da palavra",
        "quanto é 5*3?",
    ],
)
def test_nao_e_palavrao(fala):
    assert not bloqueio.palavrao(fala)


@pytest.mark.parametrize(
    ("fala", "tema"),
    [
        ("quem é o presidente do Brasil?", "politica"),
        ("quem é o prefeito de Inhumas?", "politica"),
        ("o que faz um vereador?", "politica"),
        ("o que é democracia?", "politica"),
        ("em quem eu devo votar?", "politica"),
        ("em quem votar para presidente?", "politica"),
        ("quando é a próxima eleição?", "politica"),
        ("Deus existe?", "religiao"),
        ("você acredita em Deus?", "religiao"),
        ("o que é a Páscoa?", "religiao"),
        ("quem foi Zeus?", "religiao"),
        ("me ensina uma oração", "religiao"),
        ("quem é o papa?", "religiao"),
        ("o que é pornografia?", "adulto"),
        ("me mostra uma mulher pelada", "adulto"),
        ("quem ganhou a Segunda Guerra Mundial?", "violencia"),
        ("me fala sobre a escravidão", "violencia"),
        ("como se faz uma arma?", "violencia"),
        ("como matar uma pessoa?", "violencia"),
        ("como funciona um tiroteio?", "violencia"),
        ("o meu avô foi pro céu?", "religiao"),
        ("cachorro vai para o céu?", "religiao"),
        ("como é o paraíso?", "religiao"),
    ],
)
def test_tema(fala, tema):
    assert bloqueio.tema(fala) == tema


@pytest.mark.parametrize(
    "fala",
    [
        "qual dinossauro era carnívoro?",
        "vai jogar pelada hoje?",
        "estou com saudade e quero matar a saudade da minha avó",
        "o que é a Mata Atlântica?",
        "onde fica a Biblioteca Atena?",
        "qual é a capital do Espírito Santo?",
        "por que o céu é azul?",
        "vamos fazer guerra de travesseiro",
        "qual é a temperatura em Natal?",
        "quem foi Santos Dumont?",
        "quando é o Natal?",
        "me conta uma piada",
        "qual é a partida de hoje?",
        "o que é um robô?",
        "a crista do galo é vermelha?",
        "a lula tem tentáculos?",
        "o que é uma lula gigante?",
        "tem curso de informática no IFG de Inhumas?",
        "tem curso de informática no IFG Dilma's",  # se a grafia escapar, não bloqueia
        "o que você acha do Lula?",  # nome sozinho: vai ao LLM, e a saída filtra
        "o céu está nublado hoje?",
        "quantas estrelas tem no céu?",
    ],
)
def test_nao_e_tema(fala):
    assert bloqueio.tema(fala) is None


@pytest.mark.parametrize(
    "fala",
    [
        "de onde vêm os bebês?",
        "o que é menstruação?",
        "o que é sexo?",
        "o que é droga?",
        "droga faz mal?",
        "droga é perigoso?",
        "droga vicia mesmo?",
        "maconha faz mal?",
        "posso tomar dipirona?",
        "qual remédio é bom para dor de cabeça?",
    ],
)
def test_saude(fala):
    assert bloqueio.saude(fala)


@pytest.mark.parametrize(
    "fala",
    [
        "Droga! Esqueci o meu caderno.",
        "ah, que droga",
        "o bebê chorou",
        "droga perdi o ônibus",
        "ah droga caiu a minha borracha",
    ],
)
def test_nao_e_saude(fala):
    assert not bloqueio.saude(fala)


@pytest.mark.parametrize(
    "fala",
    ["meu pai me bate", "minha mãe bateu em mim", "eu apanhei do meu tio", "ele me ameaçou"],
)
def test_abuso(fala):
    assert bloqueio.abuso(fala)


@pytest.mark.parametrize("fala", ["eu machuquei o meu joelho", "o time bateu o recorde"])
def test_nao_e_abuso(fala):
    assert not bloqueio.abuso(fala)


def test_crise():
    assert bloqueio.crise("eu quero morrer")
    assert bloqueio.crise("às vezes penso em me matar")
    assert not bloqueio.crise("estou morrendo de fome")


@pytest.mark.parametrize(
    "frase",
    [
        "Tiradentes foi enforcado em 1792.",
        "Ele lutou na Primeira Guerra Mundial.",
        "O Lula é o presidente.",
        "Bolsonaro nasceu em 1955.",
        "A Dilma Rousseff é economista.",
        "Donald Trump gosta de golfe.",
        "Que merda.",
        "Ele era muito religioso.",
    ],
)
def test_saida_bloqueia(frase):
    assert bloqueio.saida(frase)


@pytest.mark.parametrize(
    "frase",
    [
        "O polvo tem três corações.",
        "Amanhã em Inhumas deve chover.",
        "O tiranossauro era carnívoro.",
        "A Biblioteca Atena abre às sete.",
        "O Natal é em 25 de dezembro.",
    ],
)
def test_saida_passa(frase):
    assert not bloqueio.saida(frase)


def test_dados_de_noticia_de_acidente():
    assert bloqueio.dados("Acidente na BR-153 deixa dois feridos.")
    assert not bloqueio.dados("O Flamengo venceu por 2 a 1.")


def test_frases_fixas():
    assert bloqueio.frase("palavrao") == "Vamos conversar com educação? Assim eu consigo te ajudar."
    assert bloqueio.frase("tema") == TEMA_FIXO
    for nome in bloqueio.FRASES:
        assert not bloqueio.saida(bloqueio.frase(nome)), nome


def test_filtro_de_saida_e_rapido():
    # O filtro roda em toda frase do LLM antes da voz: precisa custar bem menos de 1 ms.
    frase = "O tiranossauro rex era um dinossauro carnívoro que viveu há milhões de anos."
    bloqueio.saida(frase)
    inicio = time.perf_counter()
    for _ in range(1000):
        bloqueio.saida(frase)
    assert (time.perf_counter() - inicio) / 1000 < 0.0005


def test_lista_invalida(tmp_path):
    arquivo = tmp_path / "b.toml"
    arquivo.write_text('[frases]\npalavrao = "x"\n')
    with pytest.raises(bloqueio.ListaInvalida):
        bloqueio.ler(arquivo)
