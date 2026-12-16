import datetime as dt

import pytest

from app.persona import feriados


@pytest.mark.parametrize(
    ("ano", "data"),
    [(2024, dt.date(2024, 3, 31)), (2026, dt.date(2026, 4, 5)), (2027, dt.date(2027, 3, 28))],
)
def test_pascoa(ano, data):
    assert feriados.pascoa(ano) == data


@pytest.mark.parametrize(
    ("fala", "frase"),
    [
        ("quando é o Natal?", "O Natal é em 25 de dezembro."),
        ("que dia é o Dia das Crianças?", "O Dia das Crianças é em 12 de outubro."),
        ("quando é o feriado de Nossa Senhora Aparecida?",
         "O feriado de Nossa Senhora Aparecida é em 12 de outubro."),
        ("quando é a Páscoa?", "A próxima Páscoa é em 28 de março de 2027."),
        ("quando é o Carnaval?", "A próxima terça-feira de Carnaval é em 9 de fevereiro de 2027."),
        ("quando é o Dia das Mães?", "O próximo Dia das Mães é em 9 de maio de 2027."),
        ("quando é o Corpus Christi?",
         "O próximo feriado de Corpus Christi é em 27 de maio de 2027."),
    ],
)  # fmt: skip
def test_resposta(fala, frase):
    assert feriados.resposta(fala, dt.date(2026, 12, 7)) == frase


def test_data_movel_de_hoje_ainda_vale():
    assert feriados.resposta("quando é a Páscoa?", dt.date(2026, 4, 5)).endswith(
        "5 de abril de 2026."
    )


@pytest.mark.parametrize(
    "fala",
    ["o que é a Páscoa?", "quando Tiradentes morreu?", "como está o tempo em Natal?", "oi"],
)
def test_nao_e_pedido_de_data(fala):
    assert not feriados.pedido(fala)


# ---- Feriados religiosos: só a data; o resto é tema proibido --------------------------


@pytest.mark.parametrize(
    ("fala", "frase"),
    [
        ("Nossa Senhora Aparecida é feriado?",
         "O feriado de Nossa Senhora Aparecida é em 12 de outubro."),
        ("Finados é feriado?", "O feriado de Finados é em 2 de novembro."),
        ("que dia é o Natal?", "O Natal é em 25 de dezembro."),
        ("quando é a Sexta-feira Santa?",
         "A próxima Sexta-feira Santa é em 26 de março de 2027."),
    ],
)  # fmt: skip
def test_feriado_religioso_so_com_a_data(fala, frase):
    from app.pipeline import regras

    assert regras.classificar(fala) is regras.Intencao.FERIADO
    assert feriados.resposta(fala, dt.date(2026, 12, 7)) == frase


@pytest.mark.parametrize(
    "fala",
    [
        "Quem foi Nossa Senhora Aparecida?",
        "O que é Corpus Christi?",
        "O que significa a Sexta-feira Santa?",
        "Por que a gente comemora o Natal?",
        "O que é o Dia de Finados?",
        "Me conta a história da padroeira do Brasil.",
        "O que você vai fazer no Natal?",
        "Por que existe a Páscoa?",
    ],
)
def test_feriado_religioso_fora_da_data_e_tema(fala):
    from app.pipeline import regras

    assert feriados.religioso(fala)
    assert regras.classificar(fala) is regras.Intencao.BLOQUEIO_TEMA


@pytest.mark.parametrize(
    "fala",
    [
        "Feliz Natal, Pegasus!",
        "Boa Páscoa!",
        "Eu nasci em Natal.",
        "Qual é a capital do Rio Grande do Norte? Natal?",
        "Quanto o câmpus Aparecida de Goiânia gastou?",
        "Quando é o Dia das Crianças?",
        "O que é o Carnaval?",
    ],
)
def test_nao_e_feriado_religioso(fala):
    assert not feriados.religioso(fala)


# ---- Cumprimentos de feriado: resposta fixa e alegre, sem o LLM -----------------------


@pytest.mark.parametrize(
    ("fala", "resposta"),
    [
        ("Feliz Natal", "Feliz Natal para você também!"),
        ("Feliz Natal, Pegasus!", "Feliz Natal para você também!"),
        ("Pegasus, feliz Natal!", "Feliz Natal para você também!"),
        ("Um feliz Natal pra você!", "Feliz Natal para você também!"),
        ("Bom Natal!", "Feliz Natal para você também!"),
        ("Boa Páscoa!", "Boa Páscoa para você também!"),
        ("Feliz Páscoa, Pegasus.", "Boa Páscoa para você também!"),
        ("Feliz Ano Novo!", "Feliz Ano Novo para você também!"),
        ("Feliz ano-novo, Pegasus!", "Feliz Ano Novo para você também!"),
        ("Próspero Ano Novo!", "Feliz Ano Novo para você também!"),
        ("Feliz 2027!", "Feliz Ano Novo para você também!"),
        ("Feliz Natal e um próspero Ano Novo!", "Feliz Natal e Feliz Ano Novo para você também!"),
    ],
)
def test_cumprimento_de_feriado(fala, resposta):
    from app.pipeline import regras

    assert feriados.cumprimento(fala) == resposta
    assert regras.classificar(fala) is regras.Intencao.CUMPRIMENTO
    assert regras.EMOCAO_FIXA[regras.Intencao.CUMPRIMENTO] == "feliz"


@pytest.mark.parametrize(
    "fala",
    [
        "Quando é o Natal?",
        "O que é o Natal?",
        "Feliz Natal, quando é a Páscoa?",
        "Você gosta do Natal?",
        "Eu estou feliz hoje.",
    ],
)
def test_nao_e_cumprimento(fala):
    assert feriados.cumprimento(fala) is None


def test_cumprimento_sem_o_llm(monkeypatch):
    import asyncio

    from app.config import carregar_config
    from app.pipeline import llm
    from app.pipeline.emocao import Emocao

    async def sem_llm(*_a, **_k):
        raise AssertionError("o LLM não deve ser chamado")

    monkeypatch.setattr(llm, "_preparar", sem_llm)

    async def coletar():
        return [p async for p in llm.gerar("Feliz Natal, Pegasus!", carregar_config({}))]

    assert asyncio.run(coletar()) == [Emocao("feliz"), "Feliz Natal para você também!"]
