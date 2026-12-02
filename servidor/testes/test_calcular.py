import json

import pytest

from app.ferramentas import calcular
from app.ferramentas.calcular import ContaInvalida, avaliar, formatar


@pytest.mark.parametrize(
    ("expressao", "valor"),
    [
        ("7 * 8", 56),
        ("7 x 8", 56),
        ("7×8", 56),
        ("100 / 4", 25),
        ("100 ÷ 8", 12.5),
        ("12 + 35", 47),
        ("10 - 25", -15),
        ("15% * 200", 30),
        ("200 * 15 %", 30),
        ("(2 + 3) * 4", 20),
        ("3,5 + 1,5", 5),
        ("2 ^ 10", 1024),
        ("-3 * -3", 9),
    ],
)
def test_contas(expressao, valor):
    assert avaliar(expressao) == pytest.approx(valor)


@pytest.mark.parametrize(
    "expressao",
    [
        "__import__('os').system('ls')",
        "open('x')",
        "a + 1",
        "(1).real",
        "[1, 2][0]",
        "lambda: 1",
        "1 / 0",
        "9 ** 999",
        "10 ** 20",
        "1 +",
        "",
        "1" * 200,
    ],
)
def test_recusa_o_que_nao_e_conta_simples(expressao):
    with pytest.raises(ContaInvalida):
        avaliar(expressao)


def test_formatar_em_portugues():
    assert formatar(56.0) == "56"
    assert formatar(12.5) == "12,5"
    assert formatar(1 / 3) == "0,3333"


def test_calcular_devolve_json():
    assert json.loads(calcular.calcular("7 * 8")) == {
        "expressao": "7 * 8",
        "resultado": "56",
    }
    assert "erro" in json.loads(calcular.calcular("1 / 0"))


@pytest.mark.parametrize(
    ("expressao", "resultado", "dita"),
    [
        ("7 * 8", "56", "7 vezes 8 dá 56."),
        ("7x8", "56", "7 vezes 8 dá 56."),
        ("15% * 200", "30", "15 por cento de 200 dá 30."),
        ("200 * 15%", "30", "15 por cento de 200 dá 30."),
        ("100 / 4", "25", "100 dividido por 4 dá 25."),
        ("3,5 + 1,5", "5", "3,5 mais 1,5 dá 5."),
        ("(2 + 3) * 4", "20", "Dá 20."),
        ("2 ** 10", "1024", "Dá 1024."),
        ("-3 * 2", "-6", "Dá -6."),
    ],
)
def test_fala_da_conta(expressao, resultado, dita):
    assert calcular.fala(expressao, resultado) == dita
