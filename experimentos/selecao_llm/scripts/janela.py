"""Janela experimental com recuperação da produção (E2, §4.3, passos R0 a R8).

**Não executar sem a autorização do ponto de controle B.** Até lá, este módulo só é
exercitado pelos testes, com comandos simulados.

Máquina de estados, persistida em `$EXP/janela_estado.json` (escrita atômica, com o
id da janela em todo registro):

    preparacao → desligando → experimento → recuperacao → terminal

Terminais: `restaurada` (só com o R7 em sucesso: unidades no ar **e** produção
funcional), `restauracao_nao_validada` (unidades iniciadas, mas o R7 falhou ou a
prontidão não veio no prazo; o estado real dos serviços fica no registro),
`nao_restaurada`, `desligada_por_conflito`,
`desligamento_nao_confirmado` (mandou parar, mas não confirmou que parou),
`mantida_desligada` (a produção já estava desligada no R0), e, antes de desligar a
produção, `cancelada_antes` e `abortada_antes`. Depois de um terminal, nenhum caminho
automático (fim da janela, `trap`, guarda, vigia) tenta de novo: só a recuperação
**autorizada pelo coordenador** (`restaurar --coordenador`) sai de `nao_restaurada`,
`restauracao_nao_validada`, `desligada_por_conflito` ou `desligamento_nao_confirmado`,
e enquanto a janela estiver
num deles nenhuma janela nova começa. A única transição automática a partir de um
terminal é `restaurada → desligada_por_conflito | desligamento_nao_confirmado` (a vigia
viu conflito depois da subida).

**Impedimento** (5º parecer): CONFLITO ou INCONCLUSIVO visto durante a janela (pela
vigia, por uma verificação do R6 ou antes de iniciar a inferência) fica gravado no
estado. Uma verificação LIVRE depois não o remove; com ele, nenhuma restauração
automática sobe a produção e nenhuma inferência inicia. Só a recuperação do
coordenador o remove (e isso fica no histórico).

Desligamento confirmado: código de retorno do `systemctl stop`, estado de cada unidade
(inactive ou failed) e nenhum PID que estava no cgroup delas ainda na 5090.

Travas (flock), sempre nesta ordem: `janela.lock` durante toda a janela (duas janelas
nunca rodam juntas); `restauracao.lock` para R5+R6+R7 e para a ação da vigia depois da
restauração (um caminho de cada vez); `operacoes.lock` para o R2, iniciar inferência e
cancelar (a recuperação espera um R2 em curso terminar, e depois do cancelamento nada
experimental inicia); `estado.lock` para cada leitura-modificação-escrita do estado.

Vigia durante a recuperação: no R5 verifica no modo `experimento`, no R6 no modo
`restauracao`; com conflito, só grava o impedimento (quem está recuperando confere o
impedimento e a exclusividade antes de cada subida e durante a espera, e desfaz o que
subiu). Assim vigia, guarda e fluxo principal nunca fazem transições incompatíveis.

Unidades (systemd --user, transitórias, `Restart=no`):
- inferência: `pegasus-exp-*`; o R5 para só estas e confirma o encerramento;
- supervisão: `pegasus-sup-janela` (este script), `pegasus-sup-vigia`,
  `pegasus-sup-guarda` (timer do homem morto); as duas últimas precisam estar ativas
  antes de a produção ser desligada, e só param no R8.

O R6 não usa o `pegasus-ligar` (inspeção do script: ele sempre sobe a busca e sobe
vLLM e API juntos); sobe, na ordem, só as unidades que estavam ativas no R0, com o
código de retorno de cada uma conferido. Nada aqui age sobre o SciTech Ear.

Uso (só no B, com autorização):
    python -m scripts.janela janela --roteiro modulo:funcao --duracao-min 180 \\
        [--aceitar-revisao-nao-comprovada] \\
        --turno-de-teste /caminho/python -m scripts.cliente_ws pergunta.wav
    python -m scripts.janela restaurar --automatico --motivo guarda --janela ID
    python -m scripts.janela restaurar --coordenador --janela ID
    python -m scripts.janela vigia --janela ID
"""

import argparse
import contextlib
import fcntl
import importlib
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from scripts.comum import (
    EXP,
    PREFIXO_INFERENCIA,
    PREFIXO_SUPERVISAO,
    PRODUCAO,
    UNIDADES_PRODUCAO,
    Executor,
    executar,
    unidade_experimental,
)
from scripts.exclusividade import (
    Estado,
    Indeterminado,
    Resultado,
    cgroup_da_unidade,
    codigo_coerente,
    ler_cgroup,
    pids_das_unidades,
    processos_na_5090,
    verificar_exclusividade,
)

CONFIG = Path.home() / ".config"
LLM_ENV = CONFIG / "robo-pegasus" / "llm.env"
PEGASUS_ENV = CONFIG / "robo-pegasus" / "pegasus.env"
UNIDADES_USUARIO = CONFIG / "systemd" / "user"
TURNOS = Path.home() / ".local" / "state" / "robo-pegasus" / "turnos.jsonl"
URL_STATUS = "http://127.0.0.1:8100/status"
URL_MODELOS = "http://127.0.0.1:8101/v1/models"
URL_SAUDE_LLM = "http://127.0.0.1:8101/health"
BIN = Path.home() / ".local" / "bin"

ORDEM_SUBIDA = ("pegasus-busca", "pegasus-llm", "pegasus-api")
ORDEM_PARADA = tuple(reversed(ORDEM_SUBIDA))
INTERVALO_VIGIA_S = 30
FOLGA_GUARDA_S = 15 * 60
LIMITE_SAIDA_S = 60
LIMITE_ATIVA_S = 10 * 60
LIMITE_COMANDO_S = 120
# Correção do ciclo A (parecer de b5aae08): o R7 espera a prontidão da produção (vLLM
# carregado, LLM disponível na API, unidades estáveis) por até 180 s no total, com o
# relógio monotônico e cada consulta limitada pelo tempo que resta.
LIMITE_PRONTIDAO_S = 180
CONSULTA_MAX_S = 5
INTERVALO_PRONTIDAO_S = 5

RESTAURADA = "restaurada"
RESTAURACAO_NAO_VALIDADA = "restauracao_nao_validada"
NAO_RESTAURADA = "nao_restaurada"
DESLIGADA_POR_CONFLITO = "desligada_por_conflito"
DESLIGAMENTO_NAO_CONFIRMADO = "desligamento_nao_confirmado"
MANTIDA_DESLIGADA = "mantida_desligada"
CANCELADA_ANTES = "cancelada_antes"
ABORTADA_ANTES = "abortada_antes"
TERMINAIS = frozenset(
    {
        RESTAURADA,
        RESTAURACAO_NAO_VALIDADA,
        NAO_RESTAURADA,
        DESLIGADA_POR_CONFLITO,
        DESLIGAMENTO_NAO_CONFIRMADO,
        MANTIDA_DESLIGADA,
        CANCELADA_ANTES,
        ABORTADA_ANTES,
    }
)
# Só o coordenador tira a janela destes terminais; com um deles, nenhuma janela nova.
RECUSADOS = frozenset(
    {
        NAO_RESTAURADA,
        RESTAURACAO_NAO_VALIDADA,
        DESLIGADA_POR_CONFLITO,
        DESLIGAMENTO_NAO_CONFIRMADO,
    }
)
PARADAS = ("inactive", "failed")
EM_TRANSICAO = ("activating", "deactivating", "reloading", "refreshing")
# P1 (parecer da E2): sem isto o systemd usa AccuracySec=1min e a guarda de 60 s
# disparou aos 87,5 s. Com 1 s, a tolerância experimental é de 2 s (não é tempo real).
PRECISAO_TIMER = "--timer-property=AccuracySec=1s"
_SNAPSHOT = re.compile(r"/snapshots/([0-9a-f]{40})(?:/|['\"\s,}]|$)")
# P4 (checkpoint B): `--revision <commit>` aparece nos argumentos como 'revision': '<sha>'.
_REVISAO = re.compile(r"['\"]revision['\"]\s*:\s*['\"]([0-9a-f]{40})['\"]")
_REVISAO_TOKENIZER = re.compile(r"['\"]tokenizer_revision['\"]\s*:\s*['\"]([^'\"]*)['\"]")
AUTOMATICO = "automatico"
COORDENADOR = "coordenador"


class Interrompida(Exception):
    """SIGTERM/SIGINT durante a janela: vai ao `finally`, que faz R5 a R8."""


class Cancelada(Exception):
    """A operação experimental foi cancelada: nada mais inicia."""


class JanelaOcupada(Exception):
    """Outra janela está rodando (ou a anterior não foi encerrada)."""


class EstadoInconsistente(Exception):
    """O estado persistido não é o desta janela."""


def opcoes_timer(segundos: int) -> list[str]:
    """Opções do `systemd-run` para um timer transitório (guarda e E2)."""
    return [f"--on-active={segundos}s", PRECISAO_TIMER]


def pid_vivo(pid: int) -> bool:
    """O processo existe (só a existência de /proc/PID; nada é lido dele)."""
    return Path(f"/proc/{pid}").exists()


@dataclass
class Ambiente:
    """O que a janela usa do sistema. Os testes trocam tudo por falsos."""

    executor: Executor = executar
    verificar: Callable[[str], Resultado] | None = None
    dormir: Callable[[float], None] = time.sleep
    agora: Callable[[], float] = time.monotonic  # intervalos e prazos
    relogio: Callable[[], float] = time.time  # datas nos registros
    exp: Path = EXP
    producao: Path = PRODUCAO
    # Diretório de trabalho e interpretador das unidades transitórias (explícitos).
    diretorio: Path = EXP / "repo" / "experimentos" / "selecao_llm"
    python: str = sys.executable
    ler_cgroup: Callable[[str], set[int]] = ler_cgroup
    pid_vivo: Callable[[int], bool] = pid_vivo
    turnos: Path = TURNOS
    eventos: list[str] = field(default_factory=list)
    _eventos_trava: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        if self.verificar is None:
            self.verificar = lambda modo: verificar_exclusividade(self.executor, modo)

    def evento(self, texto: str) -> None:
        with self._eventos_trava:
            self.eventos.append(texto)

    def rodar(self, comando: list[str], limite_s: float = LIMITE_COMANDO_S) -> tuple[int, str]:
        """Executa e devolve (código, saída); timeout ou erro viram código -1."""
        self.evento(" ".join(comando))
        try:
            return self.executor(comando, limite_s)
        except (TimeoutError, OSError) as e:
            self.evento(f"  falhou: {type(e).__name__}")
            return -1, ""

    @property
    def alerta(self) -> Path:
        return self.exp / "ALERTA"

    @property
    def arquivo_estado(self) -> Path:
        return self.exp / "janela_estado.json"


def _iso(amb: Ambiente) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(amb.relogio()))


def avisar(amb: Ambiente, motivo: str) -> None:
    """Aviso ao coordenador: linha no journal (saída padrão da unidade de supervisão) e
    no arquivo ALERTA. Com operador presente, ele também manda mensagem direta."""
    linha = f"{_iso(amb)} {motivo}"
    print(f"ALERTA: {linha}", flush=True)
    amb.exp.mkdir(parents=True, exist_ok=True)
    with amb.alerta.open("a", encoding="utf-8") as f:
        f.write(linha + "\n")
    amb.evento(f"ALERTA {motivo}")


# --- travas e estado persistido -----------------------------------------------------


@contextlib.contextmanager
def _flock(amb: Ambiente, nome: str, bloquear: bool = True):
    amb.exp.mkdir(parents=True, exist_ok=True)
    with (amb.exp / nome).open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if bloquear else fcntl.LOCK_NB))
        except BlockingIOError as e:
            raise JanelaOcupada(nome) from e
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def escrever_atomico(caminho: Path, dados: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(f".{caminho.name}.{os.getpid()}.{threading.get_ident()}")
    with temporario.open("w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporario, caminho)


def ler_estado(amb: Ambiente) -> dict | None:
    try:
        return json.loads(amb.arquivo_estado.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def atualizar(amb: Ambiente, janela: str, **campos) -> dict:
    """Leitura-modificação-escrita do estado, sob trava, conferindo o id da janela."""
    with _flock(amb, "estado.lock"):
        estado = ler_estado(amb)
        if estado is None or estado.get("janela") != janela:
            raise EstadoInconsistente(f"estado não é da janela {janela}")
        estado.update(campos)
        estado.setdefault("historico", []).append({"t": _iso(amb), **campos})
        escrever_atomico(amb.arquivo_estado, estado)
        return estado


def _terminal(amb: Ambiente, janela: str, terminal: str, motivo: str, **extra) -> dict:
    if terminal not in TERMINAIS:
        raise ValueError(terminal)
    return atualizar(amb, janela, fase=terminal, terminal=terminal, motivo=motivo, **extra)


def impedir(amb: Ambiente, janela: str, motivo: str) -> None:
    """Grava o impedimento de restauração automática (se ainda não há um)."""
    with _flock(amb, "estado.lock"):
        estado = ler_estado(amb)
        if estado is None or estado.get("janela") != janela:
            raise EstadoInconsistente(f"estado não é da janela {janela}")
        if estado.get("impedimento"):
            return
        estado["impedimento"] = {"t": _iso(amb), "motivo": motivo}
        estado.setdefault("historico", []).append({"t": _iso(amb), "impedimento": motivo})
        escrever_atomico(amb.arquivo_estado, estado)
    avisar(amb, f"janela {janela}: restauração automática impedida: {motivo}")


def impedimento(amb: Ambiente, janela: str) -> str | None:
    estado = ler_estado(amb) or {}
    if estado.get("janela") != janela:
        return "estado de outra janela"
    imp = estado.get("impedimento")
    return imp["motivo"] if imp else None


# --- R0: registro do estado anterior --------------------------------------------------


def _saida(amb: Ambiente, comando: list[str], limite_s: float = 30) -> str | None:
    codigo, saida = amb.rodar(comando, limite_s)
    return saida.strip() if codigo == 0 else None


def _sha256(amb: Ambiente, caminho: Path) -> str | None:
    """Só o hash (o sha256sum lê o arquivo; o conteúdo nunca passa por aqui)."""
    saida = _saida(amb, ["sha256sum", str(caminho)])
    return saida.split()[0] if saida else None


def arquivos_do_protocolo(amb: Ambiente, destino_llm: str | None) -> list[Path]:
    """Os arquivos cujo hash o R0 registra e o R6/R7 conferem (E2, §4.3, R0 e R1)."""
    arquivos = [PEGASUS_ENV, *sorted(UNIDADES_USUARIO.glob("pegasus-*.service"))]
    if destino_llm:
        arquivos.insert(0, Path(destino_llm))
    arquivos += sorted((amb.producao / "servidor" / "llm").glob("*.env"))
    arquivos.append(amb.producao / "servidor" / "scripts" / "vllm_serve.py")
    return arquivos


def hashes(amb: Ambiente, destino_llm: str | None) -> dict[str, str | None]:
    return {str(a): _sha256(amb, a) for a in arquivos_do_protocolo(amb, destino_llm)}


def estado_das_unidades(amb: Ambiente) -> dict[str, dict] | None:
    """Estado individual de cada unidade da produção (None se a consulta falhou)."""
    unidades = {}
    for unidade in UNIDADES_PRODUCAO:
        saida = _saida(
            amb,
            [
                "systemctl",
                "--user",
                "show",
                unidade,
                "--property=ActiveState",
                "--property=SubState",
                "--property=MainPID",
                "--property=ActiveEnterTimestamp",
            ],
        )
        if saida is None:
            return None
        valores = dict(linha.split("=", 1) for linha in saida.splitlines() if "=" in linha)
        if "ActiveState" not in valores:
            return None
        unidades[unidade] = valores
    return unidades


_INVOCACAO = re.compile(r"[0-9a-f]{32}")


def log_da_execucao(amb: Ambiente, unidade: str, padrao: str) -> str | None:
    """As linhas do log da execução **atual** da unidade (InvocationID) que casam com o
    padrão. Um número fixo de linhas não serve: o aquecimento do cache escreve no log a
    cada 60 s, e a linha da subida fica centenas de milhares de linhas para trás
    (achado da preparação da 1ª janela, 2026-12-21)."""
    invocacao = (
        _saida(amb, ["systemctl", "--user", "show", unidade, "--property=InvocationID", "--value"])
        or ""
    ).strip()
    if not _INVOCACAO.fullmatch(invocacao):
        return None
    comando = ["journalctl", "--user", "-u", unidade, f"_SYSTEMD_INVOCATION_ID={invocacao}"]
    return _saida(amb, [*comando, "-o", "cat", "-g", padrao], 60)


def args_do_vllm(amb: Ambiente) -> str | None:
    """A linha "non-default args" da execução atual do pegasus-llm."""
    saida = log_da_execucao(amb, "pegasus-llm", "non-default args")
    if not saida:
        return None
    linhas = [linha for linha in saida.splitlines() if "non-default args" in linha]
    return linhas[-1].split("non-default args", 1)[1].strip(" :") if linhas else None


def modelo_carregado(amb: Ambiente) -> dict | None:
    """O modelo que o vLLM da produção diz ter carregado (id e caminho)."""
    saida = _saida(amb, ["curl", "-s", "--max-time", "5", URL_MODELOS])
    try:
        dados = json.loads(saida or "")["data"][0]
        return {"id": dados.get("id"), "root": dados.get("root")}
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def refs_dos_modelos(amb: Ambiente) -> dict[str, str]:
    refs = {}
    for ref in sorted((amb.producao / "modelos" / "hub").glob("models--*/refs/main")):
        with contextlib.suppress(OSError):
            refs[ref.parent.parent.name] = ref.read_text().strip()
    return refs


def status_da_api(amb: Ambiente, limite_s: int = CONSULTA_MAX_S) -> dict | None:
    saida = _saida(amb, ["curl", "-s", "--max-time", str(limite_s), URL_STATUS], limite_s + 2)
    try:
        return json.loads(saida or "")
    except ValueError:
        return None


def _processos(amb: Ambiente) -> list[dict] | None:
    try:
        return processos_na_5090(amb.executor)
    except Indeterminado:
        return None


def registrar_estado(amb: Ambiente) -> dict:
    """R0. Campos None são os que não puderam ser obtidos."""
    destino_llm = _saida(amb, ["readlink", "-f", str(LLM_ENV)])
    unidades = estado_das_unidades(amb)
    ativas = [u for u, v in (unidades or {}).items() if v["ActiveState"] == "active"]
    return {
        "t": _iso(amb),
        "git_head": _saida(amb, ["git", "-C", str(amb.producao), "rev-parse", "HEAD"]),
        "git_status": _saida(amb, ["git", "-C", str(amb.producao), "status", "--porcelain"]),
        "llm_env": destino_llm,
        "sha256": hashes(amb, destino_llm),
        "unidades": unidades,
        "ativas": ativas,
        "api": status_da_api(amb) if "pegasus-api" in ativas else None,
        "args_vllm": args_do_vllm(amb) if "pegasus-llm" in ativas else None,
        "modelo": modelo_carregado(amb) if "pegasus-llm" in ativas else None,
        "refs_modelos": refs_dos_modelos(amb),
        "processos_5090": _processos(amb),
    }


def _r0_com_revisao(r0: dict) -> dict:
    r0["revisao_modelo"] = revisao_do_modelo(r0) if "pegasus-llm" in r0["ativas"] else None
    return r0


def revisao_do_modelo(r0: dict) -> dict:
    """A revisão do modelo carregado só é comprovada se o vLLM o abriu por um caminho
    de snapshot (`.../snapshots/<sha>`), visto no `root` do /v1/models ou nos argumentos
    do log, ou com `--revision` igual a um commit de 40 dígitos (P4). Carregado pelo
    nome do repositório, o `refs/main` pode ter mudado depois da subida, e a revisão
    fica sem prova (5º parecer: decisão do coordenador)."""
    for fonte, texto in (
        ("root", (r0.get("modelo") or {}).get("root")),
        ("args", r0.get("args_vllm")),
    ):
        if texto and (m := _SNAPSHOT.search(texto)):
            return {"revisao": m.group(1), "comprovada": True, "fonte": fonte}
    # P4: o vLLM aberto pelo nome do repositório com `--revision <commit de 40 dígitos>`
    # carrega pesos, configuração e tokenizer desse snapshot (o tokenizer segue a revisão
    # do modelo, salvo um `--tokenizer-revision` diferente, que deixa sem prova).
    args = r0.get("args_vllm") or ""
    if m := _REVISAO.search(args):
        t = _REVISAO_TOKENIZER.search(args)
        if t is None or t.group(1) == m.group(1):
            return {"revisao": m.group(1), "comprovada": True, "fonte": "args_revision"}
    return {"revisao": None, "comprovada": False, "fonte": None}


def r0_incompleto(r0: dict) -> list[str]:
    """Campos do R0 sem os quais a restauração não seria fiel."""
    faltam = [k for k in ("git_head", "llm_env", "unidades", "processos_5090") if r0[k] is None]
    faltam += [f"sha256:{a}" for a, h in r0["sha256"].items() if h is None]
    if "pegasus-llm" in r0["ativas"]:
        faltam += [k for k in ("args_vllm", "modelo") if r0[k] is None]
    if "pegasus-api" in r0["ativas"] and r0["api"] is None:
        faltam.append("api")
    return faltam


# --- unidades experimentais ------------------------------------------------------------


def _estados(amb: Ambiente, prefixo: str) -> dict[str, str] | None:
    """ActiveState das unidades carregadas com o prefixo (None se a consulta falhou)."""
    codigo, saida = amb.rodar(
        ["systemctl", "--user", "list-units", f"{prefixo}*", "--plain", "--no-legend", "--all"],
        30,
    )
    if codigo != 0:
        return None
    estados = {}
    for linha in saida.splitlines():
        partes = linha.split()
        if len(partes) >= 3:
            estados[partes[0]] = partes[2]
    return estados


def _transitoria(amb: Ambiente, nome: str) -> list[str]:
    """Início comum das unidades transitórias: sem reinício, diretório de trabalho e
    variáveis explícitos (o resto do ambiente do usuário não é herdado pelo systemd)."""
    return [
        "systemd-run",
        "--user",
        "--unit",
        nome,
        "--collect",
        "--property=Restart=no",
        f"--working-directory={amb.diretorio}",
        f"--setenv=PEGASUS_EXP={amb.exp}",
        f"--setenv=PEGASUS_PRODUCAO={amb.producao}",
    ]


def iniciar_inferencia(
    amb: Ambiente, janela: str, nome: str, comando: list[str], ambiente: Path | None = None
) -> None:
    """Inicia uma unidade de inferência experimental, só se (sob a mesma trava do
    cancelamento): a janela está no experimento, sem cancelamento nem impedimento; as
    unidades da produção estão paradas; e uma verificação nova dá LIVRE."""
    if not nome.startswith(PREFIXO_INFERENCIA):
        raise ValueError(f"unidade de inferência fora do prefixo: {nome}")
    if not comando or not os.path.isabs(comando[0]):
        raise ValueError("o comando da inferência precisa de caminho absoluto")
    with _flock(amb, "operacoes.lock"):
        estado = ler_estado(amb)
        if (
            estado is None
            or estado.get("janela") != janela
            or estado.get("cancelada")
            or estado.get("impedimento")
            or estado.get("fase") != "experimento"
        ):
            raise Cancelada(nome)
        producao = estados_individuais(amb, UNIDADES_PRODUCAO)
        if producao is None or any(e not in PARADAS for e in producao.values()):
            raise Cancelada(f"{nome}: produção não confirmada parada ({producao})")
        verificacao = amb.verificar("experimento")
        if verificacao.estado != Estado.LIVRE:
            impedir(amb, janela, f"antes de {nome}: {verificacao.estado} {verificacao.motivos}")
            raise Cancelada(f"{nome}: verificação {verificacao.estado}")
        run = _transitoria(amb, nome)
        if ambiente is not None:
            run.append(f"--property=EnvironmentFile={ambiente}")
        codigo, _ = amb.rodar([*run, "--", *comando], 30)
        if codigo != 0:
            raise RuntimeError(f"{nome} não iniciou (código {codigo})")


def cancelar(amb: Ambiente, janela: str, motivo: str) -> None:
    """Grava o cancelamento já (o R2 em curso e as inicializações o veem ao terminar) e
    depois espera a trava de operações: quando volta, nenhuma inicialização está em
    curso e nenhuma outra começa."""
    with _flock(amb, "estado.lock"):
        estado = ler_estado(amb)
        if estado is not None and estado.get("janela") == janela and not estado.get("cancelada"):
            estado["cancelada"] = motivo
            estado.setdefault("historico", []).append({"t": _iso(amb), "cancelada": motivo})
            escrever_atomico(amb.arquivo_estado, estado)
    with _flock(amb, "operacoes.lock"):
        pass


def limpar_inferencia(amb: Ambiente) -> tuple[bool, str]:
    """R5: para as unidades de inferência uma a uma e confirma o encerramento (cada uma
    parada ou descarregada, nenhum PID delas vivo nem na 5090) e, no fim, a ausência de
    unidades `pegasus-exp-*` carregadas."""
    with _flock(amb, "operacoes.lock"):
        antes = _estados(amb, PREFIXO_INFERENCIA)
        if antes is None:
            return False, "não foi possível listar as unidades experimentais"
        if not antes:
            if _processos(amb) is None:
                return False, "consulta da GPU falhou"
            return True, "ok"
        # P2: uma a uma, pelo nome exato (antes: `stop pegasus-exp-*` e só a listagem).
        ok, por_que = parar_transitorias(amb, sorted(antes))
        if not ok:
            return False, por_que
        return ausencia_confirmada(amb, PREFIXO_INFERENCIA)


def ausencia_confirmada(
    amb: Ambiente, prefixo: str, limite_s: float = LIMITE_SAIDA_S
) -> tuple[bool, str]:
    """Fim do R5 (checkpoint B): nenhuma unidade com o prefixo continua carregada. As
    transitórias têm `--collect` e somem depois do stop; uma que continue listada (mesmo
    parada) além do prazo, ou a listagem que falha, bloqueia o R6."""
    fim = amb.agora() + limite_s
    while True:
        restantes = _estados(amb, prefixo)
        if restantes == {}:
            return True, "ok"
        if amb.agora() >= fim:
            if restantes is None:
                return False, "não foi possível listar as unidades experimentais depois do R5"
            return False, f"unidades experimentais ainda carregadas: {restantes}"
        amb.dormir(1)


# --- R2 e R6 ----------------------------------------------------------------------------


def estados_individuais(amb: Ambiente, unidades: Iterable[str]) -> dict[str, str] | None:
    """Estado de cada unidade pelo `is-active` (None se a saída não é confiável)."""
    unidades = list(unidades)
    codigo, saida = amb.rodar(["systemctl", "--user", "is-active", *unidades], 30)
    linhas = [linha.strip() for linha in saida.splitlines()]
    if codigo not in (0, 3) or len(linhas) != len(unidades) or not all(linhas):
        return None
    if not codigo_coerente(codigo, linhas):
        return None
    return dict(zip(unidades, linhas, strict=True))


def estado_transitoria(amb: Ambiente, unidade: str) -> str:
    """Estado de uma unidade transitória pelo nome exato (P2): `descarregada`
    (not-found e inactive), `parada` (carregada, inactive ou failed), `ativa`,
    `em_transicao` ou `desconhecido` (consulta com erro ou timeout, campos ausentes ou
    combinação inesperada)."""
    if not unidade_experimental(unidade):
        raise ValueError(f"não é unidade transitória: {unidade}")
    codigo, saida = amb.rodar(
        ["systemctl", "--user", "show", unidade, "--property=LoadState", "--property=ActiveState"],
        30,
    )
    if codigo != 0:
        return "desconhecido"
    p = dict(linha.split("=", 1) for linha in saida.splitlines() if "=" in linha)
    carga, ativo = p.get("LoadState"), p.get("ActiveState")
    if carga == "not-found" and ativo == "inactive":
        return "descarregada"
    if carga == "loaded":
        if ativo in PARADAS:
            return "parada"
        if ativo == "active":
            return "ativa"
        if ativo in EM_TRANSICAO:
            return "em_transicao"
    return "desconhecido"


def _pids_transitoria(amb: Ambiente, unidade: str) -> set[int]:
    """PIDs do cgroup de uma unidade transitória (timers não têm). Consulta com erro,
    saída sem o campo ControlGroup, cgroup que não é o da unidade ou ilegível levantam
    Indeterminado. ControlGroup vazio só vale com a unidade descarregada ou parada
    (checkpoint B): vazio numa unidade ativa, em transição ou num estado desconhecido
    também levanta Indeterminado, como em `pids_das_unidades`."""
    if unidade.endswith(".timer"):
        return set()
    codigo, saida = amb.rodar(
        [
            "systemctl",
            "--user",
            "show",
            unidade,
            "--property=ControlGroup",
            "--property=LoadState",
            "--property=ActiveState",
        ],
        30,
    )
    if codigo != 0:
        raise Indeterminado(f"{unidade}: systemctl show saiu com o código {codigo}")
    p = dict(linha.split("=", 1) for linha in saida.splitlines() if "=" in linha)
    if "ControlGroup" not in p:
        raise Indeterminado(f"{unidade}: saída do systemctl show sem ControlGroup")
    cgroup = p["ControlGroup"]
    if not cgroup:
        carga, ativo = p.get("LoadState"), p.get("ActiveState")
        descarregada = carga == "not-found" and ativo == "inactive"
        if descarregada or (carga == "loaded" and ativo in PARADAS):
            return set()
        raise Indeterminado(f"{unidade}: sem cgroup com LoadState={carga} ActiveState={ativo}")
    if not cgroup_da_unidade(unidade.removesuffix(".service"), cgroup):
        raise Indeterminado(f"{unidade}: cgroup que não é o dela: {cgroup}")
    return amb.ler_cgroup(cgroup)


def parar_transitorias(
    amb: Ambiente, unidades: Iterable[str], limite_s: float = LIMITE_SAIDA_S
) -> tuple[bool, str]:
    """Para unidades transitórias (`pegasus-exp-*`, `pegasus-sup-*`) uma a uma, pelo
    nome exato, e confirma cada uma (P2, parecer da E2):

    - `stop` com código 0: a unidade tem de ficar parada ou descarregada;
    - código 5 (unidade não carregada): só com a conferência independente mostrando a
      unidade descarregada (o systemd descarrega as transitórias com `--collect` e os
      timers depois do disparo);
    - outro código, timeout, estado desconhecido, inconsistente (ativa depois do stop,
      carregada com código 5) ou em transição além do prazo: falha.

    Depois, nenhum PID que estava nos cgroups delas pode seguir vivo nem na 5090. As
    unidades da produção nunca passam por aqui (`parar_confirmado`)."""
    unidades = list(unidades)
    for u in unidades:
        if not unidade_experimental(u):
            raise ValueError(f"não é unidade transitória: {u}")
    pids: set[int] = set()
    try:
        for u in unidades:
            pids |= _pids_transitoria(amb, u)
    except Indeterminado as e:
        return False, f"PIDs antes da parada: {e}"
    motivos = []
    for u in unidades:
        codigo, _ = amb.rodar(["systemctl", "--user", "stop", u], 60)
        if codigo not in (0, 5):
            motivos.append(f"{u}: stop saiu com o código {codigo}")
            continue
        aceitos = ("parada", "descarregada") if codigo == 0 else ("descarregada",)
        fim = amb.agora() + limite_s
        while True:
            estado = estado_transitoria(amb, u)
            if estado in aceitos:
                break
            if estado != "em_transicao" or amb.agora() >= fim:
                motivos.append(f"{u}: stop com o código {codigo} e estado {estado}")
                break
            amb.dormir(1)
    if motivos:
        return False, "; ".join(motivos)
    fim = amb.agora() + limite_s
    while True:
        processos = _processos(amb)
        vivos = {p for p in pids if amb.pid_vivo(p)}
        na_gpu = set() if processos is None else pids & {p["pid"] for p in processos}
        if processos is not None and not vivos and not na_gpu:
            return True, "ok"
        if amb.agora() >= fim:
            if processos is None:
                return False, "consulta da GPU falhou"
            return False, f"processos remanescentes: {sorted(vivos | na_gpu)}"
        amb.dormir(2)


def _ativas(amb: Ambiente, unidades: Iterable[str]) -> bool | None:
    """True se todas estão ativas; False se alguma não está; None se não se sabe."""
    estados = estados_individuais(amb, unidades)
    return None if estados is None else all(e == "active" for e in estados.values())


def parar_confirmado(amb: Ambiente, unidades: Iterable[str]) -> tuple[bool, str]:
    """Para unidades da produção e confirma: código 0, cada unidade inactive ou failed
    e nenhum dos PIDs que estavam no cgroup delas ainda na 5090 (5º parecer)."""
    unidades = [u for u in ORDEM_PARADA if u in set(unidades)]
    if not unidades:
        return True, "nada a parar"
    try:
        pids: set[int] | None = pids_das_unidades(amb.executor, unidades, amb.ler_cgroup)
    except Indeterminado as e:
        amb.evento(f"PIDs antes da parada: {e}")
        pids = None
    codigo, _ = amb.rodar(["systemctl", "--user", "stop", *unidades])
    fim = amb.agora() + LIMITE_SAIDA_S
    while True:
        estados = estados_individuais(amb, unidades)
        paradas = estados is not None and all(e in PARADAS for e in estados.values())
        processos = _processos(amb)
        fora = (
            pids is not None and processos is not None and not pids & {p["pid"] for p in processos}
        )
        if codigo == 0 and paradas and fora:
            return True, "ok"
        if codigo != 0 or amb.agora() >= fim:
            break
        amb.dormir(2)
    motivos = []
    if codigo != 0:
        motivos.append(f"systemctl stop saiu com o código {codigo}")
    if not paradas:
        motivos.append(f"estados: {estados}")
    if pids is None:
        motivos.append("PIDs das unidades desconhecidos")
    elif not fora:
        motivos.append("processos ainda na 5090 ou consulta da GPU falhou")
    return False, "; ".join(motivos)


def desligar_producao(amb: Ambiente, r0: dict | None = None) -> tuple[bool, str]:
    """R2: para as três unidades da produção (equivalente ao pegasus-desligar) com o
    desligamento confirmado."""
    return parar_confirmado(amb, UNIDADES_PRODUCAO)


def integridade_do_r0(amb: Ambiente, r0: dict) -> list[str]:
    """O que mudou desde o R0: destino do llm.env, hashes, checkout e refs dos modelos
    (conferido antes da subida, não só no R7)."""
    destino = _saida(amb, ["readlink", "-f", str(LLM_ENV)])
    mudou = [] if destino == r0["llm_env"] else ["llm.env"]
    agora = hashes(amb, destino)
    mudou += sorted(
        a for a in set(agora) | set(r0["sha256"]) if agora.get(a) != r0["sha256"].get(a)
    )
    if _saida(amb, ["git", "-C", str(amb.producao), "rev-parse", "HEAD"]) != r0["git_head"]:
        mudou.append("git_head")
    status = _saida(amb, ["git", "-C", str(amb.producao), "status", "--porcelain"])
    if status != r0["git_status"]:
        mudou.append("git_status")
    if refs_dos_modelos(amb) != r0["refs_modelos"]:
        mudou.append("refs_modelos")
    return mudou


def _conflito_agora(amb: Ambiente, janela: str) -> str | None:
    """Impedimento gravado ou verificação não LIVRE (que vira impedimento)."""
    if motivo := impedimento(amb, janela):
        return f"impedimento: {motivo}"
    verificacao = amb.verificar("restauracao")
    if verificacao.estado != Estado.LIVRE:
        motivo = f"verificação {verificacao.estado}: {verificacao.motivos}"
        impedir(amb, janela, f"R6: {motivo}")
        return motivo
    return None


def _desfazer(
    amb: Ambiente, janela: str, iniciadas: list[str], terminal: str, motivo: str
) -> tuple[str, str]:
    ok, por_que = parar_confirmado(amb, iniciadas)
    if not ok:
        impedir(amb, janela, f"desligamento não confirmado: {por_que}")
        return DESLIGAMENTO_NAO_CONFIRMADO, f"{motivo}; desligamento não confirmado: {por_que}"
    return terminal, motivo


def restaurar(amb: Ambiente, janela: str, r0: dict) -> tuple[str, str]:
    """R6 (sob a trava de restauração, depois do R5 confirmado). Devolve o terminal e o
    motivo. Exclusividade e impedimento conferidos antes de cada subida e durante a
    espera; com conflito, para o que subiu, com a parada confirmada."""
    if motivo := impedimento(amb, janela):
        return DESLIGADA_POR_CONFLITO, f"impedimento: {motivo}"
    verificacao = amb.verificar("restauracao")
    if verificacao.estado != Estado.LIVRE:
        motivo = f"verificação {verificacao.estado}: {verificacao.motivos}"
        impedir(amb, janela, f"R6: {motivo}")
        return NAO_RESTAURADA, motivo
    ativas = [u for u in ORDEM_SUBIDA if u in r0["ativas"]]
    if not ativas:
        return MANTIDA_DESLIGADA, "nenhuma unidade estava ativa no R0"
    if mudou := integridade_do_r0(amb, r0):
        return NAO_RESTAURADA, f"arquivos diferentes do R0: {mudou}"
    iniciadas: list[str] = []
    for unidade in ativas:
        if motivo := _conflito_agora(amb, janela):
            return _desfazer(amb, janela, iniciadas, DESLIGADA_POR_CONFLITO, motivo)
        codigo, _ = amb.rodar(["systemctl", "--user", "start", unidade], LIMITE_ATIVA_S)
        iniciadas.append(unidade)
        if codigo != 0:
            return _desfazer(
                amb, janela, iniciadas, NAO_RESTAURADA, f"{unidade} não iniciou (código {codigo})"
            )
    fim = amb.agora() + LIMITE_ATIVA_S
    while True:
        if motivo := _conflito_agora(amb, janela):
            return _desfazer(
                amb, janela, iniciadas, DESLIGADA_POR_CONFLITO, f"durante a subida: {motivo}"
            )
        if _ativas(amb, iniciadas):
            break
        if amb.agora() >= fim:
            return _desfazer(
                amb, janela, iniciadas, NAO_RESTAURADA, "as unidades não ficaram ativas no prazo"
            )
        amb.dormir(5)
    if motivo := _conflito_agora(amb, janela):
        return _desfazer(
            amb, janela, iniciadas, DESLIGADA_POR_CONFLITO, f"depois da subida: {motivo}"
        )
    return RESTAURADA, "ok"


# --- R7 --------------------------------------------------------------------------------


_SESSAO = re.compile(r"sessão ([0-9a-f]+)")


def _turno_registrado(amb: Ambiente, sessao: str) -> bool | None:
    """O turno do R7 está no turnos.jsonl com a sessão que o cliente abriu, "teste": true
    e tipo "turno" (None se o arquivo não pôde ser lido)."""
    try:
        linhas = amb.turnos.read_text(encoding="utf-8").splitlines()[-500:]
    except OSError:
        return None
    for linha in reversed(linhas):
        try:
            registro = json.loads(linha)
        except ValueError:
            continue
        if registro.get("sessao") == sessao and registro.get("teste"):
            return registro.get("tipo") == "turno"
    return False


class ConflitoNoR7(Exception):
    """Impedimento ou exclusividade não LIVRE durante a prontidão ou o turno do R7."""


def _sem_conflito(amb: Ambiente, janela: str | None) -> None:
    if janela is not None and (motivo := _conflito_agora(amb, janela)):
        raise ConflitoNoR7(motivo)


def _limite_da_consulta(amb: Ambiente, fim: float) -> int | None:
    """Prazo de uma consulta: até CONSULTA_MAX_S, nunca além do prazo global (None se
    não sobra nem 1 s)."""
    restante = fim - amb.agora()
    return None if restante < 1 else int(min(CONSULTA_MAX_S, restante))


def saude_do_llm(amb: Ambiente, limite_s: int = CONSULTA_MAX_S) -> bool:
    """/health do vLLM da produção respondeu 200."""
    comando = ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time"]
    _, saida = amb.rodar([*comando, str(limite_s), URL_SAUDE_LLM], limite_s + 2)
    return (saida or "").strip() == "200"


def identidade(amb: Ambiente, unidades: Iterable[str]) -> dict[str, dict] | None:
    """ActiveState, MainPID e NRestarts de cada unidade (None se a consulta falhou)."""
    resultado = {}
    for unidade in unidades:
        saida = _saida(
            amb,
            [
                "systemctl",
                "--user",
                "show",
                unidade,
                "--property=ActiveState",
                "--property=MainPID",
                "--property=NRestarts",
            ],
        )
        if saida is None:
            return None
        valores = dict(linha.split("=", 1) for linha in saida.splitlines() if "=" in linha)
        if not {"ActiveState", "MainPID", "NRestarts"} <= set(valores):
            return None
        resultado[unidade] = {k: valores[k] for k in ("ActiveState", "MainPID", "NRestarts")}
    return resultado


def estaveis(base: dict | None, atual: dict | None) -> bool | None:
    """Todas ativas, com o mesmo MainPID e o mesmo NRestarts da base (tomada logo depois
    da subida). False também para um reinício inesperado; None se não se sabe."""
    if base is None or atual is None:
        return None
    return all(
        atual.get(u, {}).get("ActiveState") == "active"
        and atual[u]["MainPID"] == v["MainPID"]
        and atual[u]["NRestarts"] == v["NRestarts"]
        for u, v in base.items()
    )


def aguardar_prontidao(amb: Ambiente, janela: str | None, r0: dict, base: dict | None) -> dict:
    """R7, antes das checagens: espera, até LIMITE_PRONTIDAO_S no total, o /health do
    vLLM (se o pegasus-llm estava ativo no R0), o LLM disponível na API (se a API e o
    LLM estavam ativos no R0; só a API: o /status respondendo) e as unidades estáveis.
    Exclusividade e impedimento a cada volta (ConflitoNoR7). Reinício inesperado
    encerra a espera na hora: não se espera uma unidade que caiu."""
    ativas = [u for u in ORDEM_SUBIDA if u in r0["ativas"]]
    inicio = amb.agora()
    fim = inicio + LIMITE_PRONTIDAO_S
    ultimo: dict = {}

    def resultado(pronta: bool, motivo: str) -> dict:
        espera = round(amb.agora() - inicio, 1)
        return {"pronta": pronta, "motivo": motivo, "espera_s": espera, "ultimo": ultimo}

    while True:
        _sem_conflito(amb, janela)
        atual = identidade(amb, ativas)
        base = base or atual
        ultimo.update(estaveis=estaveis(base, atual), unidades=atual)
        if ultimo["estaveis"] is False:
            return resultado(False, "unidade fora do ar ou reiniciada durante a espera")
        pronto = ultimo["estaveis"] is True
        if pronto and "pegasus-llm" in ativas:
            limite = _limite_da_consulta(amb, fim)
            if limite is None:
                break
            ultimo["saude_llm"] = saude_do_llm(amb, limite)
            pronto = ultimo["saude_llm"]
        if pronto and "pegasus-api" in ativas:
            limite = _limite_da_consulta(amb, fim)
            if limite is None:
                break
            status = status_da_api(amb, limite)
            if "pegasus-llm" in ativas:
                ultimo["llm_na_api"] = bool((status or {}).get("llm", {}).get("disponivel"))
            else:
                ultimo["llm_na_api"] = status is not None
            pronto = ultimo["llm_na_api"]
        if pronto:
            _sem_conflito(amb, janela)
            return resultado(True, "ok")
        if amb.agora() >= fim:
            break
        amb.dormir(min(INTERVALO_PRONTIDAO_S, max(fim - amb.agora(), 0)))
    return resultado(False, f"produção não ficou pronta em {LIMITE_PRONTIDAO_S} s")


def estado_real(amb: Ambiente) -> dict:
    """O que está de fato no ar (registrado em todo R7, e no terminal sem validação)."""
    unidades = identidade(amb, UNIDADES_PRODUCAO)

    def ativa(u: str) -> bool:
        return unidades is None or unidades[u]["ActiveState"] == "active"

    status = status_da_api(amb) if ativa("pegasus-api") else None
    return {
        "unidades": unidades,
        "saude_llm": saude_do_llm(amb) if ativa("pegasus-llm") else False,
        "llm_na_api": None if status is None else status.get("llm", {}).get("disponivel"),
    }


def verificacao_funcional(
    amb: Ambiente,
    r0: dict,
    turno_de_teste: list[str] | None,
    janela: str | None = None,
    base: dict | None = None,
    prontidao: dict | None = None,
) -> dict:
    """R7. Cada checagem é True, False ou None (não foi possível saber). O resultado é
    "sucesso" (tudo True), "falha" (algum False) ou "inconclusivo". Só verificações do
    próprio Pegasus (o `pegasus-status` não é usado: ele roda `ps` sobre processos de
    outros projetos). Com `janela`, exclusividade e impedimento antes e depois do turno
    de teste (ConflitoNoR7); com `base`, as unidades têm de continuar estáveis até o
    fim; com `prontidao`, a espera tem de ter terminado pronta (sem ela, o turno nem
    roda: a falha já está decidida)."""
    c: dict[str, bool | None] = {}
    if prontidao is not None:
        c["pronta_no_prazo"] = prontidao["pronta"]
    c["unidades_ativas"] = _ativas(amb, [u for u in ORDEM_SUBIDA if u in r0["ativas"]])
    status = status_da_api(amb) if "pegasus-api" in r0["ativas"] else None
    if "pegasus-api" in r0["ativas"]:
        c["llm_disponivel"] = (
            None if status is None else bool(status.get("llm", {}).get("disponivel"))
        )
    if "pegasus-llm" in r0["ativas"]:
        args = args_do_vllm(amb)
        c["mesmos_args"] = None if args is None else args == r0["args_vllm"]
        modelo = modelo_carregado(amb)
        c["mesmo_modelo"] = None if modelo is None else modelo == r0["modelo"]
    c["mesmo_r0"] = not integridade_do_r0(amb, r0)
    c["so_pegasus_na_gpu"] = amb.verificar("restauracao").estado == Estado.LIVRE
    processos = _processos(amb)
    if processos is None or not r0.get("processos_5090"):
        c["memoria_ate_5pct"] = None
    else:
        antes = sum(int(p["memoria"].split()[0]) for p in r0["processos_5090"])
        depois = sum(int(p["memoria"].split()[0]) for p in processos)
        c["memoria_ate_5pct"] = abs(depois - antes) <= 0.05 * antes
    sessao = None
    if {"pegasus-llm", "pegasus-api"} <= set(r0["ativas"]):
        # Turno obrigatório quando a produção estava ativa (E2, R7 d), correlacionado
        # pela sessão que o próprio cliente abriu.
        if not turno_de_teste or (prontidao is not None and not prontidao["pronta"]):
            c["turno_de_teste"] = None
        else:
            _sem_conflito(amb, janela)
            codigo, saida = amb.rodar(turno_de_teste, 180)
            _sem_conflito(amb, janela)
            achada = _SESSAO.search(saida or "")
            sessao = achada.group(1) if achada else None
            if codigo != 0 or sessao is None:
                c["turno_de_teste"] = False
            else:
                c["turno_de_teste"] = _turno_registrado(amb, sessao)
    if base is not None:
        ativas = [u for u in ORDEM_SUBIDA if u in r0["ativas"]]
        c["unidades_estaveis"] = estaveis(base, identidade(amb, ativas))
    if any(v is False for v in c.values()):
        resultado = "falha"
    elif any(v is None for v in c.values()):
        resultado = "inconclusivo"
    else:
        resultado = "sucesso"
    return {
        "resultado": resultado,
        "checagens": c,
        "sessao_de_teste": sessao,
        "prontidao": prontidao,
        "servicos": estado_real(amb),
    }


# --- recuperação (R5 + R6 + R7) --------------------------------------------------------


def _r0(amb: Ambiente, estado: dict) -> dict:
    return json.loads(Path(estado["r0"]).read_text(encoding="utf-8"))


def recuperar(
    amb: Ambiente,
    janela: str,
    motivo: str,
    origem: str = AUTOMATICO,
    turno_de_teste: list[str] | None = None,
) -> dict:
    """Recuperação da produção por qualquer caminho. Automática: se a janela já está
    num terminal, não faz nada (nunca tenta de novo), e com impedimento não sobe a
    produção. Do coordenador: só a partir de um terminal de `RECUSADOS`; remove o
    impedimento (registrado no histórico)."""
    with _flock(amb, "restauracao.lock"):
        estado = ler_estado(amb)
        if estado is None or estado.get("janela") != janela:
            avisar(amb, f"recuperação ({motivo}) recusada: estado não é da janela {janela}")
            raise EstadoInconsistente(janela)
        terminal = estado.get("terminal")
        if origem == AUTOMATICO and terminal:
            return estado
        if origem == COORDENADOR and terminal not in RECUSADOS:
            avisar(
                amb, f"recuperação do coordenador recusada: janela em {terminal or estado['fase']}"
            )
            return estado
        if estado["fase"] == "preparacao":
            return estado  # a produção não foi tocada; quem chamou trata
        cancelar(amb, janela, motivo)  # espera um R2 ou uma inicialização em curso
        campos: dict = {
            "fase": "recuperacao",
            "etapa": "r5",
            "terminal": None,
            "origem": origem,
            "motivo": motivo,
        }
        estado = ler_estado(amb) or estado
        if origem == COORDENADOR and estado.get("impedimento"):
            campos["impedimento"] = None
            campos["impedimento_removido"] = {"por": COORDENADOR, "era": estado["impedimento"]}
        atualizar(amb, janela, **campos)
        r0 = _r0(amb, estado)
        ok, por_que = limpar_inferencia(amb)  # R5
        if not ok:
            avisar(amb, f"R5 ({motivo}): {por_que}; produção não restaurada")
            return _terminal(amb, janela, NAO_RESTAURADA, f"R5: {por_que}", origem=origem)
        atualizar(amb, janela, etapa="r6")
        terminal, por_que = restaurar(amb, janela, r0)  # R6
        if terminal not in (RESTAURADA, MANTIDA_DESLIGADA):
            avisar(amb, f"R6 ({motivo}, {origem}): {terminal}: {por_que}")
            return _terminal(amb, janela, terminal, por_que, origem=origem)
        if terminal == MANTIDA_DESLIGADA:
            return _terminal(amb, janela, terminal, por_que, origem=origem, r7=None)
        return _r7(amb, janela, r0, motivo, origem, turno_de_teste or estado.get("turno_de_teste"))


def _r7(
    amb: Ambiente,
    janela: str,
    r0: dict,
    motivo: str,
    origem: str,
    turno_de_teste: list[str] | None,
) -> dict:
    """R7 depois de um R6 com as unidades no ar. `restaurada` só com o R7 em sucesso, e
    então com o marco `producao_funcional` (fim da indisponibilidade, C13). Falha ou
    prazo: `restauracao_nao_validada`, com o estado real dos serviços e o ALERTA; a
    produção fica como está (nenhuma recuperação automática a mais). Conflito: a
    contenção de sempre, só sobre o Pegasus (para o que o R6 subiu, confirmado)."""
    atualizar(amb, janela, etapa="r7")
    ativas = [u for u in ORDEM_SUBIDA if u in r0["ativas"]]
    try:
        base = identidade(amb, ativas)
        prontidao = aguardar_prontidao(amb, janela, r0, base)
        atualizar(amb, janela, prontidao=prontidao)
        r7 = verificacao_funcional(amb, r0, turno_de_teste, janela, base, prontidao)
    except ConflitoNoR7 as e:
        terminal, por_que = _desfazer(amb, janela, ativas, DESLIGADA_POR_CONFLITO, f"R7: {e}")
        avisar(amb, f"R7 ({motivo}, {origem}): {terminal}: {por_que}")
        return _terminal(amb, janela, terminal, por_que, origem=origem, r7=None)
    if r7["resultado"] == "sucesso":
        return _terminal(
            amb, janela, RESTAURADA, "ok", origem=origem, r7=r7, producao_funcional=_iso(amb)
        )
    avisar(
        amb,
        f"R7 ({motivo}): {r7['resultado']} {r7['checagens']}; recuperação NÃO validada; "
        f"serviços: {r7['servicos']}; novas janelas bloqueadas até o coordenador",
    )
    return _terminal(
        amb, janela, RESTAURACAO_NAO_VALIDADA, f"R7 {r7['resultado']}", origem=origem, r7=r7
    )


# --- supervisão --------------------------------------------------------------------------

GUARDA = f"{PREFIXO_SUPERVISAO}guarda"
VIGIA = f"{PREFIXO_SUPERVISAO}vigia"


def iniciar_supervisao(amb: Ambiente, janela: str, duracao_min: float) -> tuple[bool, str]:
    """Guarda (timer) e vigia, com os códigos de retorno e o estado conferidos.
    Interpretador absoluto e diretório de trabalho explícito; sem GPU."""
    if not os.path.isabs(amb.python):
        raise ValueError(f"interpretador sem caminho absoluto: {amb.python}")
    script = [amb.python, "-m", "scripts.janela"]
    guarda_s = int(duracao_min * 60 + FOLGA_GUARDA_S)
    comandos = {
        GUARDA: [
            *opcoes_timer(guarda_s),
            "--",
            *script,
            "restaurar",
            "--automatico",
            "--motivo",
            "guarda",
            "--janela",
            janela,
        ],
        VIGIA: ["--", *script, "vigia", "--janela", janela],
    }
    for nome, resto in comandos.items():
        if not unidade_experimental(nome):
            raise ValueError(nome)
        codigo, _ = amb.rodar(
            [*_transitoria(amb, nome), "--setenv=CUDA_VISIBLE_DEVICES=", *resto], 30
        )
        if codigo != 0:
            return False, f"{nome} não iniciou (código {codigo})"
    if not _ativas(amb, [f"{GUARDA}.timer", VIGIA]):
        return False, "guarda ou vigia não ficaram ativas"
    return True, "ok"


def encerrar_supervisao(
    amb: Ambiente, guarda_servico: bool = True, guarda: str = GUARDA, vigia: str = VIGIA
) -> bool:
    """R8: para a guarda e a vigia e confirma que pararam (a unidade da janela termina
    com o próprio script; a guarda, quando é ela quem chama, termina sozinha). Os nomes
    só mudam na E2, que roda o R8 sobre unidades de teste."""
    if not (guarda.startswith(PREFIXO_SUPERVISAO) and vigia.startswith(PREFIXO_SUPERVISAO)):
        raise ValueError(f"unidades fora do prefixo de supervisão: {guarda}, {vigia}")
    unidades = [
        f"{guarda}.timer",
        *([f"{guarda}.service"] if guarda_servico else []),
        f"{vigia}.service",
    ]
    ok, por_que = parar_transitorias(amb, unidades)  # P2: uma a uma, nomes exatos
    if not ok:
        avisar(amb, f"R8: supervisão não confirmada parada ({por_que})")
    return ok


def caminho_da_guarda(amb: Ambiente, janela: str) -> dict:
    """Guarda (homem morto): R5 a R7 pela recuperação automática e R8 da supervisão.
    Checkpoint B: com o script da janela morto (`janela.lock` livre), registra também o
    encerramento, como o `finally` dele faria; sem isso, a janela seguinte ficava
    bloqueada por "não foi encerrada" sem caminho autorizado de saída. Com o script vivo
    (janela além do prazo), quem encerra é ele. Terminais recusados continuam
    bloqueando a próxima janela (`pendencia_anterior`)."""
    disparo = amb.relogio()
    atualizar(amb, janela, guarda_disparo=disparo)  # outra janela: EstadoInconsistente
    final = recuperar(amb, janela, "guarda", AUTOMATICO)
    parada = encerrar_supervisao(amb, guarda_servico=False)  # a guarda é este processo
    try:
        with _flock(amb, "janela.lock", bloquear=False):
            estado = ler_estado(amb)
            if (
                estado is None
                or estado.get("janela") != janela
                or not estado.get("terminal")
                or estado.get("encerrada")
            ):
                return estado or final
            final = atualizar(
                amb, janela, encerrada=True, supervisao_encerrada=parada, encerrada_por="guarda"
            )
            escrever_atomico(amb.exp / "execucoes" / janela / "relatorio_janela.json", final)
    except JanelaOcupada:
        pass  # o script da janela está vivo: o finally dele encerra
    return final


def _vigia_depois_da_restauracao(amb: Ambiente, janela: str) -> str:
    with _flock(amb, "restauracao.lock"):
        estado = ler_estado(amb)
        if estado is None or estado.get("janela") != janela:
            return "sem_janela"
        if estado.get("terminal") != RESTAURADA:
            return "terminal"
        verificacao = amb.verificar("restauracao")
        if verificacao.estado == Estado.LIVRE:
            return "livre"
        motivo = f"vigia depois da restauração: {verificacao.estado} {verificacao.motivos}"
        impedir(amb, janela, motivo)
        r0 = _r0(amb, estado)
        ok, por_que = parar_confirmado(amb, r0["ativas"])
        if ok:
            _terminal(amb, janela, DESLIGADA_POR_CONFLITO, motivo)
            avisar(amb, f"{motivo}; produção desligada")
            return "desligou_producao"
        _terminal(amb, janela, DESLIGAMENTO_NAO_CONFIRMADO, f"{motivo}; {por_que}")
        avisar(amb, f"{motivo}; desligamento NÃO confirmado: {por_que}")
        return "desligamento_nao_confirmado"


def passo_vigia(amb: Ambiente, janela: str) -> str:
    estado = ler_estado(amb)
    if estado is None or estado.get("janela") != janela:
        return "sem_janela"
    terminal = estado.get("terminal")
    if terminal == RESTAURADA:
        return _vigia_depois_da_restauracao(amb, janela)
    if terminal:
        return "terminal"  # sem nova tentativa automática
    fase = estado["fase"]
    if fase == "recuperacao":
        modo = "experimento" if estado.get("etapa") == "r5" else "restauracao"
    else:
        modo = {"experimento": "experimento", "desligando": "restauracao"}.get(fase)
    if modo is None:
        return "aguardando"
    verificacao = amb.verificar(modo)
    if verificacao.estado == Estado.LIVRE:
        return "livre"
    impedir(amb, janela, f"vigia ({fase}): {verificacao.estado} {verificacao.motivos}")
    if fase == "recuperacao":
        return "impediu"  # quem está recuperando vê o impedimento e desfaz a subida
    recuperar(amb, janela, "vigia")
    return "cancelou"


# --- janela --------------------------------------------------------------------------------


@dataclass
class Contexto:
    """O que um passo do roteiro pode fazer."""

    amb: Ambiente
    janela: str

    def iniciar(self, nome: str, comando: list[str], ambiente: Path | None = None) -> None:
        iniciar_inferencia(self.amb, self.janela, nome, comando, ambiente)

    def cancelada(self) -> bool:
        estado = ler_estado(self.amb) or {}
        return bool(estado.get("cancelada")) or estado.get("janela") != self.janela


Passo = Callable[[Contexto], None]


def novo_id(amb: Ambiente) -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime(amb.relogio())) + "-" + secrets.token_hex(3)


def pendencia_anterior(amb: Ambiente) -> str | None:
    """O que impede uma janela nova: janela anterior não encerrada, com recuperação
    pendente (terminal recusado ou impedimento) ou com supervisão ainda ativa."""
    try:
        anterior = ler_estado(amb)
    except ValueError:
        return "estado da janela anterior ilegível"
    if anterior is not None:
        nome = anterior.get("janela")
        if not anterior.get("encerrada"):
            return f"janela {nome} não foi encerrada"
        if anterior.get("terminal") in RECUSADOS:
            return f"janela {nome} em {anterior['terminal']}: recuperação do coordenador pendente"
        if anterior.get("impedimento"):
            return f"janela {nome} com impedimento: {anterior['impedimento']}"
    supervisao = _estados(amb, PREFIXO_SUPERVISAO)
    if supervisao is None:
        return "não foi possível listar as unidades de supervisão"
    vivas = {
        u: e
        for u, e in supervisao.items()
        if not u.startswith(f"{PREFIXO_SUPERVISAO}janela") and e not in PARADAS
    }
    if vivas:
        return f"supervisão anterior ainda ativa: {vivas}"
    return None


def executar_janela(
    amb: Ambiente,
    passos: Iterable[Passo],
    duracao_min: float,
    turno_de_teste: list[str] | None = None,
    janela: str | None = None,
    aceitar_revisao_nao_comprovada: bool = False,
) -> dict:
    janela = janela or novo_id(amb)
    with _flock(amb, "janela.lock", bloquear=False):
        if pendencia := pendencia_anterior(amb):
            avisar(amb, f"janela {janela} não iniciada: {pendencia}")
            raise JanelaOcupada(pendencia)
        pasta = amb.exp / "execucoes" / janela
        pasta.mkdir(parents=True, exist_ok=False)
        estado = {"janela": janela, "fase": "preparacao", "terminal": None, "historico": []}
        escrever_atomico(amb.arquivo_estado, estado)

        def encerrar_antes(terminal: str, motivo: str) -> dict:
            avisar(amb, f"janela {janela}: {terminal}: {motivo}")
            return atualizar(
                amb, janela, fase=terminal, terminal=terminal, motivo=motivo, encerrada=True
            )

        inicial = amb.verificar("inicio")
        if inicial.estado != Estado.LIVRE:
            return encerrar_antes(CANCELADA_ANTES, f"{inicial.estado} {inicial.motivos}")
        r0 = _r0_com_revisao(registrar_estado(amb))
        escrever_atomico(pasta / "r0.json", r0)
        atualizar(amb, janela, r0=str(pasta / "r0.json"), turno_de_teste=turno_de_teste)
        if faltam := r0_incompleto(r0):
            return encerrar_antes(ABORTADA_ANTES, f"R0 incompleto: {faltam}")
        if {"pegasus-llm", "pegasus-api"} <= set(r0["ativas"]) and not turno_de_teste:
            return encerrar_antes(ABORTADA_ANTES, "turno de teste do R7 não configurado")
        revisao = r0["revisao_modelo"]
        if revisao is not None and not revisao["comprovada"] and not aceitar_revisao_nao_comprovada:
            return encerrar_antes(
                ABORTADA_ANTES,
                "revisão do modelo carregado não comprovada (carregado pelo nome do "
                "repositório): decisão do coordenador necessária",
            )
        inicio_supervisao = amb.relogio()
        ok, por_que = iniciar_supervisao(amb, janela, duracao_min)
        if not ok:
            encerrar_supervisao(amb)
            return encerrar_antes(ABORTADA_ANTES, f"supervisão: {por_que}")
        # Para a conferência objetiva do ciclo B (atraso do disparo da guarda).
        atualizar(
            amb,
            janela,
            supervisao={
                "inicio": inicio_supervisao,
                "guarda_s": int(duracao_min * 60 + FOLGA_GUARDA_S),
            },
        )
        anteriores = None
        try:
            with _flock(amb, "operacoes.lock"):  # a recuperação espera o R2 terminar
                atualizar(amb, janela, fase="desligando")
                ok, por_que = desligar_producao(amb, r0)  # R2
                if not ok:
                    raise Interrompida(f"R2: {por_que}")
                atual = ler_estado(amb) or {}
                if atual.get("cancelada") or atual.get("impedimento"):
                    raise Interrompida("cancelada ou impedida durante o R2")
                if atual.get("fase") != "desligando":
                    raise Interrompida(f"fase {atual.get('fase')} depois do R2")
                atualizar(amb, janela, fase="experimento")
            ctx = Contexto(amb, janela)
            for passo in passos:
                if ctx.cancelada():
                    break
                passo(ctx)
        except (Interrompida, Cancelada) as e:
            amb.evento(f"interrompida: {e}")
        finally:
            anteriores = _ignorar_sinais()  # um segundo sinal não interrompe a recuperação
            try:
                final = recuperar(amb, janela, "fim da janela", turno_de_teste=turno_de_teste)
            except EstadoInconsistente:
                final = ler_estado(amb) or {}
            supervisao_parada = encerrar_supervisao(amb)  # R8
            final = atualizar(
                amb,
                janela,
                encerrada=True,
                supervisao_encerrada=supervisao_parada,
                eventos=list(amb.eventos),
            )
            escrever_atomico(pasta / "relatorio_janela.json", final)
            _restaurar_sinais(anteriores)
        return final


def _ignorar_sinais() -> dict:
    anteriores = {}
    with contextlib.suppress(ValueError):  # fora da thread principal não há sinais
        for s in (signal.SIGTERM, signal.SIGINT):
            anteriores[s] = signal.signal(s, signal.SIG_IGN)
    return anteriores


def _restaurar_sinais(anteriores: dict) -> None:
    for s, tratador in anteriores.items():
        signal.signal(s, tratador)


def _sinal(*_):
    raise Interrompida("sinal")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="acao", required=True)
    j = sub.add_parser("janela")
    j.add_argument("--roteiro", required=True, help="modulo:funcao que devolve os passos")
    j.add_argument("--duracao-min", type=float, required=True)
    j.add_argument(
        "--aceitar-revisao-nao-comprovada",
        action="store_true",
        help="decisão do coordenador: seguir sem prova da revisão do modelo carregado",
    )
    j.add_argument("--turno-de-teste", nargs=argparse.REMAINDER, default=None)
    r = sub.add_parser("restaurar")
    quem = r.add_mutually_exclusive_group(required=True)
    quem.add_argument("--automatico", action="store_true")
    quem.add_argument("--coordenador", action="store_true", help="recuperação autorizada")
    r.add_argument("--motivo", default="manual")
    r.add_argument("--janela", required=True)
    v = sub.add_parser("vigia")
    v.add_argument("--janela", required=True)
    args = parser.parse_args()
    amb = Ambiente()
    if args.acao == "janela":
        signal.signal(signal.SIGTERM, _sinal)
        signal.signal(signal.SIGINT, _sinal)
        modulo, funcao = args.roteiro.split(":")
        passos = getattr(importlib.import_module(modulo), funcao)()
        final = executar_janela(
            amb,
            passos,
            args.duracao_min,
            args.turno_de_teste,
            aceitar_revisao_nao_comprovada=args.aceitar_revisao_nao_comprovada,
        )
        print(json.dumps({k: final.get(k) for k in ("janela", "terminal", "motivo")}))
    elif args.acao == "restaurar":
        origem = COORDENADOR if args.coordenador else AUTOMATICO
        if args.automatico and args.motivo == "guarda":
            final = caminho_da_guarda(amb, args.janela)
        else:
            final = recuperar(amb, args.janela, args.motivo, origem)
        print(json.dumps({k: final.get(k) for k in ("janela", "terminal", "motivo")}))
    elif args.acao == "vigia":
        while passo_vigia(amb, args.janela) not in ("sem_janela",):
            estado = ler_estado(amb) or {}
            if estado.get("encerrada"):
                break
            amb.dormir(INTERVALO_VIGIA_S)


if __name__ == "__main__":
    main()
