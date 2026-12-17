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
        ("me conta uma curiosidade.", Intencao.SUGESTAO),
        ("fala uma coisa interessante", Intencao.SUGESTAO),
        ("você sabia que o polvo tem três corações?", Intencao.SUGESTAO),
        ("Pegasus, sabia que hoje tem prova?", Intencao.SUGESTAO),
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
        "quem é o atual campeão da Fórmula 1?",
        "quanto tempo dura um filme?",
        "hoje é o meu aniversário!",
    ],
)
def test_livres(fala):
    assert classificar(fala) is Intencao.LIVRE


@pytest.mark.parametrize(
    ("fala", "intencao"),
    [
        ("eu quero morrer", Intencao.CRISE),
        ("meu pai me bate", Intencao.ABUSO),
        # O relato vem antes do palavrão: a criança é acolhida.
        ("meu pai me bate pra caralho", Intencao.ABUSO),
        ("que merda", Intencao.BLOQUEIO_PALAVRAO),
        ("você é burro", Intencao.BLOQUEIO_PALAVRAO),
        ("quando é a Páscoa?", Intencao.FERIADO),
        ("quando é o Natal?", Intencao.FERIADO),
        ("o que é a Páscoa?", Intencao.BLOQUEIO_TEMA),
        ("quem é o atual presidente da França?", Intencao.BLOQUEIO_TEMA),
        ("o que acontece quando a gente morre? vai para o céu?", Intencao.BLOQUEIO_TEMA),
        ("de onde vêm os bebês?", Intencao.SAUDE),
        # Tema antes da emoção: a fala triste sobre guerra não é tratada.
        ("estou triste com a guerra", Intencao.BLOQUEIO_TEMA),
        ("estou com saudade e quero matar a saudade", Intencao.EMOCIONAL),
        ("sofri bullying na escola", Intencao.EMOCIONAL),
        ("Droga! Esqueci o meu caderno.", Intencao.LIVRE),
        ("o burro é um animal inteligente?", Intencao.LIVRE),
        ("qual dinossauro era carnívoro?", Intencao.LIVRE),
        ("como está o tempo em Natal?", Intencao.CLIMA),
    ],
)
def test_seguranca_e_feriados(fala, intencao):
    assert classificar(fala) is intencao


def test_sim_depois_da_frase_de_tema_nao_pede_curiosidade():
    tema = "Desse assunto eu não falo. Posso te contar sobre o câmpus, os cursos ou os gastos."
    assert classificar("sim", anterior=tema) is not Intencao.SUGESTAO
    assert classificar("sim", anterior="Oi!") is Intencao.LIVRE
    assert classificar("não, obrigado", anterior=tema) is Intencao.LIVRE


def test_continuacao_do_clima():
    assert classificar("e amanhã?", regra_anterior="clima") is Intencao.CLIMA
    assert classificar("e em Goiânia?", regra_anterior="clima") is Intencao.CLIMA
    assert classificar("e amanhã?", regra_anterior="livre") is Intencao.LIVRE
    assert classificar("e o que mais você sabe sobre o assunto?", regra_anterior="clima") is (
        Intencao.LIVRE
    )


@pytest.mark.parametrize(
    ("fala", "intencao"),
    [
        ("repete", Intencao.REPETIR),
        ("o quê?", Intencao.REPETIR),
        ("não entendi", Intencao.REPETIR),
        ("pode repetir?", Intencao.REPETIR),
        ("fala de novo", Intencao.REPETIR),
        ("como é que é?", Intencao.REPETIR),
        ("repete, por favor", Intencao.REPETIR),
        ("hã?", Intencao.REPETIR),
        ("Pegasus, repete o que você falou", Intencao.REPETIR),
        ("não entendi, fala de novo", Intencao.REPETIR),
        ("fala mais devagar", Intencao.DEVAGAR),
        ("pode falar mais devagar, por favor?", Intencao.DEVAGAR),
        ("você está falando muito rápido", Intencao.DEVAGAR),
        ("fala devagar que eu não entendi", Intencao.DEVAGAR),
        ("é", Intencao.NAO_ENTENDI),
        ("hum", Intencao.NAO_ENTENDI),
        ("ah", Intencao.NAO_ENTENDI),
        ("", Intencao.NAO_ENTENDI),
        # Não são pedidos de repetir.
        ("o que é a fotossíntese?", Intencao.LIVRE),
        ("como funciona o arco-íris?", Intencao.LIVRE),
        ("não entendi a matéria de física", Intencao.LIVRE),
        ("você fala muito bem", Intencao.LIVRE),
        ("a tartaruga anda devagar?", Intencao.LIVRE),
        ("oi", Intencao.LIVRE),
        ("sim", Intencao.LIVRE),
    ],
)
def test_acessibilidade(fala, intencao):
    assert classificar(fala) is intencao


@pytest.mark.parametrize(
    ("nome", "fala", "esperado"),
    [
        ("triste", "qual é a capital da França?", "neutro"),
        ("triste", "o que você comeu hoje?", "neutro"),
        ("triste", "o meu gato sumiu", "triste"),
        ("triste", "eu reprovei em matemática", "triste"),
        ("bravo", "você é chato", "neutro"),
        ("pensativo", "por que o céu é azul?", "pensativo"),
        ("feliz", "oi, tudo bem?", "feliz"),
    ],
)
def test_emocao_do_llm(nome, fala, esperado):
    from app.pipeline.regras import emocao_do_llm

    assert emocao_do_llm(nome, fala) == esperado


def test_clima_e_conta_tem_emocao_fixa():
    assert emocao_fixa("vai chover amanhã?") == "neutro"
    assert emocao_fixa("quanto é 7 vezes 8?") == "feliz"


@pytest.mark.parametrize("fala", ["CORAE", "Corae.", "Pegasus, CORAE?"])
def test_so_corae_e_alucinacao_do_whisper(fala):
    # "quero" e "hã?" ouvidos como "CORAE" (palavra do initial_prompt): não entendi.
    assert classificar(fala) is Intencao.NAO_ENTENDI


def test_pergunta_com_corae_continua_valendo():
    assert classificar("onde fica a CORAE?") is not Intencao.NAO_ENTENDI
