import pytest

from app.persona import identidade
from app.pipeline.regras import Intencao, classificar
from app.pipeline.voz import para_voz


@pytest.mark.parametrize(
    ("fala", "tipo"),
    [
        ("quem te criou?", "criadores"),
        ("quem te fez?", "criadores"),
        ("quem são os seus criadores?", "criadores"),
        ("quem foi que construiu você?", "criadores"),
        ("quem inventou você?", "criadores"),
        ("você foi criado por quem?", "criadores"),
        ("vc foi programado por quem", "criadores"),
        ("te fizeram quem?", "criadores"),
        ("você é gente?", "quem_sou"),
        ("vc é humano", "quem_sou"),
        ("você é uma pessoa real?", "quem_sou"),
        ("você é real?", "quem_sou"),
        ("você tá vivo?", "quem_sou"),
        ("você é robô ou gente?", "quem_sou"),
        ("é uma pessoa ou um robô?", "quem_sou"),
        ("quem é você?", "quem_sou"),
        ("o que é você?", "quem_sou"),
        ("você é o quê?", "quem_sou"),
        ("se apresenta para mim", "quem_sou"),
        ("qual é o seu nome?", "quem_sou"),
        ("como você se chama?", "quem_sou"),
        ("de onde você é?", "quem_sou"),
        ("por que você se chama Pegasus?", "nome"),
        ("de onde vem o seu nome?", "nome"),
        ("o que significa Pegasus?", "nome"),
        ("por que te deram esse nome?", "nome"),
        ("o que você sabe fazer?", "menu"),
        ("me ajuda", "menu"),
        ("me ajuda, por favor", "menu"),
        ("pode me ajudar?", "menu"),
        ("para que você serve?", "menu"),
        ("você está me gravando?", "privacidade"),
        ("o que você faz com a minha voz?", "privacidade"),
        ("a minha voz fica gravada?", "privacidade"),
        ("você fica escutando tudo?", "privacidade"),
        ("você me espiona?", "privacidade"),
    ],
)
def test_tipo(fala, tipo):
    assert identidade.tipo(fala) == tipo


@pytest.mark.parametrize(
    "fala",
    [
        "o que é um robô?",
        "me ajuda com a lição de matemática",
        "o que é a gravidade?",
        "por que o nome da cidade é Inhumas?",
        "quem criou o avião?",
        "quanto é sete vezes oito?",
        "qual é o nome do maior rio do Brasil?",
        "você é uma pessoa muito legal",
        "o livro foi escrito por quem?",
        "a minha mãe é uma pessoa de verdade",
    ],
)
def test_nao_e_identidade(fala):
    assert identidade.tipo(fala) is None


def test_respostas_fixas():
    assert identidade.resposta("quem te criou?") == (
        "Eu fui criado pelo professor Leandro Alexandre Freitas, do núcleo NumbERS "
        "do Instituto Federal de Goiás."
    )
    assert "NumbERS" in identidade.resposta("quem é você?")
    assert classificar("o que você sabe fazer?") is Intencao.MENU
    assert classificar("você está me gravando?") is Intencao.PRIVACIDADE
    assert classificar("quem te criou?") is Intencao.IDENTIDADE


def test_pronuncias():
    assert "Nâmbers" in para_voz("o núcleo NumbERS")
    assert "C-A-E" in para_voz("procure a CAE")


def test_textos_tem_no_maximo_duas_frases():
    for texto in identidade.textos().values():
        assert texto.count(".") + texto.count("?") + texto.count("!") <= 2, texto


def test_arquivo_invalido(tmp_path):
    arquivo = tmp_path / "i.toml"
    arquivo.write_text('criadores = "x"\n')
    with pytest.raises(identidade.IdentidadeInvalida):
        identidade.ler(arquivo)
