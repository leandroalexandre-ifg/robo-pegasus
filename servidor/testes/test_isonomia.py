"""Isonomia entre câmpus (2026-12-17): nenhum câmpus é o padrão, a mesma pergunta para
unidades diferentes tem resposta do mesmo tipo e nenhuma resposta sobre outro câmpus
menciona Inhumas."""

import asyncio
import re
from datetime import date

import pytest

from app import campi, conhecimento, transparencia
from app.config import carregar_config
from app.persona import bloqueio
from app.pipeline import llm, resumo, turno
from app.pipeline import transparencia as tp
from app.pipeline.regras import Intencao
from app.transparencia import banco, exemplo

HOJE = date(2026, 12, 16)
AVISO = "Tenho dados de gastos da Reitoria e dos câmpus Anápolis, Goiânia Oeste e Inhumas."
OUTROS = [u for u in campi.todas() if u.chave != "inhumas"]


def test_os_14_campus_e_a_reitoria():
    campus = [u for u in campi.todas() if u.campus]
    assert len(campus) == 14
    assert {u.chave for u in campus} == set(bloqueio.campus_ifg())
    assert campi.encontrar("me fala do campus goiania oeste").chave == "goiania oeste"
    assert campi.encontrar("me fala do campus goiania").chave == "goiania"
    assert campi.encontrar("e aparecida de goiania").chave == "aparecida de goiania"
    assert campi.encontrar("quanto a reitoria gastou").chave == "reitoria"
    assert campi.encontrar("quanto o campus gastou") is None


def test_listas_em_ordem_alfabetica():
    nomes = [u.curto for u in campi.ordenar(u for u in campi.todas() if u.campus)]
    assert nomes[:3] == ["Águas Lindas", "Anápolis", "Aparecida de Goiânia"]
    assert nomes[-1] == "Valparaíso"
    assert tp.aviso_de_escopo(transparencia.definicoes()) == AVISO


@pytest.fixture
def dados(tmp_path):
    caminho, pasta = exemplo.criar(tmp_path, HOJE, todas=True)
    con = banco.ler(caminho)
    yield con, pasta
    con.close()


def _gastos(dados, fala, campus=""):
    con, _ = dados
    simples = bloqueio.normalizar(fala)
    return tp.montar(simples, con, transparencia.definicoes(), {}, HOJE, 45, campus=campus)


def _forma(texto: str, nome: str) -> str:
    """A resposta sem o nome da unidade: duas do mesmo tipo ficam iguais."""
    texto = texto.replace(nome[0].upper() + nome[1:], "X").replace(nome, "X")
    return re.sub(r"\d+", "N", texto)


UNIDADES = [
    ("anapolis", "o câmpus Anápolis"),
    ("goiania oeste", "o câmpus Goiânia Oeste"),
    ("inhumas", "o câmpus Inhumas"),
    ("reitoria", "a Reitoria"),
]


@pytest.mark.parametrize(
    "pergunta",
    [
        "quanto {} gastou este ano?",
        "quanto {} gastou com custeio?",
        "quanto {} investiu este ano?",
        "quanto {} pagou em terceirizados?",
        "quanto {} pagou em bolsas?",
    ],
)
def test_mesma_pergunta_mesmo_tipo_de_resposta(dados, pergunta):
    formas = set()
    for chave, nome in UNIDADES:
        r = _gastos(dados, pergunta.format(nome))
        assert r.ok and r.campus == chave
        if chave != "inhumas":
            assert "Inhumas" not in r.texto
        formas.add(_forma(r.texto, nome))
    assert len(formas) == 1, formas


@pytest.mark.parametrize("fala", ["quanto o câmpus gastou?", "quanto foi gasto com custeio?"])
def test_sem_nome_pergunta_qual_e_segue_com_o_da_conversa(dados, fala):
    assert _gastos(dados, fala).texto == campi.DE_QUAL
    r = _gastos(dados, fala, campus="anapolis")
    assert r.texto.startswith("O câmpus Anápolis pagou")


UGS = {chave for chave, _ in UNIDADES}


@pytest.mark.parametrize("unidade", OUTROS, ids=lambda u: u.chave)
def test_nenhuma_resposta_sobre_outro_campus_menciona_inhumas(dados, unidade):
    cursos = [
        f"o que você sabe sobre {unidade.o}?",
        f"quais os cursos técnicos {unidade.do}?",
        f"quais as graduações {unidade.do}?",
    ]
    for fala in cursos:
        for r in (resumo.resumo(fala), resumo.cursos(fala), resumo.resumo(fala, "inhumas")):
            assert "Inhumas" not in r.texto, (fala, r.texto)
    gastos = [
        f"quanto {unidade.o} gastou este ano?",
        f"quais os maiores fornecedores {unidade.do}?",
    ]
    for fala in gastos:
        # Mesmo com Inhumas como o câmpus da conversa, o nome dito vale.
        for r in (_gastos(dados, fala), _gastos(dados, fala, campus="inhumas")):
            if unidade.chave in UGS:
                assert "Inhumas" not in r.texto, (fala, r.texto)
            else:  # sem dados de gastos: só o aviso aprovado, nunca o valor de outra
                assert r.texto == AVISO


@pytest.mark.parametrize("unidade", [u for u in OUTROS if u.campus], ids=lambda u: u.chave)
def test_campus_sem_dados_de_cursos(unidade):
    if resumo.textos(unidade.chave):
        pytest.skip("câmpus já com os cursos aprovados")
    texto = f"Ainda não tenho informações sobre o {unidade.nome}."
    assert resumo.resumo(f"me fala do {unidade.nome}").texto == texto
    assert resumo.cursos(f"quais os cursos técnicos do {unidade.nome}?").texto == texto


def test_todo_fato_revisado_tem_campus():
    fatos = conhecimento.ler()
    assert fatos and all(conhecimento.campus_valido(f.campus) for f in fatos)
    assert {f.campus for f in fatos} <= {conhecimento.TODOS, "inhumas"}


def _conhecimento(fala: str, campus: str = "", local: str = "") -> str:
    config = carregar_config({"PEGASUS_CAMPUS_LOCAL": local})

    async def coleta():
        return [
            p
            async for p in llm.gerar(fala, config, intencao=Intencao.CONHECIMENTO, campus=campus)
            if isinstance(p, str)
        ]

    return "".join(asyncio.run(coleta()))


@pytest.mark.parametrize(
    "fala",
    [
        "onde fica a biblioteca do câmpus já tá aí?",  # nome não reconhecido
        "onde fica a biblioteca do campos?",
        "onde fica a biblioteca?",  # sem câmpus: os fatos são de um câmpus só
    ],
)
def test_sem_campus_reconhecido_pergunta_qual(fala):
    assert _conhecimento(fala) == campi.DE_QUAL


def test_fatos_so_do_campus_pedido(monkeypatch):
    vistos = []

    async def fluxo(cliente, modelo, mensagens, config, *a, **kw):
        vistos.append(mensagens[-1]["content"])
        yield "Tem sala de estudos."

    monkeypatch.setattr(llm, "_preparar", _preparar_falso)
    monkeypatch.setattr(llm, "_fluxo", fluxo)
    # Jataí: nenhum fato dele na base, nunca os de Inhumas.
    assert _conhecimento("como é a biblioteca do câmpus Jataí?") == (
        "Ainda não tenho informações sobre o câmpus Jataí."
    )
    assert _conhecimento("como é a biblioteca?", campus="jatai") == (
        "Ainda não tenho informações sobre o câmpus Jataí."
    )
    assert not vistos
    # Inhumas (dito ou da conversa): os fatos dele.
    assert _conhecimento("como é a biblioteca do câmpus Inhumas?") == "Tem sala de estudos."
    assert _conhecimento("como é a biblioteca?", campus="inhumas") == "Tem sala de estudos."
    assert all("sala de estudos" in v for v in vistos)


async def _preparar_falso(config):
    return None, "modelo"


def test_ifg_nao_oferece_um_campus():
    texto = resumo.texto_ifg()
    assert texto == "O IFG tem 14 câmpus e cursos gratuitos. Sobre qual câmpus você quer saber?"
    assert not any(u.chave in bloqueio.normalizar(texto) for u in campi.todas())


# ---- Câmpus local (PEGASUS_CAMPUS_LOCAL) ----------------------------------------------


@pytest.mark.parametrize(
    "valor, chave",
    [
        ("", ""),
        ("Inhumas", "inhumas"),
        ("câmpus Goiânia Oeste", "goiania oeste"),
        ("jatai", "jatai"),
    ],
)
def test_config_do_campus_local(valor, chave):
    assert carregar_config({"PEGASUS_CAMPUS_LOCAL": valor}).campus_local == chave


@pytest.mark.parametrize("valor", ["Marte", "Reitoria"])
def test_campus_local_desconhecido_e_erro(valor):
    with pytest.raises(ValueError, match="PEGASUS_CAMPUS_LOCAL"):
        carregar_config({"PEGASUS_CAMPUS_LOCAL": valor})


@pytest.mark.parametrize(
    "fala, daqui",
    [
        ("tem curso de engenharia de software aqui?", True),
        ("me fala sobre o câmpus daqui", True),
        ("quanto este câmpus gastou?", True),
        ("onde fica a biblioteca neste câmpus?", True),
        ("como é nesse câmpus?", True),
        ("quanto o câmpus gastou?", False),
        ("onde fica a biblioteca?", False),
    ],
)
def test_daqui(fala, daqui):
    local = carregar_config({"PEGASUS_CAMPUS_LOCAL": "Inhumas"})
    sem_local = carregar_config({})
    simples = bloqueio.normalizar(fala)
    assert (turno._daqui(simples, local) is not None) is daqui
    assert turno._daqui(simples, sem_local) is None


@pytest.mark.parametrize(
    "fala",
    [
        "onde fica a biblioteca do câmpus?",  # "o câmpus" + algo físico
        "como é a biblioteca do câmpus?",
        "como é a biblioteca aqui?",
        "como é a biblioteca deste câmpus?",
    ],
)
def test_campus_local_nas_perguntas_fisicas(monkeypatch, fala):
    vistos = []

    async def fluxo(cliente, modelo, mensagens, config, *a, **kw):
        vistos.append(mensagens[-1]["content"])
        yield "Tem sala de estudos."

    monkeypatch.setattr(llm, "_preparar", _preparar_falso)
    monkeypatch.setattr(llm, "_fluxo", fluxo)
    assert _conhecimento(fala, local="Inhumas") == "Tem sala de estudos."
    assert vistos and "sala de estudos" in vistos[0]
    # Com outro câmpus local, os fatos de Inhumas não servem.
    assert _conhecimento(fala, local="Jataí") == (
        "Ainda não tenho informações sobre o câmpus Jataí."
    )
    # Sem câmpus local, continua a pergunta.
    assert _conhecimento(fala) == campi.DE_QUAL


@pytest.mark.parametrize(
    "fala",
    [
        "onde fica a biblioteca do câmpus já tá aí?",  # nome não reconhecido
        "onde fica a biblioteca?",  # sem "o câmpus" nem "aqui"
        "quantos professores tem o câmpus?",  # não é algo físico
    ],
)
def test_resto_continua_de_qual_campus(fala):
    assert _conhecimento(fala, local="Inhumas") == campi.DE_QUAL


# ---- Nome do câmpus ouvido com erro (transcrição) -------------------------------------


@pytest.mark.parametrize(
    "ouvido, certo",
    [
        ("Me fala do Campus Lusiane", "Me fala do câmpus Luziânia"),
        ("Me fala do campo Uruassu", "Me fala do câmpus Uruaçu"),
        ("Me fala do Campo Zubuassu", "Me fala do câmpus Uruaçu"),
        ("me fala do campus ao paraíso", "me fala do câmpus Valparaíso"),
        ("Me fala do campus Valparaizo.", "Me fala do câmpus Valparaíso."),
        ("me fala do campus Senador Caneto", "me fala do câmpus Senador Canedo"),
        ("Me fala do campus Inumas, por favor", "Me fala do câmpus Inhumas, por favor"),
    ],
)
def test_nome_parecido_depois_de_campus(ouvido, certo):
    assert campi.corrigir_nome(ouvido) == certo


@pytest.mark.parametrize(
    "fala",
    [
        "O campus tem biblioteca?",
        "Me fala do campo de futebol",
        "O campo está molhado",
        "quanto o campus Inhumas gastou",
        "Me fala do campus Goiania Oeste",
        "Onde fica o campus?",
        "a Luziana foi ao campo",  # nome de pessoa, sem "câmpus" antes
    ],
)
def test_sem_nome_parecido_fica_igual(fala):
    assert campi.corrigir_nome(fala) == fala
