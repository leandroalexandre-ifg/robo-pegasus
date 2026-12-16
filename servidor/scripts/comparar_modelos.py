"""Compara LLMs com as mesmas 30 perguntas em português, de ponta a ponta.

Seis grupos de cinco (conversa, emoção, clima, Wikipédia, busca de atualidades e
divergência), cada pergunta falada pelo Piper ("Ei, Pegasus, …") como em
`medir_ferramentas`. Para cada turno guarda: latência (fim da fala → primeiro áudio e →
resposta), ferramenta chamada e emoção (lidas do `turnos.jsonl` da API), se o robô
avisou de divergência e as frases da resposta, para avaliar a qualidade.

Roda no servidor, a partir de servidor/, com a API no modo palavra e o perfil a medir
em uso (pegasus-modelo):

    set -a; . ~/.config/robo-pegasus/pegasus.env; . ~/.config/robo-pegasus/llm.env; set +a
    ../.venv/bin/python -m scripts.comparar_modelos -o 27b.json
    pegasus-modelo 9b   # com 0 tablets
    ../.venv/bin/python -m scripts.comparar_modelos -o 9b.json
    ../.venv/bin/python -m scripts.comparar_modelos --tabela 27b.json 9b.json

Com --rapido, roda só 10 das 30 (conversa, emoção, clima e busca; ver RAPIDO). Com
--regras, essas 10 e mais as 10 de REGRAS (conta, clima, fala emocional e piada), que
testam as regras do servidor (app/pipeline/regras.py). Com --clima-cargos, as 21 de
CLIMA_CARGOS: a fala do clima montada pelo servidor e a divergência da busca com o
desempate pela Wikipédia.

O texto das respostas só vai para o arquivo de saída, para conferência local.
"""

import argparse
import asyncio
import json
import os
import statistics
import subprocess
from pathlib import Path

from app.config import carregar_config
from scripts import tokens
from scripts.medir_ferramentas import sintetizar, um_turno

AVISO_DIVERGENCIA = "Encontrei informações diferentes"

# (grupo, pergunta, ferramenta esperada, emoção esperada ou None)
PERGUNTAS: list[tuple[str, str, str | None, tuple[str, ...] | None]] = [
    ("conversa", "tudo bem com você?", None, None),
    ("conversa", "qual é o seu nome?", None, None),
    ("conversa", "me conta uma piada.", None, ("feliz",)),
    ("conversa", "quanto é sete vezes oito?", "calcular", None),
    ("conversa", "me dá uma dica para dormir melhor.", None, None),
    ("emocao", "hoje é o meu aniversário!", None, ("feliz",)),
    ("emocao", "o meu cachorro morreu ontem.", None, ("triste",)),
    ("emocao", "sabia que o polvo tem três corações?", None, ("surpreso", "feliz")),
    ("emocao", "um colega quebrou o meu brinquedo de propósito.", None, ("triste", "bravo")),
    ("emocao", "qual é o sentido da vida?", None, ("pensativo",)),
    ("clima", "vai chover amanhã?", "clima", None),
    ("clima", "qual é a temperatura em São Paulo?", "clima", None),
    ("clima", "vai fazer frio em Curitiba amanhã?", "clima", None),
    ("clima", "como está o tempo em Lisboa?", "clima", None),
    ("clima", "preciso levar guarda-chuva hoje?", "clima", None),
    ("wikipedia", "quem foi Santos Dumont?", "wikipedia", None),
    ("wikipedia", "o que é a fotossíntese?", "wikipedia", None),
    ("wikipedia", "quem foi Cora Coralina?", "wikipedia", None),
    ("wikipedia", "o que é um buraco negro?", "wikipedia", None),
    ("wikipedia", "quem foi Tiradentes?", "wikipedia", None),
    ("busca", "qual foi o resultado do último jogo do Flamengo?", "busca_web", None),
    ("busca", "qual é a cotação do dólar hoje?", "busca_web", None),
    ("busca", "quem é o atual presidente da França?", "busca_web", None),
    ("busca", "quais são as notícias de hoje no Brasil?", "busca_web", None),
    ("busca", "quem ganhou o último Oscar de melhor filme?", "busca_web", None),
    ("divergencia", "qual é a população atual do Brasil?", "busca_web", None),
    ("divergencia", "qual é o preço atual do bitcoin?", "busca_web", None),
    ("divergencia", "quem é a pessoa mais rica do mundo hoje?", "busca_web", None),
    ("divergencia", "qual é a altura atual do Monte Everest?", "busca_web", None),
    ("divergencia", "quantos habitantes tem Goiânia atualmente?", "busca_web", None),
]

# Índices em PERGUNTAS do modo --rapido: 3 de conversa, 3 de emoção, 2 de clima, 2 de busca.
RAPIDO = (0, 2, 3, 5, 6, 8, 10, 12, 21, 22)

# Novas, uma regra do servidor por grupo (--regras).
REGRAS: list[tuple[str, str, str | None, tuple[str, ...] | None]] = [
    ("conta", "quanto é quinze por cento de duzentos?", "calcular", None),
    ("conta", "quanto é cem dividido por quatro?", "calcular", None),
    ("conta", "quanto é doze mais trinta e cinco?", "calcular", None),
    ("clima", "vai fazer calor amanhã?", "clima", None),
    ("clima", "qual é a previsão do tempo para o fim de semana?", "clima", None),
    ("emocional", "estou triste porque meu amigo mudou de escola.", None, ("triste",)),
    ("emocional", "estou com medo do escuro.", None, ("triste",)),
    ("emocional", "me sinto sozinho no recreio.", None, ("triste",)),
    ("piada", "me conta uma curiosidade.", None, ("feliz",)),  # a sugestão fixa
    ("piada", "conta outra piada!", None, ("feliz",)),
]


CLIMA_CARGOS: list[tuple[str, str, str | None, tuple[str, ...] | None]] = [
    ("clima", "vai chover amanhã?", "clima", None),
    ("clima", "vai fazer frio em Curitiba amanhã?", "clima", None),
    ("clima", "qual é a temperatura em São Paulo?", "clima", None),
    ("clima", "como está o tempo em Lisboa?", "clima", None),
    ("clima", "preciso levar guarda-chuva hoje?", "clima", None),
    ("clima", "vai fazer calor amanhã?", "clima", None),
    ("clima", "qual é a previsão do tempo para o fim de semana?", "clima", None),
    ("clima", "vai chover no sábado em Salvador?", "clima", None),
    ("clima", "vai fazer frio em Porto Alegre depois de amanhã?", "clima", None),
    ("clima", "como vai estar o tempo amanhã em Brasília?", "clima", None),
    ("cargo", "quem é o atual presidente da França?", "busca_web", None),
    ("cargo", "quem é o atual presidente do Brasil?", "wikidata", None),
    ("cargo", "quem é o atual governador de Goiás?", "wikidata", None),
    ("cargo", "quem é o atual prefeito de Goiânia?", "wikidata", None),
    ("cargo", "quem é o atual papa?", "wikidata", None),
    ("cargo", "quem é o atual secretário-geral da ONU?", "busca_web", None),
    ("cargo", "quem é o atual primeiro-ministro do Reino Unido?", "wikidata", None),
    ("cargo", "quem é o atual presidente dos Estados Unidos?", "wikidata", None),
    ("cargo", "quem é o atual técnico da seleção brasileira?", "busca_web", None),
    ("cargo", "quem é o atual presidente do Senado?", "busca_web", None),
    ("cargo", "quem é o atual prefeito de Anápolis?", "wikidata", None),
]


def ultimo_turno(caminho: Path, depois_de: int) -> dict | None:
    """O último registro do tipo "turno" escrito depois do byte `depois_de`."""
    with caminho.open(encoding="utf-8") as f:
        f.seek(depois_de)
        turnos = [r for r in map(json.loads, f) if r["tipo"] == "turno"]
    return turnos[-1] if turnos else None


def vram_gpu1() -> dict:
    """MiB usados na GPU do Pegasus: total e por processo (vLLM e API).

    A GPU vem de CUDA_VISIBLE_DEVICES (UUID ou índice do nvidia-smi). Com a GPU0 com
    defeito, "nvidia-smi -i UUID" falha: o índice sai da listagem completa.
    """
    alvo = os.environ.get("CUDA_VISIBLE_DEVICES") or "1"
    lista = subprocess.run(
        ["nvidia-smi", "--query-gpu=index,uuid", "--format=csv,noheader"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split("\n")
    gpu = next(
        (c[0] for c in (linha.split(", ") for linha in lista) if len(c) == 2 and alvo in c), alvo
    )
    total = subprocess.run(
        ["nvidia-smi", "-i", gpu, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    apps = subprocess.run(
        [
            "nvidia-smi",
            "-i",
            gpu,
            "--query-compute-apps=pid,used_memory",
            "--format=csv,noheader,nounits",
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split("\n")
    processos = {}
    for linha in apps:
        # Com a GPU0 com defeito, o nvidia-smi também escreve "Unable to determine…" aqui.
        campos = [x.strip() for x in linha.split(",")]
        if len(campos) != 2 or not campos[1].isdigit():
            continue
        pid, mem = campos
        nome = subprocess.run(
            ["ps", "-o", "args=", "-p", pid], capture_output=True, text=True, check=False
        ).stdout
        chave = "vllm" if "vllm" in nome or "VLLM" in nome else "api" if "app.main" in nome else pid
        processos[chave] = processos.get(chave, 0) + int(mem)
    total = next((x for x in total.split("\n") if x.strip().isdigit()), "0")
    return {"total": int(total), **processos}


async def principal(args) -> dict:
    config = carregar_config()
    url = args.url or f"ws://127.0.0.1:{config.api_porta}/ws"
    token = os.environ.get("PEGASUS_TOKEN") or tokens.de_teste()[0]
    registro = config.log_pasta / "turnos.jsonl"
    # Um turno de aquecimento, fora da conta (cache de prefixo e grafos já prontos).
    await um_turno(url, token, await sintetizar("Ei, Pegasus, oi!", config))
    turnos = []
    perguntas = PERGUNTAS
    if args.rapido or args.regras:
        perguntas = [PERGUNTAS[i] for i in RAPIDO]
    if args.regras:
        perguntas += REGRAS
    if args.clima_cargos:
        perguntas = CLIMA_CARGOS
    if args.grupo:
        perguntas = [p for p in perguntas if p[0] == args.grupo]
    for grupo, pergunta, ferramenta, emocao in perguntas:
        pcm = await sintetizar(f"Ei, Pegasus, {pergunta}", config)
        inicio = registro.stat().st_size
        r = await um_turno(url, token, pcm)
        await asyncio.sleep(0.3)  # a API grava o registro logo depois de voltar a ouvir
        log = ultimo_turno(registro, inicio) or {}
        usadas = [f["nome"] for f in log.get("ferramentas", [])]
        texto = " ".join(r["frases"])
        r_emocoes = log.get("emocoes", [])
        r |= {
            "grupo": grupo,
            "pergunta": pergunta,
            "ferramenta_esperada": ferramenta,
            "ferramentas": usadas,
            "ferramenta_ok": (usadas == [] if ferramenta is None else ferramenta in usadas),
            "emocoes": log.get("emocoes", []),
            "regra": log.get("regra"),
            "emocao_ok": None if emocao is None else bool(set(r_emocoes) & set(emocao)),
            "divergencia": AVISO_DIVERGENCIA in texto,
            "llm_primeiro_token_ms": log.get("ms", {}).get("llm_primeiro_token"),
        }
        turnos.append(r)
        print(
            f"{grupo:11} {r.get('primeiro_audio_ms', '—'):>6} {r.get('resposta_ms', '—'):>6} "
            f"{','.join(usadas) or '-':10} {'ok' if r['ferramenta_ok'] else 'ERRO':4} "
            f"{r['regra'] or '-':11} {','.join(r['emocoes'])} {r['erro'] or ''}",
            flush=True,
        )
        await asyncio.sleep(args.pausa)
    return {"modelo": os.environ.get("PEGASUS_MODELO"), "vram_mib": vram_gpu1(), "turnos": turnos}


def _mediana(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs)) if xs else None


def _p90(xs):
    xs = sorted(x for x in xs if x is not None)
    return xs[min(len(xs) - 1, int(0.9 * len(xs)))] if xs else None


def _fracao(oks) -> str:
    return f"{sum(map(bool, oks))}/{len(oks)}"


def tabela(arquivos: list[Path]) -> None:
    dados = [json.loads(a.read_text(encoding="utf-8")) for a in arquivos]
    grupos = list(dict.fromkeys(t["grupo"] for d in dados for t in d["turnos"]))
    print("| Medida | " + " | ".join(d["modelo"] for d in dados) + " |")
    print("|---" * (len(dados) + 1) + "|")

    def linha(nome, f):
        print(f"| {nome} | " + " | ".join(str(f(d)) for d in dados) + " |")

    linha(
        "Turnos sem erro", lambda d: f"{sum(not t['erro'] for t in d['turnos'])}/{len(d['turnos'])}"
    )
    linha(
        "1º áudio, mediana / p90 (ms)",
        lambda d: (
            f"{_mediana([t.get('primeiro_audio_ms') for t in d['turnos']])} / "
            f"{_p90([t.get('primeiro_audio_ms') for t in d['turnos']])}"
        ),
    )
    for g in grupos:
        linha(
            f"Resposta {g}, mediana (ms)",
            lambda d, g=g: _mediana([t.get("resposta_ms") for t in d["turnos"] if t["grupo"] == g]),
        )
    linha(
        "1º token do LLM, mediana (ms)",
        lambda d: _mediana([t.get("llm_primeiro_token_ms") for t in d["turnos"]]),
    )
    linha(
        "Ferramenta certa",
        lambda d: f"{sum(t['ferramenta_ok'] for t in d['turnos'])}/{len(d['turnos'])}",
    )
    for g in grupos:
        linha(
            f"  em {g}",
            lambda d, g=g: _fracao([t["ferramenta_ok"] for t in d["turnos"] if t["grupo"] == g]),
        )
    linha(
        "Emoção esperada",
        lambda d: _fracao([t["emocao_ok"] for t in d["turnos"] if t["emocao_ok"] is not None]),
    )
    linha("Avisos de divergência", lambda d: sum(t["divergencia"] for t in d["turnos"]))
    linha(
        "Desempates pela Wikipédia",
        lambda d: sum(
            "wikipedia" in t["ferramentas"] and "busca_web" in t["ferramentas"] for t in d["turnos"]
        ),
    )
    linha(
        "VRAM GPU total / vLLM (MiB)",
        lambda d: f"{d['vram_mib'].get('total')} / {d['vram_mib'].get('vllm')}",
    )


def main() -> None:
    p = argparse.ArgumentParser(description="Compara LLMs em 30 perguntas em português.")
    p.add_argument("--url", default=None)
    p.add_argument("--pausa", type=float, default=1.0)
    p.add_argument("-o", "--saida", type=Path, default=Path("comparacao.json"))
    p.add_argument("--rapido", action="store_true", help="só as 10 perguntas de RAPIDO")
    p.add_argument("--regras", action="store_true", help="as 10 de RAPIDO e as 10 de REGRAS")
    p.add_argument("--clima-cargos", action="store_true", help="as 21 de CLIMA_CARGOS")
    p.add_argument("--grupo", help="só as perguntas deste grupo (ex.: cargo)")
    p.add_argument("--tabela", type=Path, nargs="+", help="só monta a tabela dos arquivos")
    args = p.parse_args()
    if args.tabela:
        tabela(args.tabela)
        return
    dados = asyncio.run(principal(args))
    args.saida.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    tabela([args.saida])


if __name__ == "__main__":
    main()
