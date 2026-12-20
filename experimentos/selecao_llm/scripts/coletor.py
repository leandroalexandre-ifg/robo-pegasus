"""Coleta de métricas durante uma execução (E2, §9, §10 e §15).

- GPU a 5 Hz pelo UUID da 5090 (`nvidia-smi -lms 200`, um processo só): potência,
  memória, uso e temperatura;
- processos na 5090 a 1 Hz (memória por PID, para o pico do Whisper);
- `/metrics` do vLLM experimental a 1 Hz (fila, KV, preempções, cache de prefixo,
  tokens).

Grava JSONL brutos em `--saida` (fora do Git). A análise (energia por integração
trapezoidal, lacunas, picos) fica nas funções `energia` e `picos`.

Uso (só no B, com autorização; no A2 só os testes):
    python -m scripts.coletor --saida DIR --duracao-s 1800 --metrics http://127.0.0.1:8111/metrics
"""

import argparse
import asyncio
import json
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from scripts.comum import UUID_5090

CAMPOS_GPU = "uuid,timestamp,power.draw,memory.used,utilization.gpu,temperature.gpu"
LACUNA_S = 1.0  # intervalo acima disso é lacuna (E2, §15.1)
LACUNAS_MAX = 0.01  # execução inválida com mais de 1% do tempo em lacunas
METRICAS = (
    "vllm:num_requests_running",
    "vllm:num_requests_waiting",
    "vllm:kv_cache_usage_perc",
    "vllm:num_preemptions_total",
    "vllm:prefix_cache_queries_total",
    "vllm:prefix_cache_hits_total",
    "vllm:prompt_tokens_total",
    "vllm:generation_tokens_total",
    "vllm:num_requests_waiting_by_reason",
)


def ler_linha_gpu(linha: str) -> dict | None:
    """Uma linha de `--query-gpu=CAMPOS_GPU --format=csv,noheader,nounits`, só da 5090."""
    partes = [p.strip() for p in linha.split(",")]
    if len(partes) != 6 or partes[0] != UUID_5090:
        return None
    try:
        return {
            "potencia_w": float(partes[2]),
            "memoria_mib": int(partes[3]),
            "uso_pct": int(partes[4]),
            "temperatura_c": int(partes[5]),
        }
    except ValueError:
        return None


def ler_prometheus(texto: str, nomes: tuple[str, ...] = METRICAS) -> dict[str, float]:
    """As métricas pedidas do texto do /metrics; com rótulos, a chave leva os rótulos.
    `_created` e comentários ficam de fora."""
    valores: dict[str, float] = {}
    for linha in texto.splitlines():
        if not linha or linha.startswith("#"):
            continue
        nome_rotulos, _, valor = linha.rpartition(" ")
        nome = nome_rotulos.split("{", 1)[0]
        if nome not in nomes:
            continue
        rotulos = nome_rotulos[len(nome) :]
        # Sem o model_name e o engine (iguais em todas as linhas): fica o que distingue.
        partes = [
            r
            for r in rotulos.strip("{}").split(",")
            if r and not r.startswith(("model_name", "engine"))
        ]
        chave = nome + (f"{{{','.join(partes)}}}" if partes else "")
        try:
            valores[chave] = valores.get(chave, 0.0) + float(valor)
        except ValueError:
            continue
    return valores


@dataclass
class Energia:
    total_wh: float
    incremental_wh: float  # total menos o repouso × duração
    duracao_s: float
    lacunas_s: float
    valida: bool  # lacunas ≤ 1% da duração


def energia(amostras: list[tuple[float, float]], repouso_w: float = 0.0) -> Energia:
    """Integração trapezoidal de (instante em s, potência em W). Intervalos acima de
    LACUNA_S contam como lacuna (e não entram no total)."""
    total_j = lacunas = 0.0
    for (t0, p0), (t1, p1) in zip(amostras, amostras[1:], strict=False):
        dt = t1 - t0
        if dt <= 0:
            continue
        if dt > LACUNA_S:
            lacunas += dt
            continue
        total_j += (p0 + p1) / 2 * dt
    duracao = amostras[-1][0] - amostras[0][0] if len(amostras) > 1 else 0.0
    medida = duracao - lacunas
    return Energia(
        total_wh=total_j / 3600,
        incremental_wh=(total_j - repouso_w * medida) / 3600,
        duracao_s=duracao,
        lacunas_s=lacunas,
        valida=duracao > 0 and lacunas <= LACUNAS_MAX * duracao,
    )


def picos(amostras_processos: list[dict]) -> dict[int, int]:
    """Pico de memória (MiB) por PID, das amostras de processos."""
    pico: dict[int, int] = {}
    for a in amostras_processos:
        for pid, mib in a["processos"].items():
            pico[int(pid)] = max(pico.get(int(pid), 0), mib)
    return pico


async def _gpu(saida: Path, ate: float) -> None:
    processo = await asyncio.create_subprocess_exec(
        "nvidia-smi",
        f"--query-gpu={CAMPOS_GPU}",
        "--format=csv,noheader,nounits",
        "-lms",
        "200",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        with saida.open("a", encoding="utf-8") as f:
            while time.time() < ate:
                linha = await asyncio.wait_for(processo.stdout.readline(), 5)
                if not linha:
                    break
                if (dados := ler_linha_gpu(linha.decode())) is not None:
                    f.write(json.dumps({"t": time.time(), **dados}) + "\n")
    finally:
        processo.terminate()
        await processo.wait()


async def _processos(saida: Path, ate: float) -> None:
    with saida.open("a", encoding="utf-8") as f:
        while time.time() < ate:
            processo = await asyncio.create_subprocess_exec(
                "nvidia-smi",
                "--query-compute-apps=gpu_uuid,pid,used_memory",
                "--format=csv,noheader,nounits",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            texto, _ = await processo.communicate()
            processos = {}
            for linha in texto.decode().splitlines():
                partes = [p.strip() for p in linha.split(",")]
                if len(partes) == 3 and partes[0] == UUID_5090:
                    processos[partes[1]] = int(partes[2])
            f.write(json.dumps({"t": time.time(), "processos": processos}) + "\n")
            await asyncio.sleep(1)


async def _metricas(url: str, saida: Path, ate: float) -> None:
    async with httpx.AsyncClient(timeout=2) as cliente:
        with saida.open("a", encoding="utf-8") as f:
            while time.time() < ate:
                t = time.time()
                try:
                    texto = (await cliente.get(url)).text
                    f.write(json.dumps({"t": t, **ler_prometheus(texto)}) + "\n")
                except httpx.HTTPError as e:
                    f.write(json.dumps({"t": t, "erro": type(e).__name__}) + "\n")
                await asyncio.sleep(max(0.0, 1 - (time.time() - t)))


async def coletar(pasta: Path, duracao_s: float, metrics: str | None) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    ate = time.time() + duracao_s
    tarefas = [_gpu(pasta / "gpu.jsonl", ate), _processos(pasta / "processos.jsonl", ate)]
    if metrics:
        tarefas.append(_metricas(metrics, pasta / "metrics.jsonl", ate))
    await asyncio.gather(*tarefas)


def main() -> None:
    parser = argparse.ArgumentParser(description="Coleta de GPU e métricas do vLLM.")
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--duracao-s", type=float, required=True)
    parser.add_argument("--metrics", default=None)
    args = parser.parse_args()
    asyncio.run(coletar(args.saida, args.duracao_s, args.metrics))


if __name__ == "__main__":
    main()
