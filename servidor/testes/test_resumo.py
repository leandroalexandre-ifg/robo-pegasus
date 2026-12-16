"""Resumo do câmpus: "o que você sabe do câmpus?" em até 4 frases do servidor."""

import asyncio
import sqlite3
from datetime import date

import pytest

from app import conhecimento, transparencia
from app.config import carregar_config
from app.ferramentas import Consulta
from app.persona import bloqueio
from app.pipeline import llm, regras, resumo, voz
from app.pipeline import transparencia as tp
from app.pipeline.emocao import Emocao
from app.pipeline.regras import Intencao
from app.transparencia import banco, exemplo

HOJE = date(2026, 12, 16)  # o exemplo põe o pagamento mais recente em 13/12/2026
CONVITE = "Pode me perguntar sobre cursos, setores ou gastos."
AVISO = "Por enquanto eu tenho informações só do câmpus Inhumas."

FATOS = """
[[fatos]]
id = "resumo-apresentacao"
tema = "apresentação"
texto = "É o câmpus do Instituto Federal de Goiás em Inhumas."
revisado = true
resumo = true

[[fatos]]
id = "resumo-cursos"
tema = "cursos"
texto = "Tem cursos técnicos e superiores."
revisado = true
resumo = true

[[fatos]]
id = "resumo-biblioteca"
tema = "biblioteca"
texto = "A biblioteca tem sala de estudos e computadores com internet."
revisado = true
resumo = true

[[fatos]]
id = "pendente"
tema = "apresentação"
texto = "Fato ainda não aprovado."
revisado = false
resumo = true

[[fatos]]
id = "fora-do-resumo"
tema = "cursos"
texto = "O câmpus oferece Engenharia de Software."
revisado = true
"""


def _base(tmp_path, texto=FATOS):
    pasta = tmp_path / "conhecimento"
    (pasta / "campus").mkdir(parents=True)
    (pasta / "campus" / "fatos_manuais.toml").write_text(texto, encoding="utf-8")
    return pasta


def _config(tmp_path, ligada=True):
    caminho, pasta = exemplo.criar(tmp_path, date.today())
    return carregar_config(
        {
            "PEGASUS_TRANSPARENCIA": "1" if ligada else "0",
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


def test_resumo_e_resposta_fixa_alegre_e_fora_da_memoria():
    assert Intencao.RESUMO in regras.RESPOSTA_FIXA
    assert Intencao.RESUMO in regras.NAO_LEMBRAR  # tem o gasto do ano
    assert regras.EMOCAO_FIXA[Intencao.RESUMO] == "feliz"


def test_so_fatos_revisados_com_resumo(tmp_path):
    partes = resumo.fatos_do_resumo(_base(tmp_path))
    assert list(partes.values()) == [
        "É o câmpus do Instituto Federal de Goiás em Inhumas.",
        "Tem cursos técnicos e superiores.",
        "A biblioteca tem sala de estudos e computadores com internet.",
    ]


def test_resumo_invalido(tmp_path):
    with pytest.raises(conhecimento.BaseInvalida, match="resumo"):
        conhecimento.ler(_base(tmp_path, FATOS.replace("resumo = true", 'resumo = "sim"', 1)))


GASTO = "Até dezembro, pagou cerca de 12 milhões e 600 mil reais, sem contar salários."
GASTO_COM_NOME = (
    "Até dezembro, o câmpus Inhumas pagou cerca de 12 milhões e 600 mil reais, sem contar salários."
)
APROVADA = (
    "É o câmpus do IFG em Inhumas, com cursos técnicos e superiores gratuitos, "
    "como Engenharia de Software e Química."
)
BIBLIOTECA = "A biblioteca tem sala de estudos e computadores com internet."


def test_ordem_e_limite_de_4_frases(tmp_path):
    partes = resumo.fatos_do_resumo(_base(tmp_path))
    partes[3] = GASTO
    texto = resumo.montar(partes)
    # O convite conta como a 4ª frase: o fato prático fica de fora.
    assert texto == (
        "É o câmpus do Instituto Federal de Goiás em Inhumas. "
        "Tem cursos técnicos e superiores. "
        f"{GASTO} {CONVITE}"
    )
    assert resumo._frases(texto) == 4
    assert len(voz.para_voz(texto)) <= resumo.MAX_CARACTERES_VOZ


# Os três valores medidos em 2026-12-16 (o real de Inhumas e dois exemplos): com a frase
# aprovada, o gasto sem "o câmpus" e o convite cabem em 265 caracteres; a biblioteca sai.
@pytest.mark.parametrize(
    "gasto",
    [
        "Até dezembro, pagou cerca de 2 milhões 990 mil reais, sem contar salários.",
        "Até novembro, pagou cerca de 27 milhões 900 mil reais, sem contar salários.",
        "Até setembro, pagou cerca de 7 milhões 770 mil reais, sem contar salários.",
        GASTO,
    ],
)
def test_frase_aprovada_com_o_gasto_cabe_e_a_biblioteca_sai(gasto):
    texto = resumo.montar({0: APROVADA, 2: BIBLIOTECA, 3: gasto})
    assert texto == f"{APROVADA} {gasto} {CONVITE}"
    assert len(voz.para_voz(texto)) <= resumo.MAX_CARACTERES_VOZ


def test_sem_espaco_sai_o_convite_mas_nunca_a_apresentacao_nem_o_gasto():
    longa = APROVADA[:-1] + ", além de cursos de formação inicial e continuada para a comunidade."
    gasto = "Até setembro, pagou cerca de 777 milhões 777 mil reais, sem contar salários."
    texto = resumo.montar({0: longa, 2: BIBLIOTECA, 3: gasto})
    assert texto == f"{longa} {gasto}"
    # Mesmo acima do teto, as duas ficam.
    enorme = longa + " Tem também" + " muitos laboratórios," * 10 + " e quadra."
    assert resumo.montar({0: enorme, 3: gasto}) == f"{enorme} {gasto}"


def test_sem_gasto_entra_o_fato_pratico(tmp_path):
    texto = resumo.montar(resumo.fatos_do_resumo(_base(tmp_path)))
    assert texto.endswith(f"computadores com internet. {CONVITE}")
    assert resumo._frases(texto) == 4


def test_sem_fato_aprovado_fica_o_gasto_e_o_convite():
    assert resumo.montar({3: GASTO_COM_NOME}) == f"{GASTO_COM_NOME} {CONVITE}"
    assert resumo.montar({2: BIBLIOTECA}) == f"{BIBLIOTECA} {CONVITE}"
    assert resumo.montar({}) == resumo.SEM_FATO


def test_fato_longo_sai_antes_do_convite():
    longo = "Tem cursos técnicos integrados ao ensino médio, " + "e muitos outros, " * 8 + "fim."
    texto = resumo.montar({0: "É o câmpus do IFG em Inhumas.", 1: longo, 3: GASTO})
    assert texto == f"É o câmpus do IFG em Inhumas. {GASTO} {CONVITE}"


def test_frase_do_gasto_para_o_resumo(tmp_path):
    caminho, pasta = exemplo.criar(tmp_path, HOJE)
    con = banco.ler(caminho)
    try:
        inhumas = transparencia.definicoes().padrao
        assert tp.total_do_ano(con, inhumas, None, HOJE, 45) == GASTO
        assert tp.total_do_ano(con, inhumas, "o câmpus Inhumas", HOJE, 45) == GASTO_COM_NOME
        # Dado velho, ou do ano anterior em janeiro: sem a frase.
        assert tp.total_do_ano(con, inhumas, None, date(2027, 3, 1), 45) is None
        assert tp.total_do_ano(con, inhumas, None, date(2027, 1, 5), 45) is None
    finally:
        con.close()


def test_sem_apresentacao_o_gasto_diz_o_nome(tmp_path, monkeypatch):
    so_biblioteca = FATOS.replace('tema = "apresentação"', 'tema = "outro"', 1)
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path, so_biblioteca))
    r = resumo._responder("me fala do câmpus", _config(tmp_path))
    assert ", o câmpus Inhumas pagou cerca de 12 milhões" in r.texto


def test_resposta_completa_de_inhumas(tmp_path, monkeypatch):
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))
    r = resumo._responder("o que você sabe do câmpus Inhumas?", _config(tmp_path))
    assert r.ok
    assert r.texto.startswith("É o câmpus do Instituto Federal de Goiás em Inhumas. Tem cursos")
    assert ", pagou cerca de 12 milhões e 600 mil reais, sem contar salários." in r.texto
    assert r.texto.endswith(CONVITE)


def test_transparencia_desligada_so_os_fatos(tmp_path, monkeypatch):
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))
    r = resumo._responder("me fala do câmpus", _config(tmp_path, ligada=False))
    assert "reais" not in r.texto
    assert r.texto.endswith(f"internet. {CONVITE}")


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
def test_outra_unidade_sem_dados_so_o_aviso(tmp_path, monkeypatch, fala):
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))
    r = resumo._responder(fala, _config(tmp_path))
    assert (r.texto, r.ok) == (AVISO, False)


def _com_dados_de_anapolis(tmp_path, responde: bool):
    """O exemplo passa a ser do câmpus Anápolis (158522), com ou sem `responde`."""
    config = _config(tmp_path)
    unidades = config.transparencia_pasta / "unidades.toml"
    texto = unidades.read_text(encoding="utf-8")
    if responde:
        antes = 'codigo = "158522"'
        inicio = texto.index(antes)
        fim = texto.index("responde = false", inicio)
        texto = texto[:fim] + "responde = true" + texto[fim + len("responde = false") :]
    unidades.write_text(texto, encoding="utf-8")
    transparencia.definicoes.cache_clear()
    con = sqlite3.connect(config.transparencia_banco)
    with con:
        con.execute("UPDATE documentos SET ug='158522'")
    con.close()
    return config


def test_outra_unidade_com_dados_so_o_gasto_e_o_aviso(tmp_path, monkeypatch):
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))
    config = _com_dados_de_anapolis(tmp_path, responde=True)
    r = resumo._responder("o que você sabe do câmpus Anápolis?", config)
    transparencia.definicoes.cache_clear()
    assert r.ok
    assert r.texto.startswith("Até ") and ", o câmpus Anápolis pagou cerca de 12 milhões" in r.texto
    assert r.texto.endswith("Informações gerais eu tenho só do câmpus Inhumas.")


def test_unidade_que_ainda_nao_responde_so_o_aviso(tmp_path, monkeypatch):
    # Coletada, mas com responde = false: nem o gasto, até a conferência.
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path))
    config = _com_dados_de_anapolis(tmp_path, responde=False)
    r = resumo._responder("o que você sabe do câmpus Anápolis?", config)
    gasto = tp._responder("quanto o câmpus Anápolis gastou?", config)
    transparencia.definicoes.cache_clear()
    assert (r.texto, r.ok) == (AVISO, False)
    assert gasto.texto.startswith("Por enquanto eu tenho os dados só do câmpus Inhumas.")


def test_gerar_responde_sem_o_llm(tmp_path, monkeypatch):
    monkeypatch.setattr(conhecimento, "PASTA", _base(tmp_path, ""))
    config = _config(tmp_path)

    async def sem_llm(*_a, **_k):
        raise AssertionError("o LLM não deve ser chamado")

    monkeypatch.setattr(llm, "_preparar", sem_llm)

    async def coletar():
        return [p async for p in llm.gerar("o que você sabe do câmpus?", config)]

    pedacos = asyncio.run(coletar())
    assert pedacos[0] == Emocao("feliz")
    assert isinstance(pedacos[1], Consulta) and pedacos[1].nome == "resumo_campus"
    assert pedacos[2].endswith(CONVITE) and "sem contar salários" in pedacos[2]


def test_turno_deixa_passar_as_4_frases(tmp_path, monkeypatch):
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
    assert resumo._frases(texto) == 4 and texto.endswith(CONVITE)
