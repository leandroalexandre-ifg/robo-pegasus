"""Inicia o `vllm` (mesmos argumentos da linha de comando) tolerando uma GPU com defeito.

Desde 2026-11 a GPU0 do servidor responde "Unknown Error" ao NVML. Na subida, o vLLM 0.33
lista o nome de todas as GPUs só para avisar se há modelos diferentes
(`NvmlCudaPlatform.log_warnings`) e cai ao consultar a GPU0, mesmo com
CUDA_VISIBLE_DEVICES apontando só para a 5090. Aqui esse aviso é desligado; o resto do
vLLM (que consulta só a GPU visível, pelo UUID) fica igual.

Uso (pegasus-llm.service): .venv/bin/python servidor/scripts/vllm_serve.py serve MODELO ...
"""

import sys

from vllm.platforms import cuda as _cuda


def _sem_aviso_de_gpus(cls) -> None:
    """Não lista as GPUs: a GPU0 com defeito derrubaria a subida."""


# No nível do módulo: vale também se o vLLM criar processos filhos por spawn.
_cuda.NvmlCudaPlatform.log_warnings = classmethod(_sem_aviso_de_gpus)

if __name__ == "__main__":
    from vllm.entrypoints.cli.main import main

    sys.argv[0] = "vllm"
    sys.exit(main())
