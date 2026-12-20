"""Constantes e utilidades comuns dos scripts da seleção do LLM.

Nada aqui fala com o SciTech Ear além do permitido: `systemctl --user is-active` das
unidades conhecidas e o `nvidia-smi` (E2, §4.2).
"""

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

# A RTX 5090 em operação. Sempre pelo UUID: a GPU0 está com defeito e o índice muda.
UUID_5090 = "GPU-6ce94312-98a9-6091-6f22-a379d666ab14"
UNIDADES_SCITECH = ("scitechear-api", "scitechear-worker")
UNIDADES_PRODUCAO = ("pegasus-llm", "pegasus-api", "pegasus-busca")
PREFIXO_INFERENCIA = "pegasus-exp-"  # vLLM, API e afins experimentais (R5 para só estas)
PREFIXO_SUPERVISAO = "pegasus-sup-"  # janela, vigia e guarda (param só no R8)

EXP = Path(os.environ.get("PEGASUS_EXP", "/data/projects/leandro/robo-pegasus-experimentos"))
PRODUCAO = Path(os.environ.get("PEGASUS_PRODUCAO", "/data/projects/leandro/robo-pegasus"))

# Executor de comandos: recebe o comando e o limite em segundos e devolve (código,
# saída padrão). Levanta TimeoutError no limite e OSError se o comando não existir. Os
# testes trocam por um falso.
Executor = Callable[[list[str], float], tuple[int, str]]


def executar(comando: list[str], limite_s: float) -> tuple[int, str]:
    try:
        r = subprocess.run(comando, capture_output=True, text=True, timeout=limite_s)
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(f"{comando[0]}: passou de {limite_s} s") from e
    return r.returncode, r.stdout


def unidade_experimental(nome: str) -> bool:
    return nome.startswith((PREFIXO_INFERENCIA, PREFIXO_SUPERVISAO))
