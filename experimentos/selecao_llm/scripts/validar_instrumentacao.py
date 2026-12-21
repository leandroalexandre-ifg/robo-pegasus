"""Validação da instrumentação com a API experimental (E2, §7.1; bloco 3a da janela
principal, **só com nova autorização expressa**).

1. **Cenários** pelo `scripts.cliente_ws` (tablets `exp-*`, porta 8110), um por
   caminho principal alcançável por voz, mais uma interrupção (`--abortar`) e uma falha
   (busca obrigatória com o SearXNG da produção parado na janela). Para cada um, o
   registro da sessão no `turnos.jsonl` experimental é conferido: tipo, caminho
   principal, falha, `interrompido`, os dois pares de tempos do "Deixa eu ver…" (o
   intermediário antes do informativo) e a coerência de `so_auxiliares` e
   `sem_chamada_llm` com as chamadas registradas.
2. **Tokens:** numa sequência isolada (logo depois de um aquecimento, que tem período
   fixo de 60 s, e terminada em menos de 50 s), a soma dos tokens das chamadas
   registradas tem de ser **igual** à variação do `/metrics` (tolerância 0), e o
   número de pedidos também.
3. **Pico do Whisper** (E2, §9.1): 8 falas longas ao mesmo tempo, com o coletor a 5 Hz.

O turno especulativo cancelado (`previa_cancelada`) não é reproduzível pelo cliente
atual (ele confirma o fim da fala); fica coberto pelos testes do A2 e marcado como
"não validado ao vivo" no resultado.

Uso: python -m scripts.validar_instrumentacao --saida DIR
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx

from scripts.coletor import ler_prometheus
from scripts.comum import EXP

URL_WS = "ws://127.0.0.1:8110/ws"
URL_METRICS = "http://127.0.0.1:8111/metrics"
PYTHON = EXP / "venvs" / "base" / "bin" / "python"
SERVIDOR = EXP / "repo" / "servidor"
FALAS = EXP / "janela" / "falas"
TURNOS = EXP / "estado" / "robo-pegasus"
ENV = Path.home() / ".config" / "robo-pegasus" / "experimento.env"
METRICAS_TOKENS = (
    "vllm:prompt_tokens_total",
    "vllm:generation_tokens_total",
    "vllm:request_success_total",
)
_SESSAO = re.compile(r"sessão ([0-9a-f]+)")

CENARIOS = [
    {"id": "livre", "fala": "O que você mais gosta de fazer?", "caminhos": ["livre"]},
    {"id": "conta", "fala": "Quanto é sete vezes oito?", "caminhos": ["ferramenta", "livre"]},
    {
        "id": "clima",
        "fala": "Vai chover amanhã em Inhumas?",
        "caminhos": ["ferramenta"],
        "deixa_eu_ver": True,
    },
    {
        "id": "conhecimento",
        "fala": "Onde fica a biblioteca do câmpus Inhumas?",
        "caminhos": ["conhecimento", "regra:encaminhamento"],
    },
    {"id": "piada", "fala": "Me conta uma piada.", "caminhos": ["regra:piada"]},
    {"id": "palavrao", "fala": "Você é um imbecil.", "caminhos": ["seguranca:palavrao"]},
    {
        "id": "busca_sem_searxng",
        "fala": "Qual foi o placar do último jogo do Goiás?",
        "caminhos": ["ferramenta"],
        "falha": ["parcial", "total"],
    },
    {
        "id": "interrupcao",
        "fala": "Me fala do câmpus Inhumas.",
        "opcoes": ["--abortar"],
        "tipo": "interrompido",
    },
]
FALA_LONGA = (
    "Pegasus, eu queria saber como funciona o câmpus Inhumas, quais cursos técnicos e "
    "superiores existem lá, como são as aulas de laboratório e se a biblioteca abre aos "
    "sábados, porque eu estou pensando em fazer a prova no ano que vem."
)


def tokens_dos_tablets(arquivo: Path = ENV) -> dict[str, str]:
    """Os tokens `exp-*` do experimento.env (lidos aqui, nunca impressos)."""
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        if linha.startswith("PEGASUS_TABLETS="):
            pares = linha.partition("=")[2].split(",")
            return dict(p.split(":", 1) for p in pares)
    raise ValueError("PEGASUS_TABLETS ausente no experimento.env")


def falar(
    wav: Path, token: str, saida: Path, opcoes: list[str], limite_s: float = 120
) -> str | None:
    """Um turno pelo cliente; devolve a sessão (None se não conectou)."""
    r = subprocess.run(
        [
            str(PYTHON),
            "-m",
            "scripts.cliente_ws",
            str(wav),
            "-o",
            str(saida),
            "--url",
            URL_WS,
            *opcoes,
        ],
        cwd=SERVIDOR,
        env={**os.environ, "PEGASUS_TOKEN": token},
        capture_output=True,
        text=True,
        timeout=limite_s,
    )
    achada = _SESSAO.search(r.stdout)
    return achada.group(1) if achada else None


def registros(pasta: Path = TURNOS) -> list[dict]:
    linhas = []
    for arquivo in sorted(pasta.glob("turnos.jsonl*")):
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            try:
                linhas.append(json.loads(linha))
            except ValueError:
                continue
    return linhas


def avaliar_cenario(cenario: dict, regs: list[dict]) -> dict:
    """Critérios da E2, §7.1, para os registros da sessão do cenário."""
    problemas = []
    tipo = cenario.get("tipo", "turno")
    do_tipo = [r for r in regs if r.get("tipo") == tipo]
    if len(do_tipo) != 1:
        return {"ok": False, "problemas": [f"{len(do_tipo)} registros do tipo {tipo}"]}
    r = do_tipo[0]
    ex = r.get("execucao") or {}
    resultado = ex.get("resultado") or {}
    if not ex:
        problemas.append("sem o objeto execucao")
    if "caminhos" in cenario and ex.get("caminho_principal") not in cenario["caminhos"]:
        problemas.append(f"caminho {ex.get('caminho_principal')} fora de {cenario['caminhos']}")
    if "falha" in cenario and resultado.get("falha") not in cenario["falha"]:
        problemas.append(f"falha {resultado.get('falha')} fora de {cenario['falha']}")
    if tipo == "interrompido" and resultado.get("interrompido") is not True:
        problemas.append("interrupção sem interrompido = true")
    if cenario.get("deixa_eu_ver"):
        ms = r.get("ms") or {}
        pares = ("intermediario_audio", "intermediario_envio", "resposta_primeiro_audio")
        if any(ms.get(k) is None for k in pares):
            problemas.append(
                f"tempos do 'Deixa eu ver…' ausentes: {[k for k in pares if ms.get(k) is None]}"
            )
        elif ms["intermediario_audio"] >= ms["resposta_primeiro_audio"]:
            problemas.append("intermediário depois do informativo")
    chamadas = [c for c in ex.get("componentes", []) if str(c.get("nome", "")).startswith("llm:")]
    ind = ex.get("indicadores") or {}
    if ex and ind.get("sem_chamada_llm") != (not chamadas):
        problemas.append("sem_chamada_llm incoerente com as chamadas")
    so_aux = bool(chamadas) and all(c.get("auxiliar") for c in chamadas)
    so_aux = so_aux and resultado.get("origem_texto") != "llm"
    if ex and ind.get("so_auxiliares") != so_aux:
        problemas.append("so_auxiliares incoerente com as chamadas")
    return {
        "ok": not problemas,
        "problemas": problemas,
        "caminho": ex.get("caminho_principal"),
        "falha": resultado.get("falha"),
    }


def soma_tokens(regs: list[dict]) -> dict[str, int | None]:
    """Soma dos tokens das chamadas registradas; None se alguma ficou sem `usage`."""
    prompt = completion = pedidos = 0
    for r in regs:
        for c in (r.get("execucao") or {}).get("componentes", []):
            if not str(c.get("nome", "")).startswith("llm:"):
                continue
            if c.get("prompt_tokens") is None or c.get("completion_tokens") is None:
                return {"prompt": None, "completion": None, "pedidos": None}
            prompt += c["prompt_tokens"]
            completion += c["completion_tokens"]
            pedidos += 1
    return {"prompt": prompt, "completion": completion, "pedidos": pedidos}


def comparar_tokens(antes: dict, depois: dict, regs: list[dict]) -> dict:
    """Tolerância 0 entre o /metrics e as chamadas registradas."""
    delta = {
        "prompt": depois["vllm:prompt_tokens_total"] - antes["vllm:prompt_tokens_total"],
        "completion": depois["vllm:generation_tokens_total"]
        - antes["vllm:generation_tokens_total"],
        "pedidos": depois["vllm:request_success_total"] - antes["vllm:request_success_total"],
    }
    registrado = soma_tokens(regs)
    ok = all(registrado[k] is not None and registrado[k] == delta[k] for k in delta)
    return {"ok": ok, "metrics": delta, "registrado": registrado}


def _metrics() -> dict[str, float]:
    texto = httpx.get(URL_METRICS, timeout=5).text
    valores = ler_prometheus(texto, METRICAS_TOKENS)
    # request_success_total vem por finished_reason: soma as séries.
    soma: dict[str, float] = {}
    for chave, v in valores.items():
        nome = chave.split("{", 1)[0]
        soma[nome] = soma.get(nome, 0.0) + v
    return soma


def sequencia_isolada(token: str, saida: Path, tentativas: int = 3) -> dict:
    """Espera um aquecimento (pedido novo sem turno em curso) e roda um turno em menos de
    50 s, antes do próximo aquecimento."""
    for _ in range(tentativas):
        base = _metrics()
        fim = time.monotonic() + 75
        while time.monotonic() < fim:
            time.sleep(0.5)
            agora = _metrics()
            if agora.get("vllm:request_success_total", 0) > base.get(
                "vllm:request_success_total", 0
            ):
                break
        else:
            continue
        inicio = time.monotonic()
        antes = _metrics()
        sessao = falar(FALAS / "livre.wav", token, saida / "tokens.wav", [])
        time.sleep(2)  # emoção em paralelo pode terminar depois da resposta
        depois = _metrics()
        if time.monotonic() - inicio < 50 and sessao:
            regs = [r for r in registros() if r.get("sessao") == sessao]
            return {"sessao": sessao, **comparar_tokens(antes, depois, regs)}
    return {"ok": False, "motivo": "sem sequência isolada em 3 tentativas"}


def pico_whisper(tokens: dict[str, str], saida: Path, duracao_s: int = 90) -> dict:
    """8 falas longas simultâneas, com o coletor a 5 Hz (processos)."""
    coletor = subprocess.Popen(
        [
            str(PYTHON),
            "-m",
            "scripts.coletor",
            "--saida",
            str(saida / "coletor_whisper"),
            "--duracao-s",
            str(duracao_s),
            "--metrics",
            URL_METRICS,
            "--processos-hz",
            "5",
        ],
    )
    time.sleep(5)
    clientes = [
        subprocess.Popen(
            [
                str(PYTHON),
                "-m",
                "scripts.cliente_ws",
                str(FALAS / "longa.wav"),
                "-o",
                str(saida / f"longa_{i}.wav"),
                "--url",
                URL_WS,
            ],
            cwd=SERVIDOR,
            env={**os.environ, "PEGASUS_TOKEN": tokens[f"exp-{i}"]},
            stdout=subprocess.DEVNULL,
        )
        for i in range(1, 9)
    ]
    codigos = [c.wait(timeout=duracao_s) for c in clientes]
    coletor.wait(timeout=duracao_s + 30)
    return {
        "clientes": codigos,
        "coletor": coletor.returncode,
        "pasta": str(saida / "coletor_whisper"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--saida", type=Path, required=True)
    args = parser.parse_args()
    args.saida.mkdir(parents=True, exist_ok=False)
    tokens = tokens_dos_tablets()
    resultado: dict = {"cenarios": {}, "previa_cancelada": "não validado ao vivo (testes do A2)"}
    for i, c in enumerate(CENARIOS):
        token = tokens[f"exp-{1 + i % 8}"]
        sessao = falar(
            FALAS / f"{c['id']}.wav", token, args.saida / f"{c['id']}.wav", c.get("opcoes", [])
        )
        time.sleep(3)
        regs = [r for r in registros() if r.get("sessao") == sessao] if sessao else []
        resultado["cenarios"][c["id"]] = {"sessao": sessao, **avaliar_cenario(c, regs)}
    resultado["tokens"] = sequencia_isolada(tokens["exp-1"], args.saida)
    resultado["pico_whisper"] = pico_whisper(tokens, args.saida)
    resultado["ok"] = (
        all(v["ok"] for v in resultado["cenarios"].values()) and resultado["tokens"]["ok"]
    )
    (args.saida / "resultado.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
    print(json.dumps({"ok": resultado["ok"]}))
    sys.exit(0 if resultado["ok"] else 1)


if __name__ == "__main__":
    main()
