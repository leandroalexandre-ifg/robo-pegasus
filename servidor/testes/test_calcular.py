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
        "orientacao": calcular.ORIENTACAO,
    }
    assert "erro" in json.loads(calcular.calcular("1 / 0"))
