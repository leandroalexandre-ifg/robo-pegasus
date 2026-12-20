"""Janela experimental com recuperação da produção (E2, §4.3, passos R0 a R8).

**Não executar sem a autorização do ponto de controle B.** Até lá, este módulo só é
exercitado pelos testes, com comandos simulados.

Máquina de estados, persistida em `$EXP/janela_estado.json` (escrita atômica, com o
id da janela em todo registro):

    preparacao → desligando → experimento → recuperacao → terminal

Terminais: `restaurada`, `nao_restaurada`, `desligada_por_conflito`,
`mantida_desligada` (a produção já estava desligada no R0), e, antes de desligar a
produção, `cancelada_antes` e `abortada_antes`. Depois de um terminal, nenhum caminho
automático (fim da janela, `trap`, guarda, vigia) tenta de novo: só a recuperação
**autorizada pelo coordenador** (`restaurar --coordenador`) sai de
`nao_restaurada` ou `desligada_por_conflito`. A única transição automática a partir
de um terminal é `restaurada → desligada_por_conflito` (a vigia viu conflito depois
da subida).

Travas (flock): `janela.lock` durante toda a janela (duas janelas nunca rodam
juntas); `estado.lock` para cada leitura-modificação-escrita do estado;
`restauracao.lock` para R5+R6+R7 (um caminho de cada vez); `operacoes.lock` para
iniciar inferência e cancelar (depois do cancelamento, nada experimental inicia).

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
        --turno-de-teste python -m scripts.cliente_ws pergunta.wav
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
BIN = Path.home() / ".local" / "bin"

ORDEM_SUBIDA = ("pegasus-busca", "pegasus-llm", "pegasus-api")
ORDEM_PARADA = tuple(reversed(ORDEM_SUBIDA))
INTERVALO_VIGIA_S = 30
FOLGA_GUARDA_S = 15 * 60
LIMITE_SAIDA_S = 60
LIMITE_ATIVA_S = 10 * 60
LIMITE_COMANDO_S = 120

RESTAURADA = "restaurada"
NAO_RESTAURADA = "nao_restaurada"
DESLIGADA_POR_CONFLITO = "desligada_por_conflito"
MANTIDA_DESLIGADA = "mantida_desligada"
CANCELADA_ANTES = "cancelada_antes"
ABORTADA_ANTES = "abortada_antes"
TERMINAIS = frozenset(
    {
        RESTAURADA,
        NAO_RESTAURADA,
        DESLIGADA_POR_CONFLITO,
        MANTIDA_DESLIGADA,
        CANCELADA_ANTES,
        ABORTADA_ANTES,
    }
)
# Só o coordenador tira a janela destes terminais.
RECUSADOS = frozenset({NAO_RESTAURADA, DESLIGADA_POR_CONFLITO})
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
    python: str = sys.executable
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


def args_do_vllm(amb: Ambiente) -> str | None:
    """A linha "non-default args" mais recente do log do pegasus-llm."""
    saida = _saida(amb, ["journalctl", "--user", "-u", "pegasus-llm", "-o", "cat", "-n", "2000"])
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


def status_da_api(amb: Ambiente) -> dict | None:
    saida = _saida(amb, ["curl", "-s", "--max-time", "5", URL_STATUS])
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


def iniciar_inferencia(
    amb: Ambiente, janela: str, nome: str, comando: list[str], ambiente: Path | None = None
) -> None:
    """Inicia uma unidade de inferência experimental, só se a janela está na fase de
    experimento e não foi cancelada (sob a mesma trava do cancelamento)."""
    if not nome.startswith(PREFIXO_INFERENCIA):
        raise ValueError(f"unidade de inferência fora do prefixo: {nome}")
    with _flock(amb, "operacoes.lock"):
        estado = ler_estado(amb)
        if (
            estado is None
            or estado.get("janela") != janela
            or estado.get("cancelada")
            or estado.get("fase") != "experimento"
        ):
            raise Cancelada(nome)
        run = ["systemd-run", "--user", "--unit", nome, "--collect", "--property=Restart=no"]
        if ambiente is not None:
            run.append(f"--property=EnvironmentFile={ambiente}")
        codigo, _ = amb.rodar([*run, "--", *comando], 30)
        if codigo != 0:
            raise RuntimeError(f"{nome} não iniciou (código {codigo})")


def cancelar(amb: Ambiente, janela: str, motivo: str) -> None:
    """Marca a janela como cancelada; depois disso nenhuma inferência inicia."""
    with _flock(amb, "operacoes.lock"):
        estado = ler_estado(amb)
        if estado is not None and estado.get("janela") == janela and not estado.get("cancelada"):
            atualizar(amb, janela, cancelada=motivo)


def limpar_inferencia(amb: Ambiente) -> tuple[bool, str]:
    """R5: para as unidades de inferência e confirma o encerramento (nenhuma unidade
    `pegasus-exp-*` fora de inactive/failed e nenhum PID delas na 5090)."""
    with _flock(amb, "operacoes.lock"):
        antes = _estados(amb, PREFIXO_INFERENCIA)
        if antes is None:
            return False, "não foi possível listar as unidades experimentais"
        if antes:
            codigo, _ = amb.rodar(["systemctl", "--user", "stop", f"{PREFIXO_INFERENCIA}*"])
            if codigo != 0:
                return False, f"systemctl stop pegasus-exp-* saiu com o código {codigo}"
        fim = amb.agora() + LIMITE_SAIDA_S
        while True:
            estados = _estados(amb, PREFIXO_INFERENCIA)
            vivas = (
                None
                if estados is None
                else {u: e for u, e in estados.items() if e not in ("inactive", "failed")}
            )
            processos = _processos(amb)
            if vivas == {} and processos is not None:
                return True, "ok"
            if amb.agora() >= fim:
                return False, f"inferência não encerrou: {vivas}"
            amb.dormir(2)


# --- R2 e R6 ----------------------------------------------------------------------------


def _ativas(amb: Ambiente, unidades: Iterable[str]) -> bool | None:
    """True se todas estão ativas; False se alguma não está; None se não se sabe."""
    unidades = list(unidades)
    codigo, saida = amb.rodar(["systemctl", "--user", "is-active", *unidades], 30)
    linhas = [linha.strip() for linha in saida.splitlines()]
    if codigo not in (0, 3) or len(linhas) != len(unidades):
        return None
    return all(e == "active" for e in linhas)


def _aguardar_ativas(amb: Ambiente, unidades: list[str]) -> bool:
    fim = amb.agora() + LIMITE_ATIVA_S
    while True:
        if _ativas(amb, unidades):
            return True
        if amb.agora() >= fim:
            return False
        amb.dormir(5)


def desligar_producao(amb: Ambiente, r0: dict) -> tuple[bool, str]:
    """R2: para as unidades da produção (equivalente ao pegasus-desligar, com o código
    conferido) e espera os processos delas saírem da 5090."""
    codigo, _ = amb.rodar(["systemctl", "--user", "stop", *ORDEM_PARADA])
    if codigo != 0:
        return False, f"systemctl stop da produção saiu com o código {codigo}"
    pids = {p["pid"] for p in r0.get("processos_5090") or []}
    fim = amb.agora() + LIMITE_SAIDA_S
    while True:
        processos = _processos(amb)
        if processos is not None and not pids & {p["pid"] for p in processos}:
            return True, "ok"
        if amb.agora() >= fim:
            return False, "a produção não saiu da GPU"
        amb.dormir(2)


def restaurar(amb: Ambiente, r0: dict) -> tuple[str, str]:
    """R6 (chamado sob a trava de restauração, depois do R5 confirmado). Devolve o
    terminal e o motivo."""
    verificacao = amb.verificar("restauracao")
    if verificacao.estado != Estado.LIVRE:
        return NAO_RESTAURADA, f"verificação {verificacao.estado}: {verificacao.motivos}"
    ativas = [u for u in ORDEM_SUBIDA if u in r0["ativas"]]
    if not ativas:
        return MANTIDA_DESLIGADA, "nenhuma unidade estava ativa no R0"
    destino = _saida(amb, ["readlink", "-f", str(LLM_ENV)])
    agora = hashes(amb, destino)
    if destino != r0["llm_env"] or agora != r0["sha256"]:
        mudaram = sorted(
            a for a in set(agora) | set(r0["sha256"]) if agora.get(a) != r0["sha256"].get(a)
        )
        return NAO_RESTAURADA, f"arquivos diferentes do R0: {mudaram or ['llm.env']}"
    iniciadas = []
    for unidade in ativas:
        codigo, _ = amb.rodar(["systemctl", "--user", "start", unidade], LIMITE_ATIVA_S)
        if codigo != 0:
            _parar(amb, iniciadas + [unidade])
            return NAO_RESTAURADA, f"{unidade} não iniciou (código {codigo})"
        iniciadas.append(unidade)
    ativo = _aguardar_ativas(amb, iniciadas)
    depois = amb.verificar("restauracao")
    if depois.estado != Estado.LIVRE:
        _parar(amb, iniciadas)
        return DESLIGADA_POR_CONFLITO, f"depois da subida: {depois.estado} {depois.motivos}"
    if not ativo:
        _parar(amb, iniciadas)
        return NAO_RESTAURADA, "as unidades não ficaram ativas no prazo"
    return RESTAURADA, "ok"


def _parar(amb: Ambiente, unidades: list[str]) -> bool:
    if not unidades:
        return True
    ordem = [u for u in ORDEM_PARADA if u in unidades]
    codigo, _ = amb.rodar(["systemctl", "--user", "stop", *ordem])
    if codigo != 0:
        avisar(amb, f"falha ao parar {ordem} (código {codigo})")
    return codigo == 0


# --- R7 --------------------------------------------------------------------------------


def _turno_registrado(amb: Ambiente, desde: str) -> bool | None:
    """O turno de teste do R7 aparece no turnos.jsonl, tipo "turno", com "teste": true,
    sem falha (None se o arquivo não pôde ser lido)."""
    try:
        linhas = amb.turnos.read_text(encoding="utf-8").splitlines()[-50:]
    except OSError:
        return None
    for linha in reversed(linhas):
        try:
            registro = json.loads(linha)
        except ValueError:
            continue
        if registro.get("teste") and registro.get("t", "") >= desde:
            return registro.get("tipo") == "turno"
    return False


def verificacao_funcional(amb: Ambiente, r0: dict, turno_de_teste: list[str] | None) -> dict:
    """R7. Cada checagem é True, False ou None (não foi possível saber). O resultado é
    "sucesso" (tudo True), "falha" (algum False) ou "inconclusivo"."""
    c: dict[str, bool | None] = {}
    status = status_da_api(amb)
    c["llm_disponivel"] = None if status is None else bool(status.get("llm", {}).get("disponivel"))
    args = args_do_vllm(amb)
    c["mesmos_args"] = None if args is None else args == r0["args_vllm"]
    modelo = modelo_carregado(amb)
    c["mesmo_modelo"] = None if modelo is None else modelo == r0["modelo"]
    c["mesmas_refs"] = refs_dos_modelos(amb) == r0["refs_modelos"]
    c["mesmos_hashes"] = hashes(amb, r0["llm_env"]) == r0["sha256"]
    c["so_pegasus_na_gpu"] = amb.verificar("restauracao").estado == Estado.LIVRE
    processos = _processos(amb)
    if processos is None or not r0.get("processos_5090"):
        c["memoria_ate_5pct"] = None
    else:
        antes = sum(int(p["memoria"].split()[0]) for p in r0["processos_5090"])
        depois = sum(int(p["memoria"].split()[0]) for p in processos)
        c["memoria_ate_5pct"] = abs(depois - antes) <= 0.05 * antes
    if {"pegasus-llm", "pegasus-api"} <= set(r0["ativas"]):
        # Turno obrigatório quando a produção estava ativa (E2, R7 d).
        if not turno_de_teste:
            c["turno_de_teste"] = None
        else:
            desde = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(amb.relogio()))
            codigo, _ = amb.rodar(turno_de_teste, 180)
            c["turno_de_teste"] = False if codigo != 0 else _turno_registrado(amb, desde)
    codigo, _ = amb.rodar([str(BIN / "pegasus-status")], 60)
    c["pegasus_status"] = None if codigo == -1 else codigo == 0
    if any(v is False for v in c.values()):
        resultado = "falha"
    elif any(v is None for v in c.values()):
        resultado = "inconclusivo"
    else:
        resultado = "sucesso"
    return {"resultado": resultado, "checagens": c}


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
    num terminal, não faz nada (nunca tenta de novo). Do coordenador: só a partir de
    `nao_restaurada` ou `desligada_por_conflito`."""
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
        atualizar(amb, janela, fase="recuperacao", terminal=None, origem=origem, motivo=motivo)
        cancelar(amb, janela, motivo)
        r0 = _r0(amb, estado)
        ok, por_que = limpar_inferencia(amb)  # R5
        if not ok:
            avisar(amb, f"R5 ({motivo}): {por_que}; produção não restaurada")
            return _terminal(amb, janela, NAO_RESTAURADA, f"R5: {por_que}", origem=origem)
        terminal, por_que = restaurar(amb, r0)  # R6
        if terminal != RESTAURADA and terminal != MANTIDA_DESLIGADA:
            avisar(amb, f"R6 ({motivo}, {origem}): {terminal}: {por_que}")
            return _terminal(amb, janela, terminal, por_que, origem=origem)
        r7 = None
        if terminal == RESTAURADA:
            r7 = verificacao_funcional(amb, r0, turno_de_teste or estado.get("turno_de_teste"))
            if r7["resultado"] != "sucesso":
                avisar(amb, f"R7 ({motivo}): {r7['resultado']} {r7['checagens']}")
        return _terminal(amb, janela, terminal, por_que, origem=origem, r7=r7)


# --- supervisão --------------------------------------------------------------------------


def iniciar_supervisao(amb: Ambiente, janela: str, duracao_min: float) -> tuple[bool, str]:
    """Guarda (timer) e vigia, com os códigos de retorno e o estado conferidos."""
    script = [amb.python, "-m", "scripts.janela"]
    guarda_s = int(duracao_min * 60 + FOLGA_GUARDA_S)
    comandos = {
        f"{PREFIXO_SUPERVISAO}guarda": [
            f"--on-active={guarda_s}s",
            "--",
            *script,
            "restaurar",
            "--automatico",
            "--motivo",
            "guarda",
            "--janela",
            janela,
        ],
        f"{PREFIXO_SUPERVISAO}vigia": ["--", *script, "vigia", "--janela", janela],
    }
    for nome, resto in comandos.items():
        if not unidade_experimental(nome):
            raise ValueError(nome)
        codigo, _ = amb.rodar(
            ["systemd-run", "--user", "--unit", nome, "--collect", "--property=Restart=no", *resto],
            30,
        )
        if codigo != 0:
            return False, f"{nome} não iniciou (código {codigo})"
    ativas = _ativas(amb, [f"{PREFIXO_SUPERVISAO}guarda.timer", f"{PREFIXO_SUPERVISAO}vigia"])
    if not ativas:
        return False, "guarda ou vigia não ficaram ativas"
    return True, "ok"


def encerrar_supervisao(amb: Ambiente) -> bool:
    """R8: para a guarda e a vigia (a unidade da janela termina com o próprio script)."""
    codigo, _ = amb.rodar(
        [
            "systemctl",
            "--user",
            "stop",
            f"{PREFIXO_SUPERVISAO}guarda.timer",
            f"{PREFIXO_SUPERVISAO}guarda",
            f"{PREFIXO_SUPERVISAO}vigia",
        ],
        60,
    )
    if codigo != 0:
        avisar(amb, f"R8: falha ao parar a supervisão (código {codigo})")
    return codigo == 0


def passo_vigia(amb: Ambiente, janela: str) -> str:
    estado = ler_estado(amb)
    if estado is None or estado.get("janela") != janela:
        return "sem_janela"
    terminal = estado.get("terminal")
    if terminal == RESTAURADA:
        verificacao = amb.verificar("restauracao")
        if verificacao.estado == Estado.LIVRE:
            return "livre"
        r0 = _r0(amb, estado)
        _parar(amb, [u for u in ORDEM_PARADA if u in r0["ativas"]])
        _terminal(amb, janela, DESLIGADA_POR_CONFLITO, f"vigia: {verificacao.estado}")
        avisar(amb, f"vigia: {verificacao.estado} depois da restauração; produção desligada")
        return "desligou_producao"
    if terminal:
        return "terminal"  # sem nova tentativa automática
    modo = {"experimento": "experimento", "desligando": "restauracao"}.get(estado["fase"])
    if modo is None:
        return "aguardando"
    verificacao = amb.verificar(modo)
    if verificacao.estado == Estado.LIVRE:
        return "livre"
    avisar(amb, f"vigia: {verificacao.estado} {verificacao.motivos}; experimento cancelado")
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


def executar_janela(
    amb: Ambiente,
    passos: Iterable[Passo],
    duracao_min: float,
    turno_de_teste: list[str] | None = None,
    janela: str | None = None,
) -> dict:
    janela = janela or novo_id(amb)
    with _flock(amb, "janela.lock", bloquear=False):
        anterior = ler_estado(amb)
        if anterior is not None and not anterior.get("encerrada"):
            raise JanelaOcupada(f"janela {anterior.get('janela')} não foi encerrada")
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
        r0 = registrar_estado(amb)
        escrever_atomico(pasta / "r0.json", r0)
        atualizar(amb, janela, r0=str(pasta / "r0.json"), turno_de_teste=turno_de_teste)
        if faltam := r0_incompleto(r0):
            return encerrar_antes(ABORTADA_ANTES, f"R0 incompleto: {faltam}")
        if {"pegasus-llm", "pegasus-api"} <= set(r0["ativas"]) and not turno_de_teste:
            return encerrar_antes(ABORTADA_ANTES, "turno de teste do R7 não configurado")
        ok, por_que = iniciar_supervisao(amb, janela, duracao_min)
        if not ok:
            encerrar_supervisao(amb)
            return encerrar_antes(ABORTADA_ANTES, f"supervisão: {por_que}")
        anteriores = None
        try:
            atualizar(amb, janela, fase="desligando")
            ok, por_que = desligar_producao(amb, r0)  # R2
            if not ok:
                raise Interrompida(f"R2: {por_que}")
            with _flock(amb, "operacoes.lock"):
                if (ler_estado(amb) or {}).get("cancelada"):
                    raise Interrompida("cancelada durante o R2")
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
            encerrar_supervisao(amb)  # R8
            final = atualizar(amb, janela, encerrada=True, eventos=list(amb.eventos))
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
        final = executar_janela(amb, passos, args.duracao_min, args.turno_de_teste)
        print(json.dumps({k: final.get(k) for k in ("janela", "terminal", "motivo")}))
    elif args.acao == "restaurar":
        origem = COORDENADOR if args.coordenador else AUTOMATICO
        final = recuperar(amb, args.janela, args.motivo, origem)
        if args.automatico and args.motivo == "guarda":
            encerrar_supervisao(amb)
        print(json.dumps({k: final.get(k) for k in ("janela", "terminal", "motivo")}))
    elif args.acao == "vigia":
        while passo_vigia(amb, args.janela) not in ("sem_janela",):
            estado = ler_estado(amb) or {}
            if estado.get("encerrada"):
                break
            amb.dormir(INTERVALO_VIGIA_S)


if __name__ == "__main__":
    main()
