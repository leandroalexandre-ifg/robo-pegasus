"""Verificação de exclusividade antes de qualquer uso da GPU (E2, §4.2).

Só dois tipos de consulta ao que não é do Pegasus:

- `systemctl --user is-active scitechear-api scitechear-worker`;
- `nvidia-smi` (a GPU pelo UUID e os processos nela).

Devolve LIVRE só se as duas unidades responderem exatamente `inactive`, se a 5090
aparecer na listagem e se todo processo nela for de uma unidade do Pegasus. Memória
livre nunca entra na decisão. Estados de transição, `failed`, erros e timeouts
impedem a subida.

Uso: python -m scripts.exclusividade   (saída JSON; código 0 LIVRE, 1 CONFLITO,
2 INCONCLUSIVO)
"""

import enum
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from scripts.comum import (
    PREFIXO_INFERENCIA,
    PREFIXO_SUPERVISAO,
    UNIDADES_PRODUCAO,
    UNIDADES_SCITECH,
    UUID_5090,
    Executor,
    executar,
)

LIMITE_SYSTEMCTL_S = 10
LIMITE_NVIDIA_S = 15
# Estados conhecidos do systemctl is-active além de "inactive": todos impedem a subida.
ESTADOS_IMPEDEM = frozenset(
    {"active", "activating", "deactivating", "reloading", "refreshing", "failed", "maintenance"}
)


class Estado(enum.StrEnum):
    LIVRE = "LIVRE"
    CONFLITO = "CONFLITO"
    INCONCLUSIVO = "INCONCLUSIVO"


@dataclass
class Resultado:
    estado: Estado
    motivos: list[str] = field(default_factory=list)
    unidades: dict[str, str] = field(default_factory=dict)
    processos_5090: list[dict] = field(default_factory=list)

    def como_dict(self) -> dict:
        return {
            "estado": str(self.estado),
            "motivos": self.motivos,
            "unidades": self.unidades,
            "processos_5090": self.processos_5090,
        }


def estados_das_unidades(executor: Executor) -> dict[str, str] | None:
    """O estado de cada unidade do SciTech, ou None se a consulta falhou."""
    try:
        _, saida = executor(
            ["systemctl", "--user", "is-active", *UNIDADES_SCITECH], LIMITE_SYSTEMCTL_S
        )
    except (TimeoutError, OSError):
        return None
    linhas = [linha.strip() for linha in saida.splitlines() if linha.strip()]
    if len(linhas) != len(UNIDADES_SCITECH):
        return None
    return dict(zip(UNIDADES_SCITECH, linhas, strict=True))


def processos_na_5090(executor: Executor) -> list[dict] | None:
    """Os processos na 5090 (pelo UUID), ou None se a consulta falhou ou a 5090 não
    apareceu na listagem."""
    try:
        _, gpus = executor(
            [
                "nvidia-smi",
                "--query-gpu=uuid,name,memory.used,memory.total",
                "--format=csv,noheader",
            ],
            LIMITE_NVIDIA_S,
        )
        _, apps = executor(
            [
                "nvidia-smi",
                "--query-compute-apps=gpu_uuid,pid,process_name,used_memory",
                "--format=csv,noheader",
            ],
            LIMITE_NVIDIA_S,
        )
    except (TimeoutError, OSError):
        return None
    if not any(linha.split(",")[0].strip() == UUID_5090 for linha in gpus.splitlines()):
        return None
    processos = []
    for linha in apps.splitlines():
        partes = [p.strip() for p in linha.split(",")]
        if len(partes) < 4 or partes[0] != UUID_5090:
            continue
        try:
            pid = int(partes[1])
        except ValueError:
            return None  # saída que não se consegue interpretar
        processos.append({"pid": pid, "nome": partes[2][-40:], "memoria": partes[3]})
    return processos


def unidades_do_pegasus(executor: Executor) -> list[str] | None:
    """As unidades carregadas do Pegasus: produção, `pegasus-exp-*` e `pegasus-sup-*`."""
    try:
        _, saida = executor(
            ["systemctl", "--user", "list-units", "pegasus-*", "--plain", "--no-legend", "--all"],
            LIMITE_SYSTEMCTL_S,
        )
    except (TimeoutError, OSError):
        return None
    nomes = {linha.split()[0].removesuffix(".service") for linha in saida.splitlines() if linha}
    nomes = {n for n in nomes if not n.endswith((".timer", ".scope", ".slice"))}
    return sorted(
        n
        for n in nomes
        if n in UNIDADES_PRODUCAO or n.startswith((PREFIXO_INFERENCIA, PREFIXO_SUPERVISAO))
    )


def ler_cgroup(caminho: str) -> set[int]:
    """Os PIDs do cgroup de uma unidade do Pegasus (e dos cgroups filhos)."""
    raiz = Path("/sys/fs/cgroup") / caminho.lstrip("/")
    pids: set[int] = set()
    for procs in [raiz / "cgroup.procs", *raiz.rglob("*/cgroup.procs")]:
        try:
            pids |= {int(p) for p in procs.read_text().split()}
        except (OSError, ValueError):
            continue
    return pids


def pids_do_pegasus(
    executor: Executor, ler: Callable[[str], set[int]] = ler_cgroup
) -> set[int] | None:
    unidades = unidades_do_pegasus(executor)
    if unidades is None:
        return None
    pids: set[int] = set()
    for unidade in unidades:
        try:
            _, cgroup = executor(
                ["systemctl", "--user", "show", "-p", "ControlGroup", "--value", unidade],
                LIMITE_SYSTEMCTL_S,
            )
        except (TimeoutError, OSError):
            return None
        if cgroup.strip():
            pids |= ler(cgroup.strip())
    return pids


def verificar_exclusividade(
    executor: Executor = executar,
    pids: Callable[[Executor], set[int] | None] = pids_do_pegasus,
) -> Resultado:
    motivos: list[str] = []
    conflito = inconclusivo = False

    unidades = estados_das_unidades(executor)
    if unidades is None:
        inconclusivo = True
        motivos.append("systemctl is-active falhou ou a saída não pôde ser interpretada")
        unidades = {}
    for nome, estado in unidades.items():
        if estado == "inactive":
            continue
        if estado in ESTADOS_IMPEDEM:
            conflito = True
            motivos.append(f"{nome}: {estado}")
        else:
            inconclusivo = True
            motivos.append(f"{nome}: estado desconhecido {estado!r}")

    processos = processos_na_5090(executor)
    if processos is None:
        inconclusivo = True
        motivos.append("nvidia-smi falhou ou a 5090 não apareceu na listagem")
        processos = []
    elif processos:
        do_pegasus = pids(executor)
        if do_pegasus is None:
            inconclusivo = True
            motivos.append("não foi possível obter os PIDs das unidades do Pegasus")
        else:
            for p in processos:
                if p["pid"] not in do_pegasus:
                    conflito = True
                    motivos.append(f"processo alheio na 5090: PID {p['pid']}")

    estado = Estado.LIVRE
    if inconclusivo:
        estado = Estado.INCONCLUSIVO
    if conflito:
        estado = Estado.CONFLITO
    return Resultado(estado, motivos, unidades, processos)


CODIGOS = {Estado.LIVRE: 0, Estado.CONFLITO: 1, Estado.INCONCLUSIVO: 2}


def main() -> None:
    resultado = verificar_exclusividade()
    print(json.dumps(resultado.como_dict(), ensure_ascii=False))
    sys.exit(CODIGOS[resultado.estado])


if __name__ == "__main__":
    main()
