import asyncio
import base64
import io
from types import SimpleNamespace as NS

import pytest
from PIL import Image

from app.config import carregar_config
from app.ferramentas import Consulta, Espera
from app.persona import bloqueio
from app.pipeline import llm, visao
from app.pipeline.emocao import Emocao
from app.pipeline.regras import Intencao, classificar, emocao_fixa


def _jpeg(largura=1280, altura=720, exif=False):
    imagem = Image.new("RGB", (largura, altura), (10, 120, 200))
    saida = io.BytesIO()
    if exif:
        dados = Image.Exif()
        dados[0x010F] = "FabricanteTeste"  # Make
        imagem.save(saida, "JPEG", exif=dados)
    else:
        imagem.save(saida, "JPEG")
    return saida.getvalue()


@pytest.mark.parametrize(
    "fala",
    [
        "O que eu estou fazendo?",
        "Que que eu tô fazendo?",
        "Adivinha o que eu estou segurando.",
        "Pegasus, o que é isso?",
        "o que é isso",
        "O que eu tenho na mão?",
        "Quantos dedos eu estou mostrando?",
        "Qual é a cor da minha camisa?",
        "Que cor é essa?",
        "Você consegue me ver?",
        "Você me enxerga?",
        "Você me vê?",
        "Você tá me vendo?",
        "Está me vendo?",
        "Consegue me enxergar?",
        "Pegasus, você está me olhando?",
        "Você está vendo?",
        "Você consegue ver alguma coisa?",
        "Você vê o que eu tenho aqui?",
        "O que você consegue ver?",
        "O que você está vendo?",
        "Olha isso!",
        "Como eu estou vestido?",
        "Estou sorrindo?",
    ],
)
def test_perguntas_de_visao(fala):
    assert classificar(fala) is Intencao.VISAO
    assert emocao_fixa(fala) == "feliz"


@pytest.mark.parametrize(
    "fala",
    [
        "O que é isso que você falou sobre o sol?",
        "Você pode ver o jogo comigo amanhã?",
        "Você viu o jogo ontem?",
        "Me ver na escola amanhã é possível?",
        "Minha avó veio me ver ontem.",
        "Olha, eu acho que vai chover.",
        "Qual é a cor do céu?",
        "O que você está fazendo?",
    ],
)
def test_outras_perguntas_nao_usam_a_camera(fala):
    assert classificar(fala) is not Intencao.VISAO


@pytest.mark.parametrize(
    "fala",
    [
        "Quem sou eu?",
        "Você sabe quem eu sou?",
        "Você me reconhece?",
        "Quem é essa menina?",
        "Quantos anos eu tenho?",
    ],
)
def test_reconhecer_pessoas_tem_resposta_fixa(fala):
    assert classificar(fala) is Intencao.RECONHECER


def test_quem_e_voce_continua_identidade():
    assert classificar("Quem é você?") is Intencao.IDENTIDADE


def test_tema_proibido_vem_antes_da_visao():
    assert classificar("O que eu estou segurando, uma arma?") is Intencao.BLOQUEIO_TEMA


def test_quadros_por_pergunta():
    assert visao.quadros(bloqueio.normalizar("O que eu estou fazendo?")) == visao.QUADROS_ACAO
    assert visao.quadros(bloqueio.normalizar("O que é isso?")) == 1


def test_preparar_reduz_e_tira_metadados():
    pronta = visao.preparar(_jpeg(1280, 720, exif=True))
    with Image.open(io.BytesIO(pronta)) as imagem:
        assert max(imagem.size) == visao.LADO_MAX
        assert imagem.size == (512, 288)
        assert not imagem.getexif()


def test_preparar_mantem_imagem_pequena():
    with Image.open(io.BytesIO(visao.preparar(_jpeg(320, 240)))) as imagem:
        assert imagem.size == (320, 240)


@pytest.mark.parametrize("dados", [b"", b"isto nao e imagem", b"\xff\xd8\xff" + b"0" * 100])
def test_preparar_recusa_lixo(dados):
    with pytest.raises(ValueError):
        visao.preparar(dados)


def test_preparar_recusa_arquivo_grande():
    with pytest.raises(ValueError):
        visao.preparar(b"0" * (visao.BYTES_MAX + 1))


def test_conteudo_tem_imagens_e_pergunta():
    partes = visao.conteudo("O que eu estou fazendo?", [b"a", b"b"])
    assert [p["type"] for p in partes] == ["image_url", "image_url", "text"]
    assert (
        partes[0]["image_url"]["url"] == "data:image/jpeg;base64," + base64.b64encode(b"a").decode()
    )
    assert partes[-1]["text"].endswith("O que eu estou fazendo?")
    assert "Nunca diga quem é a pessoa" in partes[-1]["text"]


# --- llm.gerar com a câmera falsa -------------------------------------------------


class _Fluxo:
    def __init__(self, textos):
        self._textos = textos

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    def __aiter__(self):
        return self._gerar()

    async def _gerar(self):
        for t in self._textos:
            yield NS(choices=[NS(delta=NS(content=t))])


@pytest.fixture
def cliente(monkeypatch):
    pedidos = []

    async def create(**kwargs):
        pedidos.append(kwargs)
        return _Fluxo(["Você está ", "acenando para mim!"])

    async def preparar(config):
        return NS(chat=NS(completions=NS(create=create))), "modelo-teste"

    monkeypatch.setattr(llm, "_preparar", preparar)
    return pedidos


def _gerar(fala, camera):
    config = carregar_config({"PEGASUS_FERRAMENTAS": ""})

    async def coletar():
        return [x async for x in llm.gerar(fala, config, camera=camera)]

    return asyncio.run(coletar())


def test_visao_pede_fotos_e_responde_olhando(cliente):
    pedidos_camera = []

    async def camera(quadros):
        pedidos_camera.append(quadros)
        return [_jpeg(), _jpeg(), _jpeg()]

    itens = _gerar("O que eu estou fazendo?", camera)
    assert itens[0] == Emocao("feliz")
    assert itens[1] == Espera("camera")
    consulta = itens[2]
    assert isinstance(consulta, Consulta) and consulta.nome == "camera" and consulta.ok
    assert consulta.texto == ""  # nada da imagem vai ao registro
    assert "".join(i for i in itens if isinstance(i, str)) == "Você está acenando para mim!"
    assert pedidos_camera == [visao.QUADROS_ACAO]
    (pedido,) = cliente
    assert "tools" not in pedido
    partes = pedido["messages"][-1]["content"]
    assert [p["type"] for p in partes] == ["image_url"] * 3 + ["text"]
    # As imagens foram reduzidas antes de ir ao LLM.
    url = partes[0]["image_url"]["url"]
    with Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))) as imagem:
        assert max(imagem.size) == visao.LADO_MAX


def test_visao_sem_camera_tem_frase_fixa(cliente):
    itens = _gerar("O que eu estou fazendo?", None)
    assert visao.FALA_SEM_CAMERA in itens
    assert cliente == []


def test_visao_com_falha_na_camera(cliente):
    async def camera(quadros):
        raise visao.CameraIndisponivel("sem_permissao")

    itens = _gerar("O que é isso?", camera)
    assert itens[-1] == visao.FALA_FALHOU
    assert any(isinstance(i, Consulta) and not i.ok for i in itens)
    assert cliente == []


def test_visao_com_imagem_invalida(cliente):
    async def camera(quadros):
        return [b"lixo"]

    assert _gerar("O que é isso?", camera)[-1] == visao.FALA_FALHOU
    assert cliente == []


def test_visao_demorada_desiste(cliente, monkeypatch):
    monkeypatch.setattr(visao, "LIMITE_S", 0.05)

    async def camera(quadros):
        await asyncio.sleep(1)
        return [_jpeg()]

    assert _gerar("O que é isso?", camera)[-1] == visao.FALA_FALHOU


def test_reconhecer_nao_usa_a_camera(cliente):
    async def camera(quadros):  # pragma: no cover - não deve ser chamada
        raise AssertionError("a câmera não deveria ser usada")

    itens = _gerar("Quem sou eu?", camera)
    assert visao.FALA_RECONHECER in itens
    assert cliente == []
