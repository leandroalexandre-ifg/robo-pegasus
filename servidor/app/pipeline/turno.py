"""Um turno de conversa: áudio do usuário → blocos de áudio da resposta, em fluxo."""

import asyncio
import collections
import contextlib
import logging
import random
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from dataclasses import dataclass, field

import numpy as np

from app import campi, persona
from app.config import Config
from app.ferramentas import Consulta, Divergencia, Espera
from app.persona import bloqueio
from app.pipeline import execucao, llm, regras, resumo, sentido, stt, tts
from app.pipeline.emocao import Emocao, limpar_para_voz
from app.pipeline.execucao import Execucao
from app.pipeline.frases import cortar_frases
from app.pipeline.llm import Historico
from app.pipeline.sentido import Resultado as ResultadoSentido
from app.pipeline.voz import corrigir_grafia


@dataclass
class BlocoAudio:
    frase: str
    pcm: bytes  # PCM 16 bits mono
    taxa: int
    espera: bool = False  # "Deixa eu ver…": não entra na memória nem conta como resposta


@dataclass
class Turno:
    """Texto e tempos de um turno. Os tempos contam a partir da criação do turno,
    que deve coincidir com o fim da fala do usuário."""

    texto_usuario: str = ""
    frases: list[str] = field(default_factory=list)
    emocoes: list[str] = field(default_factory=list)
    tempos: dict[str, float] = field(default_factory=dict)
    tts_s: float = 0.0  # soma do tempo do Piper em todas as frases
    fim_escuta: str = ""  # o que encerrou a escuta: vad, listen_stop ou limite
    vad_s: float = 0.0  # silêncio esperado depois da fala até decidir que ela acabou
    memoria: int = 0  # turnos anteriores enviados ao LLM
    reserva: bool = False  # o LLM não respondeu e o robô disse a fala de reserva
    despedida: bool = False  # a fala encerrou a conversa e o robô se despediu
    consultas: list[Consulta] = field(default_factory=list)  # ferramentas de rede usadas
    divergencia: bool = False  # os resultados da busca discordavam; o robô não afirmou
    regra: str = "livre"  # regras.Intencao da fala: conta, clima, emocional, piada…
    # Classificador por sentido (só quando as regras deram "livre"): a intenção mais
    # parecida, a similaridade e se passou do limiar. Nunca o texto.
    sentido: ResultadoSentido | None = None
    # A resposta do LLM foi trocada pela frase de tema: "saida" (uma frase dele) ou
    # "dados" (o resultado da busca ou da Wikipédia).
    bloqueio: str = ""
    filtro_s: float = 0.0  # soma do tempo do filtro de saída em todas as frases
    # Pede fotos ao tablet (visao.Camera), posta pela sessão; None sem câmera. Não vai
    # ao registro.
    camera: Callable[[int], Awaitable[list[bytes]]] | None = field(
        default=None, repr=False, compare=False
    )
    confianca: float | None = None  # confiança média da transcrição (avg_logprob do Whisper)
    lento: bool = False  # voz mais devagar ("fala mais devagar")
    # A última resposta do robô na conversa (o "quanto?" depois do ranking dos
    # fornecedores). Não vai ao registro.
    anterior: str = field(default="", repr=False)
    # A fala chegou dentro da janela de conversa (PEGASUS_CONVERSA_S, posta pela sessão).
    na_conversa: bool = False
    # Na janela de conversa, o tipo da última resposta de transparência ("terceirizados",
    # "fornecedores"…): "e no ano passado?" repete o mesmo tipo.
    tipo_anterior: str = field(default="", repr=False)
    # A resposta foi a pergunta dos cursos repetida por não entender a escolha.
    repergunta: bool = False
    # A unidade da conversa (campi.Unidade.chave), para cursos e gastos sem o nome do
    # câmpus; posta por `falar` (a da Conversa, na janela, ou a da resposta a "De qual
    # câmpus?").
    campus: str = ""
    # A pergunta respondida: a fala ou, depois de "De qual câmpus?", a pergunta de antes.
    pergunta: str = field(default="", repr=False)
    # O que executou no turno (instrumentação da seleção do LLM; vai ao registro só com
    # PEGASUS_INSTRUMENTACAO=1).
    execucao: Execucao = field(default_factory=Execucao, repr=False, compare=False)
    # Instrumentação (5º parecer): o turno começou como prévia do VAD; frases que a
    # sessão começou a enviar (tts_start) e que terminou de enviar (tts_end). As
    # produzidas são `frases`.
    previa: bool = False
    frases_enfileiradas: int = 0
    frases_entregues: int = 0
    _inicio: float = field(default_factory=time.perf_counter, repr=False)

    def marcar(self, etapa: str) -> None:
        """Registra o instante da primeira ocorrência da etapa."""
        self.tempos.setdefault(etapa, time.perf_counter() - self._inicio)

    @property
    def etapa(self) -> str:
        """A última etapa concluída (onde o turno estava ao falhar)."""
        return max(self.tempos, key=self.tempos.__getitem__, default="inicio")

    @property
    def resposta(self) -> str:
        return " ".join(self.frases)


@dataclass
class Conversa:
    """O que a sessão lembra entre os turnos: a memória curta (fala do usuário e
    resposta) que vai ao LLM e a última resposta e intenção, para as regras ("sim"
    depois da frase de tema, "e amanhã?" depois do clima)."""

    memoria_turnos: int = 6
    historico: collections.deque = field(init=False)
    ultima_resposta: str = ""
    ultima_regra: str = ""
    # O tipo da última resposta de transparência ("" se a última não foi de transparência).
    ultimo_tipo: str = ""
    # Piadas já contadas nesta conexão: não se repetem enquanto houver
    # outras (a memória é zerada na despedida; esta lista, não).
    ditas: collections.deque = field(init=False)
    lento: bool = False  # "fala mais devagar": vale até a despedida (ou a memória zerar)
    # O robô já repetiu a pergunta dos cursos por não entender a escolha (uma vez só).
    menu_repetido: bool = False
    # A unidade de que se está falando (campi.Unidade.chave): a pergunta de cursos ou
    # gastos sem o nome do câmpus segue com ela, na janela de conversa.
    campus: str = ""
    # A pergunta que esperava o câmpus ("quanto o câmpus gastou?" → "De qual câmpus?").
    pendente: str = ""

    def __post_init__(self):
        self.historico = collections.deque(maxlen=self.memoria_turnos)
        self.ditas = collections.deque(maxlen=200)

    def lembrar(self, turno: "Turno") -> None:
        """Guarda o que o robô chegou a dizer, mesmo se o turno foi interrompido. Falas
        bloqueadas (palavrão, tema, relato de violência) não entram na memória."""
        if not turno.frases or turno.reserva or turno.despedida:
            return
        if turno.regra in regras.ACESSIBILIDADE:
            return
        self.ultima_resposta = turno.resposta
        self.ultima_regra = str(turno.regra)
        if turno.regra in (regras.Intencao.CURSOS, regras.Intencao.RESUMO):
            # Fica marcada até uma resposta do menu que não seja a repetição (o LLM às
            # vezes repete a pergunta por conta própria: não conta como nova chance).
            self.menu_repetido = turno.repergunta
        self.pendente = ""
        for c in reversed(turno.consultas):
            if isinstance(c.dados, dict) and c.dados.get("campus"):
                self.campus = c.dados["campus"]
                break
        if resumo.pede_o_campus(turno.resposta):
            # "De qual câmpus?" (ou a apresentação do IFG): o nome, em seguida, responde a
            # esta pergunta.
            self.pendente = turno.pergunta or turno.texto_usuario
            if turno.regra in (regras.Intencao.IFG, regras.Intencao.RESUMO):
                self.pendente = RESUMO_SEM_CAMPUS  # também o "sim" depois do IFG
        self.ultimo_tipo = ""
        if turno.regra == regras.Intencao.TRANSPARENCIA:
            consultas = [c.nome for c in turno.consultas if c.nome.startswith("transparencia_")]
            if consultas:
                self.ultimo_tipo = consultas[-1].removeprefix("transparencia_")
        if turno.regra == regras.Intencao.PIADA:
            self.ditas.append(turno.resposta)
        if turno.texto_usuario and turno.regra not in regras.NAO_LEMBRAR:
            self.historico.append((turno.texto_usuario, turno.resposta))

    def esquecer(self) -> None:
        self.historico.clear()
        self.ultima_resposta = self.ultima_regra = self.ultimo_tipo = ""
        self.campus = self.pendente = ""
        self.lento = False


# Fim de frase numa frase já cortada: "?" ou "." no fim (o corte da vírgula não conta).
_FIM_DE_FRASE = re.compile(r"[.!?…]+[\"')\]»]*$")

NEUTRO = Emocao("neutro")


def _daqui(simples: str, config: Config) -> campi.Unidade | None:
    """O câmpus local (PEGASUS_CAMPUS_LOCAL) quando a fala diz "aqui", "daqui", "neste
    câmpus"…; sem câmpus local configurado, nenhum."""
    if config.campus_local and campi.e_daqui(simples):
        return campi.por_chave(config.campus_local)
    return None


# A pergunta pendente depois da apresentação do IFG ("…Sobre qual câmpus você quer
# saber?"): o nome do câmpus, em seguida, dá o resumo dele.
RESUMO_SEM_CAMPUS = "o que você sabe sobre o câmpus"
REPETICOES_SEM_FALA = 1
FALA_RESERVA = "Desculpe, me perdi. Pode perguntar de novo?"
# Acessibilidade (regras.ACESSIBILIDADE), sem o LLM.
FALA_NAO_ENTENDI = "Não entendi direito. Pode repetir?"
FALA_NADA_DITO = "Eu ainda não disse nada. Pode perguntar!"
FALA_DEVAGAR = "Tudo bem, vou falar mais devagar."
# Ditas enquanto uma ferramenta de rede consulta a internet. Sintetizadas uma vez só.
FRASES_ESPERA = ("Deixa eu ver…", "Só um instante…", "Vou dar uma olhada…")
_esperas: dict[str, tuple[bytes, int]] = {}
log = logging.getLogger("pegasus.turno")


async def frase_de_espera(config: Config, lento: bool = False) -> BlocoAudio:
    """Uma das FRASES_ESPERA, já sintetizada (na subida ou no primeiro uso)."""
    frase = random.choice(FRASES_ESPERA)
    if lento:
        pcm, taxa = await asyncio.wait_for(
            tts.sintetizar(frase, config, lento=True), config.tts_limite_s
        )
        return BlocoAudio(frase, pcm, taxa, espera=True)
    if frase not in _esperas:
        _esperas[frase] = await asyncio.wait_for(tts.sintetizar(frase, config), config.tts_limite_s)
    pcm, taxa = _esperas[frase]
    return BlocoAudio(frase, pcm, taxa, espera=True)


async def preparar_esperas(config: Config) -> None:
    for frase in FRASES_ESPERA:
        _esperas[frase] = await tts.sintetizar(frase, config)


async def _pedacos_medidos(
    texto: str, config: Config, turno: Turno, historico: Historico, evitar: tuple[str, ...]
) -> AsyncIterator[str | Emocao]:
    intencao = regras.Intencao(turno.regra)
    tipo = turno.sentido.tipo if turno.sentido else None
    async for pedaco in llm.gerar(
        texto,
        config,
        historico,
        intencao,
        evitar=evitar,
        identidade_tipo=tipo,
        camera=turno.camera,
        anterior=turno.anterior,
        tipo_anterior=turno.tipo_anterior,
        campus=turno.campus,
    ):
        if isinstance(pedaco, bloqueio.Bloqueio):
            turno.bloqueio = pedaco.onde
            turno.regra = regras.Intencao.BLOQUEIO_TEMA
            if pedaco.onde == "dados":
                turno.execucao.componente("bloqueio_dados", "substituiu")
                turno.execucao.modificar("bloqueio_dados")
            continue
        if isinstance(pedaco, Consulta):
            turno.consultas.append(pedaco)
            turno.marcar("ferramenta_fim")
            turno.execucao.componente(
                _componente_da_consulta(pedaco.nome), "ok" if pedaco.ok else "erro", ms=pedaco.ms
            )
            continue
        if isinstance(pedaco, Divergencia):
            turno.divergencia = True
            continue
        if isinstance(pedaco, Espera):
            turno.marcar("ferramenta_chamada")
        elif isinstance(pedaco, Emocao):
            turno.marcar("emocao_llm")
        else:
            turno.marcar("llm_primeiro_token")
        yield pedaco
    turno.marcar("llm_fim")


# Consultas que não são ferramentas do LLM: dados locais montados pelo servidor.
_DADOS_LOCAIS = ("transparencia_", "resumo_campus", "cursos")


def _componente_da_consulta(nome: str) -> str:
    if nome == "camera":
        return "camera"
    if nome.startswith(_DADOS_LOCAIS):
        return f"dados:{nome}"
    return f"ferramenta:{nome}"


async def _emocao_medida(
    texto: str, config: Config, turno: Turno, historico: Historico
) -> Emocao | None:
    try:
        emocao = await llm.escolher_emocao(texto, config, historico)
    except Exception as e:  # sem emoção o turno segue, com neutro
        log.warning("falha ao escolher a emoção: %s", e)
        turno.execucao.componente("emocao", "erro")
        return None
    turno.marcar("emocao_llm")
    if emocao is None:
        turno.execucao.componente("emocao", "invalida")
    return emocao


async def transcrever(audio: np.ndarray, config: Config, turno: Turno) -> str:
    try:
        turno.texto_usuario = await asyncio.wait_for(
            stt.transcrever(audio, config), config.stt_limite_s
        )
    except Exception:
        turno.execucao.componente("stt", "erro")
        turno.execucao.falhou("stt")
        raise
    turno.confianca = getattr(turno.texto_usuario, "confianca", None)
    turno.marcar("stt")
    resultado = "ok"
    if not turno.texto_usuario:
        resultado = "vazio"
    elif turno.confianca is not None and turno.confianca < config.stt_confianca_min:
        resultado = "confianca_baixa"
    turno.execucao.componente("stt", resultado)
    return turno.texto_usuario


def _registrar_emocao(emocao: Emocao, turno: Turno) -> Emocao:
    turno.emocoes.append(emocao.nome)
    turno.marcar("emocao")
    return emocao


class _Fim:
    """Marca, na fila de `falar`, que a produção das frases terminou."""


@dataclass
class _Falha:
    erro: BaseException


async def _produzir(
    texto: str,
    config: Config,
    turno: Turno,
    historico: Historico,
    fila: asyncio.Queue,
    evitar: tuple[str, ...] = (),
    pronta: str | None = None,
) -> None:
    """Gera as frases (e, no modo "antes", a emoção do fluxo) e põe cada bloco de
    áudio na fila assim que o Piper termina. Roda à frente de quem envia."""

    async def sintetizar(frase: str) -> BlocoAudio:
        t = time.perf_counter()
        sintese = (
            tts.sintetizar(frase, config, lento=True)
            if turno.lento
            else (tts.sintetizar(frase, config))
        )
        try:
            pcm, taxa = await asyncio.wait_for(sintese, config.tts_limite_s)
        except Exception:
            turno.execucao.componente("tts", "erro")
            turno.execucao.falhou("tts")
            raise
        turno.tts_s += time.perf_counter() - t
        return BlocoAudio(frase, pcm, taxa)

    emocao_vista = config.emocao_modo == "paralelo"  # no paralelo, a emoção vem à parte
    maiuscula = False
    falou = False
    esperou = False

    async def por(bloco: BlocoAudio, origem: str = "deterministica") -> None:
        nonlocal emocao_vista, falou
        if not emocao_vista:
            log.info("o LLM não chamou definir_emocao antes da fala; usando neutro")
            emocao_vista = True
            await fila.put(NEUTRO)
        turno.marcar("primeiro_audio")  # o primeiro áudio pronto; o envio é medido na sessão
        if bloco.espera:
            turno.marcar("intermediario_audio")  # "Deixa eu ver…"
        else:
            falou = True
            turno.marcar("resposta_primeiro_audio")
            turno.execucao.origens.append(origem)
        await fila.put(bloco)

    filtradas = 0  # frases do LLM que passaram pelo filtro de saída

    def bloqueada(frase: str) -> bool:
        """Filtro de saída: palavrão ou tema proibido numa frase do LLM."""
        nonlocal filtradas
        t = time.perf_counter()
        achou = bloqueio.saida(frase)
        turno.filtro_s += time.perf_counter() - t
        filtradas += 1
        if achou:
            turno.execucao.componente("filtro_saida", "substituiu")
            turno.execucao.modificar("filtro_saida")
        return achou

    limite = persona.frases_max(config)
    ditas = 0  # frases completas da resposta, para o limite da persona

    async def rodada(contexto: Historico) -> None:
        nonlocal emocao_vista, esperou, maiuscula, ditas
        pedacos = _pedacos_medidos(texto, config, turno, contexto, evitar)
        async with aclosing(cortar_frases(pedacos, primeira_na_virgula=True)) as itens:
            async for item in itens:
                if isinstance(item, Espera):
                    # Só antes de qualquer fala e uma vez por turno.
                    if not (falou or esperou):
                        esperou = True
                        await por(await frase_de_espera(config, turno.lento))
                    continue
                if isinstance(item, Emocao):
                    emocao_vista = True
                    await fila.put(item)
                    continue
                # A voz nunca lê marcações nem fontes; "Guiânia" vira "Goiânia" já no texto
                # do tablet.
                limpa = limpar_para_voz(item)
                frase = corrigir_grafia(limpa)
                if frase != limpa:
                    turno.execucao.modificar("grafias")
                if not frase:
                    # "Segundo a Wikipédia," sozinho (a 1ª frase corta na vírgula): a
                    # próxima frase começa com maiúscula.
                    maiuscula = maiuscula or bool(item.strip())
                    continue
                if maiuscula:
                    frase, maiuscula = frase[:1].upper() + frase[1:], False
                turno.marcar("llm_primeira_frase")
                if turno.regra not in regras.RESPOSTA_FIXA and bloqueada(frase):
                    # O resto da resposta é descartado (o aclosing interrompe o LLM) e o
                    # robô diz a frase de tema; numa fala emocional, uma frase de
                    # acolhimento. O texto bloqueado não vai ao registro.
                    log.info("frase do LLM bloqueada pelo filtro de saída")
                    turno.bloqueio = "saida"
                    if turno.regra == regras.Intencao.EMOCIONAL:
                        await por(await sintetizar(bloqueio.frase("acolher")))
                        return
                    turno.regra = regras.Intencao.BLOQUEIO_TEMA
                    await por(await sintetizar(bloqueio.frase("tema")))
                    return
                origem = turno.execucao.origem_da_frase(item)
                await por(await sintetizar(frase), origem)
                if _FIM_DE_FRASE.search(frase):
                    ditas += 1
                    if ditas >= limite:
                        # Toda resposta tem no máximo `frases_max` frases: o resto é
                        # descartado e o aclosing interrompe o LLM.
                        turno.execucao.componente("corte_frases", "limite")
                        turno.execucao.modificar("corte_frases")
                        return

    try:
        if pronta is not None:
            # Resposta do servidor que depende da conversa (repetir, devagar…): sem o LLM.
            await por(await sintetizar(pronta))
            await fila.put(_Fim())
            return
        for tentativa in range(1 + REPETICOES_SEM_FALA):
            contexto = historico
            if tentativa:
                # O Qwen3.8 às vezes encerra o turno no primeiro token: a resposta vem
                # vazia, com finish_reason "stop". Depende do conteúdo da memória (até
                # metade das vezes com certas conversas) e nunca foi visto sem ela, então
                # a nova tentativa vai sem memória: perde o contexto, mas responde.
                log.warning("o LLM terminou sem dizer nada; repetindo o pedido sem a memória")
                turno.marcar("llm_repeticao")
                contexto = ()
            await rodada(contexto)
            if falou:
                break
        else:
            log.warning("o LLM não disse nada depois de repetir; usando a fala de reserva")
            turno.reserva = True
            await por(await sintetizar(FALA_RESERVA))
    except Exception as e:
        await fila.put(_Falha(e))
    else:
        if filtradas and "filtro_saida" not in turno.execucao.modificado:
            turno.execucao.componente("filtro_saida", "passou", frases=filtradas)
        await fila.put(_Fim())


async def falar(
    texto: str,
    config: Config,
    turno: Turno,
    historico: Historico = (),
    conversa: Conversa | None = None,
) -> AsyncIterator[BlocoAudio | Emocao]:
    """A resposta ao texto do usuário (ver `_falar`). Com a instrumentação ligada, as
    chamadas ao LLM deste turno se registram em `turno.execucao`; desligada, nenhuma
    chamada é medida e o pedido não leva `stream_options`. O contexto anterior volta
    no fim do turno, também com cancelamento."""
    with execucao.no_turno(turno.execucao if config.instrumentacao else None):
        async with aclosing(_falar(texto, config, turno, historico, conversa)) as itens:
            async for item in itens:
                yield item


async def _falar(
    texto: str,
    config: Config,
    turno: Turno,
    historico: Historico = (),
    conversa: Conversa | None = None,
) -> AsyncIterator[BlocoAudio | Emocao]:
    """Gera a resposta ao texto do usuário: um bloco de áudio por frase e, no meio
    deles, uma emoção para o rosto, assim que ela chega. O primeiro áudio não espera
    a emoção: no modo "paralelo" ela costuma chegar durante a primeira frase.

    Se a emoção não chegar em `emocao_espera_s` depois do primeiro áudio, vai neutro.
    Se o LLM terminar sem dizer nada, o pedido é repetido uma vez; se ainda vier
    vazio, o robô diz FALA_RESERVA em vez de ficar mudo.

    Com `conversa`, a memória vem dela (e não de `historico`), e as regras veem a
    última resposta e a última intenção."""
    fila: asyncio.Queue = asyncio.Queue()
    pedido = None
    anterior = regra_anterior = ""
    evitar: tuple[str, ...] = ()
    if conversa is not None:
        evitar = tuple(conversa.ditas)
        historico = tuple(conversa.historico)
        anterior, regra_anterior = conversa.ultima_resposta, conversa.ultima_regra
    turno.anterior = anterior
    resposta_ao_campus = False
    if conversa is not None and turno.na_conversa:
        turno.tipo_anterior = conversa.ultimo_tipo
        turno.campus = conversa.campus
        simples = bloqueio.normalizar(texto)
        unidade = campi.encontrar(simples) or _daqui(simples, config)
        if (
            conversa.pendente
            and resumo.pede_o_campus(anterior)
            and unidade is not None
            and len(simples.split()) <= 6
        ):
            # "Anápolis" depois de "De qual câmpus?": responde à pergunta de antes.
            texto, turno.campus, resposta_ao_campus = conversa.pendente, unidade.chave, True
    simples = bloqueio.normalizar(texto)
    if not resposta_ao_campus and campi.encontrar(simples) is None:
        if (local := _daqui(simples, config)) is not None:
            turno.campus = local.chave  # "aqui" vale sobre o câmpus da conversa
    turno.pergunta = texto
    menu_repetido = conversa is not None and conversa.menu_repetido
    turno.regra = regras.classificar(
        texto,
        anterior,
        regra_anterior,
        turno.tipo_anterior,
        na_conversa=turno.na_conversa,
        menu_repetido=menu_repetido,
    )
    if turno.regra == regras.Intencao.CURSOS:
        simples = bloqueio.normalizar(texto)
        turno.repergunta = resumo.lista(simples, anterior, turno.na_conversa) is None
    confianca_baixa = turno.confianca is not None and turno.confianca < config.stt_confianca_min
    if resposta_ao_campus:
        confianca_baixa = False  # o nome de um câmpus, logo depois de "De qual câmpus?"
    if (
        confianca_baixa
        and turno.na_conversa
        and turno.regra in (regras.Intencao.CURSOS, regras.Intencao.RESUMO)
        and resumo.pergunta_do_robo(anterior)
    ):
        # Resposta curta a uma pergunta do robô ("Seem" depois de "Quer saber quais?"): o
        # Whisper tem pouca certeza em uma palavra só, mas o contexto restringe as opções.
        confianca_baixa = False
    if turno.regra == regras.Intencao.LIVRE and not confianca_baixa:
        # As regras exatas não reconheceram: o classificador por sentido tenta as variações.
        turno.sentido = await sentido.classificar(texto, config)
        if turno.sentido is not None:
            turno.marcar("sentido")
            if turno.sentido.intencao is not None:
                turno.regra = turno.sentido.intencao
    if confianca_baixa:
        # O Whisper não teve certeza: melhor pedir para repetir do que responder outra coisa.
        log.info("transcrição com confiança baixa (%.2f); pedindo para repetir", turno.confianca)
        turno.regra = regras.Intencao.NAO_ENTENDI
    turno.execucao.regra_inicial = str(turno.regra)
    turno.execucao.componente("regras", str(turno.regra))
    if turno.sentido is not None:
        turno.execucao.componente(
            "sentido",
            "aceita" if turno.sentido.aceita else "rejeitada",
            intencao=turno.sentido.nome,
        )
    pronta = None
    if turno.regra == regras.Intencao.NAO_ENTENDI:
        pronta = FALA_NAO_ENTENDI
    elif turno.regra == regras.Intencao.REPETIR:
        pronta = (conversa.ultima_resposta if conversa else "") or FALA_NADA_DITO
    elif turno.regra == regras.Intencao.DEVAGAR:
        pronta = FALA_DEVAGAR
        if conversa is not None:
            conversa.lento = True
    turno.lento = bool(conversa and conversa.lento)
    # Com a emoção fixada pela regra (triste, feliz, surpreso), ela vem do próprio gerar.
    if config.emocao_modo == "paralelo" and turno.regra not in regras.EMOCAO_FIXA:
        # Requisição própria, em paralelo com a fala; o resultado entra na fila.
        pedido = asyncio.create_task(_emocao_medida(texto, config, turno, historico))
        pedido.add_done_callback(lambda t: t.cancelled() or fila.put_nowait(t.result() or NEUTRO))
    regra_inicial = turno.regra  # o filtro de saída pode trocá-la no meio do turno
    produtor = asyncio.create_task(_produzir(texto, config, turno, historico, fila, evitar, pronta))
    prazo = None  # até quando o rosto espera a emoção, contado do primeiro áudio
    terminou = False
    try:
        while not (terminou and (turno.emocoes or prazo is None)):
            espera = None
            if prazo is not None and not turno.emocoes:
                espera = max(0.0, prazo - time.perf_counter())
            try:
                item = await asyncio.wait_for(fila.get(), espera)
            except TimeoutError:
                log.warning(
                    "emoção não chegou em %.0f ms; usando neutro", config.emocao_espera_s * 1000
                )
                turno.execucao.componente("emocao", "atrasada")
                item = NEUTRO
            if isinstance(item, _Falha):
                raise item.erro
            if isinstance(item, _Fim):
                terminou = True
            elif isinstance(item, Emocao):
                if regra_inicial not in regras.EMOCAO_FIXA:  # a do LLM passa pela trava
                    travada = Emocao(regras.emocao_do_llm(item.nome, texto))
                    if not turno.emocoes and item is not NEUTRO:  # não o neutro de reserva
                        mudou = travada.nome != item.nome
                        turno.execucao.componente("trava_emocao", "alterou" if mudou else "manteve")
                    item = travada
                if turno.emocoes:
                    log.info("emoção %s chegou depois do prazo; descartada", item.nome)
                else:
                    yield _registrar_emocao(item, turno)
            else:
                if not item.espera:
                    turno.frases.append(item.frase)  # só o que saiu daqui entra na memória
                if prazo is None:
                    prazo = time.perf_counter() + config.emocao_espera_s
                yield item
    finally:
        # Turno interrompido ou emoção atrasada: não espera mais nada.
        for tarefa in (produtor, pedido):
            if tarefa is not None:
                tarefa.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await produtor
    turno.marcar("fim")


async def conversar(
    audio: np.ndarray, config: Config, turno: Turno
) -> AsyncIterator[BlocoAudio | Emocao]:
    """Transcreve o áudio e devolve a emoção e a resposta falada, um bloco por frase."""
    if await transcrever(audio, config, turno):
        async for bloco in falar(turno.texto_usuario, config, turno):
            yield bloco
