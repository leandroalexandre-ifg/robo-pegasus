"""Coleta de métricas durante uma execução (E2, §9, §10 e §15).

- GPU a 5 Hz pelo UUID da 5090 (`nvidia-smi --query-gpu … -lms 200`): potência,
  memória, uso e temperatura;
- processos na 5090: 1 Hz por padrão, ou 5 Hz (`--processos-hz 5`) na medição
  específica do pico de memória do Whisper (E2, §9.1);
- `/metrics` do vLLM experimental a 1 Hz.

Cada amostra guarda o relógio de parede (`t`, para datas) e o monotônico (`m`, para
intervalos e durações) e a linha bruta. Amostras inválidas, falhas, timeouts e
respostas HTTP sem sucesso viram registros de erro, nunca valores 0. O
`eventos.jsonl` marca o início, o fim e um encerramento prematuro de cada fonte.

A análise (`integridade`, `energia`, `energia_por_operacao`, `picos`) calcula a
frequência obtida, as lacunas iniciais, finais e internas e a validade (lacunas
≤ 1% da duração, E2 §15.1).

Uso (só no B, com autorização; até lá só os testes):
    python -m scripts.coletor --saida DIR --duracao-s 1800 \\
        --metrics http://127.0.0.1:8111/metrics [--processos-hz 5]
"""

import argparse
import asyncio
import json
import math
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

from scripts.comum import UUID_5090

CAMPOS_GPU = "uuid,timestamp,power.draw,memory.used,utilization.gpu,temperature.gpu"
LACUNA_S = 1.0  # intervalo acima disso é lacuna (E2, §15.1)
FREQUENCIA_GPU_HZ = 5.0
FREQUENCIA_METRICS_HZ = 1.0


def limite_de_lacuna(frequencia_hz: float) -> float:
    """Limite de lacuna de uma fonte: LACUNA_S (1 s, E2 §15.1) nas fontes de 5 Hz e dois
    períodos nas mais lentas. Numa fonte de 1 Hz, um limite de 1 s marcava como lacuna
    quase todo intervalo normal (1,001 a 1,003 s na E1). A energia continua com LACUNA_S."""
    return max(LACUNA_S, 2.0 / frequencia_hz)


LACUNAS_MAX = 0.01  # execução inválida com mais de 1% do tempo em lacunas
LIMITE_NVIDIA_S = 5.0
LIMITE_HTTP_S = 2.0
MANIFESTO = "manifesto.json"
ARQUIVOS = ("gpu.jsonl", "processos.jsonl", "metrics.jsonl", "eventos.jsonl")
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
    """Uma linha de `--query-gpu=CAMPOS_GPU --format=csv,noheader,nounits` da 5090.
    None se for de outra GPU ou se algum campo não for um número ("[N/A]")."""
    partes = [p.strip() for p in linha.split(",")]
    if len(partes) != 6 or partes[0] != UUID_5090:
        return None
    try:
        valores = {
            "potencia_w": float(partes[2]),
            "memoria_mib": int(partes[3]),
            "uso_pct": int(partes[4]),
            "temperatura_c": int(partes[5]),
        }
    except ValueError:
        return None
    # 5º parecer: "nan", "inf" e negativos não são medidas (float("nan") passava)
    if not all(math.isfinite(v) and v >= 0 for v in valores.values()):
        return None
    if valores["uso_pct"] > 100:
        return None
    return valores


def ler_processos(saida: str) -> dict[str, int] | None:
    """`--query-compute-apps=gpu_uuid,pid,used_memory --format=csv,noheader,nounits`:
    PID → MiB na 5090. Saída vazia é "sem processos"; linha inválida dá None."""
    processos = {}
    for linha in saida.splitlines():
        if not linha.strip():
            continue
        partes = [p.strip() for p in linha.split(",")]
        if len(partes) != 3:
            return None
        if partes[0] != UUID_5090:
            continue
        if not partes[1].isdigit() or not partes[2].isdigit():
            return None
        processos[partes[1]] = int(partes[2])
    return processos


def ler_prometheus(texto: str, nomes: tuple[str, ...] = METRICAS) -> dict[str, float]:
    """As métricas pedidas do texto do /metrics; com rótulos, a chave leva os rótulos
    que distinguem as séries. Métrica ausente fica ausente (nunca 0)."""
    valores: dict[str, float] = {}
    for linha in texto.splitlines():
        if not linha or linha.startswith("#"):
            continue
        nome_rotulos, _, valor = linha.rpartition(" ")
        nome = nome_rotulos.split("{", 1)[0]
        if nome not in nomes:
            continue
        rotulos = nome_rotulos[len(nome) :].strip("{}")
        partes = [r for r in rotulos.split(",") if r and not r.startswith(("model_name", "engine"))]
        chave = nome + (f"{{{','.join(partes)}}}" if partes else "")
        try:
            numero = float(valor)
        except ValueError:
            continue
        if not math.isfinite(numero):  # NaN/Inf: ausente (5º parecer)
            continue
        valores[chave] = valores.get(chave, 0.0) + numero
    return valores


def serie(amostras: list[dict], chave: str) -> list[float | None]:
    """A série de uma métrica; amostra com erro ou sem a métrica dá None (ausente)."""
    return [None if "erro" in a else a.get(chave) for a in amostras]


# --- análise -----------------------------------------------------------------------------


@dataclass
class Integridade:
    amostras: int
    invalidas: int
    frequencia_hz: float | None  # obtida, pelo relógio monotônico
    limite_lacuna_s: float
    lacuna_inicial_s: float
    lacuna_final_s: float
    lacunas_internas_s: float
    fracao_lacunas: float
    encerramento_prematuro: bool
    valida: bool


def integridade(
    amostras: list[dict],
    inicio_m: float,
    fim_m: float,
    prematuro: bool = False,
    limite_s: float = LACUNA_S,
) -> Integridade:
    """Amostras válidas são as sem "erro"/"invalida". Lacunas: do início à primeira
    amostra, da última ao fim e, entre amostras, todo intervalo acima de `limite_s`
    (`limite_de_lacuna` da frequência nominal da fonte)."""
    validas = sorted(a["m"] for a in amostras if "erro" not in a and not a.get("invalida"))
    duracao = max(fim_m - inicio_m, 0.0)
    if not validas:
        return Integridade(
            len(amostras), len(amostras), None, limite_s, duracao, 0.0, 0.0, 1.0, prematuro, False
        )
    inicial = max(validas[0] - inicio_m, 0.0)
    final = max(fim_m - validas[-1], 0.0)
    internas = sum(b - a for a, b in zip(validas, validas[1:], strict=False) if b - a > limite_s)
    lacunas = internas + (inicial if inicial > limite_s else 0) + (final if final > limite_s else 0)
    fracao = lacunas / duracao if duracao else 1.0
    span = validas[-1] - validas[0]
    frequencia = (len(validas) - 1) / span if span > 0 else None
    return Integridade(
        amostras=len(amostras),
        invalidas=len(amostras) - len(validas),
        frequencia_hz=frequencia,
        limite_lacuna_s=limite_s,
        lacuna_inicial_s=inicial,
        lacuna_final_s=final,
        lacunas_internas_s=internas,
        fracao_lacunas=fracao,
        encerramento_prematuro=prematuro,
        valida=not prematuro and fracao <= LACUNAS_MAX,
    )


@dataclass
class Energia:
    """Energia da GPU inteira (medida), incremental (menos o repouso × duração) e a
    duração efetivamente medida. A estimativa por operação vem de
    `energia_por_operacao` e é rotulada como estimada."""

    gpu_inteira_wh: float
    incremental_wh: float
    duracao_medida_s: float
    lacunas_s: float
    valida: bool


def energia(amostras: list[tuple[float, float]], repouso_w: float = 0.0) -> Energia:
    """Integração trapezoidal de (instante monotônico em s, potência em W). Intervalos
    acima de LACUNA_S são lacunas e não entram no total."""
    total_j = lacunas = medida = 0.0
    for (t0, p0), (t1, p1) in zip(amostras, amostras[1:], strict=False):
        dt = t1 - t0
        if dt <= 0:
            continue
        if dt > LACUNA_S:
            lacunas += dt
            continue
        total_j += (p0 + p1) / 2 * dt
        medida += dt
    duracao = amostras[-1][0] - amostras[0][0] if len(amostras) > 1 else 0.0
    return Energia(
        gpu_inteira_wh=total_j / 3600,
        incremental_wh=(total_j - repouso_w * medida) / 3600,
        duracao_medida_s=medida,
        lacunas_s=lacunas,
        valida=duracao > 0 and lacunas <= LACUNAS_MAX * duracao,
    )


def energia_por_operacao(e: Energia, operacoes: int) -> dict:
    """Consumo **estimado** por operação (turno ou pedido): a energia incremental
    dividida pelas operações do intervalo. Não é uma medida por operação."""
    return {
        "estimado_wh_por_operacao": e.incremental_wh / operacoes
        if operacoes and e.valida
        else None,
        "operacoes": operacoes,
        "base": "incremental",
    }


def picos(amostras_processos: list[dict]) -> dict[int, int]:
    """Pico de memória (MiB) por PID, das amostras de processos válidas."""
    pico: dict[int, int] = {}
    for a in amostras_processos:
        for pid, mib in (a.get("processos") or {}).items():
            pico[int(pid)] = max(pico.get(int(pid), 0), mib)
    return pico


# --- coleta ------------------------------------------------------------------------------


class SeriesMisturadas(Exception):
    """Registros de outra coleta na pasta (ou pasta sem manifesto)."""


class Gravador:
    """Uma coleta por pasta (5º parecer): a pasta precisa estar vazia, o manifesto é
    criado com escrita exclusiva e todo registro leva o id da coleta."""

    def __init__(
        self,
        pasta: Path,
        relogio: Callable[[], float],
        mono: Callable[[], float],
        parametros: dict | None = None,
    ):
        self.pasta = pasta
        self.relogio = relogio
        self.mono = mono
        pasta.mkdir(parents=True, exist_ok=True)
        if any(pasta.iterdir()):
            raise FileExistsError(f"pasta de coleta já usada: {pasta}")
        self.coleta = secrets.token_hex(6)
        manifesto = {"coleta": self.coleta, "t": relogio(), "m": mono(), **(parametros or {})}
        with (pasta / MANIFESTO).open("x", encoding="utf-8") as f:
            json.dump(manifesto, f, ensure_ascii=False)

    def gravar(self, arquivo: str, **dados) -> None:
        registro = {"c": self.coleta, "t": self.relogio(), "m": self.mono(), **dados}
        with (self.pasta / arquivo).open("a", encoding="utf-8") as f:
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")


async def _linhas_nvidia(comando: list[str]) -> AsyncIterator[str]:
    processo = await asyncio.create_subprocess_exec(
        *comando, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        while linha := await processo.stdout.readline():
            yield linha.decode()
    finally:
        if processo.returncode is None:
            processo.terminate()
        await processo.wait()


async def _consultar_nvidia(comando: list[str]) -> tuple[int, str]:
    processo = await asyncio.create_subprocess_exec(
        *comando, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        saida, _ = await asyncio.wait_for(processo.communicate(), LIMITE_NVIDIA_S)
    except TimeoutError:
        processo.kill()
        await processo.wait()
        raise
    return processo.returncode, saida.decode()


COMANDO_GPU = [
    "nvidia-smi",
    f"--query-gpu={CAMPOS_GPU}",
    "--format=csv,noheader,nounits",
    "-lms",
    "200",
]
COMANDO_PROCESSOS = [
    "nvidia-smi",
    "--query-compute-apps=gpu_uuid,pid,used_memory",
    "--format=csv,noheader,nounits",
]


async def coletar_gpu(
    g: Gravador,
    ate_m: float,
    linhas: Callable[[], AsyncIterator[str]] = lambda: _linhas_nvidia(COMANDO_GPU),
) -> None:
    """Um processo `-lms 200`; cada linha vira uma amostra (ou uma inválida). Sem linha
    nova em LIMITE_NVIDIA_S, grava o timeout e reabre o processo."""
    g.gravar("eventos.jsonl", fonte="gpu", evento="inicio")
    while g.mono() < ate_m:
        fluxo = linhas()
        try:
            while g.mono() < ate_m:
                espera = min(LIMITE_NVIDIA_S, max(ate_m - g.mono(), 0.01))
                try:
                    linha = await asyncio.wait_for(anext(fluxo), espera)
                except StopAsyncIteration:
                    if g.mono() < ate_m:
                        g.gravar("eventos.jsonl", fonte="gpu", evento="encerramento_prematuro")
                        return
                    break
                except TimeoutError:
                    if g.mono() < ate_m:  # sem linha nova no prazo: reabre o processo
                        g.gravar("gpu.jsonl", erro="timeout")
                    break
                dados = ler_linha_gpu(linha)
                if dados is None:
                    if UUID_5090 in linha or "," not in linha:
                        g.gravar("gpu.jsonl", invalida=True, bruto=linha.strip())
                    continue
                g.gravar("gpu.jsonl", bruto=linha.strip(), **dados)
        finally:
            await fluxo.aclose()
    g.gravar("eventos.jsonl", fonte="gpu", evento="fim")


async def coletar_processos(
    g: Gravador,
    ate_m: float,
    hz: float = 1.0,
    consultar: Callable[[], Awaitable[tuple[int, str]]] = lambda: _consultar_nvidia(
        COMANDO_PROCESSOS
    ),
) -> None:
    periodo = 1 / hz
    g.gravar("eventos.jsonl", fonte="processos", evento="inicio", hz=hz)
    while (inicio := g.mono()) < ate_m:
        try:
            codigo, saida = await consultar()
        except (TimeoutError, OSError) as e:
            g.gravar("processos.jsonl", erro=type(e).__name__)
        else:
            processos = ler_processos(saida) if codigo == 0 else None
            if processos is None:
                g.gravar("processos.jsonl", erro=f"codigo {codigo} ou saida invalida", bruto=saida)
            else:
                g.gravar("processos.jsonl", processos=processos, bruto=saida)
        await asyncio.sleep(max(0.0, periodo - (g.mono() - inicio)))
    g.gravar("eventos.jsonl", fonte="processos", evento="fim")


async def coletar_metricas(
    g: Gravador, url: str, ate_m: float, transporte: httpx.AsyncBaseTransport | None = None
) -> None:
    g.gravar("eventos.jsonl", fonte="metrics", evento="inicio")
    async with httpx.AsyncClient(timeout=LIMITE_HTTP_S, transport=transporte) as cliente:
        while (inicio := g.mono()) < ate_m:
            try:
                resposta = await cliente.get(url)
            except httpx.HTTPError as e:
                g.gravar("metrics.jsonl", erro=type(e).__name__)
            else:
                if resposta.status_code != 200:
                    g.gravar("metrics.jsonl", erro=f"http {resposta.status_code}")
                else:
                    g.gravar("metrics.jsonl", http=200, **ler_prometheus(resposta.text))
            await asyncio.sleep(max(0.0, 1 - (g.mono() - inicio)))
    g.gravar("eventos.jsonl", fonte="metrics", evento="fim")


def ler_jsonl(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    return [
        json.loads(linha) for linha in caminho.read_text(encoding="utf-8").splitlines() if linha
    ]


def conferir_series(pasta: Path) -> str:
    """O id da coleta do manifesto; levanta `SeriesMisturadas` se algum registro é de
    outra coleta."""
    try:
        coleta = json.loads((pasta / MANIFESTO).read_text(encoding="utf-8"))["coleta"]
    except (OSError, ValueError, KeyError) as e:
        raise SeriesMisturadas(f"sem manifesto válido em {pasta}") from e
    for arquivo in ARQUIVOS:
        for registro in ler_jsonl(pasta / arquivo):
            if registro.get("c") != coleta:
                raise SeriesMisturadas(f"{arquivo}: registro de outra coleta ({registro.get('c')})")
    return coleta


def resumo(pasta: Path) -> dict:
    """Integridade de cada fonte, a partir dos arquivos brutos (de uma só coleta)."""
    conferir_series(pasta)
    eventos = ler_jsonl(pasta / "eventos.jsonl")
    manifesto = json.loads((pasta / MANIFESTO).read_text(encoding="utf-8"))
    saida = {}
    for fonte, arquivo, hz in (
        ("gpu", "gpu.jsonl", FREQUENCIA_GPU_HZ),
        ("processos", "processos.jsonl", manifesto.get("processos_hz")),
        ("metrics", "metrics.jsonl", FREQUENCIA_METRICS_HZ),
    ):
        marcas = [e for e in eventos if e["fonte"] == fonte]
        if not marcas:
            continue
        if hz is None:  # sem a frequência pedida, o limite de lacuna fica indefinido
            raise ValueError(f"manifesto sem a frequência da fonte {fonte}")
        inicio = next(e["m"] for e in marcas if e["evento"] == "inicio")
        fins = [e["m"] for e in marcas if e["evento"] in ("fim", "encerramento_prematuro")]
        prematuro = any(e["evento"] == "encerramento_prematuro" for e in marcas)
        fim = (
            fins[-1] if fins else max((a["m"] for a in ler_jsonl(pasta / arquivo)), default=inicio)
        )
        saida[fonte] = asdict(
            integridade(
                ler_jsonl(pasta / arquivo), inicio, fim, prematuro or not fins, limite_de_lacuna(hz)
            )
        )
    return saida


async def coletar(pasta: Path, duracao_s: float, metrics: str | None, processos_hz: float) -> None:
    g = Gravador(
        pasta,
        time.time,
        time.monotonic,
        {"duracao_s": duracao_s, "metrics": metrics, "processos_hz": processos_hz},
    )
    ate = time.monotonic() + duracao_s
    tarefas = [coletar_gpu(g, ate), coletar_processos(g, ate, processos_hz)]
    if metrics:
        tarefas.append(coletar_metricas(g, metrics, ate))
    await asyncio.gather(*tarefas)
    with (pasta / "resumo.json").open("x", encoding="utf-8") as f:
        json.dump(resumo(pasta), f, indent=1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Coleta de GPU e métricas do vLLM.")
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument("--duracao-s", type=float, required=True)
    parser.add_argument("--metrics", default=None)
    parser.add_argument("--processos-hz", type=float, choices=(1.0, 5.0), default=1.0)
    args = parser.parse_args()
    asyncio.run(coletar(args.saida, args.duracao_s, args.metrics, args.processos_hz))


if __name__ == "__main__":
    main()
