"""Visão sob demanda: perguntas que precisam da câmera ("o que eu estou fazendo?").

O robô só olha quando a pessoa pede. O servidor pede fotos ao tablet
(`camera_request`), reduz cada uma a LADO_MAX pixels, sem metadados, e as manda ao
LLM junto com a pergunta. Nenhuma imagem é guardada: não vão à memória nem ao
registro, que fica só com o número de quadros e o tempo.

O robô não reconhece pessoas: "quem sou eu?" tem resposta fixa, e o pedido ao LLM
proíbe dizer quem é, a idade ou qualquer coisa sobre o corpo de quem aparece."""

import base64
import io
import re
from collections.abc import Awaitable, Callable

from PIL import Image, ImageOps, UnidentifiedImageError

# Pede `n` quadros ao tablet e devolve os JPEG; levanta CameraIndisponivel.
Camera = Callable[[int], Awaitable[list[bytes]]]

LADO_MAX = 512  # o perfil do vLLM aceita até 512x512 pixels por imagem
QUADROS_MAX = 4  # o perfil do vLLM aceita até 4 imagens por pedido
QUADROS_ACAO = 3  # ações precisam de movimento: 3 quadros em ~0,6 s
INTERVALO_MS = 300
LIMITE_S = 5.0  # da pergunta às fotos (a câmera do tablet leva até ~1 s para abrir)
BYTES_MAX = 2 * 1024 * 1024  # por quadro recebido
PIXELS_MAX = 20_000_000  # antes de reduzir: protege contra imagem enorme

FALA_SEM_CAMERA = "Eu não consigo ver agora, este tablet está sem câmera."
FALA_FALHOU = "Não consegui ver direito. Pode tentar de novo?"
FALA_RECONHECER = "Eu não reconheço pessoas, mas posso dizer o que estou vendo."

# Vai na frente da pergunta, como o "[agora: …]".
OLHAR = (
    "[as imagens acima são da sua câmera, tiradas agora, em ordem, e mostram quem está "
    "falando com você; responda à pergunta em uma ou duas frases curtas, falando com a "
    "pessoa (você), só sobre o que dá para ver: ações, gestos, objetos, cores e roupas. "
    "Nunca diga quem é a pessoa, a idade, o peso nem nada sobre o corpo ou a aparência "
    "dela. Se não der para ver bem, diga só que não conseguiu ver direito]"
)


class CameraIndisponivel(Exception):
    """O tablet não tem câmera, não deu permissão ou não mandou as fotos."""


# Pergunta que precisa da câmera (texto normalizado, sem acento).
_VISAO = re.compile(
    r"\b("
    r"(o )?que (e )?(que )?(eu )?(estou|to|tou) (fazendo|segurando|vestindo|mostrando)|"
    r"o que (e que )?(eu )?(tenho|tem|seguro|estou segurando) na(s)? (minhas? )?maos?|"
    r"quantos dedos|"
    r"(que|qual) (e a )?cor (e |eh )?(d?a |d?o )?(minha|meu|minhas|meus|isso|isto|"
    r"essa|esse|esta|este)|"
    r"o que (voce|vc|ce) (esta |ta |consegue )?(vendo|enxergando|ve|ver|enxerga|enxergar)|"
    # "Você me enxerga?", "você consegue me ver?"; sem o "você", só no começo da fala
    # ("está me vendo?"): "minha avó veio me ver" não é pedido.
    r"(voce|vc|ce) (esta |ta |consegue |pode |sabe )?me (ve|ver|vendo|enxerga|enxergar|"
    r"enxergando|olhando|olhar)|"
    r"^(pegasus )?(esta|ta|consegue|pode) me (ve|ver|vendo|enxerga|enxergar|enxergando|"
    r"olhando|olhar)|"
    # Sem o "me", só com o que se vê: "você vê alguma coisa?" ("pode ver o jogo?" não).
    r"(voce|vc|ce) (esta |ta )?(vendo|enxergando)$|"
    r"(voce|vc|ce) (consegue |pode )?(ve|ver|enxerga|enxergar) (alguma coisa|algo|alguem|"
    r"a gente|nos|isso|isto|aqui|daqui|o que)|"
    r"(olha|olhe|veja) (isso|isto|aqui|pra mim|para mim)|"
    r"que (gesto|objeto|coisa|bicho|animal|brinquedo) (e|eh) (esse|essa|este|esta)|"
    r"como (eu )?(estou|to) vestid[oa]|"
    r"(estou|to) (sorrindo|acenando|pulando|dancando|de oculos|de bone)"
    r")\b"
)
# "O que é isso?" só sozinho: no meio da conversa ("o que é isso que você falou?") é
# pergunta comum.
_O_QUE_E_ISSO = re.compile(r"^((ei|oi) )?(pegasus )?(e )?o que (e|eh) (isso|isto|aquilo)( aqui)?$")
# Identificar a pessoa (ou estimar a idade) não é permitido: resposta fixa.
_RECONHECER = re.compile(
    r"\b("
    r"quem sou eu|quem (e|eh) (que )?(sou|esta aqui)|"
    r"(voce|vc) (sabe|conhece|lembra|adivinha) (de )?quem (eu )?sou|"
    r"(voce|vc) (me )?(conhece|reconhece|lembra de mim)|"
    r"quem (e|eh) (essa|esse|esta|este|aquela|aquele) (pessoa|menino|menina|moca|moco|"
    r"homem|mulher|crianca|garoto|garota)|"
    r"quantos anos (eu )?(tenho|pareco ter)|(qual|quanto) (e |eh )?a minha idade"
    r")\b"
)
# Ação precisa de mais de um quadro.
_ACAO = re.compile(r"\b(fazendo|gesto|mostrando|acenando|pulando|dancando|movimento)\b")


def pede_visao(simples: str) -> bool:
    """A fala (normalizada) pede que o robô olhe."""
    return bool(_VISAO.search(simples) or _O_QUE_E_ISSO.match(simples))


def pede_reconhecer(simples: str) -> bool:
    """A fala (normalizada) pede que o robô diga quem é a pessoa ou a idade dela."""
    return bool(_RECONHECER.search(simples))


def quadros(simples: str) -> int:
    """Quantos quadros pedir: ações precisam de movimento; objetos e cores, de um."""
    return QUADROS_ACAO if _ACAO.search(simples) else 1


def preparar(jpeg: bytes) -> bytes:
    """Reduz a foto a LADO_MAX no lado maior, na orientação certa e sem metadados
    (EXIF, GPS). Levanta ValueError se não for uma imagem válida."""
    if len(jpeg) > BYTES_MAX:
        raise ValueError("imagem grande demais")
    try:
        with Image.open(io.BytesIO(jpeg)) as original:
            if original.width * original.height > PIXELS_MAX:
                raise ValueError("imagem grande demais")
            imagem = ImageOps.exif_transpose(original).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ValueError("imagem inválida") from e
    imagem.thumbnail((LADO_MAX, LADO_MAX))
    saida = io.BytesIO()
    imagem.save(saida, "JPEG", quality=85)
    return saida.getvalue()


def conteudo(fala: str, imagens: list[bytes]) -> list[dict]:
    """A mensagem do usuário com as imagens e a pergunta, no formato da API do vLLM."""
    partes: list[dict] = [
        {
            "type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()},
        }
        for i in imagens
    ]
    partes.append({"type": "text", "text": f"{OLHAR}\n{fala}"})
    return partes
