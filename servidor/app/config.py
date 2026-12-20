"""Configuração do servidor, lida de variáveis de ambiente."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.ferramentas import NOMES as NOMES_FERRAMENTAS
from app.seguranca import carregar_tablets

RAIZ_REPOSITORIO = Path(__file__).resolve().parents[2]
SERVIDOR = RAIZ_REPOSITORIO / "servidor"
MODELOS = RAIZ_REPOSITORIO / "modelos"
_PASTA_ESTADO = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")


@dataclass(frozen=True)
class Config:
    # LLM (vLLM, API compatível com OpenAI)
    llm_url: str
    llm_chave: str = field(repr=False)
    llm_modelo: str | None  # None: usa o primeiro modelo de /v1/models
    llm_max_tokens: int
    llm_temperatura: float
    emocao_modo: str  # "antes": a fala chama a ferramenta; "paralelo": requisição própria
    memoria_turnos: int  # turnos anteriores da sessão enviados ao LLM
    memoria_s: float  # a memória é zerada depois disso sem conversa; 0: só ao desconectar
    emocao_espera_s: float  # prazo da emoção depois do primeiro áudio (paralelo); depois, neutro

    # Whisper (faster-whisper)
    whisper_modelo: str
    whisper_dispositivo: str  # "cuda" ou "cpu"
    whisper_gpu: str  # índice físico da GPU; nunca a GPU0 (SciTech Ear)
    whisper_precisao: str  # compute_type do CTranslate2
    whisper_cache: Path
    whisper_idioma: str
    whisper_beam: int
    whisper_prompt: str | None  # vocabulário que o Whisper deve esperar

    # Piper
    piper_voz: Path

    # Persona (arquivo TOML editável, lido na subida)
    persona_arquivo: Path

    # Ferramentas do LLM (PEGASUS_FERRAMENTAS); vazio: nenhuma
    ferramentas: tuple[str, ...]
    fuso: str  # fuso horário do "[agora: …]" e do clima
    cidade: str  # cidade do clima quando a pessoa não diz qual
    busca_url: str  # SearXNG local (só 127.0.0.1)
    busca_por_minuto: int  # buscas por minuto, somando todos os tablets
    clima_limite_s: float
    wikipedia_limite_s: float
    busca_limite_s: float
    ferramentas_limite_s: float  # todas as consultas de um turno juntas

    # Silero VAD: fim da fala sem listen_stop
    vad_limiar: float
    vad_silencio_s: float  # silêncio que encerra a fala
    vad_previa_s: float  # silêncio com que o turno já começa, sem enviar nada; 0 desliga
    vad_sem_fala_s: float  # escuta sem nenhuma fala que volta a ocioso
    conversa_s: float  # modo palavra: escuta aberta depois de cada resposta; 0 desliga

    # Limites de tempo de cada etapa. A etapa que passa do limite encerra o turno com erro.
    stt_limite_s: float  # transcrição de uma fala
    llm_limite_s: float  # espera por cada pedaço do fluxo do LLM (inclui o primeiro)
    tts_limite_s: float  # síntese de uma frase
    turno_limite_s: float  # turno inteiro, do fim da fala ao último áudio

    # Registro dos turnos (só tempos e contagens), em arquivo rotacionado diariamente
    log_pasta: Path
    log_dias: int  # arquivos antigos guardados

    # Como a escuta começa: "toque" (listen_start) ou "palavra" ("Pegasus", em escuta contínua)
    ativacao: str

    # Servidor WebSocket
    api_host: str
    api_porta: int
    max_sessoes: int  # tablets conectados ao mesmo tempo (uma sessão por token)
    # Proxies confiáveis (o Caddy): só deles vale o X-Forwarded-For
    proxies: frozenset[str]
    # (nome, token) de cada tablet, de PEGASUS_TABLETS; vazio recusa todos
    tablets: tuple[tuple[str, str], ...] = field(repr=False)
    # Acessibilidade: abaixo desta confiança média da transcrição (avg_logprob do
    # Whisper), o robô pede para repetir em vez de chutar
    stt_confianca_min: float = -1.0
    # "Fala mais devagar": multiplica a duração da voz (length_scale do Piper)
    tts_lento: float = 1.35
    # Base de conhecimento: fração mínima das palavras distintivas da pergunta que um
    # fato precisa ter para ir ao LLM
    conhecimento_minimo: float = 0.5
    # Classificador por sentido (pipeline/sentido.py): modelo de embeddings, na CPU.
    # Vazio (o padrão) desliga a camada.
    sentido_modelo: str = ""
    sentido_threads: int = 4
    # Transparência orçamentária: banco local (scripts/coletar_transparencia.py), pasta
    # com unidades.toml e intermediarios.toml, a revisão dos fornecedores (fora do Git:
    # a coleta semanal acrescenta empresas e nunca bloqueia o git pull) e idade máxima
    # do dado (dias entre o pagamento mais recente no portal e hoje) antes de virar
    # "ainda não tenho esse dado"
    # PEGASUS_TRANSPARENCIA: desligada (padrão), as perguntas de gastos recebem a frase
    # de sem dado e a coleta não roda
    transparencia: bool = False
    transparencia_banco: Path = _PASTA_ESTADO / "robo-pegasus" / "transparencia.db"
    transparencia_pasta: Path = SERVIDOR / "dados" / "transparencia"
    transparencia_fornecedores: Path = _PASTA_ESTADO / "robo-pegasus" / "fornecedores.toml"
    transparencia_max_dias: int = 45
    # Câmpus onde o robô está (chave de app/campi.py; vazio: nenhum). "Aqui", "neste
    # câmpus" e "o câmpus" numa pergunta sobre algo físico resolvem para ele.
    campus_local: str = ""
    # Experimentos de transcrição (scripts/experimento_stt.py), desligados por padrão:
    # hotwords do faster-whisper e redução de ruído antes do Whisper ("noisereduce").
    whisper_hotwords: str | None = None
    stt_ruido: str = ""
    # Instrumentação da seleção do LLM (experimentos/selecao_llm, E2 §7.1), desligada por
    # padrão: com PEGASUS_INSTRUMENTACAO=1, o turnos.jsonl ganha o objeto "execucao" e o
    # tipo "previa_cancelada", e os pedidos em fluxo ao vLLM pedem o uso de tokens.
    instrumentacao: bool = False


# Vocabulário que o Whisper deve esperar (initial_prompt). Medido em 2026-12-09 com o
# mesmo áudio do Piper (bateria principal + independente, 420 frases): com o câmpus, a
# regra certa sai em 404, contra 400 só com "robô, Pegasus" (NumbERS, CORAE, IFG Inhumas,
# "foda-se", "o quê?"); sem "Inhumas" e "câmpus", também 400. "custeio" entrou em
# 2026-12-16: 839 de 894 áudios com a regra certa, contra 838 sem (447 frases × 2
# sínteses, Whisper na CPU), 1 melhora e nenhuma piora (docs/ferramentas.md).
# Anápolis, Goiânia Oeste e Reitoria (2026-12-16): mesmo áudio das baterias (516 falas),
# regra certa em 498 contra 494 sem elas; só "como tranco o meu curso?" piorou.
# O começo é o de antes (com os 14 nomes em ordem alfabética no começo, a bateria em voz
# ouviu "câmpus Inhumas" como "Campos em Umas"); os outros câmpus vêm no fim (2026-12-17).
# Repetir "câmpus Uruaçu, câmpus Luziânia, câmpus Valparaíso" no fim (2026-12-17) fez o
# Whisper ouvir "Uruaçu" no lugar de "Inhumas": o reforço desses nomes ficou na
# correção aproximada depois de "câmpus" (campi.corrigir_nome) e nas grafias.
WHISPER_PROMPT = (
    "robô, Pegasus, IFG, Inhumas, CORAE, NumbERS, câmpus, custeio, "
    "Anápolis, Goiânia Oeste, Reitoria, Águas Lindas, Aparecida de Goiânia, "
    "Cidade de Goiás, Formosa, Goiânia, Itumbiara, Jataí, Luziânia, Senador Canedo, "
    "Uruaçu, Valparaíso"
)

# Classificador por sentido: modelo medido e calibrado (licença e medições em
# docs/licencas.md e docs/ferramentas.md). Desligado por padrão desde 2026-12-09: na
# 1ª medição só deu falsos positivos. Para ligar: PEGASUS_SENTIDO_MODELO=<este nome>.
SENTIDO_MODELO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODOS_EMOCAO = ("antes", "paralelo")


def _modo_emocao(valor: str) -> str:
    if valor not in MODOS_EMOCAO:
        raise ValueError(f"PEGASUS_EMOCAO_MODO deve ser um de {MODOS_EMOCAO}, não {valor!r}")
    return valor


def _ferramentas(valor: str) -> tuple[str, ...]:
    nomes = tuple(dict.fromkeys(n.strip() for n in valor.split(",") if n.strip()))
    if desconhecidas := [n for n in nomes if n not in NOMES_FERRAMENTAS]:
        raise ValueError(
            f"PEGASUS_FERRAMENTAS: desconhecidas {desconhecidas}; válidas: {NOMES_FERRAMENTAS}"
        )
    return nomes


def _fuso(valor: str) -> str:
    try:
        ZoneInfo(valor)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"PEGASUS_FUSO: fuso horário desconhecido: {valor!r}") from None
    return valor


MODOS_ATIVACAO = ("toque", "palavra")


def _ligado(valor: str) -> bool:
    v = valor.strip().lower()
    if v in ("", "0", "false", "nao", "não", "off", "desligado", "desligada"):
        return False
    if v in ("1", "true", "sim", "on", "ligado", "ligada"):
        return True
    raise ValueError(f"liga/desliga inválido: {valor!r} (use 1 ou 0)")


def _modo_ativacao(valor: str) -> str:
    if valor not in MODOS_ATIVACAO:
        raise ValueError(f"PEGASUS_ATIVACAO deve ser um de {MODOS_ATIVACAO}, não {valor!r}")
    return valor


def caminho_fornecedores(env: Mapping[str, str] | None = None) -> Path:
    """A revisão dos fornecedores da transparência (aprovações e nomes falados): fica
    fora do checkout, em ~/.local/state/robo-pegasus/fornecedores.toml."""
    env = os.environ if env is None else env
    padrao = _PASTA_ESTADO / "robo-pegasus" / "fornecedores.toml"
    return Path(env.get("PEGASUS_TRANSPARENCIA_FORNECEDORES") or padrao)


def carregar_config(ambiente: dict[str, str] | None = None) -> Config:
    env = os.environ if ambiente is None else ambiente
    return Config(
        llm_url=env.get("PEGASUS_LLM_URL", "http://127.0.0.1:8101/v1"),
        llm_chave=env.get("PEGASUS_LLM_CHAVE", "EMPTY"),
        llm_modelo=env.get("PEGASUS_MODELO") or None,
        llm_max_tokens=int(env.get("PEGASUS_LLM_MAX_TOKENS", "150")),
        llm_temperatura=float(env.get("PEGASUS_LLM_TEMPERATURA", "0.7")),
        memoria_turnos=int(env.get("PEGASUS_MEMORIA_TURNOS", "6")),
        memoria_s=float(env.get("PEGASUS_MEMORIA_S", "180")),
        emocao_modo=_modo_emocao(env.get("PEGASUS_EMOCAO_MODO", "antes")),
        emocao_espera_s=int(env.get("PEGASUS_EMOCAO_ESPERA_MS", "1000")) / 1000,
        whisper_modelo=env.get("PEGASUS_WHISPER_MODELO", "large-v3-turbo"),
        whisper_dispositivo=env.get("PEGASUS_WHISPER_DISPOSITIVO", "cuda"),
        whisper_gpu=env.get("PEGASUS_WHISPER_GPU", "1"),
        whisper_precisao=env.get("PEGASUS_WHISPER_PRECISAO", "float16"),
        whisper_cache=Path(env.get("PEGASUS_WHISPER_CACHE", str(MODELOS / "hub"))),
        whisper_idioma=env.get("PEGASUS_WHISPER_IDIOMA", "pt"),
        whisper_beam=int(env.get("PEGASUS_WHISPER_BEAM", "1")),
        whisper_prompt=env.get("PEGASUS_WHISPER_PROMPT", WHISPER_PROMPT) or None,
        piper_voz=Path(
            env.get("PEGASUS_PIPER_VOZ", str(MODELOS / "piper" / "pt_BR-faber-medium.onnx"))
        ),
        persona_arquivo=Path(env.get("PEGASUS_PERSONA", str(SERVIDOR / "persona.toml"))),
        ferramentas=_ferramentas(env.get("PEGASUS_FERRAMENTAS", "")),
        fuso=_fuso(env.get("PEGASUS_FUSO", "America/Sao_Paulo")),
        cidade=env.get("PEGASUS_CIDADE", "Inhumas").strip() or "Inhumas",
        busca_url=env.get("PEGASUS_BUSCA_URL", "http://127.0.0.1:8104"),
        busca_por_minuto=int(env.get("PEGASUS_BUSCA_POR_MINUTO", "20")),
        clima_limite_s=int(env.get("PEGASUS_CLIMA_LIMITE_MS", "2500")) / 1000,
        wikipedia_limite_s=int(env.get("PEGASUS_WIKIPEDIA_LIMITE_MS", "2000")) / 1000,
        busca_limite_s=int(env.get("PEGASUS_BUSCA_LIMITE_MS", "3000")) / 1000,
        ferramentas_limite_s=int(env.get("PEGASUS_FERRAMENTAS_LIMITE_MS", "4000")) / 1000,
        vad_limiar=float(env.get("PEGASUS_VAD_LIMIAR", "0.5")),
        vad_silencio_s=int(env.get("PEGASUS_VAD_SILENCIO_MS", "750")) / 1000,
        vad_previa_s=int(env.get("PEGASUS_VAD_PREVIA_MS", "300")) / 1000,
        vad_sem_fala_s=int(env.get("PEGASUS_VAD_SEM_FALA_MS", "8000")) / 1000,
        conversa_s=float(env.get("PEGASUS_CONVERSA_S", "8")),
        stt_limite_s=int(env.get("PEGASUS_STT_LIMITE_MS", "5000")) / 1000,
        llm_limite_s=int(env.get("PEGASUS_LLM_LIMITE_MS", "10000")) / 1000,
        tts_limite_s=int(env.get("PEGASUS_TTS_LIMITE_MS", "5000")) / 1000,
        turno_limite_s=int(env.get("PEGASUS_TURNO_LIMITE_MS", "60000")) / 1000,
        log_pasta=Path(env.get("PEGASUS_LOG_PASTA", str(_PASTA_ESTADO / "robo-pegasus"))),
        log_dias=int(env.get("PEGASUS_LOG_DIAS", "30")),
        ativacao=_modo_ativacao(env.get("PEGASUS_ATIVACAO", "toque")),
        api_host=env.get("PEGASUS_HOST", "127.0.0.1"),
        api_porta=int(env.get("PEGASUS_PORTA_API", "8100")),
        max_sessoes=int(env.get("PEGASUS_MAX_SESSOES", "4")),
        proxies=frozenset(
            p.strip() for p in env.get("PEGASUS_PROXIES", "127.0.0.1,::1").split(",") if p.strip()
        ),
        tablets=carregar_tablets(env.get("PEGASUS_TABLETS", "")),
        stt_confianca_min=float(env.get("PEGASUS_STT_CONFIANCA_MIN", "-1.0")),
        tts_lento=float(env.get("PEGASUS_TTS_LENTO", "1.35")),
        conhecimento_minimo=float(env.get("PEGASUS_CONHECIMENTO_MIN", "0.5")),
        sentido_modelo=env.get("PEGASUS_SENTIDO_MODELO", "").strip(),
        sentido_threads=int(env.get("PEGASUS_SENTIDO_THREADS", "4")),
        transparencia=_ligado(env.get("PEGASUS_TRANSPARENCIA", "")),
        transparencia_banco=Path(
            env.get(
                "PEGASUS_TRANSPARENCIA_BANCO",
                str(_PASTA_ESTADO / "robo-pegasus" / "transparencia.db"),
            )
        ),
        transparencia_pasta=Path(
            env.get("PEGASUS_TRANSPARENCIA_PASTA", str(SERVIDOR / "dados" / "transparencia"))
        ),
        transparencia_fornecedores=caminho_fornecedores(env),
        transparencia_max_dias=int(env.get("PEGASUS_TRANSPARENCIA_MAX_DIAS", "45")),
        campus_local=_campus_local(env.get("PEGASUS_CAMPUS_LOCAL", "")),
        whisper_hotwords=env.get("PEGASUS_WHISPER_HOTWORDS") or None,
        stt_ruido=_ruido(env.get("PEGASUS_STT_RUIDO", "")),
        instrumentacao=env.get("PEGASUS_INSTRUMENTACAO", "0") == "1",
    )


RUIDOS = ("", "noisereduce")


def _ruido(valor: str) -> str:
    valor = valor.strip().lower()
    if valor not in RUIDOS:
        raise ValueError(f"PEGASUS_STT_RUIDO: use {' ou '.join(r for r in RUIDOS if r)}")
    return valor


def _campus_local(valor: str) -> str:
    """A chave do câmpus de PEGASUS_CAMPUS_LOCAL ("Inhumas", "câmpus Inhumas" ou a
    chave); vazio, nenhum. Nome desconhecido é erro de configuração."""
    if not valor.strip():
        return ""
    from app import campi  # aqui: app.persona importa a configuração

    if (unidade := campi.do_nome(valor)) is None or not unidade.campus:
        raise ValueError(f"PEGASUS_CAMPUS_LOCAL: câmpus desconhecido: {valor!r}")
    return unidade.chave


def resumo_publico(config: Config) -> dict[str, object]:
    """Configuração que pode ir para o log: sem tokens nem chaves."""
    whisper = config.whisper_dispositivo
    if whisper == "cuda":
        whisper = f"cuda (GPU{config.whisper_gpu})"
    resumo: dict[str, object] = {
        "ativacao": config.ativacao,
        "tablets": [nome for nome, _ in config.tablets],
        "max_sessoes": config.max_sessoes,
        "conversa_s": config.conversa_s,
        "emocao_modo": config.emocao_modo,
        "llm_modelo": config.llm_modelo or "(primeiro de /v1/models)",
        "api": f"{config.api_host}:{config.api_porta}",
        "voz": config.piper_voz.stem,
        "persona": str(config.persona_arquivo),
        "ferramentas": list(config.ferramentas) or "nenhuma",
        "fuso": config.fuso,
        "transparencia": "ligada" if config.transparencia else "desligada",
        "cidade": config.cidade,
        "campus_local": config.campus_local or "nenhum",
        "vad_silencio_ms": round(config.vad_silencio_s * 1000),
        "vad_previa_ms": round(config.vad_previa_s * 1000),
        "memoria_turnos": config.memoria_turnos,
        "memoria_s": config.memoria_s,
        "log_turnos": f"{config.log_pasta} ({config.log_dias} dias)",
        "whisper": f"{config.whisper_modelo}, {whisper}, {config.whisper_precisao}",
        "sentido": config.sentido_modelo or "desligado",
    }
    if config.instrumentacao:
        resumo["instrumentacao"] = "ligada"
    if config.emocao_modo == "paralelo":
        resumo["emocao_espera_ms"] = round(config.emocao_espera_s * 1000)
    return resumo
