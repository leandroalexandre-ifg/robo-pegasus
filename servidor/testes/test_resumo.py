"""Resumo de um câmpus ("o que você sabe do câmpus Inhumas?") e a continuação sobre os cursos."""

import asyncio
from datetime import date

import pytest

from app import campi
from app.config import carregar_config
from app.ferramentas import Consulta
from app.persona import bloqueio
from app.pipeline import llm, regras, resumo
from app.pipeline.emocao import Emocao
from app.pipeline.regras import Intencao
from app.transparencia import exemplo

DE_QUAL = campi.DE_QUAL
T = resumo.textos("inhumas")
RESUMO = T["resumo"]
PERGUNTA = T["pergunta"]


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


def _cursos(fala, anterior="", na_conversa=True):
    """A intenção e, se for dos cursos, a chave da fala."""
    intencao = regras.classificar(fala, anterior, na_conversa=na_conversa)
    chave = resumo.lista(bloqueio.normalizar(fala), anterior, na_conversa)
    return intencao, chave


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
        "me fala do campo, Senador Canedo",  # ou "campo", sempre com o nome
        "me fala do campo Cidade de Goiás",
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
        "me fala do campo",  # "campo" sem o nome de um câmpus é outra coisa
        "me fala do campo de futebol",
        "o que você sabe do IFG?",
        "como está o tempo em Inhumas?",
    ],
)
def test_nao_e_o_resumo(fala):
    assert regras.classificar(fala) is not Intencao.RESUMO


def test_resumo_e_resposta_fixa_alegre():
    assert Intencao.RESUMO in regras.RESPOSTA_FIXA
    assert Intencao.CURSOS in regras.RESPOSTA_FIXA
    assert Intencao.RESUMO not in regras.NAO_LEMBRAR  # sem valores: pode ir à memória
    assert regras.EMOCAO_FIXA[Intencao.RESUMO] == "feliz"
    assert regras.EMOCAO_FIXA[Intencao.CURSOS] == "feliz"


def test_textos_aprovados():
    assert (
        RESUMO == "O câmpus Inhumas tem cursos técnicos, EJA e três graduações. Quer saber quais?"
    )
    assert PERGUNTA == "Técnicos, jovens e adultos ou graduação?"
    assert "Panificação" in T["eja"] and "2027" in T["tecnicos"]
    assert "Engenharia de Software" in T["graduacao"]
    for texto in T.values():
        assert not bloqueio.saida(texto), texto


def _fato(id_, texto, revisado=True):
    return f'[[fatos]]\nid = "{id_}"\ntexto = "{texto}"\nrevisado = {str(revisado).lower()}\n'


def test_textos_por_campus_e_pergunta_dos_niveis(tmp_path):
    (tmp_path / "fatos.toml").write_text(
        _fato("cursos-cidade-de-goias-resumo", "R.")
        + _fato("cursos-cidade-de-goias-graduacao", "G.")
        + _fato("cursos-cidade-de-goias-pos", "P.")
        + _fato("cursos-formosa-resumo", "F.")
        + _fato("cursos-formosa-tecnicos", "T.")
        + _fato("cursos-jatai-resumo", "J.", revisado=False),
        encoding="utf-8",
    )
    # O manual vale sobre o coletado.
    (tmp_path / "fatos_manuais.toml").write_text(
        _fato("cursos-formosa-tecnicos", "Técnicos aprovados."), encoding="utf-8"
    )
    goias = resumo.textos("cidade de goias", tmp_path)
    assert goias["pergunta"] == "Graduação ou pós-graduação?"
    formosa = resumo.textos("formosa", tmp_path)
    assert formosa["tecnicos"] == "Técnicos aprovados."
    assert "pergunta" not in formosa  # um nível só: o "sim" dá a lista direto
    assert resumo.textos("jatai", tmp_path) == {}  # não revisado


@pytest.mark.parametrize(
    "fala", ["o que você sabe sobre o câmpus Inhumas?", "quero conhecer o câmpus Inhumas"]
)
def test_resumo_curto_sem_gastos(fala):
    r = resumo.resumo(fala)
    assert (r.texto, r.ok, r.campus) == (RESUMO, True, "inhumas")


@pytest.mark.parametrize(
    "fala", ["me fala do câmpus", "o que você sabe do câmpus?", "me fala sobre o câmpus daqui"]
)
def test_resumo_sem_campus_pergunta_qual(fala):
    assert resumo.resumo(fala) == resumo.Resposta(DE_QUAL, False)
    # Com o câmpus da conversa, segue com ele.
    assert resumo.resumo(fala, "inhumas").texto == RESUMO


@pytest.mark.parametrize(
    ("fala", "texto"),
    [
        ("o que você sabe da Reitoria?", "Ainda não tenho informações sobre a Reitoria."),
        (
            "me fala do câmpus Goiânia Oeste",
            "Ainda não tenho informações sobre o câmpus Goiânia Oeste.",
        ),
        (
            "o que você sabe do câmpus Senador Canedo?",
            "Ainda não tenho informações sobre o câmpus Senador Canedo.",
        ),
    ],
)
def test_campus_sem_dados(fala, texto):
    r = resumo.resumo(fala)
    assert (r.texto, r.ok) == (texto, False)
    assert "Inhumas" not in r.texto


# Continuação na janela de conversa


@pytest.mark.parametrize(
    "fala", ["sim", "Quais?", "quero", "quero sim", "pode falar", "Sim, Pegasus."]
)
@pytest.mark.parametrize("anterior", [RESUMO, PERGUNTA])
def test_aceite_pergunta_qual_lista(fala, anterior):
    assert _cursos(fala, anterior) == (Intencao.CURSOS, "pergunta")


@pytest.mark.parametrize(
    ("fala", "chave"),
    [
        ("técnicos", "tecnicos"),
        ("Os técnicos.", "tecnicos"),
        ("quero os cursos técnicos", "tecnicos"),
        ("EJA", "eja"),
        ("a EJA", "eja"),
        ("é já", "eja"),  # o Whisper às vezes escreve assim
        ("graduação", "graduacao"),
        ("as graduações", "graduacao"),
        ("superiores", "graduacao"),
        ("os cursos superiores", "graduacao"),
    ],
)
@pytest.mark.parametrize("anterior", [RESUMO, PERGUNTA])
def test_escolha_da_lista(fala, chave, anterior):
    assert _cursos(fala, anterior) == (Intencao.CURSOS, chave)


def test_continuacao_so_na_janela_e_depois_do_resumo():
    # Fora da janela de conversa, ou depois de outra resposta, "sim" não é dos cursos.
    assert _cursos("sim", RESUMO, na_conversa=False) == (Intencao.LIVRE, None)
    assert _cursos("sim", "Oi! Tudo bem?")[1] is None
    assert _cursos("técnicos", "Oi! Tudo bem?")[1] is None
    assert _cursos("graduação", RESUMO, na_conversa=False)[1] is None


@pytest.mark.parametrize(
    "fala",
    [
        "quanto tempo dura Engenharia de Software?",
        "quanto tempo dura a graduação?",
        "qual é o turno dos cursos técnicos?",
    ],
)
def test_pergunta_especifica_vai_aos_fatos(fala):
    assert _cursos(fala, RESUMO) == (Intencao.CONHECIMENTO, None)


@pytest.mark.parametrize(
    ("fala", "chave"),
    [
        ("quais os cursos técnicos?", "tecnicos"),
        ("quais as pós-graduações do câmpus Formosa?", "pos"),
        ("quais os cursos de especialização?", "pos"),
        ("Quais são os cursos técnicos do câmpus?", "tecnicos"),
        ("quais cursos técnicos o câmpus tem?", "tecnicos"),
        ("quais são os cursos superiores?", "graduacao"),
        ("quais são as graduações do câmpus Inhumas?", "graduacao"),
        ("quais cursos tem na EJA?", "eja"),
    ],
)
def test_lista_a_qualquer_momento(fala, chave):
    assert _cursos(fala, na_conversa=False) == (Intencao.CURSOS, chave)


@pytest.mark.parametrize(
    ("fala", "texto"),
    [
        (
            "quais os cursos técnicos do câmpus Anápolis?",
            "Ainda não tenho informações sobre o câmpus Anápolis.",
        ),
        ("quais são as graduações da Reitoria?", "Ainda não tenho informações sobre a Reitoria."),
        ("quais os cursos técnicos?", DE_QUAL),
        (
            "quais as pós-graduações do câmpus Inhumas?",
            "Ainda não tenho informações sobre a pós-graduação do câmpus Inhumas.",
        ),
    ],
)
def test_lista_de_campus_sem_dados_ou_sem_nome(fala, texto):
    assert _cursos(fala, na_conversa=False)[0] is Intencao.CURSOS
    assert resumo.cursos(fala).texto == texto


@pytest.mark.parametrize("fala", ["não", "Não, obrigado.", "não quero", "agora não", "não precisa"])
@pytest.mark.parametrize("anterior", [RESUMO, PERGUNTA])
def test_recusa_depois_do_resumo(fala, anterior):
    assert resumo.recusa(fala, anterior)


@pytest.mark.parametrize(
    ("fala", "anterior"),
    [
        ("não", "Oi! Tudo bem?"),
        ("não sei", RESUMO),
        ("não, quero os técnicos", RESUMO),
        ("sim", RESUMO),
    ],
)
def test_nao_e_recusa(fala, anterior):
    assert not resumo.recusa(fala, anterior)


def _gerar(fala, config, anterior=""):
    async def coletar():
        return [p async for p in llm.gerar(fala, config, anterior=anterior)]

    return asyncio.run(coletar())


@pytest.fixture
def sem_llm(monkeypatch):
    async def falha(*_a, **_k):
        raise AssertionError("o LLM não deve ser chamado")

    monkeypatch.setattr(llm, "_preparar", falha)


def test_gerar_resumo_sem_o_llm(tmp_path, sem_llm):
    pedacos = _gerar("o que você sabe do câmpus Inhumas?", _config(tmp_path))
    assert pedacos[0] == Emocao("feliz")
    assert isinstance(pedacos[1], Consulta) and pedacos[1].nome == "resumo_campus"
    assert pedacos[2] == RESUMO


@pytest.mark.parametrize(
    ("fala", "anterior", "chave"),
    [
        ("sim", RESUMO, "pergunta"),
        ("técnicos", PERGUNTA, "tecnicos"),
        ("EJA", PERGUNTA, "eja"),
        ("graduação", RESUMO, "graduacao"),
        ("quais os cursos técnicos do câmpus Inhumas?", "", "tecnicos"),
    ],
)
def test_gerar_lista_sem_o_llm(tmp_path, sem_llm, fala, anterior, chave):
    # A intenção vem do turno (já na janela de conversa); o gerar só escolhe o texto.
    config = _config(tmp_path)

    async def coletar():
        return [
            p async for p in llm.gerar(fala, config, intencao=Intencao.CURSOS, anterior=anterior)
        ]

    pedacos = asyncio.run(coletar())
    assert [p for p in pedacos if not isinstance(p, Consulta)] == [Emocao("feliz"), T[chave]]


def test_turno_na_janela_continua_os_cursos(tmp_path, monkeypatch):
    from app.pipeline import tts
    from app.pipeline import turno as turno_mod

    async def sintetizar(texto, config, lento=False):
        return texto.encode(), 22_050

    monkeypatch.setattr(tts, "sintetizar", sintetizar)
    config = _config(tmp_path)
    conversa = turno_mod.Conversa(6)

    async def rodar(fala, na_conversa=True):
        t = turno_mod.Turno(texto_usuario=fala)
        t.na_conversa = na_conversa
        frases = [
            b.frase
            async for b in turno_mod.falar(fala, config, t, conversa=conversa)
            if isinstance(b, turno_mod.BlocoAudio)
        ]
        conversa.lembrar(t)
        return t.regra, " ".join(frases)

    assert asyncio.run(rodar("o que você sabe do câmpus?")) == (Intencao.RESUMO, DE_QUAL)
    assert asyncio.run(rodar("Inhumas")) == (Intencao.RESUMO, RESUMO)
    assert conversa.campus == "inhumas"
    assert asyncio.run(rodar("sim")) == (Intencao.CURSOS, PERGUNTA)
    assert asyncio.run(rodar("técnicos")) == (Intencao.CURSOS, T["tecnicos"])
    # A pergunta sem nome segue com o câmpus da conversa.
    assert asyncio.run(rodar("quais são as graduações?")) == (Intencao.CURSOS, T["graduacao"])


# Regressão (2026-12-16): as 5 falas exatas que o tablet respondia com "não sei".

IFG = "O IFG tem 14 câmpus e cursos gratuitos. Sobre qual câmpus você quer saber?"
REGRESSAO = [
    ("o que você sabe sobre o câmpus Inhumas?", Intencao.RESUMO, RESUMO),
    ("o que você sabe do câmpus?", Intencao.RESUMO, DE_QUAL),
    ("o que você sabe sobre o IFG?", Intencao.IFG, IFG),
    ("me fala do IFG", Intencao.IFG, IFG),
    ("quais cursos tem no câmpus?", Intencao.RESUMO, DE_QUAL),
]


@pytest.mark.parametrize(("fala", "intencao", "resposta"), REGRESSAO)
def test_regressao_cinco_falas(tmp_path, sem_llm, fala, intencao, resposta):
    assert regras.classificar(fala) is intencao
    pedacos = [p for p in _gerar(fala, _config(tmp_path)) if isinstance(p, str)]
    assert pedacos == [resposta]
    assert "recepção" not in resposta


def test_ifg_vem_do_fato_aprovado():
    assert resumo.texto_ifg() == IFG


@pytest.mark.parametrize(
    "fala",
    [
        "o que você sabe, só li o campus Inhumas",  # como o Whisper ouviu
        "o que você sabe so li o campus inhumas",
        "o que você sabe sobre li o câmpus Inhumas?",
    ],
)
def test_tropeco_da_transcricao_ainda_e_o_resumo(fala):
    from app.pipeline import voz

    assert regras.classificar(fala) is Intencao.RESUMO  # tolerância de 2 palavras
    assert regras.classificar(voz.corrigir_inicio(fala)) is Intencao.RESUMO


@pytest.mark.parametrize(
    "fala",
    [
        "o que você sabe da sala do câmpus?",
        "me fala da cantina do câmpus",
        "o que você sabe sobre os cursos do câmpus?",
    ],
)
def test_tolerancia_nao_pega_outras_perguntas(fala):
    assert regras.classificar(fala) not in (Intencao.RESUMO, Intencao.IFG)


def test_ifg_de_outro_campus_e_o_resumo_com_aviso():
    assert regras.classificar("o que você sabe do IFG Anápolis?") is Intencao.RESUMO


@pytest.mark.parametrize(
    "fala",
    [
        "o que você sabe sobre o IFG?",
        "me fala do IFG",
        "o que é o IFG?",
        "Pegasus, me conta sobre o Instituto Federal de Goiás",
        "o que você sabe sobre o instituto federal?",
    ],
)
def test_pergunta_do_ifg(fala):
    assert regras.classificar(fala) is Intencao.IFG


def test_sim_depois_do_ifg_vai_ao_resumo_e_nao_encerra():
    assert regras.classificar("sim", IFG, na_conversa=True) is Intencao.RESUMO
    assert regras.classificar("quero", IFG, na_conversa=True) is Intencao.RESUMO
    assert regras.classificar("sim", IFG, na_conversa=False) is not Intencao.RESUMO
    assert resumo.recusa("não", IFG)
    assert not resumo.recusa("sim", IFG)


@pytest.mark.parametrize(
    "fala",
    [
        "quais cursos tem no câmpus?",
        "quais são os cursos que o câmpus oferece?",
        "que cursos tem aqui?",
    ],
)
def test_pergunta_geral_dos_cursos_e_o_resumo(fala):
    assert regras.classificar(fala) is Intencao.RESUMO


def test_turno_ifg_sim_resumo_sim_pergunta(tmp_path, monkeypatch):
    from app.pipeline import tts
    from app.pipeline import turno as turno_mod

    async def sintetizar(texto, config, lento=False):
        return texto.encode(), 22_050

    monkeypatch.setattr(tts, "sintetizar", sintetizar)
    config = _config(tmp_path)
    conversa = turno_mod.Conversa(6)

    async def rodar(fala):
        t = turno_mod.Turno(texto_usuario=fala)
        t.na_conversa = True
        frases = [
            b.frase
            async for b in turno_mod.falar(fala, config, t, conversa=conversa)
            if isinstance(b, turno_mod.BlocoAudio)
        ]
        conversa.lembrar(t)
        return t.regra, " ".join(frases)

    assert asyncio.run(rodar("o que você sabe sobre o IFG?")) == (Intencao.IFG, IFG)
    assert asyncio.run(rodar("sim")) == (Intencao.RESUMO, DE_QUAL)
    assert asyncio.run(rodar("Inhumas")) == (Intencao.RESUMO, RESUMO)
    assert asyncio.run(rodar("sim")) == (Intencao.CURSOS, PERGUNTA)
    # O nome do câmpus logo depois da apresentação do IFG dá o resumo dele.
    assert asyncio.run(rodar("o que você sabe sobre o IFG?")) == (Intencao.IFG, IFG)
    assert asyncio.run(rodar("Anápolis")) == (
        Intencao.RESUMO,
        "Ainda não tenho informações sobre o câmpus Anápolis.",
    )


# Continuação com os erros de transcrição das respostas curtas (bateria em voz, 2026-12-16).


@pytest.mark.parametrize(
    ("fala", "anterior", "chave"),
    [
        ("Seem", RESUMO, "pergunta"),
        ("Sin", RESUMO, "pergunta"),
        ("Seen", RESUMO, "pergunta"),
        ("Sim.", RESUMO, "pergunta"),
        ("Cora", RESUMO, "pergunta"),
        ("Corae", RESUMO, "pergunta"),
        ("Quer", RESUMO, "pergunta"),
        ("E eu", PERGUNTA, "eja"),
        ("Eja", PERGUNTA, "eja"),
        ("É já", PERGUNTA, "eja"),
        ("Eia", PERGUNTA, "eja"),
        ("E aí, já.", PERGUNTA, "eja"),
        ("Ejar", PERGUNTA, "eja"),
        ("jovens e adultos", PERGUNTA, "eja"),
        ("Jovens e adultos.", PERGUNTA, "eja"),
        ("jovens", PERGUNTA, "eja"),
        ("adultos", PERGUNTA, "eja"),
        ("jovem e adulto", PERGUNTA, "eja"),
        ("os jovens", PERGUNTA, "eja"),
        ("Tecnicus", PERGUNTA, "tecnicos"),
        ("Técnico", PERGUNTA, "tecnicos"),
        ("Técnicas", PERGUNTA, "tecnicos"),
        ("Graduaçam", PERGUNTA, "graduacao"),
        ("Gradação", PERGUNTA, "graduacao"),
    ],
)
def test_continuacao_com_erro_de_transcricao(fala, anterior, chave):
    assert _cursos(fala, anterior) == (Intencao.CURSOS, chave)


@pytest.mark.parametrize("fala", ["Seem", "E eu", "Tecnicus", "Cora"])
def test_erro_de_transcricao_fora_da_janela_nao_e_continuacao(fala):
    assert resumo.lista(bloqueio.normalizar(fala), RESUMO, na_conversa=False) is None
    assert resumo.lista(bloqueio.normalizar(fala), "Agora faz 24 graus.", True) is None


def test_sim_ouvido_errado_depois_do_ifg_vai_ao_resumo():
    assert regras.classificar("Seem", IFG, na_conversa=True) is Intencao.RESUMO


@pytest.mark.parametrize("fala", ["banana", "sei lá", "não sei", "Gale"])
def test_resposta_que_nao_e_opcao_repete_a_pergunta(fala):
    assert regras.classificar(fala, PERGUNTA, na_conversa=True) is Intencao.CURSOS
    assert regras.classificar(fala, RESUMO, na_conversa=True) is Intencao.CURSOS
    # Uma vez só.
    assert (
        regras.classificar(fala, PERGUNTA, na_conversa=True, menu_repetido=True)
        is not Intencao.CURSOS
    )
    # Fora da janela, não.
    assert regras.classificar(fala, PERGUNTA) is not Intencao.CURSOS


@pytest.mark.parametrize(
    "fala",
    [
        "quanto o câmpus gastou?",
        "onde fica a biblioteca?",
        "conta uma piada",
        "quanto tempo dura?",
        "me conta como é o câmpus de noite",
    ],
)
def test_outras_perguntas_nao_repetem_o_menu(fala):
    assert regras.classificar(fala, PERGUNTA, na_conversa=True) is not Intencao.CURSOS


def test_turno_repete_o_menu_uma_vez_e_aceita_com_confianca_baixa(tmp_path, monkeypatch, sem_llm):
    from app.pipeline import stt, tts
    from app.pipeline import turno as turno_mod

    async def sintetizar(texto, config, lento=False):
        return texto.encode(), 22_050

    monkeypatch.setattr(tts, "sintetizar", sintetizar)
    config = _config(tmp_path)
    conversa = turno_mod.Conversa(6)

    async def rodar(fala, confianca=None):
        texto = stt.Transcricao(fala, confianca)
        t = turno_mod.Turno(texto_usuario=texto)
        t.na_conversa = True
        frases = [
            b.frase
            async for b in turno_mod.falar(texto, config, t, conversa=conversa)
            if isinstance(b, turno_mod.BlocoAudio)
        ]
        conversa.lembrar(t)
        return t.regra, " ".join(frases)

    assert asyncio.run(rodar("o que você sabe do câmpus Inhumas?")) == (Intencao.RESUMO, RESUMO)
    # "Sim" ouvido como "Seem", com a confiança baixa do Whisper numa palavra só.
    assert asyncio.run(rodar("Seem", confianca=-1.4)) == (Intencao.CURSOS, PERGUNTA)
    assert not conversa.menu_repetido
    assert asyncio.run(rodar("banana")) == (Intencao.CURSOS, PERGUNTA)
    assert conversa.menu_repetido
    # Na segunda vez, não repete: a fala segue as outras regras.
    assert (
        regras.classificar("banana", conversa.ultima_resposta, na_conversa=True, menu_repetido=True)
        is not Intencao.CURSOS
    )
    # A escolha certa ainda vale depois da repetição, e zera a marca.
    assert asyncio.run(rodar("EJA")) == (Intencao.CURSOS, T["eja"])
    assert not conversa.menu_repetido


def test_corae_sozinho_so_vale_como_quero_depois_da_pergunta():
    assert regras.classificar("CORAE", RESUMO, na_conversa=True) is Intencao.CURSOS
    assert regras.classificar("CORAE", RESUMO) is Intencao.NAO_ENTENDI
    assert regras.classificar("CORAE", "Agora faz 24 graus.", na_conversa=True) is (
        Intencao.NAO_ENTENDI
    )


@pytest.mark.parametrize("fala", ["jovens", "adultos", "jovem e adulto"])
def test_jovens_e_adultos_fora_do_menu_nao_e_a_lista(fala):
    assert resumo.lista(bloqueio.normalizar(fala), "Agora faz 24 graus.", True) is None
