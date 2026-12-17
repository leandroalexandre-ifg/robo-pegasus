import asyncio

import pytest

from app import conhecimento
from app.config import carregar_config
from app.conhecimento import assunto, encaminhamento
from app.conhecimento.bm25 import Indice, termos
from app.pipeline import llm
from app.pipeline.regras import Intencao, classificar


def _base(tmp_path):
    campus = tmp_path / "campus"
    campus.mkdir()
    (campus / "fatos.toml").write_text(
        'descartados = ["campus-3"]\n'
        '[[fatos]]\nid = "campus-1"\ntema = "biblioteca"\n'
        'texto = "A Biblioteca Atena abre das 7h às 22h."\nrevisado = true\n'
        '[[fatos]]\nid = "campus-2"\ntexto = "O câmpus tem curso técnico em química."\n'
        "revisado = false\n"
        '[[fatos]]\nid = "campus-3"\ntexto = "Fato descartado."\nrevisado = true\n'
        '[[fatos]]\nid = "campus-4"\ntexto = "Texto coletado."\nrevisado = true\n',
        encoding="utf-8",
    )
    (campus / "fatos_manuais.toml").write_text(
        '[[fatos]]\nid = "campus-4"\ntexto = "O câmpus fica na Avenida Universitária."\n'
        "revisado = true\n"
        '[[fatos]]\nid = "campus-5"\ntexto = ""\nrevisado = false\n',
        encoding="utf-8",
    )
    # O câmpus dos coletados vem da fonte; o manual diz o seu.
    (tmp_path / "fontes.toml").write_text('[campus]\ncampus = "inhumas"\nurls = []\n')
    conhecimento.recarregar()
    return tmp_path


def test_fato_revisado_sem_campus_e_erro(tmp_path):
    pasta = tmp_path / "x"
    pasta.mkdir()
    (pasta / "fatos.toml").write_text('[[fatos]]\nid = "x-1"\ntexto = "A."\nrevisado = true\n')
    with pytest.raises(conhecimento.BaseInvalida, match="sem câmpus"):
        conhecimento.ler(tmp_path)
    (pasta / "fatos.toml").write_text(
        '[[fatos]]\nid = "x-1"\ncampus = "marte"\ntexto = "A."\nrevisado = true\n'
    )
    with pytest.raises(conhecimento.BaseInvalida, match="desconhecido"):
        conhecimento.ler(tmp_path)


def test_busca_filtra_pelo_campus(tmp_path):
    pasta = _base(tmp_path)
    fala = "qual é o horário da biblioteca?"
    assert conhecimento.buscar(fala, pasta=pasta, campus=frozenset({"inhumas"}))
    assert conhecimento.buscar(fala, pasta=pasta, campus=frozenset({"jatai", "ifg"})) == []


def test_so_revisados_manual_substitui_e_descartados_saem(tmp_path):
    fatos = {f.id: f.texto for f in conhecimento.ler(_base(tmp_path))}
    assert fatos == {
        "campus-1": "A Biblioteca Atena abre das 7h às 22h.",
        "campus-4": "O câmpus fica na Avenida Universitária.",
    }


def test_busca_bm25(tmp_path):
    pasta = _base(tmp_path)
    achados = conhecimento.buscar("qual é o horário da biblioteca?", pasta=pasta)
    assert [f.id for f in achados] == ["campus-1"]
    assert conhecimento.buscar("qual é a capital da França?", pasta=pasta) == []
    conhecimento.recarregar()


def test_termos_sem_plural_nem_acento():
    assert termos("As bibliotecas do Câmpus") == ["biblio", "campu"]
    assert termos("biblioteca") == ["biblio"]


def test_indice_ordena_pela_pontuacao():
    indice = Indice(["gato preto", "cachorro", "gato gato branco"])
    assert [i for i, _, _ in indice.buscar("gato")] == [2, 0]
    assert [c for _, _, c in indice.buscar("gato preto")] == [1.0, 0.5]


def test_base_real_valida():
    # Os arquivos de dados/conhecimento/ carregam; o fato manual do curso está revisado.
    conhecimento.recarregar()
    ids = {f.id for f in conhecimento.ler()}
    assert "campus-engenharia-de-software" in ids
    assert conhecimento.buscar("qual é o turno de engenharia de software?")


@pytest.mark.parametrize(
    "fala",
    [
        "tem curso técnico no IFG Inhumas?",  # "quais cursos tem…?" é o resumo
        "onde fica a biblioteca?",
        "quando começam as aulas?",
        "o que é o NumbERS?",
        "como faço a minha matrícula?",
        "como arrumo um estágio?",
        "o câmpus tem laboratórios?",
        "a que horas abre a biblioteca?",
        "até que horas a biblioteca funciona?",
        "como eu entro no IF?",
        "o que precisa pra estudar aqui?",
        "quais cursos tem no IF?",
    ],
)
def test_e_do_campus(fala):
    assert assunto.e_do_campus(fala)
    assert classificar(fala) is Intencao.CONHECIMENTO


@pytest.mark.parametrize(
    "fala",
    [
        "onde fica o Japão?",
        "qual é a capital da França?",
        "o que é um laboratório?",
        "por que a biblioteca de Alexandria era famosa?",
        "quanto é sete vezes oito?",
        "me conta uma piada",
        "que horas são?",
        "que horas fecha o mercado?",
        "o que é um if em programação?",
        "if em inglês quer dizer o quê?",
    ],
)
def test_nao_e_do_campus(fala):
    assert not assunto.e_do_campus(fala)


@pytest.mark.parametrize(
    ("fala", "setor"),
    [
        ("como faço a minha matrícula?", "a CORAE"),
        ("preciso do meu histórico escolar", "a CORAE"),
        ("como peço o auxílio estudantil?", "a CAE"),
        ("como arrumo um estágio?", "o CIEE"),
        ("como renovo o empréstimo de um livro?", "a Biblioteca Atena"),
        ("como vejo as minhas notas?", "a coordenação do seu curso"),
        ("onde fica a biblioteca?", None),
        ("quando é a matrícula dos calouros?", None),
    ],
)
def test_encaminhamento(fala, setor):
    assert encaminhamento.setor(fala) == setor
    if setor:
        assert encaminhamento.resposta(fala) == f"Para isso, procure {setor}."


def _gerar(texto):
    config = carregar_config({"PEGASUS_EMOCAO_MODO": "paralelo"})

    async def coletar():
        return [p async for p in llm.gerar(texto, config, intencao=Intencao.CONHECIMENTO)]

    return [p for p in asyncio.run(coletar()) if isinstance(p, str)]


def test_encaminha_sem_o_llm(monkeypatch):
    monkeypatch.setattr(llm, "_preparar", None)  # chamar o LLM quebraria o teste
    assert _gerar("como faço a minha matrícula?") == ["Para isso, procure a CORAE."]


def test_sem_fato_diz_que_nao_sabe(monkeypatch):
    monkeypatch.setattr(llm, "_preparar", None)
    monkeypatch.setattr(llm.conhecimento, "buscar", lambda *a, **k: [])
    assert _gerar("onde fica o ginásio?") == [encaminhamento.frase("sem_fato")]


def test_fatos_vao_como_dados_externos_sem_ferramentas(monkeypatch):
    pedidos = []

    async def preparar(config):
        return object(), "modelo"

    async def fluxo(cliente, modelo, mensagens, config, *args, **kwargs):
        pedidos.append((mensagens, args, kwargs))
        yield "Fica aberta das 7h às 22h."

    texto = "A Biblioteca Atena abre das 7h às 22h."
    fato = conhecimento.Fato("campus-1", texto, "campus", campus=conhecimento.TODOS)
    monkeypatch.setattr(llm, "_preparar", preparar)
    monkeypatch.setattr(llm, "_fluxo", fluxo)
    monkeypatch.setattr(llm.conhecimento, "buscar", lambda *a, **k: [fato])
    assert _gerar("qual é o horário da biblioteca?") == ["Fica aberta das 7h às 22h."]
    mensagens, args, kwargs = pedidos[0]
    fala = mensagens[-1]["content"]
    assert "DADOS EXTERNOS" in fala and fato.texto in fala and llm.SO_DADOS in fala
    assert not args and not kwargs  # sem ferramentas
