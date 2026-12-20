"""Verificação de exclusividade antes de qualquer uso da GPU (E2, §4.2).

Só dois tipos de consulta ao que não é do Pegasus:

- `systemctl --user is-active scitechear-api scitechear-worker`;
- `nvidia-smi` (a GPU pelo UUID e os processos nela).

Devolve LIVRE só se as duas unidades responderem exatamente `inactive`, se a 5090
aparecer uma única vez na listagem e se todo processo nela pertencer a uma unidade
**autorizada no modo** da verificação. Memória livre nunca entra na decisão. Qualquer
código de retorno inesperado, saída incompleta, linha que não se interpreta ou
falha ao ler um cgroup dá INCONCLUSIVO, que impede a subida como o CONFLITO.

Modos (quais unidades podem ter processos na 5090):
- `inicio`: antes da janela, só a produção (`pegasus-llm`, `pegasus-api`);
- `experimento`: durante a janela, só a inferência experimental (`pegasus-exp-*`);
- `restauracao`: no R6, antes e depois da subida, só a produção; processo
  experimental remanescente é CONFLITO.
A supervisão (`pegasus-sup-*`) nunca é consumidora autorizada da GPU.

Esta verificação é uma proteção unilateral do Pegasus: não garante exclusão mútua
bilateral (E2, §4.2; E0, §3.2).

Uso: python -m scripts.exclusividade --modo inicio   (JSON; 0 LIVRE, 1 CONFLITO,
2 INCONCLUSIVO)
"""

import argparse
import enum
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from scripts.comum import (
    PREFIXO_INFERENCIA,
    PREFIXO_SUPERVISAO,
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
# is-active: 0 se todas estão ativas; 3 se alguma não está. Outro código: não se sabe.
_CODIGOS_IS_ACTIVE = {0, 3}
_UUID = re.compile(r"^GPU-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_MEMORIA = re.compile(r"^\d+ MiB$")
# Unidades da produção que usam a GPU (a busca não usa).
UNIDADES_GPU_PRODUCAO = ("pegasus-llm", "pegasus-api")
MODOS = ("inicio", "experimento", "restauracao")
CONSULTA_GPUS = [
    "nvidia-smi",
    "--query-gpu=uuid,name,memory.used,memory.total",
    "--format=csv,noheader",
]
# process_name por último: o nome pode ter vírgulas (split com limite).
CONSULTA_PROCESSOS = [
    "nvidia-smi",
    "--query-compute-apps=gpu_uuid,pid,used_memory,process_name",
    "--format=csv,noheader",
]


class Estado(enum.StrEnum):
    LIVRE = "LIVRE"
    CONFLITO = "CONFLITO"
    INCONCLUSIVO = "INCONCLUSIVO"


class Indeterminado(Exception):
    """A consulta falhou ou a saída não pôde ser interpretada com segurança."""


@dataclass
class Resultado:
    estado: Estado
    modo: str = "inicio"
    motivos: list[str] = field(default_factory=list)
    unidades: dict[str, str] = field(default_factory=dict)
    processos_5090: list[dict] = field(default_factory=list)

    def como_dict(self) -> dict:
        return {
            "estado": str(self.estado),
            "modo": self.modo,
            "motivos": self.motivos,
            "unidades": self.unidades,
            "processos_5090": self.processos_5090,
        }


def _rodar(executor: Executor, comando: list[str], limite: float) -> tuple[int, str]:
    try:
        return executor(comando, limite)
    except (TimeoutError, OSError) as e:
        raise Indeterminado(f"{comando[0]}: {type(e).__name__}") from e


def estados_das_unidades(executor: Executor) -> dict[str, str]:
    """O estado de cada unidade do SciTech (Indeterminado se a saída não é confiável)."""
    codigo, saida = _rodar(
        executor, ["systemctl", "--user", "is-active", *UNIDADES_SCITECH], LIMITE_SYSTEMCTL_S
    )
    if codigo not in _CODIGOS_IS_ACTIVE:
        raise Indeterminado(f"systemctl is-active saiu com o código {codigo}")
    linhas = [linha.strip() for linha in saida.splitlines()]
    if len(linhas) != len(UNIDADES_SCITECH) or not all(linhas):
        raise Indeterminado("systemctl is-active com saída incompleta")
    estados = dict(zip(UNIDADES_SCITECH, linhas, strict=True))
    if (codigo == 0) != all(e == "active" for e in estados.values()):
        raise Indeterminado("código do systemctl is-active incoerente com a saída")
    return estados


def _gpu_presente(executor: Executor) -> None:
    codigo, saida = _rodar(executor, CONSULTA_GPUS, LIMITE_NVIDIA_S)
    if codigo != 0:
        raise Indeterminado(f"nvidia-smi (GPUs) saiu com o código {codigo}")
    uuids = []
    for linha in saida.splitlines():
        if not linha.strip():
            continue
        partes = [p.strip() for p in linha.split(",")]
        if len(partes) != 4 or not _UUID.match(partes[0]):
            raise Indeterminado("linha de GPU que não se interpreta")
        uuids.append(partes[0])
    if uuids.count(UUID_5090) != 1:
        raise Indeterminado("a 5090 não aparece exatamente uma vez na listagem")


def processos_na_5090(executor: Executor) -> list[dict]:
    """Os processos na 5090. Lista vazia só quando as duas consultas deram certo e não
    há processo nenhum; qualquer falha ou linha estranha levanta Indeterminado."""
    _gpu_presente(executor)
    codigo, saida = _rodar(executor, CONSULTA_PROCESSOS, LIMITE_NVIDIA_S)
    if codigo != 0:
        raise Indeterminado(f"nvidia-smi (processos) saiu com o código {codigo}")
    processos = []
    for linha in saida.splitlines():
        if not linha.strip():
            continue
        partes = [p.strip() for p in linha.split(",", 3)]
        if len(partes) != 4 or not _UUID.match(partes[0]):
            raise Indeterminado("linha de processo que não se interpreta")
        if partes[0] != UUID_5090:
            continue  # processo em outra GPU
        if not partes[1].isdigit() or int(partes[1]) <= 0 or not _MEMORIA.match(partes[2]):
            raise Indeterminado("PID ou memória inválidos na linha de processo")
        processos.append({"pid": int(partes[1]), "memoria": partes[2], "nome": partes[3][-40:]})
    return processos


def ler_cgroup(caminho: str) -> set[int]:
    """Os PIDs do cgroup de uma unidade do Pegasus (e dos filhos). Falha de leitura
    levanta Indeterminado: na dúvida, não se autoriza nada."""
    raiz = Path("/sys/fs/cgroup") / caminho.lstrip("/")
    try:
        arquivos = [raiz / "cgroup.procs", *raiz.rglob("*/cgroup.procs")]
        return {int(p) for procs in arquivos for p in procs.read_text().split()}
    except (OSError, ValueError) as e:
        raise Indeterminado(f"cgroup {caminho}: {type(e).__name__}") from e


def unidades_autorizadas(executor: Executor, modo: str) -> list[str]:
    """As unidades carregadas que podem ter processos na 5090 neste modo."""
    codigo, saida = _rodar(
        executor,
        ["systemctl", "--user", "list-units", "pegasus-*", "--plain", "--no-legend", "--all"],
        LIMITE_SYSTEMCTL_S,
    )
    if codigo != 0:
        raise Indeterminado(f"systemctl list-units saiu com o código {codigo}")
    nomes = set()
    for linha in saida.splitlines():
        if not linha.strip():
            continue
        unidade = linha.split()[0]
        if unidade.endswith(".service"):
            nomes.add(unidade.removesuffix(".service"))
    if modo == "experimento":
        return sorted(n for n in nomes if n.startswith(PREFIXO_INFERENCIA))
    return sorted(n for n in nomes if n in UNIDADES_GPU_PRODUCAO)


def propriedades(executor: Executor, unidade: str, *nomes: str) -> dict[str, str]:
    """Propriedades de uma unidade do Pegasus pelo `systemctl show` (chave=valor)."""
    codigo, saida = _rodar(
        executor,
        ["systemctl", "--user", "show", unidade, *(f"--property={n}" for n in nomes)],
        LIMITE_SYSTEMCTL_S,
    )
    if codigo != 0:
        raise Indeterminado(f"systemctl show {unidade} saiu com o código {codigo}")
    valores = dict(linha.split("=", 1) for linha in saida.splitlines() if "=" in linha)
    if faltam := set(nomes) - set(valores):
        raise Indeterminado(f"systemctl show {unidade} sem {sorted(faltam)}")
    return valores


def pids_autorizados(
    executor: Executor, modo: str, ler: Callable[[str], set[int]] | None = None
) -> set[int]:
    ler = ler or ler_cgroup
    pids: set[int] = set()
    for unidade in unidades_autorizadas(executor, modo):
        if unidade.startswith(PREFIXO_SUPERVISAO):  # nunca (defesa em profundidade)
            continue
        p = propriedades(executor, unidade, "ControlGroup", "ActiveState")
        if p["ActiveState"] == "inactive":
            continue
        if not p["ControlGroup"]:
            raise Indeterminado(f"{unidade} {p['ActiveState']} sem cgroup")
        pids |= ler(p["ControlGroup"])
    return pids


def verificar_exclusividade(
    executor: Executor = executar,
    modo: str = "inicio",
    ler: Callable[[str], set[int]] | None = None,
) -> Resultado:
    if modo not in MODOS:
        raise ValueError(f"modo desconhecido: {modo}")
    motivos: list[str] = []
    conflito = inconclusivo = False
    unidades: dict[str, str] = {}
    processos: list[dict] = []

    try:
        unidades = estados_das_unidades(executor)
    except Indeterminado as e:
        inconclusivo = True
        motivos.append(str(e))
    for nome, estado in unidades.items():
        if estado == "inactive":
            continue
        if estado in ESTADOS_IMPEDEM:
            conflito = True
            motivos.append(f"{nome}: {estado}")
        else:
            inconclusivo = True
            motivos.append(f"{nome}: estado desconhecido {estado!r}")

    try:
        processos = processos_na_5090(executor)
    except Indeterminado as e:
        inconclusivo = True
        motivos.append(str(e))
    if processos:
        try:
            autorizados = pids_autorizados(executor, modo, ler)
        except Indeterminado as e:
            inconclusivo = True
            motivos.append(f"PIDs autorizados: {e}")
        else:
            for p in processos:
                if p["pid"] not in autorizados:
                    conflito = True
                    motivos.append(f"processo não autorizado no modo {modo}: PID {p['pid']}")

    estado = Estado.LIVRE
    if inconclusivo:
        estado = Estado.INCONCLUSIVO
    if conflito:
        estado = Estado.CONFLITO
    return Resultado(estado, modo, motivos, unidades, processos)


CODIGOS = {Estado.LIVRE: 0, Estado.CONFLITO: 1, Estado.INCONCLUSIVO: 2}


def main() -> None:
    parser = argparse.ArgumentParser(description="Verificação de exclusividade da 5090.")
    parser.add_argument("--modo", choices=MODOS, default="inicio")
    resultado = verificar_exclusividade(modo=parser.parse_args().modo)
    print(json.dumps(resultado.como_dict(), ensure_ascii=False))
    sys.exit(CODIGOS[resultado.estado])


if __name__ == "__main__":
    main()
