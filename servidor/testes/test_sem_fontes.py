"""O robô não cita fontes: nem nas falas montadas no servidor nem no que o LLM escreve."""

import pytest

from app.ferramentas import FALA_DIVERGENTE, busca, clima, divergencia, wikidata, wikipedia
from app.pipeline.emocao import limpar_para_voz


@pytest.mark.parametrize("modulo", [busca, clima, wikipedia, wikidata])
def test_nome_da_fonte_e_so_interno(modulo):
    # Nome curto para o registro; nada que pareça uma citação falada.
    assert " " not in modulo.FONTE


@pytest.mark.parametrize(
    ("frase", "esperada"),
    [
        ("Segundo a previsão do tempo, amanhã chove.", "Amanhã chove."),
        ("Segundo a Wikipédia, o polvo tem três corações.", "O polvo tem três corações."),
        ("Segundo uma busca na internet, o dólar está alto.", "O dólar está alto."),
        ("O dólar está alto, de acordo com a busca.", "O dólar está alto."),
    ],
)
def test_citacao_do_llm_sai(frase, esperada):
    assert limpar_para_voz(frase) == esperada


def test_fala_do_consenso_sem_fonte():
    fala = divergencia.fala("quem é o atual técnico da seleção?", "Carlo Ancelotti")
    assert "segundo" not in fala.casefold()
    assert "busca" not in fala.casefold()


def test_aviso_de_divergencia_fica():
    assert limpar_para_voz(FALA_DIVERGENTE) == FALA_DIVERGENTE
