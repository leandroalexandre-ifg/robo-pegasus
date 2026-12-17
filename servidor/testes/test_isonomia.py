"""Isonomia entre câmpus (2026-12-17): nenhum câmpus é o padrão, a mesma pergunta para
unidades diferentes tem resposta do mesmo tipo e nenhuma resposta sobre outro câmpus
menciona Inhumas."""

import re
from datetime import date

import pytest

from app import campi, transparencia
from app.persona import bloqueio
from app.pipeline import llm, resumo
from app.pipeline import transparencia as tp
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


def test_fato_sem_campus_e_do_campus_da_base():
    assert llm._campus_do_fato("A biblioteca tem sala de estudos.") == llm.CAMPUS_DA_BASE
    assert llm._campus_do_fato("O câmpus Formosa tem biblioteca.") == "formosa"


def test_ifg_nao_oferece_um_campus():
    texto = resumo.texto_ifg()
    assert texto == "O IFG tem 14 câmpus e cursos gratuitos. Sobre qual câmpus você quer saber?"
    assert not any(u.chave in bloqueio.normalizar(texto) for u in campi.todas())
