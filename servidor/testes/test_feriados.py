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
