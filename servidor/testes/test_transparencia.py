"""Transparência orçamentária: leitura do portal, banco, regras e fala."""

import asyncio
import dataclasses
import shutil
from datetime import date, timedelta

import httpx
import pytest

from app import transparencia
from app.config import carregar_config
from app.ferramentas import Consulta
from app.persona import bloqueio
from app.pipeline import llm, regras, voz
from app.pipeline import transparencia as tp
from app.pipeline.emocao import Emocao
from app.pipeline.regras import Intencao
from app.transparencia import banco, exemplo, portal

HOJE = date(2026, 12, 16)  # o exemplo põe o pagamento mais recente em 13/12/2026


@pytest.fixture
def dados(tmp_path):
    caminho, pasta = exemplo.criar(tmp_path, HOJE)
    con = banco.ler(caminho)
    yield con, pasta
    con.close()


def _resposta(
    dados, fala: str, dia: date = HOJE, max_dias: int = 45, campus: str = "inhumas"
) -> tp.Resposta:
    """A resposta numa conversa sobre o câmpus Inhumas (`campus`): a pergunta sem nome
    segue com ele (isonomia: sem unidade na conversa, o robô pergunta qual)."""
    con, pasta = dados
    simples = bloqueio.normalizar(fala)
    aprovados = transparencia.fornecedores_aprovados.__wrapped__(pasta / "fornecedores.toml")
    d = transparencia.definicoes()
    return tp.montar(simples, con, d, aprovados, dia, max_dias, campus=campus)


def _na_conversa(*args, campus: str = "inhumas", **kw) -> tp.Resposta:
    """tp.montar numa conversa sobre o câmpus Inhumas (ver _resposta)."""
    return tp.montar(*args, campus=campus, **kw)


# ---- Leitura do portal ----------------------------------------------------------------


def test_codigos_de_grupo_e_elemento():
    assert portal.grupo("3 - Outras Despesas Correntes") == "3"
    assert portal.grupo("Investimentos") == "4"
    assert portal.grupo("33903700") == "3"
    assert portal.grupo("") is None
    assert portal.elemento("37 - Locação de Mão-de-Obra") == "37"
    assert portal.elemento("Auxílio Financeiro a Estudantes") == "18"
    assert portal.elemento("339037") == "37"
    assert portal.elemento("8") == "08"
    assert portal.elemento("Descrição desconhecida") is None


def test_valor_em_formato_brasileiro_ou_numero():
    assert portal.valor("1.234.567,89") == 1234567.89
    assert portal.valor("1234.5") == 1234.5
    assert portal.valor("R$ 10,00") == 10.0
    assert portal.valor(None) == 0.0
    assert portal.valor(7) == 7.0
    assert portal.valor("-") == 0.0


def test_favorecido_so_guarda_empresa():
    assert portal.favorecido("12.345.678/0001-90", "EMPRESA X LTDA") == (
        portal.EMPRESA,
        "12345678000190",
        "EMPRESA X LTDA",
    )
    # MEI: a razão social traz o nome e o CPF do dono.
    assert portal.favorecido("12.345.678/0001-90", "FULANO DE TAL 12345678901") == (
        portal.MEI,
        None,
        None,
    )
    assert portal.favorecido("12345678000190", "FULANA MEI")[0] == portal.MEI
    assert portal.favorecido("***.456.789-**", "ESTUDANTE") == (portal.PESSOA, None, None)
    assert portal.favorecido("12345678901", "ALGUÉM")[0] == portal.PESSOA
    assert portal.favorecido("158432", "IFG INHUMAS")[0] == portal.OUTRO


def test_documento_sem_dados_pessoais_e_anulacao_negativa():
    item = {
        "documento": "158432264292026OB000001",
        "data": "13/12/2026",
        "codigoUg": "158432",
        "grupo": "Outras Despesas Correntes",
        "elemento": "Auxílio Financeiro a Estudantes",
        "acao": "2994 - Assistência aos Estudantes",
        "especie": "Anulação",
        "codigoFavorecido": "***.456.789-**",
        "nomeFavorecido": "NOME DO ESTUDANTE",
        "observacao": "pagamento a NOME DO ESTUDANTE",
        "valor": "500,00",
    }
    d = portal.documento(item, "158432", 3)
    assert d.valor == -500.0
    assert (d.grupo, d.elemento, d.acao) == ("3", "18", "2994")
    assert d.cnpj is None and d.razao_social is None
    assert "ESTUDANTE" not in repr(d)


def test_restos_a_pagar():
    itens = [
        {"valorPago": "100,00", "valorRestoPago": "0,00"},
        {"valorPago": "0", "valorRestoPago": "50,50"},
    ]
    assert portal.restos(itens) == (100.0, 50.5)


# ---- Banco ----------------------------------------------------------------------------


def test_pago_separa_exercicio_e_restos(dados):
    con, _ = dados
    p = banco.pago(con, exemplo.UG, 2026)
    assert p.total == pytest.approx(12_626_567)
    assert p.rap == pytest.approx(1_000_000)
    assert p.exercicio == pytest.approx(11_626_567)
    assert banco.referencia(con, exemplo.UG) == date(2026, 12, 13)
    assert banco.ano_completo(con, exemplo.UG, 2025)
    assert not banco.ano_completo(con, exemplo.UG, 2026)


def test_regravar_o_dia_mantem_a_separacao_de_restos(tmp_path):
    caminho, _ = exemplo.criar(tmp_path, HOJE)
    con = banco.abrir(caminho)
    dia = date(2026, 12, 13)
    docs = [d for d in exemplo.documentos(HOJE) if d.data == dia]
    banco.gravar(con, exemplo.UG, 3, dia, docs)
    assert banco.pago(con, exemplo.UG, 2026).rap == pytest.approx(1_000_000)
    assert banco.sem_restos(con, exemplo.UG) == []
    con.close()


# ---- Valor falado ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("valor", "falado"),
    [
        (12_345_678, "cerca de 12 milhões e 300 mil reais"),
        (12_300_000, "12 milhões e 300 mil reais"),
        (2_000_000, "2 milhões de reais"),
        (1_000_000, "1 milhão de reais"),
        (1_234_567, "cerca de 1 milhão 230 mil reais"),
        (845_300, "cerca de 845 mil reais"),
        (9_876, "cerca de 9 mil 880 reais"),
        (1_050_000, "1 milhão e 50 mil reais"),
        (2_100_000, "2 milhões e 100 mil reais"),
        (500, "500 reais"),
        (1, "1 real"),
        (1_500_000_000, "1 bilhão e 500 milhões de reais"),
    ],
)
def test_valor_falado(valor, falado):
    assert tp.valor_falado(valor) == falado


def test_valor_falado_na_voz():
    assert voz.para_voz("cerca de 12 milhões e 300 mil reais") == (
        "cerca de doze milhões e trezentos mil reais"
    )
    assert voz.para_voz("1 milhão de reais") == "um milhão de reais"
    assert voz.para_voz("2 milhões de reais") == "dois milhões de reais"
    assert voz.para_voz("cerca de 1 milhão 230 mil reais") == (
        "cerca de um milhão duzentos e trinta mil reais"
    )
    falado = voz.para_voz("cerca de 9 mil 880 reais")
    assert falado == "cerca de nove mil oitocentos e oitenta reais"


# ---- Regras ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fala",
    [
        "Quanto o câmpus gastou este ano?",
        "Quanto o IFG Inhumas pagou em 2025?",
        "Qual é o orçamento do câmpus?",
        "Quanto foi gasto com terceirizados?",
        "Quanto custa a terceirização do câmpus?",
        "Quais são os maiores fornecedores do câmpus?",
        "Quanto o câmpus investiu em obras?",
        "Quanto foi investido em equipamentos este ano?",
        "Quanto o câmpus pagou em bolsas no ano passado?",
        "Quanto o câmpus gastou com auxílio estudantil?",
        "Quanto o IFG gastou?",
        "Quanto a reitoria pagou?",
        "Quais são as despesas do câmpus?",
        "Para quem o câmpus mais pagou?",
    ],
)
def test_pedidos_de_transparencia(fala):
    assert regras.classificar(fala) is Intencao.TRANSPARENCIA


@pytest.mark.parametrize(
    "fala",
    [
        "Quanto custa estudar no IFG?",
        "O IFG oferece assistência estudantil?",
        "Quanto tempo eu gasto até o câmpus?",
        "Quanto você pagou nesse tênis?",
        "O que é custeio?",
        "Quanto paga a bolsa de iniciação científica?",
        "Quantos alunos tem o câmpus?",
        "Onde fica a biblioteca?",
    ],
)
def test_nao_sao_transparencia(fala):
    assert regras.classificar(fala) is not Intencao.TRANSPARENCIA


@pytest.mark.parametrize(
    "fala",
    [
        "O governo cortou verba?",
        "Por que cortaram a verba do câmpus?",
        "Foi justo gastar tanto com terceirizados?",
        "Você acha que o câmpus gasta muito dinheiro?",
        "Por que o câmpus gastou tanto?",
        "O orçamento do câmpus é um desperdício?",
        "De quem é a culpa da falta de verba?",
    ],
)
def test_opiniao_sobre_gastos_e_tema_proibido(fala):
    assert regras.classificar(fala) is Intencao.BLOQUEIO_TEMA


@pytest.mark.parametrize("fala", ["Foi justo?", "Por que cortaram?", "Isso é muito?"])
def test_opiniao_curta_depois_da_resposta_de_gastos(fala):
    assert regras.classificar(fala, regra_anterior="transparencia") is Intencao.BLOQUEIO_TEMA
    assert regras.classificar(fala) is not Intencao.BLOQUEIO_TEMA


def test_problema_pessoal_nao_e_opiniao():
    assert regras.classificar("Por que eu não recebi minha bolsa?") is not Intencao.BLOQUEIO_TEMA
    assert regras.classificar("Por que eu não recebi meu pagamento?") is not Intencao.BLOQUEIO_TEMA


def test_continuacao_depois_de_gastos():
    ant = "transparencia"
    assert regras.classificar("E no ano passado?", regra_anterior=ant) is Intencao.TRANSPARENCIA
    assert regras.classificar("E com bolsas?", regra_anterior=ant) is Intencao.TRANSPARENCIA
    assert regras.classificar("E você gosta de pizza?", regra_anterior=ant) is not (
        Intencao.TRANSPARENCIA
    )


def test_tipo_ano_e_escopo():
    d = transparencia.definicoes()
    assert tp.tipo("quais os maiores fornecedores") == "fornecedores"
    assert tp.tipo("quanto foi pago em bolsas") == "auxilios"
    assert tp.tipo("quanto o campus gastou") == "total"
    assert tp.ano("quanto gastou em 2024", 2026) == 2024
    assert tp.ano("quanto gastou no ano passado", 2026) == 2025
    # Isonomia: sem nome (e sem unidade na conversa), nenhuma unidade.
    assert tp.escopo("quanto o campus gastou", d) is None
    assert tp.escopo("quanto o ifg gastou no campus", d) is None
    assert tp.escopo("quanto o campus gastou", d, "anapolis").codigo == "158522"
    assert tp.escopo("quanto o ifg inhumas gastou", d).codigo == "158432"
    assert tp.escopo("quanto o ifg gastou", d) == tp.FORA
    assert tp.escopo("quanto o campus formosa pagou", d) == tp.FORA
    assert tp.escopo("quanto o campus goiania gastou", d) == tp.FORA
    assert tp.escopo("quanto o campus gastou", d, "formosa") == tp.FORA


# ---- Respostas ------------------------------------------------------------------------


def test_total_com_mes_de_referencia(dados):
    r = _resposta(dados, "Quanto o câmpus gastou este ano?")
    assert r.ok and r.tipo == "total"
    assert r.texto == (
        "O câmpus Inhumas pagou cerca de 12 milhões e 600 mil reais, sem contar salários, até "
        "dezembro de 2026."
    )


def test_custeio_investimento_e_terceirizados(dados):
    assert _resposta(dados, "Quanto o câmpus gastou com custeio?").texto == (
        "O câmpus Inhumas pagou cerca de 11 milhões e 400 mil reais em custeio, que são as "
        "despesas do dia a dia, até dezembro de 2026."
    )
    assert _resposta(dados, "Quanto o câmpus investiu?").texto == (
        "O câmpus Inhumas pagou cerca de 1 milhão 230 mil reais em investimentos, como "
        "obras e equipamentos, até dezembro de 2026."
    )
    assert _resposta(dados, "Quanto foi gasto com terceirizados?").texto == (
        "O câmpus Inhumas pagou 9 milhões e 500 mil reais em terceirizados até dezembro de 2026."
    )


def test_bolsas_e_auxilios_so_totais_por_modalidade(dados):
    assert _resposta(dados, "Quanto o câmpus pagou em bolsas?").texto == (
        "O câmpus Inhumas pagou 1 milhão e 500 mil reais em auxílios a estudantes e 300 mil "
        "reais em bolsas de pesquisa até dezembro de 2026."
    )


def test_fornecedores_so_aprovados_pelo_nome(dados):
    # Os 3 maiores: Vigilância Fictícia e Equipamentos Modelo (não aprovadas) e Limpeza
    # Exemplo. Só os nomes, sem valores.
    r = _resposta(dados, "Quais são os maiores fornecedores do câmpus?")
    assert r.texto == (
        "Em 2026, entre os maiores fornecedores do câmpus Inhumas está Limpeza Exemplo."
    )
    simples = bloqueio.normalizar(r.texto)
    assert "vigilancia" not in simples and "equipamentos modelo" not in simples
    assert "fulano" not in simples


def test_fornecedores_sem_nenhum_aprovado(dados, tmp_path):
    con, _ = dados
    r = _na_conversa(
        "quais os maiores fornecedores do campus",
        con,
        transparencia.definicoes(),
        {},
        HOJE,
        45,
    )
    assert r.texto == (
        "Até dezembro de 2026, o câmpus Inhumas pagou cerca de 10 milhões e 800 mil reais a "
        "fornecedores."
    )


BANCO = ("00000000000191", "BANCO DO BRASIL SA")


def _com_intermediarios(tmp_path):
    """Acrescenta ao exemplo pagamentos ao Banco do Brasil (crédito de auxílio em conta
    de estudante e conta vinculada da terceirização) e a uma empresa no elemento 20."""
    dia = HOJE - timedelta(days=4)
    docs = [
        exemplo._doc(901, dia, 5_000_000.0, "3", "18", *BANCO),
        exemplo._doc(902, dia, 200_000.0, "3", "37", *BANCO),
        exemplo._doc(903, dia, 50_000.0, "3", "20", "55555555000155", "EVENTOS BOLSA LTDA"),
    ]
    con = banco.abrir(tmp_path / "transparencia.db")
    banco.gravar(con, exemplo.UG, 3, dia, docs)
    for d in docs:
        banco.gravar_restos(con, d.codigo, d.valor, 0.0)
    con.close()


def test_fornecedores_sem_bancos_nem_auxilios(dados, tmp_path):
    _com_intermediarios(tmp_path)
    con, _ = dados
    d = transparencia.definicoes()
    aprovados = {
        BANCO[0]: "Banco do Brasil",
        "55555555000155": "Eventos Bolsa",
        exemplo.APROVADO[0]: exemplo.APROVADO[2],
    }
    r = _na_conversa("quais os maiores fornecedores do campus", con, d, aprovados, HOJE, 45)
    # Mesmo aprovados, o banco (5,2 milhões) e a empresa do elemento 20 não são
    # fornecedores: não entram entre os 3 maiores nem no total.
    assert r.texto == (
        "Em 2026, entre os maiores fornecedores do câmpus Inhumas está Limpeza Exemplo."
    )
    sem_elem = ["18", "20"]
    sem_cnpj = [BANCO[0]]
    assert banco.pago_a_fornecedores(con, exemplo.UG, 2026, ["36"], sem_elem, sem_cnpj) == (
        10_826_567.0
    )
    assert BANCO[0] not in dict(banco.maiores_empresas(con, exemplo.UG, 2026, 9, [], sem_cnpj))
    # O dinheiro saiu do câmpus: o banco continua nos terceirizados e nos auxílios.
    assert _resposta(dados, "Quanto o câmpus gastou com terceirizados?").texto == (
        "O câmpus Inhumas pagou 9 milhões e 700 mil reais em terceirizados até dezembro de 2026."
    )


@pytest.mark.parametrize(
    ("cnpj", "razao", "esperado"),
    [
        ("00000000000191", "BANCO DO BRASIL SA", True),
        ("00000000123456", "", True),  # outra agência do BB: vale a raiz
        ("00360305000104", "CAIXA ECONOMICA FEDERAL", True),
        ("99999999000199", "Caixa Econômica Federal", True),  # pelo nome
        ("99999999000199", "BANCO XYZ S.A.", True),
        ("99999999000199", "COOPERATIVA DE CREDITO DO CERRADO - SICOOB", True),
        ("99999999000199", "CAIXA ESCOLAR DO COLEGIO X", False),
        ("99999999000199", "BANCOS E CADEIRAS LTDA", False),
        ("22068281000157", "CWF BRASIL SERVICOS LTDA", False),
        (None, None, False),
    ],
)
def test_intermediarios(cnpj, razao, esperado):
    assert transparencia.definicoes().intermediarios.contem(cnpj, razao) is esperado


def test_intermediarios_raiz_invalida(tmp_path):
    shutil.copy(transparencia.PASTA / "unidades.toml", tmp_path / "unidades.toml")
    (tmp_path / "intermediarios.toml").write_text('raizes_cnpj = ["123"]\n', encoding="utf-8")
    with pytest.raises(ValueError, match="8 dígitos"):
        transparencia.definicoes.__wrapped__(tmp_path)


TODOS = {
    exemplo.NAO_APROVADO[0]: exemplo.NAO_APROVADO[2],
    exemplo.APROVADO[0]: exemplo.APROVADO[2],
    "33333333000133": "Equipamentos Modelo",
}
RANKING = "quais os maiores fornecedores do campus"


def _montar(dados, fala, aprovados, anterior=""):
    con, _ = dados
    d = transparencia.definicoes()
    return _na_conversa(bloqueio.normalizar(fala), con, d, aprovados, HOJE, 45, anterior)


def test_ranking_com_os_3_aprovados_so_nomes(dados):
    r = _montar(dados, RANKING, TODOS)
    assert r.texto == (
        "Em 2026, os maiores fornecedores do câmpus Inhumas foram Vigilância Fictícia, "
        "Limpeza Exemplo e Equipamentos Modelo."
    )
    assert "reais" not in r.texto


def test_ranking_nunca_puxa_o_4o_colocado(dados, tmp_path):
    dia = HOJE - timedelta(days=4)
    quarta = ("66666666000166", "QUARTA COLOCADA LTDA")
    con_w = banco.abrir(tmp_path / "transparencia.db")
    banco.gravar(con_w, exemplo.UG, 3, dia, [exemplo._doc(904, dia, 100_000.0, "3", "39", *quarta)])
    con_w.close()
    # Só a 4ª colocada aprovada: nenhum dos 3 maiores pode ser citado, vai o total.
    r = _montar(dados, RANKING, {quarta[0]: "Quarta Colocada"})
    assert "Quarta" not in r.texto
    assert r.texto == (
        "Até dezembro de 2026, o câmpus Inhumas pagou cerca de 10 milhões e 900 mil reais a "
        "fornecedores."
    )
    # A 1ª e a 4ª aprovadas: só a 1ª.
    aprovados = {quarta[0]: "Quarta Colocada", exemplo.NAO_APROVADO[0]: "Vigilância Fictícia"}
    assert _montar(dados, RANKING, aprovados).texto == (
        "Em 2026, entre os maiores fornecedores do câmpus Inhumas está Vigilância Fictícia."
    )


def test_ranking_do_ano_passado_com_um_so(dados):
    r = _montar(dados, "quais foram os maiores fornecedores do campus no ano passado", TODOS)
    assert r.texto == "Em 2025, o maior fornecedor do câmpus Inhumas foi Limpeza Exemplo."
    v = _montar(dados, "quanto?", TODOS, r.texto)
    assert v.texto == "Em 2025, Limpeza Exemplo recebeu 9 milhões 870 mil reais."


@pytest.mark.parametrize("fala", ["quanto?", "Quanto cada um recebeu?", "e quanto foi?"])
def test_quanto_depois_do_ranking_da_os_valores(dados, fala):
    ranking = _montar(dados, RANKING, TODOS).texto
    r = _montar(dados, fala, TODOS, ranking)
    assert r.texto == (
        "Até dezembro de 2026, Vigilância Fictícia recebeu 6 milhões de reais, Limpeza "
        "Exemplo, 3 milhões e 500 mil reais e Equipamentos Modelo, cerca de 1 milhão 230 mil "
        "reais."
    )
    assert r.tipo == "fornecedores_valores" and r.ok
    assert len([c for c in r.texto if c in ".!?"]) <= 2
    # Só os citados: o não aprovado continua sem nome nem valor.
    so_um = _montar(dados, RANKING, {exemplo.APROVADO[0]: exemplo.APROVADO[2]}).texto
    r = _montar(dados, fala, {exemplo.APROVADO[0]: exemplo.APROVADO[2]}, so_um)
    assert r.texto == "Até dezembro de 2026, Limpeza Exemplo recebeu 3 milhões e 500 mil reais."


def test_quanto_so_vale_logo_depois_do_ranking():
    ranking = "Em 2026, os maiores fornecedores do câmpus Inhumas foram A, B e C."
    t = "transparencia"
    assert regras.classificar("quanto?", ranking, t) is Intencao.TRANSPARENCIA
    assert regras.classificar("quanto cada um recebeu?", ranking, t) is Intencao.TRANSPARENCIA
    assert tp.valores_do_ranking("quanto", t, ranking)
    # Sem o ranking antes, ou com outra pergunta, não.
    total = "O câmpus Inhumas pagou cerca de 2 milhões de reais, sem contar salários."
    assert not tp.valores_do_ranking("quanto", t, total)
    assert not tp.valores_do_ranking("quanto", "livre", ranking)
    assert not tp.valores_do_ranking("quanto o campus gastou", t, ranking)
    assert not tp.valores_do_ranking("e quanto no ano passado", t, ranking)
    assert not tp.valores_do_ranking("quanto foi o total", t, ranking)
    assert not tp.valores_do_ranking("quanto tempo falta pro intervalo", t, ranking)
    # O Whisper ouviu "campos" (2026-12-16): com o verbo de gasto, é o total.
    assert not tp.valores_do_ranking("quanto o campos gastou", t, ranking)
    assert regras.classificar("quanto?", total, t) is not Intencao.TRANSPARENCIA


# ---- Continuação na janela de conversa ("e no ano passado?") --------------------------


@pytest.mark.parametrize(
    ("tipo_anterior", "esperado"),
    [
        ("total", "Em 2025, o câmpus Inhumas pagou 9 milhões 870 mil reais, sem contar salários."),
        (
            "custeio",
            "Em 2025, o câmpus Inhumas pagou 9 milhões 870 mil reais em custeio, que são as "
            "despesas do dia a dia.",
        ),
        (
            "investimento",
            "Em 2025, o câmpus Inhumas não pagou investimentos diretamente. Obras e "
            "equipamentos podem ser pagos pela Reitoria.",
        ),
        ("terceirizados", "Em 2025, não encontrei pagamentos de terceirizados do câmpus Inhumas."),
        (
            "auxilios",
            "Em 2025, não encontrei pagamentos de bolsas e auxílios a estudantes do câmpus "
            "Inhumas.",
        ),
        ("fornecedores", "Em 2025, o maior fornecedor do câmpus Inhumas foi Limpeza Exemplo."),
        # Depois do "quanto?", a continuação volta ao ranking.
        (
            "fornecedores_valores",
            "Em 2025, o maior fornecedor do câmpus Inhumas foi Limpeza Exemplo.",
        ),
    ],
)
def test_continuacao_herda_o_tipo(dados, tipo_anterior, esperado):
    con, pasta = dados
    aprovados = transparencia.fornecedores_aprovados.__wrapped__(pasta / "fornecedores.toml")
    d = transparencia.definicoes()
    for fala in ("e no ano passado", "e em 2025"):
        r = _na_conversa(fala, con, d, aprovados, HOJE, 45, "", tipo_anterior)
        assert r.texto == esperado


@pytest.mark.parametrize("fala", ["e este ano", "este ano", "neste ano"])
def test_continuacao_e_este_ano(dados, fala):
    con, pasta = dados
    d = transparencia.definicoes()
    r = _na_conversa(fala, con, d, {}, HOJE, 45, "", "terceirizados")
    assert r.texto == (
        "O câmpus Inhumas pagou 9 milhões e 500 mil reais em terceirizados até dezembro de 2026."
    )


def test_so_o_ano_vale_so_na_janela():
    # O Whisper perdeu o "e" de "e este ano?" (2026-12-16).
    t = "transparencia"
    assert regras.classificar("Este ano", "", t, "terceirizados") is Intencao.TRANSPARENCIA
    assert regras.classificar("No ano passado.", "", t, "custeio") is Intencao.TRANSPARENCIA
    assert regras.classificar("Em 2025?", "", t, "total") is Intencao.TRANSPARENCIA
    # Fora da janela (sem o tipo anterior), como antes.
    assert regras.classificar("Este ano", "", t) is not Intencao.TRANSPARENCIA
    assert not tp.pedido("este ano foi bom", t, "", "custeio")


def test_continuacao_fora_da_janela_e_a_de_antes(dados):
    con, _ = dados
    d = transparencia.definicoes()
    # Sem o tipo anterior (fora da janela de conversa): o total, como antes.
    r = _na_conversa("e no ano passado", con, d, {}, HOJE, 45)
    assert r.texto.endswith("sem contar salários.")
    # A fala que diz o tipo vale mais que o anterior.
    assert tp.tipo_da_continuacao("e com terceirizados no ano passado", "auxilios") is None
    assert tp.tipo_da_continuacao("e no ano passado", "") is None
    assert tp.tipo_da_continuacao("quanto o campus gastou no ano passado", "custeio") is None
    assert tp.tipo_da_continuacao("e voce", "custeio") is None


def test_janela_de_conversa_passa_o_tipo_anterior(monkeypatch):
    from app.pipeline import tts
    from app.pipeline import turno as turno_mod

    recebidos = []

    async def gerar(texto, config, historico=(), intencao=None, **kw):
        recebidos.append(kw.get("tipo_anterior"))
        yield Consulta("transparencia_terceirizados", True, "", None, 1)
        yield "O câmpus Inhumas pagou 1 real em terceirizados."

    async def sintetizar(texto, config, lento=False):
        return texto.encode(), 22_050

    monkeypatch.setattr(llm, "gerar", gerar)
    monkeypatch.setattr(tts, "sintetizar", sintetizar)
    config = carregar_config({"PEGASUS_EMOCAO_MODO": "paralelo", "PEGASUS_SENTIDO_MODELO": ""})
    conversa = turno_mod.Conversa()

    async def turno(fala, na_conversa):
        t = turno_mod.Turno(texto_usuario=fala, na_conversa=na_conversa)
        async for _ in turno_mod.falar(fala, config, t, conversa=conversa):
            pass
        conversa.lembrar(t)
        return t

    async def rodar():
        await turno("Quanto o câmpus gastou com terceirizados?", False)
        assert conversa.ultimo_tipo == "terceirizados"
        await turno("e no ano passado?", True)
        await turno("e no ano passado?", False)

    asyncio.run(rodar())
    assert recebidos == ["", "terceirizados", ""]


def test_ano_anterior_completo(dados):
    assert _resposta(dados, "Quanto o câmpus gastou no ano passado?").texto == (
        "Em 2025, o câmpus Inhumas pagou 9 milhões 870 mil reais, sem contar salários."
    )


@pytest.mark.parametrize(
    "fala", ["Quanto o câmpus gastou em 2027?", "Quanto o câmpus gastou em 2023?"]
)
def test_ano_sem_dado(dados, fala):
    r = _resposta(dados, fala)
    assert r.texto == tp.SEM_DADO and not r.ok


def test_dado_desatualizado(dados):
    ref = date(2026, 12, 13)
    assert _resposta(dados, "Quanto o câmpus gastou em 2026?", ref + timedelta(days=45)).ok
    r = _resposta(dados, "Quanto o câmpus gastou em 2026?", ref + timedelta(days=46))
    assert r.texto == tp.SEM_DADO
    assert not _resposta(dados, "Quanto o câmpus gastou em 2026?", HOJE, max_dias=2).ok


def test_banco_vazio():
    r = _na_conversa("quanto o campus gastou", None, transparencia.definicoes(), {}, HOJE, 45)
    assert r.texto == tp.SEM_DADO


AVISO = "Tenho dados de gastos da Reitoria e dos câmpus Anápolis, Goiânia Oeste e Inhumas."


@pytest.mark.parametrize(
    "fala",
    [
        "Quanto o IFG gastou?",
        "Quanto o Instituto Federal de Goiás investiu?",
        "Quais os maiores fornecedores do IFG?",
        "Quanto o câmpus Goiânia gastou?",
        "Quanto o câmpus Formosa pagou?",
        "Quanto o câmpus Senador Canedo gastou no ano passado?",
        "Quais os maiores fornecedores do câmpus Goiânia?",
        "Quanto o câmpus Jataí investiu?",
    ],
)
def test_escopo_fora_das_unidades(dados, fala):
    # IFG inteiro ou câmpus fora das UGs: só o aviso, sem o valor de Inhumas nem a soma
    # das unidades como se fosse o IFG.
    assert _resposta(dados, fala).texto == AVISO


def _definicoes_com(responde: dict[str, bool]):
    d = transparencia.definicoes()
    unidades = tuple(
        dataclasses.replace(u, responde=responde.get(u.codigo, u.responde)) for u in d.unidades
    )
    return dataclasses.replace(d, unidades=unidades)


@pytest.mark.parametrize(
    ("responde", "aviso"),
    [
        ({}, AVISO),
        (
            {"158641": False},
            "Tenho dados de gastos da Reitoria e dos câmpus Anápolis e Inhumas.",
        ),
        (
            {"158153": False, "158522": False, "158641": False},
            "Tenho dados de gastos só do câmpus Inhumas.",
        ),
        (
            {"158522": False, "158641": False},
            "Tenho dados de gastos da Reitoria e do câmpus Inhumas.",
        ),
        (
            {"158153": False, "158641": False},
            "Tenho dados de gastos dos câmpus Anápolis e Inhumas.",
        ),
    ],
)
def test_aviso_de_escopo_das_unidades_que_respondem(responde, aviso):
    # Uma UG liberada (responde = true) entra sozinha no aviso.
    assert tp.aviso_de_escopo(_definicoes_com(responde)) == aviso


PERGUNTAS = [
    "Quanto o câmpus gastou este ano?",
    "Quanto o câmpus gastou com custeio?",
    "Quanto o câmpus investiu?",
    "Quanto foi gasto com terceirizados?",
    "Quanto o câmpus pagou em bolsas?",
    "Quais são os maiores fornecedores do câmpus?",
    "Quanto o câmpus gastou no ano passado?",
    "Quanto o câmpus gastou em 2027?",
    "Quanto o IFG gastou?",
    "Quais os maiores fornecedores do IFG?",
]


@pytest.mark.parametrize("fala", PERGUNTAS)
def test_nenhuma_resposta_cai_no_filtro_de_saida(dados, fala):
    texto = _resposta(dados, fala).texto
    assert not bloqueio.saida(texto)
    assert not bloqueio.tema(texto)
    assert len([c for c in texto if c in ".!?"]) <= 2


def test_frases_fixas_passam_no_filtro():
    for frase in (tp.SEM_DADO, AVISO, tp.aviso_de_escopo(_definicoes_com({"158641": False}))):
        assert not bloqueio.saida(frase)


def test_nome_aprovado_que_cai_no_filtro_nao_e_dito(dados):
    con, _ = dados
    aprovados = {exemplo.APROVADO[0]: "Comercial Governo Ltda"}
    r = _na_conversa(
        "quais os maiores fornecedores do campus",
        con,
        transparencia.definicoes(),
        aprovados,
        HOJE,
        45,
    )
    assert "Governo" not in r.texto


# ---- No fluxo do LLM ------------------------------------------------------------------


def test_gerar_responde_sem_o_llm(tmp_path, monkeypatch):
    caminho, pasta = exemplo.criar(tmp_path, date.today())
    config = carregar_config(
        {
            "PEGASUS_TRANSPARENCIA": "1",
            "PEGASUS_TRANSPARENCIA_BANCO": str(caminho),
            "PEGASUS_TRANSPARENCIA_PASTA": str(pasta),
            "PEGASUS_TRANSPARENCIA_FORNECEDORES": str(pasta / "fornecedores.toml"),
        }
    )
    transparencia.fornecedores_aprovados.cache_clear()

    async def sem_llm(*_a, **_k):
        raise AssertionError("o LLM não deve ser chamado")

    monkeypatch.setattr(llm, "_preparar", sem_llm)

    async def coletar():
        return [p async for p in llm.gerar("Quanto o câmpus Inhumas gastou este ano?", config)]

    pedacos = asyncio.run(coletar())
    transparencia.fornecedores_aprovados.cache_clear()
    assert pedacos[0] == Emocao("neutro")
    consulta = pedacos[1]
    assert isinstance(consulta, Consulta) and consulta.nome == "transparencia_total"
    assert consulta.ok
    assert pedacos[2].startswith("O câmpus Inhumas pagou cerca de 12 milhões e 600 mil reais")


def test_transparencia_e_resposta_fixa_e_nao_vai_para_a_memoria():
    assert Intencao.TRANSPARENCIA in regras.RESPOSTA_FIXA
    assert Intencao.TRANSPARENCIA in regras.NAO_LEMBRAR
    assert regras.EMOCAO_FIXA[Intencao.TRANSPARENCIA] == "neutro"


# ---- Coletor --------------------------------------------------------------------------


def test_coletor_pagina_e_separa_restos(tmp_path):
    from scripts import coletar_transparencia as coletor

    dia = date.today() - timedelta(days=2)
    pedidos = []
    ugs = set()

    def responder(request: httpx.Request) -> httpx.Response:
        pedidos.append(request)
        assert request.headers["chave-api-dados"] == "segredo"
        p = request.url.params
        if request.url.path.endswith("/despesas/empenhos-impactados"):
            if p["codigoDocumento"].endswith("1"):
                restos = {"valorPago": "70,00", "valorRestoPago": "30,00"}
            else:
                restos = {"valorPago": "10,00", "valorRestoPago": "0,00"}
            return httpx.Response(200, json=[restos])
        ugs.add(p["unidadeGestora"])
        if (
            p["unidadeGestora"] == "158432"
            and p["dataEmissao"] == dia.strftime("%d/%m/%Y")
            and p["fase"] == "3"
        ):
            if p["pagina"] == "1":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "documento": "158432264292026OB000001",
                            "data": dia.strftime("%d/%m/%Y"),
                            "grupo": "3",
                            "elemento": "37",
                            "codigoFavorecido": "55.555.555/0001-55",
                            "nomeFavorecido": "NOVA EMPRESA LTDA",
                            "valor": "100,00",
                        },
                        {
                            "documento": "158432264292026OB000002",
                            "data": dia.strftime("%d/%m/%Y"),
                            "grupo": "3",
                            "elemento": "39",
                            "codigoFavorecido": "66.666.666/0001-66",
                            "nomeFavorecido": "BELTRANO 12345678901",
                            "valor": "10,00",
                        },
                    ],
                )
        return httpx.Response(200, json=[])

    cliente = httpx.Client(base_url=portal.URL, transport=httpx.MockTransport(responder))
    cliente.headers["chave-api-dados"] = "segredo"
    api = coletor.Portal("segredo", 10**9, cliente)
    pasta = tmp_path / "transparencia"
    pasta.mkdir()
    (pasta / "unidades.toml").write_text(
        (transparencia.PASTA / "unidades.toml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (pasta / "fornecedores.toml").write_text("# cabeçalho\ndescartados = []\n", encoding="utf-8")
    caminho = tmp_path / "t.db"
    coletor.coletar(api, caminho, pasta, [dia.year], 5, pasta / "fornecedores.toml")
    con = banco.ler(caminho)
    p = banco.pago(con, "158432", dia.year)
    con.close()
    assert p.total == 110.0
    assert (p.exercicio, p.rap) == (80.0, 30.0)
    # A coleta inclui as unidades que ainda não respondem (responde = false).
    assert ugs == {"158432", "158153", "158522", "158641"}
    texto = (pasta / "fornecedores.toml").read_text(encoding="utf-8")
    assert "NOVA EMPRESA LTDA" in texto and "revisado = false" in texto
    assert "BELTRANO" not in texto  # MEI nunca entra na lista
    assert texto.startswith("# cabeçalho")


def test_pagamento_sem_empenho_nao_e_consultado_de_novo(tmp_path):
    from scripts import coletar_transparencia as coletor

    caminho, _ = exemplo.criar(tmp_path, HOJE)
    con = banco.abrir(caminho)
    dia = HOJE - timedelta(days=4)
    docs = [
        _doc(1, 100.0, "3", "39"),  # empenho ligado: separa
        _doc(2, 200.0, None, None, "Sem informação"),  # sem empenho ligado: marca
        _doc(3, 300.0, "3", "39"),  # falha no portal: tenta de novo
    ]
    banco.gravar(con, exemplo.UG, banco.PAGAMENTO, dia, docs)
    consultados = []

    def responder(request: httpx.Request) -> httpx.Response:
        codigo = request.url.params["codigoDocumento"]
        consultados.append(codigo)
        if codigo == docs[0].codigo:
            return httpx.Response(200, json=[{"valorPago": "60,00", "valorRestoPago": "40,00"}])
        if codigo == docs[1].codigo:
            return httpx.Response(200, json=[])
        return httpx.Response(404)  # falha sem as novas tentativas (com espera)

    cliente = httpx.Client(base_url=portal.URL, transport=httpx.MockTransport(responder))
    api = coletor.Portal("segredo", 10**9, cliente)
    assert coletor.separar(api, con, exemplo.UG) == (1, 1, 1)
    consultados.clear()
    assert coletor.separar(api, con, exemplo.UG) == (0, 0, 1)
    assert consultados == [docs[2].codigo]
    # Regravar o dia (coleta dos dias recentes) mantém a marca.
    banco.gravar(con, exemplo.UG, banco.PAGAMENTO, dia, docs)
    assert banco.sem_restos(con, exemplo.UG) == [docs[2].codigo]
    con.close()


def test_banco_antigo_ganha_a_coluna_sem_empenho(tmp_path):
    import sqlite3

    caminho = tmp_path / "antigo.db"
    antigo = sqlite3.connect(caminho)
    antigo.executescript(
        banco._ESQUEMA.replace("    sem_empenho INTEGER NOT NULL DEFAULT 0,\n", "")
    )
    antigo.close()
    con = banco.abrir(caminho)
    colunas = {c[1] for c in con.execute("PRAGMA table_info(documentos)")}
    assert "sem_empenho" in colunas
    banco.gravar(con, exemplo.UG, banco.PAGAMENTO, HOJE, [_doc(1, 10.0, "3", "39")])
    con.close()


def test_revisao_dos_fornecedores_fica_fora_do_git(tmp_path):
    import tomllib

    from app import toml_simples
    from scripts import coletar_transparencia as coletor

    # Padrão: no estado do usuário, fora do checkout; a variável muda o local.
    padrao = carregar_config({}).transparencia_fornecedores
    from app import config as cfg

    assert padrao == cfg._PASTA_ESTADO / "robo-pegasus" / "fornecedores.toml"
    assert transparencia.PASTA not in padrao.parents
    outro = tmp_path / "f.toml"
    variavel = {"PEGASUS_TRANSPARENCIA_FORNECEDORES": str(outro)}
    assert carregar_config(variavel).transparencia_fornecedores == outro
    # No repositório só o modelo, sem nenhuma empresa.
    modelo = tomllib.loads(transparencia.EXEMPLO_FORNECEDORES.read_text(encoding="utf-8"))
    assert modelo.get("descartados") == []
    # Sem o arquivo, a coleta o cria com o cabeçalho do modelo.
    caminho, _ = exemplo.criar(tmp_path / "e", HOJE)
    con = banco.ler(caminho)
    destino = tmp_path / "estado" / "fornecedores.toml"
    assert coletor.novas_empresas(con, destino) > 0
    con.close()
    texto = destino.read_text(encoding="utf-8")
    assert texto.startswith(toml_simples.cabecalho(transparencia.EXEMPLO_FORNECEDORES))
    assert "LIMPEZA EXEMPLO LTDA" in texto and "revisado = false" in texto
    assert transparencia.fornecedores_aprovados.__wrapped__(destino) == {}


# ---- Liga/desliga ---------------------------------------------------------------------


def test_desligada_por_padrao_responde_sem_dado(tmp_path):
    caminho, pasta = exemplo.criar(tmp_path, date.today())
    ambiente = {
        "PEGASUS_TRANSPARENCIA_BANCO": str(caminho),
        "PEGASUS_TRANSPARENCIA_PASTA": str(pasta),
    }
    config = carregar_config(ambiente)
    assert not config.transparencia
    r = asyncio.run(tp.responder("Quanto o câmpus Inhumas gastou este ano?", config))
    assert r.texto == tp.SEM_DADO and not r.ok
    ligada = carregar_config(ambiente | {"PEGASUS_TRANSPARENCIA": "1"})
    assert asyncio.run(tp.responder("Quanto o câmpus Inhumas gastou este ano?", ligada)).ok


def test_liga_desliga_no_ambiente():
    assert carregar_config({"PEGASUS_TRANSPARENCIA": "sim"}).transparencia
    assert not carregar_config({"PEGASUS_TRANSPARENCIA": "0"}).transparencia
    with pytest.raises(ValueError):
        carregar_config({"PEGASUS_TRANSPARENCIA": "talvez"})


def test_coleta_nao_roda_desligada(monkeypatch):
    from scripts import coletar_transparencia as coletor

    monkeypatch.setenv("PEGASUS_TRANSPARENCIA_CHAVE", "segredo")
    monkeypatch.delenv("PEGASUS_TRANSPARENCIA", raising=False)
    monkeypatch.setattr("sys.argv", ["coletar_transparencia"])
    with pytest.raises(SystemExit) as saida:
        coletor.main()
    assert "desligada" in str(saida.value)


# ---- Nomes dos câmpus e o bloqueio ----------------------------------------------------


@pytest.mark.parametrize(
    "nome",
    [
        "Senador Canedo",
        "Cidade de Goiás",
        "Águas Lindas",
        "Aparecida de Goiânia",
        "Goiânia Oeste",
        "Valparaíso",
        "Uruaçu",
    ],
)
def test_nome_de_campus_nao_dispara_o_bloqueio(nome):
    assert not bloqueio.tema(f"O câmpus {nome} tem curso de informática?")
    assert not bloqueio.saida(f"O câmpus {nome} fica longe daqui.")


def test_lista_tem_os_14_campus():
    assert len(bloqueio.campus_ifg()) == 14
    assert "senador canedo" in bloqueio.campus_ifg()


def test_senador_canedo_recebe_o_aviso_de_escopo(dados):
    fala = "Quanto o câmpus Senador Canedo gastou?"
    assert regras.classificar(fala) is Intencao.TRANSPARENCIA
    assert _resposta(dados, fala).texto == AVISO


@pytest.mark.parametrize(
    "fala", ["O senador votou?", "Quem é o senador de Goiás?", "O que diz a Bíblia?"]
)
def test_politica_e_religiao_continuam_bloqueadas(fala):
    assert regras.classificar(fala) is Intencao.BLOQUEIO_TEMA


# ---- Problema com a própria bolsa: CAE ------------------------------------------------

CAE = "Para isso, procure a Coordenação de Assistência Estudantil (CAE)."


@pytest.mark.parametrize(
    "fala",
    [
        "Por que eu não recebi minha bolsa?",
        "Por que eu não recebi meu auxílio?",
        "Meu auxílio não caiu este mês.",
        "Minha bolsa está atrasada.",
        "Por que cortaram meu auxílio?",
        "Quando vou receber o meu auxílio?",
        "O pagamento da minha bolsa atrasou.",
        "Eu não recebi o auxílio.",
        # Qualquer ordem e com a transcrição imperfeita (2026-12-17).
        "Porque cortar o meu auxílio",
        "Cortaram minha bolsa",
        "Meu auxílio cortou",
        "Minha bolsa de pesquisa sumiu do sistema",
        "O auxílio parou de cair pra mim",
        "Eu tô com o auxílio parado",
        "Auxilio meu não caiu",
        "A bolsa não caiu, eu preciso dela",
        "Não recebi o auxílio, eu",
    ],
)
def test_problema_com_a_bolsa_vai_para_a_cae(fala):
    from app.conhecimento import encaminhamento

    assert regras.classificar(fala) is Intencao.CONHECIMENTO
    assert encaminhamento.resposta(fala) == CAE


def test_cae_na_voz():
    assert "C-A-E" in voz.para_voz(CAE)


@pytest.mark.parametrize(
    "fala",
    [
        "Quanto o câmpus pagou em bolsas?",
        "Perdi minha bolsa no ônibus.",
        "Quanto o câmpus gastou com auxílio estudantil?",
        "O que é o auxílio permanência?",
    ],
)
def test_nao_e_problema_de_bolsa(fala):
    assert not tp.problema_de_bolsa(bloqueio.normalizar(fala))


# ---- Ano sem investimento pago pela UG ------------------------------------------------


def test_ano_sem_investimento_nunca_diz_nao_encontrei(tmp_path):
    import sqlite3

    caminho, _ = exemplo.criar(tmp_path, HOJE)
    con = sqlite3.connect(caminho)
    with con:
        con.execute("DELETE FROM documentos WHERE grupo = '4'")
    con.close()
    con = banco.ler(caminho)
    d = transparencia.definicoes()
    r = _na_conversa("quanto o campus investiu", con, d, {}, HOJE, 45)
    assert r.texto == (
        "Neste ano, o câmpus Inhumas não pagou investimentos diretamente. Obras e equipamentos "
        "podem ser pagos pela Reitoria."
    )
    passado = _na_conversa("quanto o campus investiu no ano passado", con, d, {}, HOJE, 45)
    assert passado.texto.startswith(
        "Em 2025, o câmpus Inhumas não pagou investimentos diretamente."
    )
    escopo = _na_conversa("quanto o campus goiania investiu", con, d, {}, HOJE, 45)
    assert escopo.texto == AVISO
    con.close()
    for texto in (r.texto, passado.texto, escopo.texto):
        assert "não encontrei" not in texto
        assert not bloqueio.saida(texto)


def test_unidade_que_ainda_nao_responde_fica_fora_do_escopo():
    # Já coletada (responde = false), mas sem resposta até a conferência.
    fala = bloqueio.normalizar("e o câmpus Goiânia Oeste?")
    assert tp.escopo(fala, _definicoes_com({"158641": False})) == tp.FORA


@pytest.mark.parametrize(
    ("fala", "codigo"),
    [
        ("quanto o câmpus Anápolis gastou?", "158522"),
        ("quanto a Reitoria pagou?", "158153"),
        ("e o câmpus Goiânia Oeste?", "158641"),
    ],
)
def test_unidades_conferidas_respondem(fala, codigo):
    # Conferidas contra o portal em 2026-12-17 (responde = true).
    unidade = tp.escopo(bloqueio.normalizar(fala), transparencia.definicoes())
    assert unidade is not None and unidade.codigo == codigo


# ---- Total falado, Reitoria e benefícios dos servidores (2026-12-17) ------------------


def _gravar(tmp_path, ug: str, docs):
    con = banco.abrir(tmp_path / "transparencia.db")
    dia = docs[0].data
    banco.gravar(con, ug, 3, dia, docs)
    for d in docs:
        banco.gravar_restos(con, d.codigo, d.valor, 0.0)
    con.close()


def _doc(n, valor, grupo, elemento, acao=None, ug=exemplo.UG, fav=BANCO):
    d = exemplo._doc(n, HOJE - timedelta(days=4), valor, grupo, elemento, *fav)
    return dataclasses.replace(d, acao=acao, ug=ug, codigo=f"{ug}{d.codigo[6:]}")


@pytest.mark.parametrize(
    "fala",
    [
        "Quanto o câmpus gastou este ano?",
        "Quanto o câmpus gastou com custeio?",
        "Quanto o câmpus investiu este ano?",
        "Quanto o câmpus gastou com terceirizados?",
        "Quanto o câmpus pagou em bolsas e auxílios?",
    ],
)
def test_total_falado_sem_folha_nem_documentos_sem_grupo(dados, tmp_path, fala):
    antes = _resposta(dados, fala).texto
    _gravar(
        tmp_path,
        exemplo.UG,
        [
            _doc(801, 2_000_000.0, "1", "11", "20TP"),  # pessoal
            _doc(802, 3_000_000.0, None, None, "-14 - Múltiplo"),  # folha sem grupo
            _doc(803, 400_000.0, "3", "46", "212B"),  # benefício de servidor no grupo 3
            _doc(804, 300_000.0, "3", "37", "0181"),
            _doc(805, 200_000.0, "4", "52", "20TP"),
            _doc(806, 100_000.0, "3", "18", "2004"),
        ],
    )
    assert _resposta(dados, fala).texto == antes
    # Os documentos continuam no banco.
    con, _ = dados
    assert banco.pago(con, exemplo.UG, 2026).total > 18_000_000


def test_total_falado_soma_custeio_e_investimento(dados):
    con, _ = dados
    d = transparencia.definicoes()
    assert d.grupos_falados == ("3", "4")
    assert {"20TP", "0181"} <= set(d.acoes_fora)
    total = banco.pago(con, exemplo.UG, 2026, d.grupos_falados, None, d.acoes_fora).total
    custeio = banco.pago(con, exemplo.UG, 2026, ["3"]).total
    investimento = banco.pago(con, exemplo.UG, 2026, ["4"]).total
    assert total == pytest.approx(custeio + investimento)
    assert "sem contar salários" in _resposta(dados, "Quanto o câmpus gastou este ano?").texto


def _reitoria(cita: bool = True):
    d = transparencia.definicoes()
    return dataclasses.replace(
        d,
        unidades=tuple(
            dataclasses.replace(u, responde=True, cita_fornecedores=cita or u.padrao)
            for u in d.unidades
        ),
    )


def test_reitoria_com_artigo_feminino_e_sem_folha(dados, tmp_path):
    reitoria = ("158153",)
    _gravar(
        tmp_path,
        "158153",
        [
            _doc(1, 20_000_000.0, "1", "11", "20TP", ug=reitoria[0]),
            _doc(2, 25_000_000.0, None, None, "-14 - Múltiplo", ug=reitoria[0]),
            _doc(3, 1_000_000.0, "3", "39", "20RL", ug=reitoria[0], fav=exemplo.APROVADO[:2]),
            _doc(4, 500_000.0, "4", "51", "15R4", ug=reitoria[0], fav=exemplo.APROVADO[:2]),
        ],
    )
    con, _ = dados
    d = _reitoria()
    r = _na_conversa("quanto a reitoria gastou este ano", con, d, {}, HOJE, 45)
    assert r.texto == (
        "A Reitoria pagou 1 milhão e 500 mil reais, sem contar salários, até dezembro de 2026."
    )
    r = _na_conversa("quanto a reitoria gastou com custeio", con, d, {}, HOJE, 45)
    assert r.texto.startswith("A Reitoria pagou 1 milhão de reais em custeio")
    r = _na_conversa("quais os maiores fornecedores da reitoria", con, d, {}, HOJE, 45)
    assert r.texto.startswith("Até dezembro de 2026, a Reitoria pagou")
    aprovados = {exemplo.APROVADO[0]: exemplo.APROVADO[2]}
    r = _na_conversa("quais os maiores fornecedores da reitoria", con, d, aprovados, HOJE, 45)
    assert r.texto == f"Em 2026, o maior fornecedor da Reitoria foi {exemplo.APROVADO[2]}."
    # "Quanto?" logo depois: o ranking "da Reitoria" é reconhecido.
    v = _na_conversa("quanto", con, d, aprovados, HOJE, 45, r.texto)
    assert v.tipo == "fornecedores_valores" and v.ok
    r = _na_conversa("quanto a reitoria pagou em bolsas e auxilios", con, d, {}, HOJE, 45)
    assert r.texto == (
        "Até dezembro de 2026, não encontrei pagamentos de bolsas e auxílios a estudantes "
        "da Reitoria."
    )


def test_reitoria_sem_investimento_no_ano(dados, tmp_path):
    u = next(u for u in _reitoria().unidades if u.codigo == "158153")
    assert (u.o, u.do) == ("a Reitoria", "da Reitoria")
    inhumas = transparencia.definicoes().padrao
    assert (inhumas.o, inhumas.do) == ("o câmpus Inhumas", "do câmpus Inhumas")
    _gravar(tmp_path, "158153", [_doc(1, 1_000_000.0, "3", "39", "20RL", ug="158153")])
    con, _ = dados
    r = _na_conversa("quanto a reitoria investiu este ano", con, _reitoria(), {}, HOJE, 45)
    # Sem "Obras e equipamentos podem ser pagos pela Reitoria" para a própria Reitoria.
    assert r.texto == "Neste ano, a Reitoria não pagou investimentos diretamente."


GEAP = ("03658432000182", "GEAP AUTOGESTAO EM SAUDE")
FUNPRESP = ("48307555000107", "PLANO EXECUTIVO FEDERAL")


@pytest.mark.parametrize(
    ("cnpj", "razao", "esperado"),
    [
        (*GEAP, True),
        (*FUNPRESP, True),
        ("99999999000199", "FUNPRESP-EXE FUNDACAO DE PREVIDENCIA COMPLEMENTAR", True),
        ("99999999000199", "FUNDACAO DE APOIO A PESQUISA", False),  # fundação de apoio fica
        ("00997151000166", "FUNDACAO DE DESENVOLVIMENTO DE TECNOPOLIS FUNTEC", False),
    ],
)
def test_beneficios_dos_servidores(cnpj, razao, esperado):
    d = transparencia.definicoes()
    assert d.beneficios.contem(cnpj, razao) is esperado
    assert d.nao_fornecedor(cnpj, razao) is esperado


def test_fornecedores_sem_previdencia_nem_plano_de_saude(dados, tmp_path):
    _gravar(
        tmp_path,
        exemplo.UG,
        [
            _doc(701, 50_000_000.0, "3", "39", "20RL", fav=GEAP),
            _doc(702, 40_000_000.0, "3", "39", "20RL", fav=FUNPRESP),
        ],
    )
    aprovados = {GEAP[0]: "Geap", FUNPRESP[0]: "Funpresp", **TODOS}
    r = _montar(dados, RANKING, aprovados)
    assert r.texto == (
        "Em 2026, os maiores fornecedores do câmpus Inhumas foram Vigilância Fictícia, "
        "Limpeza Exemplo e Equipamentos Modelo."
    )
    r = _montar(dados, RANKING, {})
    assert r.texto == (
        "Até dezembro de 2026, o câmpus Inhumas pagou cerca de 10 milhões e 800 mil reais a "
        "fornecedores."
    )


def test_total_falado_inclui_sem_grupo_de_acao_conhecida(dados, tmp_path):
    antes = _resposta(dados, "Quanto o câmpus gastou este ano?").texto
    assert "12 milhões e 600 mil" in antes
    _gravar(
        tmp_path,
        exemplo.UG,
        [
            _doc(811, 1_000_000.0, None, None, "20RL"),  # funcionamento sem grupo: entra
            _doc(812, 5_000_000.0, None, None, "-14 - Múltiplo"),  # fora
            _doc(813, 5_000_000.0, None, None, "Sem informaç"),  # ação desconhecida: fora
            _doc(814, 5_000_000.0, None, None, "20TP"),  # folha: fora
            _doc(815, 5_000_000.0, None, None, "0181"),  # aposentadoria: fora
            _doc(816, 5_000_000.0, None, None, None),  # sem ação: fora
        ],
    )
    assert "13 milhões e 600 mil" in _resposta(dados, "Quanto o câmpus gastou este ano?").texto
    # Custeio e investimento continuam só pelo grupo.
    assert "custeio" in _resposta(dados, "Quanto o câmpus gastou com custeio?").texto
    con, _ = dados
    d = transparencia.definicoes()
    custeio = banco.pago(con, exemplo.UG, 2026, ["3"], None, d.acoes_fora).total
    assert custeio == banco.pago(con, exemplo.UG, 2026, ["3"]).total


def test_unidade_sem_citar_fornecedores_da_so_o_total(dados, tmp_path):
    # Mesmo com a empresa aprovada (para Inhumas), a Reitoria não cita nomes.
    d = transparencia.definicoes()
    assert not any(u.cita_fornecedores for u in d.unidades if not u.padrao)
    assert d.padrao.cita_fornecedores
    _gravar(
        tmp_path,
        "158153",
        [_doc(1, 1_000_000.0, "3", "39", "20RL", ug="158153", fav=exemplo.APROVADO[:2])],
    )
    con, _ = dados
    aprovados = {exemplo.APROVADO[0]: exemplo.APROVADO[2]}
    r = _na_conversa(
        "quais os maiores fornecedores da reitoria", con, _reitoria(False), aprovados, HOJE, 45
    )  # noqa: E501
    assert r.texto == "Até dezembro de 2026, a Reitoria pagou 1 milhão de reais a fornecedores."
    assert exemplo.APROVADO[2] not in r.texto
    # Inhumas continua citando os aprovados.
    r = _montar(dados, RANKING, TODOS)
    assert r.texto.startswith("Em 2026, os maiores fornecedores do câmpus Inhumas foram")
