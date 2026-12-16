"""Resumo do câmpus: "o que você sabe do câmpus?" fala só dos cursos, do servidor."""

import asyncio
from datetime import date

import pytest

from app import conhecimento
from app.config import carregar_config
from app.ferramentas import Consulta
from app.persona import bloqueio
from app.pipeline import llm, regras, resumo
from app.pipeline.emocao import Emocao
from app.pipeline.regras import Intencao
from app.transparencia import exemplo

AVISO = "Por enquanto eu tenho informações só do câmpus Inhumas."
CURSOS = (
    "O câmpus Inhumas do IFG oferece cursos técnicos integrados ao ensino médio em "
    "Agroindústria, Química, Informática para Internet e, com ingresso em 2027, "
    "Inteligência Artificial. Na Educação de Jovens e Adultos, tem o técnico em "
    "Panificação. Os cursos superiores são Engenharia de Software, Ciência e Tecnologia "
    "de Alimentos e Licenciatura em Química."
)

FATOS = f"""
[[fatos]]
id = "resumo-cursos"
tema = "cursos"
texto = "{CURSOS}"
revisado = true
resumo = true

[[fatos]]
id = "pendente"
tema = "cursos"
texto = "Fato ainda não aprovado."
revisado = false
resumo = true

[[fatos]]
id = "fora-do-resumo"
tema = "biblioteca"
texto = "A biblioteca tem sala de estudos e computadores com internet."
revisado = true
"""


def _base(tmp_path, texto=FATOS):
    pasta = tmp_path / "conhecimento"
    (pasta / "campus").mkdir(parents=True)
    (pasta / "campus" / "fatos_manuais.toml").write_text(texto, encoding="utf-8")
    return pasta


def _config(tmp_path):
    caminho, pasta = exemplo.criar(tmp_path, date.today())
    return carregar_config(
        {
            "PEGASUS_TRANSPARENCIA": "1",
            "PEGASUS_TRANSPARENCIA_BANCO": str(caminho),
            "PEGASUS_TRANSPARENCIA_PASTA": str(pasta),
            "PEGASUS_TRANSPARENCIA_FORNECEDORES": str(pasta / "fornecedores.toml"),
            "PEGASUS_SENTIDO_MODELO": "",
        }
    )


@pytest.mark.parametrize(
    "fala",
    [
        "o que você sabe do câmpus Inhumas?",
        "me fala do câmpus",
        "O que você sabe sobre o câmpus?",
        "me conta sobre o IFG Inhumas",
        "Pegasus, me fala um pouco do câmpus",
        "o que você pode me contar sobre o câmpus?",
        "me fala sobre o câmpus daqui",
        "quero conhecer o câmpus Inhumas",
        "me fala do campos Inhumas",  # o Whisper às vezes escreve "campos"
        "o que você sabe da Reitoria?",
        "me fala do câmpus Goiânia Oeste",
        "o que você sabe do câmpus Anápolis?",
    ],
)
def test_pergunta_ampla_e_o_resumo(fala):
    assert resumo.pede(bloqueio.normalizar(fala))
    assert regras.classificar(fala) is Intencao.RESUMO


@pytest.mark.parametrize(
    "fala",
    [
        "o que você sabe sobre os cursos do câmpus?",
        "me fala da biblioteca do câmpus",
        "quanto o câmpus gastou?",
        "me fala de Anápolis",
        "o que você sabe do IFG?",
        "como está o tempo em Inhumas?",
    ],
)
def test_nao_e_o_resumo(fala):
    assert regras.classificar(fala) is not Intencao.RESUMO


def test_resumo_e_resposta_fixa_alegre():
    assert Intencao.RESUMO in regras.RESPOSTA_FIXA
    assert Intencao.RESUMO not in regras.NAO_LEMBRAR  # sem valores: pode ir à memória
    assert regras.EMOCAO_FIXA[Intencao.RESUMO] == "feliz"


def test_so_fatos_revisados_com_resumo(tmp_path):
    assert resumo.fatos_do_resumo(_base(tmp_path)) == [CURSOS]
    assert resumo.montar([]) == resumo.SEM_FATO


def test_resumo_invalido(tmp_path):
    with pytest.raises(conhecimento.BaseInvalida, match="resumo"):
        conhecimento.ler(_base(tmp_path, FATOS.replace("resumo = true", 'resumo = "sim"', 1)))


def test_base_real_tem_o_resumo_dos_cursos():
    assert resumo.fatos_do_resumo() == [CURSOS]


@pytest.mark.parametrize(
    "fala",
    ["o que você sabe sobre o câmpus Inhumas?", "me fala do câmpus", "quero conhecer o câmpus"],
)
def test_resumo_so_dos_cursos_sem_gastos(tmp_path, monkeypatch, fala):
    # Com a transparência ligada e dados no banco, o resumo continua sem valores.
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))
    r = resumo._responder(fala, _config(tmp_path))
    assert (r.texto, r.ok) == (CURSOS, True)
    assert "reais" not in r.texto and "pagou" not in r.texto


@pytest.mark.parametrize(
    "fala",
    [
        "o que você sabe da Reitoria?",
        "me fala do câmpus Goiânia Oeste",
        "o que você sabe do câmpus Anápolis?",
        "me fala do câmpus Goiânia",
        "o que você sabe do câmpus Senador Canedo?",
    ],
)
def test_outra_unidade_so_o_aviso(tmp_path, monkeypatch, fala):
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))
    r = resumo._responder(fala, _config(tmp_path))
    assert (r.texto, r.ok) == (AVISO, False)


def test_gerar_responde_sem_o_llm(tmp_path, monkeypatch):
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))
    config = _config(tmp_path)

    async def sem_llm(*_a, **_k):
        raise AssertionError("o LLM não deve ser chamado")

    monkeypatch.setattr(llm, "_preparar", sem_llm)

    async def coletar():
        return [p async for p in llm.gerar("o que você sabe do câmpus?", config)]

    pedacos = asyncio.run(coletar())
    assert pedacos[0] == Emocao("feliz")
    assert isinstance(pedacos[1], Consulta) and pedacos[1].nome == "resumo_campus"
    assert pedacos[2] == CURSOS


def test_turno_deixa_passar_as_3_frases(tmp_path, monkeypatch):
    from app.pipeline import tts
    from app.pipeline import turno as turno_mod

    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))

    async def sintetizar(texto, config, lento=False):
        return texto.encode(), 22_050

    monkeypatch.setattr(tts, "sintetizar", sintetizar)
    config = _config(tmp_path)

    async def rodar(fala):
        t = turno_mod.Turno(texto_usuario=fala)
        frases = [
            b.frase
            async for b in turno_mod.falar(fala, config, t)
            if isinstance(b, turno_mod.BlocoAudio)
        ]
        return t, " ".join(frases)

    t, texto = asyncio.run(rodar("o que você sabe do câmpus?"))
    assert t.regra == Intencao.RESUMO
    assert texto == CURSOS
