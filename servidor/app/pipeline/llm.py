"""Texto → resposta com o LLM servido pelo vLLM (API compatível com OpenAI)."""

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing
from dataclasses import dataclass

import httpx
from openai import AsyncOpenAI

from app import campi, conhecimento, persona
from app import ferramentas as ferramentas_rede
from app.config import Config
from app.conhecimento import encaminhamento
from app.ferramentas import (
    FALA_DIVERGENTE,
    Consulta,
    Divergencia,
    Espera,
    atualidade,
    divergencia,
)
from app.ferramentas.agora import agora, hoje
from app.ferramentas.atualidade import _normalizar
from app.ferramentas.limpeza import envolver
from app.persona import bloqueio, feriados, identidade, piadas
from app.pipeline import execucao, regras, resumo, transparencia, visao
from app.pipeline.emocao import FERRAMENTA, Emocao, cortar_marcacoes, emocao_da_chamada
from app.pipeline.regras import Intencao

log = logging.getLogger("pegasus.llm")

_cliente: AsyncOpenAI | None = None
_modelo: str | None = None

# Sem modo de raciocínio (<think>), por latência.
_SEM_RACIOCINIO = {"chat_template_kwargs": {"enable_thinking": False}}
_TEM_TEXTO = re.compile(r"\w")
LIMITE_CONEXAO_S = 2.0
_INDISPONIVEL = '{"erro": "ferramenta indisponível"}'


async def _preparar(config: Config) -> tuple[AsyncOpenAI, str]:
    global _cliente, _modelo
    if _cliente is None:
        _cliente = AsyncOpenAI(
            base_url=config.llm_url,
            api_key=config.llm_chave,
            # read vale para cada pedaço do fluxo, inclusive o primeiro token.
            timeout=httpx.Timeout(config.llm_limite_s, connect=LIMITE_CONEXAO_S),
            # Sem novas tentativas: com o vLLM fora, o turno falha na hora e o
            # monitor de saúde avisa os tablets.
            max_retries=0,
        )
    if _modelo is None:
        _modelo = config.llm_modelo or (await _cliente.models.list()).data[0].id
    return _cliente, _modelo


Historico = Sequence[tuple[str, str]]  # (fala do usuário, resposta do robô), do mais antigo

PROMPT_AGORA = (
    "A mensagem do usuário começa com a data e a hora atuais entre colchetes, como "
    "[agora: …]. Use-as só quando a pergunta precisar delas e não fale da data nem da hora "
    "sem que perguntem."
)


def _sistema(config: Config) -> str:
    sistema = persona.prompt_sistema(config)
    if "data_hora" in config.ferramentas:
        sistema += f"\n{PROMPT_AGORA}"
    return sistema


def _fala_atual(texto_usuario: str, config: Config) -> str:
    """A fala do usuário, com a data e a hora na frente se data_hora estiver ligada.
    Só a fala atual: o histórico vai sem elas, e o começo do prompt não muda."""
    if "data_hora" not in config.ferramentas:
        return texto_usuario
    return f"[agora: {agora(config.fuso)}]\n{texto_usuario}"


def _mensagens(texto_usuario: str, sistema: str, historico: Historico = ()) -> list[dict]:
    mensagens = [{"role": "system", "content": sistema}]
    for usuario, robo in historico:
        mensagens += [{"role": "user", "content": usuario}, {"role": "assistant", "content": robo}]
    return mensagens + [{"role": "user", "content": texto_usuario}]


async def _fluxo(
    cliente: AsyncOpenAI,
    modelo: str,
    mensagens: list[dict],
    config: Config,
    chamadas: dict[int, dict] | None = None,
    oferecidas: Sequence[dict] = (),
    obrigatoria: str | None = None,
    finalidade: str = "resposta",
) -> AsyncIterator[str | Espera]:
    """Uma requisição em fluxo: devolve o texto e acumula em `chamadas` as chamadas
    das ferramentas `oferecidas`. Ao começar uma chamada de ferramenta de rede, devolve
    Espera (antes dos argumentos). Com `obrigatoria`, o modelo tem
    de chamar essa ferramenta (tool_choice nomeado) e não diz nada antes."""
    ferramentas = {}
    if oferecidas:
        escolha = "auto"
        if obrigatoria:
            escolha = {"type": "function", "function": {"name": obrigatoria}}
        ferramentas = {"tools": list(oferecidas), "tool_choice": escolha}
    extra = _SEM_RACIOCINIO
    if config.instrumentacao:
        # O vLLM manda o uso de tokens num último pedaço, sem choices.
        ferramentas["stream_options"] = {"include_usage": True}
    medida = _medir(finalidade, len(oferecidas))
    try:
        fluxo = await cliente.chat.completions.create(
            model=modelo,
            messages=mensagens,
            **ferramentas,
            max_tokens=config.llm_max_tokens,
            temperature=config.llm_temperatura,
            stream=True,
            extra_body=extra,
        )
        # aclosing: se o consumidor parar antes do fim, o fluxo (e a conexão) fecham já.
        async with aclosing(_ler_fluxo(fluxo, chamadas, oferecidas, medida)) as itens:
            async for item in itens:
                yield item
    except (GeneratorExit, asyncio.CancelledError):
        if medida is not None:
            medida.fim("cancelada")
        raise
    except Exception:
        if medida is not None:
            medida.fim("erro")
            _falhou(f"llm:{finalidade}")
        raise
    else:
        if medida is not None:
            medida.fim("ok")


def _medir(finalidade: str, ferramentas: int = 0, fluxo: bool = True) -> execucao.Chamada | None:
    """Registra a chamada na Execucao do turno, se houver (instrumentação)."""
    if (atual := execucao.atual()) is None:
        return None
    return atual.chamada(finalidade, ferramentas, fluxo)


def _falhou(componente: str) -> None:
    if (atual := execucao.atual()) is not None:
        atual.falhou(componente)


def _componente(nome: str, resultado: str, **dados) -> None:
    if (atual := execucao.atual()) is not None:
        atual.componente(nome, resultado, **dados)


def _descartar_texto() -> None:
    """A segunda rodada começou a gerar, mas a fala é outra (consenso, divergência ou
    desempate): o texto gerado não conta como texto do LLM entregue."""
    if (atual := execucao.atual()) is not None:
        for c in reversed(atual.chamadas):
            if c.finalidade == "segunda_rodada":
                c.descartar()
                break


async def _medido(medida: execucao.Chamada | None, pedido):
    """Espera um pedido sem fluxo, registrando o tempo, o uso e o resultado."""
    try:
        resposta = await pedido
    except (GeneratorExit, asyncio.CancelledError):
        if medida is not None:
            medida.fim("cancelada")
        raise
    except Exception:
        if medida is not None:
            medida.fim("erro")
        raise
    if medida is not None:
        medida.uso(getattr(resposta, "usage", None))
        if escolhas := getattr(resposta, "choices", None):
            medida.finish_reason = getattr(escolhas[0], "finish_reason", None)
        medida.fim("ok")
    return resposta


async def _ler_fluxo(
    fluxo,
    chamadas: dict[int, dict] | None,
    oferecidas: Sequence[dict],
    medida: execucao.Chamada | None,
) -> AsyncIterator[str | Espera]:
    de_rede = {f["function"]["name"] for f in oferecidas} & set(ferramentas_rede.DE_REDE)
    avisadas: set[int] = set()
    # O async with fecha a conexão se o consumidor parar antes do fim.
    async with fluxo:
        async for pedaco in fluxo:
            if medida is not None:
                medida.uso(getattr(pedaco, "usage", None))
            if not pedaco.choices:
                continue
            escolha = pedaco.choices[0]
            delta = escolha.delta
            if medida is not None:
                if getattr(escolha, "finish_reason", None):
                    medida.finish_reason = escolha.finish_reason
                if delta.content or getattr(delta, "tool_calls", None):
                    medida.primeiro()
                if delta.content:
                    medida.texto(delta.content, bool(_TEM_TEXTO.search(delta.content)))
            if delta.content:
                yield delta.content
            for tc in getattr(delta, "tool_calls", None) or []:
                if chamadas is None:
                    continue
                chamada = chamadas.setdefault(tc.index, {"id": None, "nome": "", "args": ""})
                chamada["id"] = tc.id or chamada["id"]
                if tc.function:
                    chamada["nome"] += tc.function.name or ""
                    chamada["args"] += tc.function.arguments or ""
                if tc.index not in avisadas and chamada["nome"] in de_rede:
                    avisadas.add(tc.index)
                    yield Espera(chamada["nome"])


async def _texto_limpo[T](fluxo: AsyncIterator[str | T]) -> AsyncIterator[str | T]:
    # Se o modelo imitar uma chamada de ferramenta no texto, a fala termina ali e
    # o aclosing interrompe a geração.
    async with aclosing(fluxo) as pedacos:
        async for pedaco in cortar_marcacoes(pedacos):
            yield pedaco


def _resultado_das_chamadas(
    chamadas: dict[int, dict], resultados: dict[int, str], dito: str = ""
) -> list[dict]:
    """Mensagens que devolvem ao modelo as chamadas que ele fez e os resultados
    ("ok" para definir_emocao; erro para uma ferramenta que não está ligada)."""
    ids = {i: c["id"] or f"chamada-{i}" for i, c in chamadas.items()}
    assistente = {
        "role": "assistant",
        "content": dito or None,
        "tool_calls": [
            {
                "id": ids[i],
                "type": "function",
                "function": {"name": c["nome"], "arguments": c["args"]},
            }
            for i, c in chamadas.items()
        ],
    }

    def resultado(i: int) -> str:
        if i in resultados:
            return resultados[i]
        return "ok" if chamadas[i]["nome"] == FERRAMENTA["function"]["name"] else _INDISPONIVEL

    return [assistente] + [
        {"role": "tool", "tool_call_id": ids[i], "content": resultado(i)} for i in ids
    ]


def _emocoes(chamadas: dict[int, dict], executaveis: Sequence[str]) -> list[Emocao]:
    emocoes = []
    for c in chamadas.values():
        if c["nome"] in executaveis:
            continue
        if emocao := emocao_da_chamada(c["nome"], c["args"]):
            emocoes.append(emocao)
        else:
            # Os argumentos são texto livre do modelo: não vão para o log.
            log.warning("chamada de ferramenta ignorada: %s", c["nome"][:40])
    return emocoes


SISTEMA_EXTRACAO = (
    "Você lê resultados numerados e diz, para cada um, a resposta curta que ele dá à "
    "pergunta: só o nome, o valor ou o fato, em até 6 palavras, sem data se a pergunta não "
    "pedir. Se o resultado não responde à pergunta, deixe a resposta vazia. Em assunto, "
    "dê o título do verbete da Wikipédia em português que responderia à pergunta."
)
_ESQUEMA_EXTRACAO = {
    "type": "object",
    "properties": {
        "respostas": {
            "type": "array",
            "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "fonte": {"type": "integer"},
                    "resposta": {"type": "string", "maxLength": 60},
                },
                "required": ["fonte", "resposta"],
            },
        },
        "assunto": {"type": "string", "maxLength": 60},
    },
    "required": ["respostas", "assunto"],
}
LIMITE_EXTRACAO_S = 1.5


@dataclass(frozen=True)
class _Desempate:
    """A busca divergia e a Wikipédia concorda com uma das respostas: a fala usa só a
    Wikipédia, no lugar dos resultados da busca."""

    wikipedia: Consulta
    busca_texto: str


@dataclass(frozen=True)
class _Consenso:
    """2 ou mais fontes da busca concordam: a fala é a resposta extraída, montada pelo
    servidor (divergencia.fala), sem o LLM reescrever."""

    fala: str


async def extrair_respostas(
    pergunta: str, resultados: str, config: Config
) -> tuple[list[tuple[int, str]], str]:
    """Pede ao LLM a resposta curta de cada resultado numerado e o verbete provável da
    Wikipédia. A saída é JSON restrito ao esquema; um texto de página pode, no máximo,
    trocar uma resposta, e quem compara as respostas é o servidor (divergencia.py)."""
    cliente, modelo = await _preparar(config)
    medida = _medir("extracao", fluxo=False)
    resposta = await _medido(
        medida,
        cliente.chat.completions.create(
            model=modelo,
            messages=[
                {"role": "system", "content": SISTEMA_EXTRACAO},
                {"role": "user", "content": f"Pergunta: {pergunta}\nResultados:\n{resultados}"},
            ],
            max_tokens=150,
            temperature=0,
            extra_body=_SEM_RACIOCINIO | {"structured_outputs": {"json": _ESQUEMA_EXTRACAO}},
        ),
    )
    dados = ferramentas_rede._argumentos(resposta.choices[0].message.content or "")
    respostas = []
    for item in dados.get("respostas") or []:
        if isinstance(item, dict) and isinstance(item.get("fonte"), int):
            respostas.append((item["fonte"], str(item.get("resposta") or "")))
    assunto = dados.get("assunto")
    return respostas, assunto if isinstance(assunto, str) else ""


async def conferir(
    pergunta: str, termos: str, busca: Consulta, config: Config
) -> Divergencia | _Desempate | _Consenso | None:
    """Confere se as fontes da busca dão respostas diferentes para o mesmo fato.

    _Consenso: 2 ou mais fontes concordam e nenhuma diverge. None: só uma responde
    (ou nenhuma); a fala fica com o LLM. Se 2 ou mais fontes divergem, a Wikipédia
    desempata: se a resposta dela coincide com um dos grupos, _Desempate; senão (ou
    sem Wikipédia), Divergencia."""
    respostas, assunto = await asyncio.wait_for(
        extrair_respostas(pergunta, busca.texto, config), LIMITE_EXTRACAO_S
    )
    dominios = (busca.dados or {}).get("dominios") or [] if isinstance(busca.dados, dict) else []
    pares = [
        (dominios[f - 1] if 0 < f <= len(dominios) else f"fonte {f}", resposta)
        for f, resposta in respostas
    ]
    grupos = divergencia.agrupar(pares)
    if not divergencia.divergem(grupos):
        if grupo := divergencia.consenso(grupos):
            log.info(
                "busca: %d fontes concordam; a fala sai da resposta extraída", len(grupo.fontes)
            )
            return _Consenso(divergencia.fala(pergunta, grupo.completa))
        return None
    log.info("busca: %d respostas diferentes em %d fontes", len(grupos), len(pares))
    if "wikipedia" not in config.ferramentas:
        return Divergencia()
    try:
        argumentos = json.dumps({"assunto": assunto or termos}, ensure_ascii=False)
        wiki = await ferramentas_rede._consultar("wikipedia", argumentos, config)
        if not (wiki.ok and wiki.fonte):
            return Divergencia()
        da_wikipedia, _ = await asyncio.wait_for(
            extrair_respostas(pergunta, f"1. pt.wikipedia.org — {wiki.texto}", config),
            LIMITE_EXTRACAO_S,
        )
    except Exception as e:  # sem o desempate, vale a divergência
        log.warning("desempate pela Wikipédia falhou: %s", type(e).__name__)
        return Divergencia()
    resposta = da_wikipedia[0][1] if da_wikipedia else ""
    if divergencia.desempate(grupos, resposta) is None:
        return Divergencia()
    log.info("a Wikipédia desempatou a busca")
    return _Desempate(wiki, busca.texto)


async def _veredito(conferencia: asyncio.Task | None, config: Config):
    """O resultado da conferência; sem ele (falha ou demora), a resposta segue normal."""
    if conferencia is None:
        return None
    limite = 2 * LIMITE_EXTRACAO_S + config.wikipedia_limite_s + 0.5
    try:
        return await asyncio.wait_for(asyncio.shield(conferencia), limite)
    except Exception as e:
        log.warning("conferência dos resultados da busca falhou: %s", type(e).__name__)
        return None


def _so_a_wikipedia(mensagens: list[dict], desempate: _Desempate) -> list[dict]:
    """As mensagens com o resultado da busca trocado pelo da Wikipédia."""
    return [
        m | {"content": desempate.wikipedia.texto}
        if m.get("role") == "tool" and m.get("content") == desempate.busca_texto
        else m
        for m in mensagens
    ]


async def _depois_das_consultas(
    cliente: AsyncOpenAI,
    modelo: str,
    mensagens: list[dict],
    config: Config,
    consultas: list[Consulta],
    conferencia: asyncio.Task | None = None,
) -> AsyncIterator[str | Divergencia | Consulta]:
    """Segunda requisição, sem ferramentas, com os resultados. O robô não cita a fonte:
    a resposta vai direto ao fato (e limpar_para_voz tira citações que escaparem).

    `conferencia` (conferir, em paralelo) é esperada quando chega o primeiro pedaço:
    se 2 ou mais fontes concordam, a fala é a resposta extraída (sem o LLM); se 2 ou
    mais divergem e a Wikipédia não desempata, a geração para e o robô
    diz FALA_DIVERGENTE, sem afirmar nenhuma; se ela desempata, a fala recomeça só com
    os dados da Wikipédia."""
    comecou = False
    fluxo = _fluxo(cliente, modelo, mensagens, config, finalidade="segunda_rodada")
    async with aclosing(_texto_limpo(fluxo)) as pedacos:
        async for pedaco in pedacos:
            if not comecou and _TEM_TEXTO.search(pedaco):
                comecou = True
                veredito = await _veredito(conferencia, config)
                if veredito is not None:
                    _descartar_texto()  # a fala não é o texto desta rodada
                if isinstance(veredito, Divergencia):
                    log.info("resultados da busca divergem; o robô não afirma nenhum")
                    yield veredito
                    yield FALA_DIVERGENTE
                    return
                if isinstance(veredito, _Consenso):
                    yield veredito.fala
                    return
                if isinstance(veredito, _Desempate):
                    yield veredito.wikipedia  # vai para o registro do turno
                    async for p in _depois_das_consultas(
                        cliente,
                        modelo,
                        _so_a_wikipedia(mensagens, veredito),
                        config,
                        [veredito.wikipedia],
                    ):
                        yield p
                    return
            if comecou:
                yield pedaco


def _conferir(
    pergunta: str, chamadas: dict[int, dict], consultas: list[Consulta], config: Config
) -> asyncio.Task | None:
    """Começa a conferir, em paralelo com a resposta, se os resultados da busca_web
    divergem. Só a busca: Wikipédia e clima vêm de uma fonte só."""
    for chamada, consulta in zip(chamadas.values(), consultas, strict=False):
        if consulta.nome == "busca_web" and consulta.ok and consulta.fonte:
            argumentos = ferramentas_rede._argumentos(chamada["args"])
            termos = argumentos.get("consulta")
            termos = termos if isinstance(termos, str) else ""
            return asyncio.create_task(conferir(pergunta, termos[:100], consulta, config))
    return None


def _prompt_da_fala(config: Config) -> tuple[str, list[dict]]:
    """Prompt de sistema e ferramentas da requisição da fala: o começo fixo do prompt,
    igual em todo turno (o aquecimento do cache usa o mesmo)."""
    oferecidas = ferramentas_rede.definicoes(config)
    sistema = _sistema(config)
    if config.emocao_modo == "antes":
        oferecidas = [FERRAMENTA, *oferecidas]
        sistema += f"\n{persona.PROMPT_EMOCAO}"
    if orientacao := ferramentas_rede.prompt(config):
        sistema += f"\n{orientacao}"
    return sistema, oferecidas


def prefixos_fixos(config: Config) -> list[tuple[str, list[dict]]]:
    """(sistema, ferramentas) de cada tipo de requisição: a da fala, a segunda rodada
    depois de uma consulta (sem ferramentas) e a da emoção em paralelo."""
    sistema, oferecidas = _prompt_da_fala(config)
    prefixos = [(sistema, oferecidas)]
    if oferecidas:
        prefixos.append((sistema, []))
    if config.emocao_modo == "paralelo":
        prefixos.append((persona.prompt_sistema(config), [FERRAMENTA]))
    if "busca_web" in ferramentas_rede.ativas_de_rede(config):
        prefixos.append((SISTEMA_EXTRACAO, []))
    return prefixos


def _cidade_dita(argumentos: str, texto_usuario: str, historico: Historico) -> str:
    """Tira a cidade da chamada do clima se ninguém a disse: o 9B inventa "São Paulo"
    para "vai chover amanhã?". Vale a fala atual e as falas anteriores do usuário
    ("e em Lisboa?" … "e amanhã?"); sem cidade, o clima usa a do robô."""
    cidade = ferramentas_rede._argumentos(argumentos).get("cidade")
    if not isinstance(cidade, str) or not cidade.strip():
        return argumentos
    falas = " ".join([texto_usuario, *(usuario for usuario, _ in historico)])
    if _normalizar(cidade.strip()) in _normalizar(falas):
        return argumentos
    log.info("clima: cidade que não foi dita descartada; usando a padrão")
    return "{}"


def _fala_pronta(consultas: Sequence[Consulta], texto_usuario: str) -> str | None:
    """A resposta montada pelo servidor, sem a segunda requisição, quando o turno foi só
    uma conta (calcular.fala) ou só o clima (clima.fala): o 9B erra ao escrever os
    números e às vezes os contradiz. None se não for o caso; aí o LLM responde."""
    from app.ferramentas import calcular, clima

    if len(consultas) != 1 or not consultas[0].ok:
        return None
    consulta = consultas[0]
    if consulta.nome == "calcular":
        dados = ferramentas_rede._argumentos(consulta.texto)
        return calcular.fala(str(dados.get("expressao", "")), str(dados.get("resultado", "")))
    if consulta.nome == "clima":
        return clima.fala(consulta.dados, texto_usuario)
    return None


# Vai na frente da fala emocional, como o "[agora: …]": o prompt de sistema não muda
# e o cache de prefixo continua valendo.
# Pedido junto da fala sobre o câmpus: só os fatos da base, nada de memória do modelo.
SO_DADOS = (
    "[responda só com os fatos dos DADOS EXTERNOS abaixo, em no máximo duas frases curtas; "
    'se a resposta não estiver neles, diga só "Ainda não tenho essa informação.", sem comentar '
    "os dados]"
)
ACOLHER = (
    "[a pessoa está contando algo triste ou difícil: acolha com carinho, em uma ou duas "
    "frases curtas, sem dar explicações nem informações]"
)
# Ferramenta obrigatória de cada intenção (se estiver ligada).
_OBRIGATORIAS = {Intencao.CONTA: "calcular", Intencao.CLIMA: "clima"}


def _fixa(
    intencao: Intencao, texto_usuario: str, config: Config, identidade_tipo: str | None = None
) -> str | None:
    """A resposta fixa do servidor para a intenção, sem o LLM; None se não houver.
    `identidade_tipo` vem do classificador por sentido, quando a regra não achou o tipo."""
    if nome := regras.FRASE_FIXA.get(intencao):
        return bloqueio.frase(nome)
    if intencao is Intencao.CUMPRIMENTO:
        return feriados.cumprimento(texto_usuario)
    if intencao is Intencao.FERIADO:
        return feriados.resposta(texto_usuario, hoje(config.fuso))
    if intencao is Intencao.MENU:
        return identidade.textos()["menu"]
    if intencao is Intencao.PRIVACIDADE:
        return identidade.textos()["privacidade"]
    if intencao is Intencao.RECONHECER:
        return visao.FALA_RECONHECER
    if intencao is Intencao.IDENTIDADE:
        resposta = identidade.resposta(texto_usuario)
        if resposta is None and identidade_tipo:
            resposta = identidade.textos()[identidade_tipo]
        return resposta
    return None


async def _olhar(
    texto_usuario: str, config: Config, historico: Historico, camera: visao.Camera | None
) -> AsyncIterator[str | Espera | Consulta]:
    """Pergunta que precisa da câmera: diz "Deixa eu ver…", pede as fotos ao tablet e
    responde olhando para elas, sem ferramentas. As imagens não saem daqui: a memória
    e o registro ficam só com o texto e a Consulta "camera" (quadros e tempo)."""
    if camera is None:
        yield visao.FALA_SEM_CAMERA
        return
    yield Espera("camera")
    simples = bloqueio.normalizar(texto_usuario)
    inicio = time.perf_counter()
    try:
        brutos = await asyncio.wait_for(camera(visao.quadros(simples)), visao.LIMITE_S)
        imagens = [visao.preparar(b) for b in brutos[: visao.QUADROS_MAX]]
    except (TimeoutError, ValueError, visao.CameraIndisponivel) as e:
        imagens = []
        log.info("câmera: sem fotos (%s)", type(e).__name__)
    ms = round((time.perf_counter() - inicio) * 1000)
    yield Consulta("camera", bool(imagens), "", None, ms)
    if not imagens:
        yield visao.FALA_FALHOU
        return
    cliente, modelo = await _preparar(config)
    mensagens = _mensagens("", _sistema(config), historico)
    mensagens[-1]["content"] = visao.conteudo(_fala_atual(texto_usuario, config), imagens)
    async for pedaco in _texto_limpo(
        _fluxo(cliente, modelo, mensagens, config, finalidade="visao")
    ):
        yield pedaco


# Ferramentas cujo texto vem de páginas da internet: o resultado passa pelo bloqueio.
_DE_PAGINAS = ("busca_web", "wikipedia")


def _bloqueado(consultas: Sequence[Consulta]) -> bool:
    return any(c.ok and c.nome in _DE_PAGINAS and bloqueio.dados(c.texto) for c in consultas)


# "câmpus" dito sem um nome reconhecido ("a biblioteca do câmpus já tá aí"): o Whisper
# ouve "campus" ou "campos".
_PALAVRA_CAMPUS = re.compile(r"\b(?:campus|campos|campi)\b")

# "O câmpus" sem nome: a palavra no fim da fala ou seguida de uma destas (senão, o que
# vem depois é um nome que a transcrição não reconheceu: "do câmpus já tá aí").
_O_CAMPUS = re.compile(
    r"\b(?:campus|campos)(?:$| (?:fica|ficam|abre|abrem|fecha|fecham|tem|e|esta|estao|"
    r"funciona|funcionam|para|pra|que|com|hoje|agora|aberta|aberto|onde|quando|aqui|"
    r"daqui)\b)"
)
# Coisas físicas do câmpus (onde o robô está): "a biblioteca do câmpus".
_FISICO = re.compile(
    r"\b(?:biblioteca|salas?|laboratorios?|lab|cantina|refeitorio|banheiros?|bebedouros?|"
    r"auditorio|ginasio|quadra|blocos?|secretaria|coordenac\w*|recepcao|setor\w*|predio|"
    r"porta|estacionamento|cursos?|portaria|enfermaria)\b"
)


def _do_campus_local(simples: str) -> bool:
    """A pergunta aponta o câmpus onde o robô está: "aqui"/"neste câmpus", ou "o câmpus"
    sem nome numa pergunta sobre algo físico ("onde fica a biblioteca do câmpus?")."""
    if campi.e_daqui(simples):
        return True
    return bool(_O_CAMPUS.search(simples) and _FISICO.search(simples))


async def _do_campus(
    texto_usuario: str, config: Config, historico: Historico, campus: str = ""
) -> AsyncIterator[str]:
    """Pergunta sobre o câmpus: encaminhamento (frase fixa), senão os fatos revisados
    da base (BM25, até 3) para o LLM, sem ferramentas; sem fato, "Ainda não tenho essa
    informação.".

    Isonomia: só os fatos do câmpus pedido (o nome dito, senão o da conversa, `campus`)
    e os do IFG inteiro. Com "câmpus" sem nome reconhecido, ou sem câmpus nenhum e só
    fatos de um câmpus, o robô pergunta "De qual câmpus?": nunca usa os de outro."""
    if (frase := encaminhamento.resposta(texto_usuario)) is not None:
        _componente("conhecimento", "encaminhamento")
        yield frase
        return
    simples = bloqueio.normalizar(texto_usuario)
    unidade = campi.encontrar(simples) or (campi.por_chave(campus) if campus else None)
    if unidade is None and config.campus_local and _do_campus_local(simples):
        unidade = campi.por_chave(config.campus_local)
    if unidade is None and _PALAVRA_CAMPUS.search(simples):
        log.info("base de conhecimento: câmpus sem nome reconhecido")
        _componente("conhecimento", "pergunta_campus")
        yield campi.DE_QUAL
        return
    permitidos = frozenset({conhecimento.TODOS, unidade.chave}) if unidade else None
    minimo = config.conhecimento_minimo
    fatos = conhecimento.buscar(texto_usuario, k=3, minimo=minimo, campus=permitidos)
    if unidade is None and any(f.campus != conhecimento.TODOS for f in fatos):
        log.info("base de conhecimento: fatos de um câmpus, sem o câmpus da fala")
        _componente("conhecimento", "pergunta_campus")
        yield campi.DE_QUAL
        return
    if unidade is not None and not fatos and not conhecimento.tem_campus(unidade.chave):
        log.info("base de conhecimento: nenhum fato da unidade pedida")
        _componente("conhecimento", "sem_unidade")
        yield campi.sem_informacao(unidade)
        return
    if not fatos:
        log.info("base de conhecimento: nenhum fato para a fala")
        _componente("conhecimento", "sem_fato")
        yield encaminhamento.frase("sem_fato")
        return
    log.info("base de conhecimento: %s", ", ".join(f.id for f in fatos))
    _componente("conhecimento", "ok", fatos=[f.id for f in fatos])
    cliente, modelo = await _preparar(config)
    sistema, _ = _prompt_da_fala(config)
    dados = envolver("\n".join(f"- {f.texto}" for f in fatos))
    fala = _fala_atual(f"{SO_DADOS}\n{texto_usuario}\n\n{dados}", config)
    mensagens = _mensagens(fala, sistema, historico)
    async for pedaco in _texto_limpo(_fluxo(cliente, modelo, mensagens, config)):
        yield pedaco


async def gerar(
    texto_usuario: str,
    config: Config,
    historico: Historico = (),
    intencao: Intencao | None = None,
    evitar: Sequence[str] = (),
    identidade_tipo: str | None = None,
    camera: visao.Camera | None = None,
    anterior: str = "",
    tipo_anterior: str = "",
    campus: str = "",
) -> AsyncIterator[str | Emocao | Espera | Consulta | Divergencia | bloqueio.Bloqueio]:
    """Devolve a fala em pedaços de texto, à medida que o LLM gera.

    No modo de emoção "antes", a requisição oferece a ferramenta definir_emocao e o
    prompt pede que ela seja chamada antes da resposta; a Emocao sai no fluxo assim
    que a chamada termina. No modo "paralelo", a emoção vem de escolher_emocao.

    Com ferramentas de rede ligadas (PEGASUS_FERRAMENTAS), elas também são oferecidas.
    Se o LLM chamar uma, sai Espera (o robô pode dizer "Deixa eu ver…"), a consulta é
    feita, sai a Consulta (para o registro) e a fala vem numa segunda requisição, sem
    ferramentas: um texto de página não consegue disparar outra chamada. Os resultados
    da busca_web são conferidos ao mesmo tempo; se divergirem, sai Divergencia e o
    robô diz que encontrou informações diferentes.
    Se a fala pergunta por algo recente (atualidade.pede_busca), a busca_web é
    obrigatória: o modelo não tem como responder de memória.

    Antes de tudo valem as regras do servidor (regras.classificar, ou `intencao` já
    decidida por quem chama): palavrão, tema proibido, saúde, relato de violência e
    feriado têm resposta fixa; a piada sai da lista curada, sem o LLM; a
    fala emocional vai sem ferramentas, com o rosto triste e o pedido de acolher; conta
    e clima obrigam a ferramenta calcular ou clima. Um resultado da busca ou da
    Wikipédia com tema proibido, crime ou acidente vira Bloqueio e a frase de tema.
    `historico` são os turnos anteriores da sessão; `evitar`, as piadas
    já contadas nela. `campus` é a unidade da conversa (campi.Unidade.chave): vale
    para a pergunta de cursos ou gastos sem o nome do câmpus. A unidade de que a
    resposta fala vai em Consulta.dados["campus"]."""
    if intencao is None:
        intencao = regras.classificar(texto_usuario)
    if emocao := regras.EMOCAO_FIXA.get(intencao):
        yield Emocao(emocao)
    if (fixa := _fixa(intencao, texto_usuario, config, identidade_tipo)) is not None:
        yield fixa
        return
    if intencao is Intencao.PIADA:
        yield piadas.escolher("piadas", [*evitar, *(robo for _, robo in historico)])
        return

    if intencao is Intencao.TRANSPARENCIA:
        # Fala montada no servidor com os totais do banco; o tipo da pergunta vai ao
        # registro como a consulta "transparencia_<tipo>" (sem valores).
        inicio = time.perf_counter()
        resposta = await transparencia.responder(
            texto_usuario, config, anterior, tipo_anterior, campus
        )
        ms = round((time.perf_counter() - inicio) * 1000)
        dados = {"campus": resposta.campus}
        yield Consulta(f"transparencia_{resposta.tipo}", resposta.ok, "", None, ms, dados)
        yield resposta.texto
        return

    if intencao is Intencao.RESUMO:
        # Resumo do câmpus, frase aprovada em dados/cursos.
        inicio = time.perf_counter()
        r = await resumo.responder(texto_usuario, config, campus)
        ms = round((time.perf_counter() - inicio) * 1000)
        yield Consulta("resumo_campus", r.ok, "", None, ms, {"campus": r.campus})
        yield r.texto
        return

    if intencao is Intencao.IFG:
        # Apresentação do IFG: o fato manual aprovado, sem o LLM.
        yield resumo.texto_ifg() or encaminhamento.frase("sem_fato")
        return

    if intencao is Intencao.CURSOS:
        # Lista dos cursos (continuação do resumo ou "quais os cursos técnicos?").
        r = resumo.cursos(texto_usuario, anterior, campus)
        yield Consulta("cursos", r.ok, "", None, 0, {"campus": r.campus})
        yield r.texto
        return

    if intencao is Intencao.CONHECIMENTO:
        async for pedaco in _do_campus(texto_usuario, config, historico, campus):
            yield pedaco
        return

    if intencao is Intencao.VISAO:
        async for pedaco in _olhar(texto_usuario, config, historico, camera):
            yield pedaco
        return

    cliente, modelo = await _preparar(config)
    rede = ferramentas_rede.ativas_de_rede(config)
    executaveis = ferramentas_rede.executaveis(config)
    sistema, oferecidas = _prompt_da_fala(config)
    fala = _fala_atual(texto_usuario, config)
    if intencao is Intencao.EMOCIONAL:
        # Sem ferramentas: nada de consultar a Wikipédia sobre o luto da criança.
        fala = _fala_atual(f"{ACOLHER}\n{texto_usuario}", config)
        oferecidas = []
    mensagens = _mensagens(fala, sistema, historico)
    if not oferecidas:
        async for pedaco in _texto_limpo(_fluxo(cliente, modelo, mensagens, config)):
            yield pedaco
        return

    obrigatoria = None
    if (nome := _OBRIGATORIAS.get(intencao)) and nome in executaveis:
        obrigatoria = nome
        log.info("regra %s: %s obrigatória", intencao, nome)
    elif "busca_web" in rede and atualidade.pede_busca(texto_usuario):
        obrigatoria = "busca_web"
        log.info("pergunta sobre fato recente: busca_web obrigatória")
    chamadas: dict[int, dict] = {}
    dito: list[str] = []
    async for pedaco in _texto_limpo(
        _fluxo(cliente, modelo, mensagens, config, chamadas, oferecidas, obrigatoria=obrigatoria)
    ):
        if isinstance(pedaco, str):
            dito.append(pedaco)
        yield pedaco
    falou = bool(_TEM_TEXTO.search("".join(dito)))
    for emocao in _emocoes(chamadas, executaveis):
        yield emocao

    consultar = {i: c for i, c in chamadas.items() if c["nome"] in executaveis}
    if consultar:
        for c in consultar.values():
            if c["nome"] == "clima":
                c["args"] = _cidade_dita(c["args"], texto_usuario, historico)
        consultas = await ferramentas_rede.executar(
            [(c["nome"], c["args"]) for c in consultar.values()], config
        )
        for consulta in consultas:
            yield consulta
        if _bloqueado(consultas):
            log.info("resultado da consulta com tema proibido; a resposta é a frase de tema")
            yield bloqueio.Bloqueio("dados")
            yield bloqueio.frase("tema")
            return
        if not falou and (pronta := _fala_pronta(consultas, texto_usuario)):
            yield pronta
            return
        resultados = dict(zip(consultar, (c.texto for c in consultas), strict=False))
        for i in list(consultar)[len(consultas) :]:  # além do máximo por turno
            resultados[i] = '{"erro": "uma consulta por vez"}'
        # O que já foi dito antes da chamada ("Vou verificar.") volta ao modelo como
        # parte da mensagem dele, para a continuação não repetir nem contradizer.
        mensagens += _resultado_das_chamadas(chamadas, resultados, "".join(dito).strip())
        conferencia = _conferir(texto_usuario, consultar, consultas, config)
        try:
            async for pedaco in _depois_das_consultas(
                cliente, modelo, mensagens, config, consultas, conferencia
            ):
                yield pedaco
        finally:
            if conferencia is not None:
                conferencia.cancel()
    elif chamadas and not falou:
        # O Qwen3.8 encerra o turno logo após a chamada: devolve o resultado e pede
        # a fala numa segunda requisição. Ela vai sem a lista de ferramentas, porque
        # com tool_choice "none" o modelo ainda gera a chamada e o vLLM a descarta,
        # devolvendo texto vazio.
        mensagens += _resultado_das_chamadas(chamadas, {})
        segunda = _fluxo(cliente, modelo, mensagens, config, finalidade="segunda_rodada")
        async for pedaco in _texto_limpo(segunda):
            yield pedaco


async def escolher_emocao(
    texto_usuario: str, config: Config, historico: Historico = ()
) -> Emocao | None:
    """Modo "paralelo": pede ao LLM a chamada de definir_emocao para a fala do usuário.

    tool_choice nomeado obriga a chamada; devolve None se a resposta não trouxer uma
    emoção válida."""
    cliente, modelo = await _preparar(config)
    medida = _medir("emocao", 1, fluxo=False)
    resposta = await _medido(
        medida,
        cliente.chat.completions.create(
            model=modelo,
            # Sem o "[agora: …]": a emoção não depende dele, e o prompt menor pesa menos na
            # GPU enquanto a fala é gerada ao mesmo tempo.
            messages=_mensagens(texto_usuario, persona.prompt_sistema(config), historico),
            tools=[FERRAMENTA],
            tool_choice={"type": "function", "function": {"name": FERRAMENTA["function"]["name"]}},
            # O Qwen3.8 escreve a chamada no formato XML: ~32 tokens.
            max_tokens=64,
            temperature=0.3,
            extra_body=_SEM_RACIOCINIO,
        ),
    )
    for chamada in resposta.choices[0].message.tool_calls or []:
        if emocao := emocao_da_chamada(chamada.function.name, chamada.function.arguments):
            return emocao
        log.warning("chamada de ferramenta ignorada: %s", chamada.function.name[:40])
    return None
