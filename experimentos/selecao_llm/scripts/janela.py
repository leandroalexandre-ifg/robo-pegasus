"""Janela experimental com recuperação da produção (E2, §4.3, passos R0 a R8).

**Não executar sem a autorização do ponto de controle B.** No A2 este módulo só é
exercitado pelos testes, com comandos simulados.

Grupos de unidades (systemd --user, transitórias):
- inferência: `pegasus-exp-*` (vLLM, API); o R5 para só estas;
- supervisão: `pegasus-sup-janela` (este script), `pegasus-sup-vigia` e
  `pegasus-sup-guarda` (homem morto); param só no R8, depois da restauração.

A produção só volta (R6) depois de `verificar_exclusividade` dar LIVRE, por qualquer
caminho (fim normal, `trap`, guarda ou vigia), e é verificada de novo logo depois da
subida. Sem LIVRE, a produção fica desligada, o coordenador é avisado e não há nova
tentativa automática. Nada aqui age sobre o SciTech Ear.

Uso (só no B, com autorização):
    python -m scripts.janela janela --roteiro modulo:funcao --duracao-min 180
    python -m scripts.janela restaurar --motivo manual      # R6 + R7, com a verificação
    python -m scripts.janela vigia                          # laço da pegasus-sup-vigia
"""

import argparse
import contextlib
import fcntl
import importlib
import json
import signal
import sys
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
    Resultado,
    ler_cgroup,
    processos_na_5090,
    unidades_do_pegasus,
    verificar_exclusividade,
)

BIN = Path.home() / ".local" / "bin"
CONFIG = Path.home() / ".config"
LLM_ENV = CONFIG / "robo-pegasus" / "llm.env"
PEGASUS_ENV = CONFIG / "robo-pegasus" / "pegasus.env"
UNIDADES_USUARIO = CONFIG / "systemd" / "user"
INTERVALO_VIGIA_S = 30
FOLGA_GUARDA_S = 15 * 60
LIMITE_SAIDA_GPU_S = 60
LIMITE_LIGAR_S = 15 * 60
LIMITE_LLM_ATIVO_S = 10 * 60


class Interrompida(Exception):
    """SIGTERM/SIGINT durante a janela: vai ao `finally`, que faz R5 e R6."""


@dataclass
class Ambiente:
    """O que a janela usa do sistema. Os testes trocam tudo por falsos."""

    executor: Executor = executar
    verificar: Callable[[], Resultado] = verificar_exclusividade
    dormir: Callable[[float], None] = time.sleep
    agora: Callable[[], float] = time.time
    exp: Path = EXP
    producao: Path = PRODUCAO
    python: str = sys.executable
    eventos: list[str] = field(default_factory=list)

    def rodar(self, comando: list[str], limite_s: float = 60) -> tuple[int, str]:
        self.eventos.append(" ".join(comando))
        return self.executor(comando, limite_s)

    @property
    def alerta(self) -> Path:
        return self.exp / "ALERTA"

    @property
    def cancelar(self) -> Path:
        return self.exp / "CANCELAR"

    @property
    def fase(self) -> Path:
        return self.exp / "fase"

    @property
    def janela_atual(self) -> Path:
        return self.exp / "janela_atual.json"


def avisar(amb: Ambiente, motivo: str) -> None:
    """Aviso ao coordenador: linha no journal da unidade de supervisão (saída padrão)
    e no arquivo ALERTA. Com operador presente, ele também manda mensagem direta."""
    linha = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(amb.agora()))} {motivo}"
    print(f"ALERTA: {linha}", flush=True)
    amb.alerta.parent.mkdir(parents=True, exist_ok=True)
    with amb.alerta.open("a", encoding="utf-8") as f:
        f.write(linha + "\n")
    amb.eventos.append(f"ALERTA {motivo}")


# --- R0: registro do estado anterior -----------------------------------------------------


def _sha256(amb: Ambiente, caminho: Path) -> str | None:
    """Só o hash (sha256sum lê o arquivo; o conteúdo nunca passa por aqui)."""
    try:
        codigo, saida = amb.rodar(["sha256sum", str(caminho)], 30)
    except (TimeoutError, OSError):
        return None
    return saida.split()[0] if codigo == 0 and saida else None


def _saida(amb: Ambiente, comando: list[str], limite_s: float = 30) -> str | None:
    try:
        codigo, saida = amb.rodar(comando, limite_s)
    except (TimeoutError, OSError):
        return None
    return saida.strip() if codigo == 0 else None


def args_do_vllm(amb: Ambiente) -> str | None:
    """A linha "non-default args" mais recente do log do pegasus-llm (só o trecho dos
    argumentos)."""
    saida = _saida(amb, ["journalctl", "--user", "-u", "pegasus-llm", "-o", "cat", "-n", "2000"])
    if not saida:
        return None
    linhas = [linha for linha in saida.splitlines() if "non-default args" in linha]
    return linhas[-1].split("non-default args", 1)[1].strip(" :") if linhas else None


def refs_dos_modelos(amb: Ambiente) -> dict[str, str]:
    refs = {}
    for ref in sorted((amb.producao / "modelos" / "hub").glob("models--*/refs/main")):
        with contextlib.suppress(OSError):
            refs[ref.parent.parent.name] = ref.read_text().strip()
    return refs


def registrar_estado(amb: Ambiente) -> dict:
    """R0: o estado da produção antes de desligá-la."""
    destino_llm = _saida(amb, ["readlink", "-f", str(LLM_ENV)])
    unidades = sorted(UNIDADES_USUARIO.glob("pegasus-*.service"))
    show = _saida(
        amb,
        [
            "systemctl",
            "--user",
            "show",
            *UNIDADES_PRODUCAO,
            "-p",
            "Id,ActiveState,MainPID,ActiveEnterTimestamp",
        ],
    )
    processos = processos_na_5090(amb.executor) or []
    return {
        "t": amb.agora(),
        "git_head": _saida(amb, ["git", "-C", str(amb.producao), "rev-parse", "HEAD"]),
        "git_status": _saida(amb, ["git", "-C", str(amb.producao), "status", "--porcelain"]),
        "llm_env": destino_llm,
        "sha256": {
            "llm_env": _sha256(amb, Path(destino_llm)) if destino_llm else None,
            "pegasus_env": _sha256(amb, PEGASUS_ENV),
            **{u.name: _sha256(amb, u) for u in unidades},
        },
        "unidades": show,
        "producao_ativa": bool(show) and "ActiveState=active" in show,
        "args_vllm": args_do_vllm(amb),
        "refs_modelos": refs_dos_modelos(amb),
        "processos_5090": processos,
    }


# --- R2, unidades, R5 ----------------------------------------------------------------------


def esperar_saida_da_gpu(amb: Ambiente, pids: Iterable[int]) -> bool:
    """Espera os PIDs saírem da 5090 (até LIMITE_SAIDA_GPU_S)."""
    pids = set(pids)
    fim = amb.agora() + LIMITE_SAIDA_GPU_S
    while True:
        processos = processos_na_5090(amb.executor)
        if processos is not None and not pids & {p["pid"] for p in processos}:
            return True
        if amb.agora() >= fim:
            return False
        amb.dormir(2)


def desligar_producao(amb: Ambiente, estado: dict) -> bool:
    """R2: pegasus-desligar e confirmação de que os PIDs saíram da GPU."""
    amb.rodar([str(BIN / "pegasus-desligar")], 120)
    return esperar_saida_da_gpu(amb, (p["pid"] for p in estado.get("processos_5090", [])))


def iniciar_unidade(
    amb: Ambiente,
    nome: str,
    comando: list[str],
    arquivo_ambiente: Path | None = None,
    temporizador_s: int | None = None,
) -> None:
    """Unidade transitória do Pegasus experimental (só pegasus-exp-* e pegasus-sup-*)."""
    if not unidade_experimental(nome):
        raise ValueError(f"unidade fora dos prefixos experimentais: {nome}")
    run = ["systemd-run", "--user", "--unit", nome, "--collect"]
    if arquivo_ambiente is not None:
        run.append(f"--property=EnvironmentFile={arquivo_ambiente}")
    if temporizador_s is not None:
        run.append(f"--on-active={temporizador_s}s")
    amb.rodar([*run, "--", *comando], 30)


def pids_experimentais(amb: Ambiente, ler: Callable[[str], set[int]] | None = None) -> set[int]:
    """PIDs das unidades de inferência experimentais (pelo cgroup de cada uma)."""
    ler = ler or ler_cgroup
    pids: set[int] = set()
    for unidade in unidades_do_pegasus(amb.executor) or []:
        if not unidade.startswith(PREFIXO_INFERENCIA):
            continue
        cgroup = _saida(
            amb, ["systemctl", "--user", "show", "-p", "ControlGroup", "--value", unidade]
        )
        if cgroup:
            pids |= ler(cgroup)
    return pids


def limpar_inferencia(amb: Ambiente, ler: Callable[[str], set[int]] | None = None) -> bool:
    """R5: para só a inferência experimental e confirma a saída da GPU."""
    antes = pids_experimentais(amb, ler)
    amb.rodar(["systemctl", "--user", "stop", f"{PREFIXO_INFERENCIA}*"], 120)
    return esperar_saida_da_gpu(amb, antes)


# --- R6: restauração ----------------------------------------------------------------------

RESTAURADA = "restaurada"
NAO_RESTAURADA = "nao_restaurada"
MANTIDA_DESLIGADA = "mantida_desligada"  # a produção já estava desligada no R0
DESLIGADA_POR_CONFLITO = "desligada_por_conflito"


@contextlib.contextmanager
def _trava(amb: Ambiente):
    """O trap, a guarda e a vigia podem chegar ao R6 juntos: um de cada vez."""
    amb.exp.mkdir(parents=True, exist_ok=True)
    with (amb.exp / "restauracao.lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _llm_ativo(amb: Ambiente) -> bool:
    fim = amb.agora() + LIMITE_LLM_ATIVO_S
    while True:
        saida = _saida(amb, ["systemctl", "--user", "is-active", "pegasus-llm"], 10)
        if saida == "active":
            return True
        if amb.agora() >= fim:
            return False
        amb.dormir(5)


def restaurar(amb: Ambiente, estado: dict, motivo: str, gpu_livre: bool = True) -> str:
    """R6. Toda tentativa começa pela verificação de exclusividade; sem LIVRE, a
    produção fica desligada e não há nova tentativa automática."""
    with _trava(amb):
        if amb.fase.exists() and amb.fase.read_text().strip() == RESTAURADA:
            return RESTAURADA  # outro caminho já restaurou
        if not gpu_livre:
            avisar(amb, f"R6 ({motivo}): processos experimentais não saíram da GPU")
            return NAO_RESTAURADA
        verificacao = amb.verificar()
        if verificacao.estado != Estado.LIVRE:
            avisar(amb, f"R6 ({motivo}): {verificacao.estado} {verificacao.motivos}")
            return NAO_RESTAURADA
        if not estado.get("producao_ativa"):
            return MANTIDA_DESLIGADA
        destino = _saida(amb, ["readlink", "-f", str(LLM_ENV)])
        if destino != estado.get("llm_env") or (
            _sha256(amb, Path(destino)) != estado.get("sha256", {}).get("llm_env")
        ):
            avisar(amb, f"R6 ({motivo}): llm.env diferente do registrado no R0")
            return NAO_RESTAURADA
        amb.rodar([str(BIN / "pegasus-ligar")], LIMITE_LIGAR_S)
        ativo = _llm_ativo(amb)
        depois = amb.verificar()
        if depois.estado != Estado.LIVRE:
            amb.rodar([str(BIN / "pegasus-desligar")], 120)
            avisar(amb, f"R6 ({motivo}): conflito depois da subida; produção desligada")
            return DESLIGADA_POR_CONFLITO
        if not ativo:
            avisar(amb, f"R6 ({motivo}): pegasus-llm não ficou ativo")
            return NAO_RESTAURADA
        amb.fase.write_text(RESTAURADA)
        return RESTAURADA


# --- R7 e R8 ------------------------------------------------------------------------------


def verificacao_funcional(
    amb: Ambiente, estado: dict, turno_de_teste: list[str] | None = None
) -> dict:
    """R7: status, mesmos argumentos e modelo, só o Pegasus na GPU, um turno de teste e
    o pegasus-status."""
    status = _saida(amb, ["curl", "-s", "--max-time", "5", "http://127.0.0.1:8100/status"])
    try:
        disponivel = bool(json.loads(status or "{}").get("llm", {}).get("disponivel"))
    except ValueError:
        disponivel = False
    processos = processos_na_5090(amb.executor) or []
    memoria = sum(int(p["memoria"].split()[0]) for p in processos)
    antes = sum(int(p["memoria"].split()[0]) for p in estado.get("processos_5090", []))
    verificacao = amb.verificar()
    checagens = {
        "llm_disponivel": disponivel,
        "mesmos_args": args_do_vllm(amb) == estado.get("args_vllm"),
        "mesmos_modelos": refs_dos_modelos(amb) == estado.get("refs_modelos"),
        "so_pegasus_na_gpu": verificacao.estado == Estado.LIVRE,
        "memoria_ate_5pct": bool(antes) and abs(memoria - antes) <= 0.05 * antes,
    }
    if turno_de_teste:
        checagens["turno_de_teste"] = _saida(amb, turno_de_teste, 120) is not None
    try:
        codigo, _ = amb.rodar([str(BIN / "pegasus-status")], 60)
        checagens["pegasus_status"] = codigo == 0
    except (TimeoutError, OSError):
        checagens["pegasus_status"] = False
    checagens["ok"] = all(checagens.values())
    return checagens


def encerrar(amb: Ambiente, relatorio: dict, destino: Path) -> None:
    """R8: relatório e fim da supervisão (a guarda e a vigia; a janela termina sozinha)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    relatorio["eventos"] = list(amb.eventos)
    destino.write_text(json.dumps(relatorio, ensure_ascii=False, indent=1), encoding="utf-8")
    amb.rodar(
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
    with contextlib.suppress(FileNotFoundError):
        amb.janela_atual.unlink()


# --- vigia --------------------------------------------------------------------------------


def passo_vigia(amb: Ambiente, estado: dict) -> str:
    """Uma rodada da vigia. Em experimento, conflito cancela a operação (R5) e chama o
    R6 (que não restaura sem LIVRE). Depois da restauração, conflito desliga o Pegasus."""
    verificacao = amb.verificar()
    if verificacao.estado == Estado.LIVRE:
        return "livre"
    fase = amb.fase.read_text().strip() if amb.fase.exists() else ""
    if fase != RESTAURADA and amb.cancelar.exists():
        return "ja_cancelado"  # o aviso já foi dado; a produção espera o coordenador
    if fase == RESTAURADA:
        amb.rodar([str(BIN / "pegasus-desligar")], 120)
        avisar(amb, f"vigia: {verificacao.estado} depois da restauração; produção desligada")
        return "desligou_producao"
    amb.cancelar.write_text(str(verificacao.estado))
    avisar(amb, f"vigia: {verificacao.estado} {verificacao.motivos}; experimento cancelado")
    saiu = limpar_inferencia(amb)
    restaurar(amb, estado, "vigia", gpu_livre=saiu)
    return "cancelou"


# --- janela -------------------------------------------------------------------------------

Passo = Callable[[Ambiente], None]


def executar_janela(
    amb: Ambiente,
    passos: Iterable[Passo],
    duracao_min: float,
    id_janela: str,
    turno_de_teste: list[str] | None = None,
) -> dict:
    pasta = amb.exp / "execucoes" / id_janela
    relatorio: dict = {"id": id_janela, "inicio": amb.agora()}
    inicial = amb.verificar()
    relatorio["verificacao_inicial"] = inicial.como_dict()
    if inicial.estado != Estado.LIVRE:
        avisar(amb, f"janela {id_janela} cancelada antes de começar: {inicial.estado}")
        relatorio["resultado"] = "cancelada_antes"
        return relatorio
    estado = registrar_estado(amb)  # R0
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "estado_anterior.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1))
    amb.janela_atual.write_text(json.dumps({"id": id_janela, "pasta": str(pasta)}))
    with contextlib.suppress(FileNotFoundError):
        amb.cancelar.unlink()
    amb.fase.write_text("experimento")
    guarda_s = int(duracao_min * 60 + FOLGA_GUARDA_S)
    script = [amb.python, "-m", "scripts.janela"]
    iniciar_unidade(
        amb,
        f"{PREFIXO_SUPERVISAO}guarda",
        [*script, "restaurar", "--motivo", "guarda"],
        None,
        guarda_s,
    )
    iniciar_unidade(amb, f"{PREFIXO_SUPERVISAO}vigia", [*script, "vigia"])
    resultado_r6 = None
    try:
        relatorio["producao_desligada"] = desligar_producao(amb, estado)  # R2
        if not relatorio["producao_desligada"]:
            raise Interrompida("a produção não saiu da GPU")
        for passo in passos:
            if amb.cancelar.exists():
                relatorio["cancelada_pela_vigia"] = amb.cancelar.read_text()
                break
            passo(amb)
    except Interrompida as e:
        relatorio["interrompida"] = str(e) or "sinal"
    finally:
        anteriores = _ignorar_sinais()  # um segundo sinal não interrompe a recuperação
        saiu = limpar_inferencia(amb)  # R5
        relatorio["inferencia_saiu_da_gpu"] = saiu
        resultado_r6 = restaurar(amb, estado, "fim da janela", gpu_livre=saiu)  # R6
        relatorio["r6"] = resultado_r6
        if resultado_r6 == RESTAURADA:
            relatorio["r7"] = verificacao_funcional(amb, estado, turno_de_teste)
        relatorio["fim"] = amb.agora()
        encerrar(amb, relatorio, pasta / "relatorio_janela.json")  # R8
        _restaurar_sinais(anteriores)
    return relatorio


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


def _estado_atual(amb: Ambiente) -> dict:
    atual = json.loads(amb.janela_atual.read_text())
    return json.loads((Path(atual["pasta"]) / "estado_anterior.json").read_text())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="acao", required=True)
    j = sub.add_parser("janela")
    j.add_argument("--roteiro", required=True, help="modulo:funcao que devolve os passos")
    j.add_argument("--duracao-min", type=float, required=True)
    j.add_argument("--id", default=time.strftime("%Y%m%d-%H%M%S"))
    j.add_argument("--turno-de-teste", nargs="*", default=None)
    r = sub.add_parser("restaurar")
    r.add_argument("--motivo", default="manual")
    sub.add_parser("vigia")
    args = parser.parse_args()
    amb = Ambiente()
    if args.acao == "janela":
        signal.signal(signal.SIGTERM, _sinal)
        signal.signal(signal.SIGINT, _sinal)
        modulo, funcao = args.roteiro.split(":")
        passos = getattr(importlib.import_module(modulo), funcao)()
        relatorio = executar_janela(amb, passos, args.duracao_min, args.id, args.turno_de_teste)
        print(json.dumps({k: relatorio.get(k) for k in ("id", "r6", "resultado")}))
    elif args.acao == "restaurar":
        estado = _estado_atual(amb)
        amb.cancelar.write_text(args.motivo)  # se a janela ainda roda, ela para no próximo passo
        saiu = limpar_inferencia(amb)
        print(restaurar(amb, estado, args.motivo, gpu_livre=saiu))
    elif args.acao == "vigia":
        estado = _estado_atual(amb)
        while True:
            passo_vigia(amb, estado)
            amb.dormir(INTERVALO_VIGIA_S)


if __name__ == "__main__":
    main()
