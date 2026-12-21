"""Roteiros da 1ª janela (`plano_janela_1.md`), para `janela --roteiro scripts.roteiros:<nome>`.

- `ciclo_a`: B1 experimental até o `/health` e espera o SIGTERM do operador (o `finally`
  da janela recupera). Sem sinal em 15 min, a janela termina pelo fluxo normal e o ciclo
  é reprovado na conferência (o caminho do sinal não foi exercitado).
- `ciclo_b`: o mesmo, esperando o SIGKILL (a guarda recupera). Se a guarda disparar com
  o script vivo, o ciclo também é reprovado (`encerrada_por` não é a guarda).
- `principal` (**só com nova autorização expressa**): 3a instrumentação, 3b marcadores de
  cache e 3c F1 de B1 e B0, cada bloco só se couber antes do prazo dos passos.

**Prazo dos passos:** `supervisao.inicio + guarda_s − 15 min` (a duração pedida na linha
de comando), gravado pela janela. A duração é escolhida pela conferência do orçamento
(`conferir_ciclo orcamento`) para que a indisponibilidade acumulada, mesmo pelo caminho
da guarda, fique no limite autorizado. Um bloco que não cabe é pulado (e os seguintes),
e o motivo vai ao estado: assim os cortes seguem a ordem 3c, 3b, 3a.

Falha de carregamento (R3) ou unidade experimental caída (R4) levantam `Cancelada`: a
janela segue para o R5 e o R6 pelo `finally`. Nenhum passo age sobre a produção nem
sobre o SciTech Ear; as unidades experimentais só sobem por `iniciar_inferencia`.
"""

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path

from scripts import janela
from scripts.comum import EXP
from scripts.janela import Cancelada, Contexto

MODELO_9B = "RedHatAI/Qwen3.5-9B-FP8-dynamic"
REVISAO_9B = "b7b02b9b0e128b5961be3226ce85d71cd52a94a7"  # P4 (checkpoint_B.md, §3.2)
# Os mesmos argumentos da produção (servidor/llm/qwen3.5-9b.env e pegasus-llm.service).
ARGS_PRODUCAO = [
    "--max-model-len",
    "8192",
    "--max-num-seqs",
    "8",
    "--enable-auto-tool-choice",
    "--tool-call-parser",
    "qwen3_coder",
    "--prefix-match-unit",
    "16",
    "--limit-mm-per-prompt.image.count",
    "4",
    "--limit-mm-per-prompt.image.width",
    "512",
    "--limit-mm-per-prompt.image.height",
    "512",
    "--mm-processor-kwargs.size.longest_edge",
    "262144",
    "--limit-mm-per-prompt.video.count",
    "0",
    "--mm-processor-cache-gb",
    "1",
    "--max-num-batched-tokens",
    "2048",
]
# B0 é a produção; a fração da B1 é a estimativa inicial da E2, §2, até a medição da §9.
FRACOES = {"B0": 0.45, "B1": float(os.environ.get("PEGASUS_JANELA_FRACAO_B1", "0.80"))}
VLLM = "pegasus-exp-vllm"
API = "pegasus-exp-api"
PORTA_LLM = 8111
URL_STATUS_API = "http://127.0.0.1:8110/status"
ENV_EXPERIMENTO = Path.home() / ".config" / "robo-pegasus" / "experimento.env"
PYTHON = EXP / "venvs" / "base" / "bin" / "python"
LIMITE_SAUDE_S = 10 * 60
ESPERA_SINAL_A_S = 15 * 60
ESPERA_SINAL_B_S = 60 * 60
RESERVA_BLOCO_S = 5 * 60  # folga dentro do prazo, além da duração prevista do bloco

Passo = Callable[[Contexto], None]


def comando_vllm(config: str, python: Path = PYTHON, exp: Path = EXP) -> list[str]:
    """vLLM experimental com a revisão fixada (P4), na porta 8111, só local."""
    return [
        str(python),
        str(exp / "repo" / "servidor" / "scripts" / "vllm_serve.py"),
        "serve",
        MODELO_9B,
        "--revision",
        REVISAO_9B,
        "--host",
        "127.0.0.1",
        "--port",
        str(PORTA_LLM),
        "--gpu-memory-utilization",
        f"{FRACOES[config]:.2f}",
        *ARGS_PRODUCAO,
    ]


def marcar(ctx: Contexto, nome: str, **extra) -> None:
    """Marco do roteiro no estado da janela (instante de parede e dados)."""
    estado = janela.ler_estado(ctx.amb) or {}
    marcos = list(estado.get("marcos", []))
    marcos.append({"marco": nome, "t": ctx.amb.relogio(), **extra})
    janela.atualizar(ctx.amb, ctx.janela, marcos=marcos)


def prazo_dos_passos(ctx: Contexto) -> float:
    """Instante (relógio de parede) até o qual os passos podem rodar: a duração pedida."""
    sup = (janela.ler_estado(ctx.amb) or {}).get("supervisao")
    if not sup:
        raise Cancelada("supervisão sem registro de início: prazo desconhecido")
    return sup["inicio"] + sup["guarda_s"] - janela.FOLGA_GUARDA_S


def subir(config: str) -> Passo:
    def passo(ctx: Contexto) -> None:
        ctx.iniciar(VLLM, comando_vllm(config), ENV_EXPERIMENTO)
        marcar(ctx, f"vllm_{config}_iniciado")

    return passo


def aguardar_saude(config: str, limite_s: float = LIMITE_SAUDE_S, porta: int = PORTA_LLM) -> Passo:
    """R3: `/health` em até 10 min; unidade parada ou desconhecida durante a espera
    também é falha de carregamento."""

    def passo(ctx: Contexto) -> None:
        fim = ctx.amb.agora() + limite_s
        url = f"http://127.0.0.1:{porta}/health"
        while True:
            if ctx.cancelada():
                raise Cancelada("cancelada durante a subida")
            codigo, _ = ctx.amb.rodar(["curl", "-sf", "--max-time", "5", url], 10)
            if codigo == 0:
                marcar(ctx, f"vllm_{config}_saudavel")
                return
            estado = janela.estado_transitoria(ctx.amb, f"{VLLM}.service")
            if estado not in ("ativa", "em_transicao"):
                raise Cancelada(f"R3: {VLLM} {estado} antes do /health")
            if ctx.amb.agora() >= fim:
                raise Cancelada(f"R3: {VLLM} sem /health em {limite_s:.0f} s")
            ctx.amb.dormir(5)

    return passo


def aguardar_interrupcao(ciclo: str, limite_s: float) -> Passo:
    """Fica à espera do sinal do operador. O SIGTERM vira `Interrompida` aqui dentro;
    o SIGKILL encerra o processo. Sem sinal no prazo, termina com `Cancelada`."""

    def passo(ctx: Contexto) -> None:
        marcar(ctx, f"{ciclo}_pronto_para_interromper")
        fim = ctx.amb.agora() + limite_s
        while not ctx.cancelada():
            if ctx.amb.agora() >= fim:
                raise Cancelada(f"{ciclo}: nenhuma interrupção em {limite_s:.0f} s")
            ctx.amb.dormir(1)

    return passo


def ciclo_a() -> list[Passo]:
    return [subir("B1"), aguardar_saude("B1"), aguardar_interrupcao("ciclo_a", ESPERA_SINAL_A_S)]


class CicloNaoLiberado(RuntimeError):
    """O roteiro se recusa antes do R0: nada é tocado na produção."""


def exigir_aprovados(exp: Path, *ciclos: str) -> None:
    from scripts.conferir_ciclo import veredito_aprovado

    faltam = [c for c in ciclos if veredito_aprovado(exp, c) is None]
    if faltam:
        raise CicloNaoLiberado(
            f"sem veredito com aprovação integral do(s) ciclo(s) {', '.join(faltam).upper()}"
        )


def ciclo_b(exp: Path | None = None) -> list[Passo]:
    """Condição 6 do coordenador: só com o ciclo A aprovado em todos os critérios."""
    exigir_aprovados(exp or EXP, "a")
    return [subir("B1"), aguardar_saude("B1"), aguardar_interrupcao("ciclo_b", ESPERA_SINAL_B_S)]


# --- janela principal (só com nova autorização) -----------------------------------------


def bloco(nome: str, duracao_s: float, executar: Callable[[Contexto, float], None]) -> Passo:
    """Roda o bloco só se ele cabe antes do prazo (com a reserva); senão pula este e os
    seguintes. `executar` recebe o tempo que pode usar."""

    def passo(ctx: Contexto) -> None:
        estado = janela.ler_estado(ctx.amb) or {}
        if estado.get("cortes"):
            return  # um bloco anterior não coube: os seguintes também não rodam
        resta = prazo_dos_passos(ctx) - ctx.amb.relogio()
        if resta < duracao_s + RESERVA_BLOCO_S:
            janela.atualizar(
                ctx.amb, ctx.janela, cortes=[{"bloco": nome, "restavam_s": round(resta)}]
            )
            return
        marcar(ctx, f"{nome}_inicio")
        executar(ctx, min(duracao_s, resta - RESERVA_BLOCO_S))
        marcar(ctx, f"{nome}_fim")

    return passo


def pasta_da_janela(ctx: Contexto) -> Path:
    return ctx.amb.exp / "execucoes" / ctx.janela


def rodar_medicao(ctx: Contexto, nome: str, comando: list[str], limite_s: float) -> dict:
    """Uma medição como subprocesso com limite (o tempo do bloco nunca é excedido). O
    código e a saída vão ao arquivo do bloco; código diferente de 0 não interrompe a
    janela (o resultado do candidato é registrado), mas fica no estado."""
    codigo, saida = ctx.amb.rodar(comando, limite_s)
    registro = {"medicao": nome, "codigo": codigo, "saida": saida[-4000:]}
    destino = pasta_da_janela(ctx) / f"{nome}.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
    marcar(ctx, f"{nome}_codigo", codigo=codigo)
    return registro


DATASETS = Path(__file__).resolve().parent.parent / "datasets"


def casos_f1(ctx: Contexto, datasets: Path = DATASETS) -> Path:
    """Os casos da F1 para B0 e B1 (o mesmo conjunto para as duas): sem as imagens da
    AU8, os 3 de visão saem e isso vai ao estado (comparabilidade: §8 do relatório da
    preparação)."""
    import tomllib

    casos = tomllib.loads((datasets / "f1.toml").read_text(encoding="utf-8"))["casos"]
    faltam = sorted({i for c in casos for i in c.get("imagens", []) if not (datasets / i).exists()})
    destino = pasta_da_janela(ctx) / "f1_casos.json"
    if faltam:
        casos = [c for c in casos if c.get("estrato") != "visao"]
        janela.atualizar(ctx.amb, ctx.janela, f1_visao={"avaliada": False, "faltam": faltam})
    else:
        janela.atualizar(ctx.amb, ctx.janela, f1_visao={"avaliada": True})
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"casos": casos}, ensure_ascii=False), encoding="utf-8")
    return destino


def f1(config: str) -> Callable[[Contexto, float], None]:
    def executar(ctx: Contexto, limite_s: float) -> None:
        casos = pasta_da_janela(ctx) / "f1_casos.json"
        if not casos.exists():
            casos = casos_f1(ctx)
        comando = [
            str(PYTHON),
            "-m",
            "scripts.bateria_isolada",
            "--casos",
            str(casos),
            "--condicao",
            "A1",
            "--url",
            f"http://127.0.0.1:{PORTA_LLM}/v1",
            "--saida",
            str(pasta_da_janela(ctx) / f"f1_{config}.jsonl"),
        ]
        rodar_medicao(ctx, f"f1_{config}", comando, limite_s)

    return executar


def trocar_para(config: str) -> Callable[[Contexto, float], None]:
    """Para o vLLM experimental (pelo nome exato, com a parada confirmada) e sobe outra
    configuração. Falha na parada é tratada como R4/R5: cancela."""

    def executar(ctx: Contexto, limite_s: float) -> None:
        ok, por_que = janela.parar_transitorias(ctx.amb, [f"{VLLM}.service"])
        if not ok:
            raise Cancelada(f"troca para {config}: {por_que}")
        ok, por_que = janela.ausencia_confirmada(ctx.amb, VLLM)
        if not ok:
            raise Cancelada(f"troca para {config}: {por_que}")
        subir(config)(ctx)
        aguardar_saude(config, min(LIMITE_SAUDE_S, limite_s))(ctx)

    return executar


def medicao_externa(modulo: str, *args: str) -> Callable[[Contexto, float], None]:
    """Um executor de `scripts.<modulo>` (instrumentação, cache) com a pasta da janela."""

    def executar(ctx: Contexto, limite_s: float) -> None:
        comando = [
            str(PYTHON),
            "-m",
            f"scripts.{modulo}",
            "--saida",
            str(pasta_da_janela(ctx) / modulo),
            *args,
        ]
        rodar_medicao(ctx, modulo, comando, limite_s)

    return executar


def subir_api(ctx: Contexto, limite_s: float) -> None:
    """API experimental (porta 8110) com o banco fictício da transparência, recriado na
    hora (os dados do exemplo são relativos à data)."""
    from datetime import date

    from app.transparencia import exemplo

    exemplo.criar(ctx.amb.exp / "estado" / "transparencia_ficticia", date.today(), todas=True)
    ctx.iniciar(API, [str(PYTHON), "-m", "app.main"], ENV_EXPERIMENTO)
    marcar(ctx, "api_iniciada")
    fim = ctx.amb.agora() + min(limite_s, 300)
    while True:
        codigo, _ = ctx.amb.rodar(
            ["curl", "-sf", "--max-time", "5", "http://127.0.0.1:8110/status"], 10
        )
        if codigo == 0:
            marcar(ctx, "api_saudavel")
            return
        if ctx.amb.agora() >= fim:
            raise Cancelada("API experimental sem /status em 5 min")
        ctx.amb.dormir(5)


def parar_api(ctx: Contexto, limite_s: float) -> None:
    """3b exige a B1 isolada: a API (e o aquecimento dela) para antes."""
    ok, por_que = janela.parar_transitorias(ctx.amb, [f"{API}.service"])
    if not ok:
        raise Cancelada(f"parada da API experimental: {por_que}")


def em_sequencia(*partes: Callable[[Contexto, float], None]) -> Callable[[Contexto, float], None]:
    def executar(ctx: Contexto, limite_s: float) -> None:
        fim = ctx.amb.agora() + limite_s
        for parte in partes:
            parte(ctx, max(0.0, fim - ctx.amb.agora()))

    return executar


def principal(exp: Path | None = None) -> list[Passo]:
    """AU11: só com os ciclos A e B aprovados integralmente (e a nova autorização
    expressa do coordenador, que é do operador conferir)."""
    exigir_aprovados(exp or EXP, "a", "b")
    return [
        subir("B1"),
        aguardar_saude("B1"),
        bloco(
            "3a_instrumentacao",
            50 * 60,
            em_sequencia(subir_api, medicao_externa("validar_instrumentacao"), parar_api),
        ),
        bloco("3b_cache", 20 * 60, medicao_externa("cache_marcadores")),
        bloco("3c_f1_B1", 20 * 60, f1("B1")),
        bloco("3c_f1_B0", 25 * 60, em_sequencia(trocar_para("B0"), f1("B0"))),
    ]


def main() -> None:
    """Só mostra os comandos do vLLM (conferência antes da janela); não executa nada."""
    json.dump({c: comando_vllm(c) for c in FRACOES}, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
