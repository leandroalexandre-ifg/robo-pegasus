import pytest

from app.ferramentas.clima import fala

PREVISAO = {
    "current": {"temperature_2m": 24.6, "weather_code": 3},
    "daily": {
        # 2026-12-02 é quarta-feira; sábado e domingo são os índices 3 e 4.
        "time": [f"2026-12-0{d}" for d in range(2, 9)],
        "weather_code": [95, 95, 61, 63, 1, 0, 3],
        "temperature_2m_max": [30.6, 31.2, 27, 26, 29, 33, 28],
        "temperature_2m_min": [20.1, 21, 19, 18.6, 17, 20, 19],
        "precipitation_probability_max": [90, 97, 40, 70, 10, 5, 20],
    },
}
DADOS = {"cidade": "Goiânia", "previsao": PREVISAO}


@pytest.mark.parametrize(
    ("pergunta", "resposta"),
    [
        (
            "vai chover amanhã?",
            "Amanhã em Goiânia deve chover: a chance de chuva é de 97%, com trovoadas.",
        ),
        (
            "preciso levar guarda-chuva hoje?",
            "Hoje em Goiânia deve chover: a chance de chuva é de 90%, com trovoadas.",
        ),
        (
            "vai chover depois de amanhã?",
            "Depois de amanhã em Goiânia pode chover: a chance de chuva é de 40%, com chuva fraca.",
        ),
        (
            "vai chover no domingo?",
            "No domingo em Goiânia não deve chover: a chance de chuva é de 10%.",
        ),
        (
            "vai fazer calor amanhã?",
            "Amanhã em Goiânia vai fazer calor, com temperatura entre 21 e 31 graus.",
        ),
        (
            "vai fazer frio amanhã?",
            "Amanhã em Goiânia não vai fazer frio, com temperatura entre 21 e 31 graus.",
        ),
        (
            "qual é a temperatura?",
            "Agora em Goiânia faz 25 graus; hoje a temperatura fica entre 20 e 31 graus.",
        ),
        (
            "como está o tempo?",
            "Agora em Goiânia faz 25 graus, nublado; hoje: trovoadas, entre 20 e 31 graus, "
            "com 90% de chance de chuva.",
        ),
        (
            "qual é a previsão para o fim de semana?",
            "No sábado em Goiânia: chuva, entre 19 e 26 graus, com 70% de chance de chuva. "
            "E no domingo: poucas nuvens, entre 17 e 29 graus, com 10% de chance de chuva.",
        ),
    ],
)
def test_fala_montada_dos_dados(pergunta, resposta):
    assert fala(DADOS, pergunta) == resposta
    assert "Segundo" not in resposta


def test_frio_de_verdade():
    dados = {
        "cidade": "Curitiba",
        "previsao": {
            "daily": {
                "time": ["2026-07-01", "2026-07-02"],
                "weather_code": [3, 3],
                "temperature_2m_max": [15.2, 14],
                "temperature_2m_min": [6.8, 5],
            }
        },
    }
    assert fala(dados, "vai fazer frio amanhã?") == (
        "Amanhã em Curitiba vai fazer frio, com temperatura entre 5 e 14 graus."
    )


@pytest.mark.parametrize("dados", [None, {}, {"previsao": "x"}, {"previsao": {}}])
def test_sem_dados_volta_ao_llm(dados):
    assert fala(dados, "vai chover amanhã?") is None


def test_sem_cidade_nos_dados():
    dados = {"previsao": PREVISAO}
    assert fala(dados, "vai chover amanhã?").startswith("Amanhã deve chover")
