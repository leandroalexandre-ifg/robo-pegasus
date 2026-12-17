"""Experimentos de transcrição: roda a bateria em voz (Piper → Whisper) com cada
configuração do Whisper e monta a tabela de acerto por categoria, acerto da
transcrição, latência e memória da GPU.

    python -m scripts.experimento_stt -o ~/avaliacao/stt            # todas
    python -m scripts.experimento_stt -o ~/avaliacao/stt --so base v3
    python -m scripts.experimento_stt -o ~/avaliacao/stt --wav dados/avaliacao/voz_real
    python -m scripts.experimento_stt --tabela ~/avaliacao/stt

Cada configuração roda num processo próprio (scripts.avaliar ou scripts.bateria_wav),
com as variáveis PEGASUS_* da configuração por cima do ambiente. A memória da GPU é
a do processo da bateria (nvidia-smi), que carrega só o Whisper (e o MiniLM, se
ligado): é o que a opção somaria à API. Se um processo do Ollama aparecer na GPU
durante a medição, a rodada para (a GPU é dividida com o SciTech Ear).
"""

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

ARQUIVOS = ["isonomia", "regressao_campus", "resumo_campus", "independente", "transparencia"]

# nome → (descrição, variáveis de ambiente, argumentos extras da bateria)
CONFIGURACOES: dict[str, tuple[str, dict[str, str], list[str]]] = {
    "base": ("turbo, beam 1, initial_prompt (produção)", {}, []),
    "v3": ("large-v3, beam 1, initial_prompt", {"PEGASUS_WHISPER_MODELO": "large-v3"}, []),
    # Na precisão int8 (pesos) com float16, para caber ao lado do Ollama do SciTech Ear.
    "v3_int8": (
        "large-v3 int8_float16, beam 1, initial_prompt",
        {"PEGASUS_WHISPER_MODELO": "large-v3", "PEGASUS_WHISPER_PRECISAO": "int8_float16"},
        [],
    ),
    "turbo_int8": (
        "turbo int8_float16, beam 1, initial_prompt",
        {"PEGASUS_WHISPER_PRECISAO": "int8_float16"},
        [],
    ),
    "beam5": ("turbo, beam 5, initial_prompt", {"PEGASUS_WHISPER_BEAM": "5"}, []),
    "hot": ("turbo, beam 1, hotwords sem prompt", {"PEGASUS_WHISPER_PROMPT": "", "HOT": "1"}, []),
    "hot5": (
        "turbo, beam 5, hotwords sem prompt",
        {"PEGASUS_WHISPER_PROMPT": "", "HOT": "1", "PEGASUS_WHISPER_BEAM": "5"},
        [],
    ),
    "nr": ("turbo + noisereduce", {"PEGASUS_STT_RUIDO": "noisereduce"}, []),
    "ruido": ("turbo, voz com ruído rosa a 10 dB", {}, ["--ruido", "10"]),
    "ruido_nr": (
        "turbo + noisereduce, voz com ruído a 10 dB",
        {"PEGASUS_STT_RUIDO": "noisereduce"},
        ["--ruido", "10"],
    ),
}


def _ambiente(extra: dict[str, str]) -> dict[str, str]:
    env = dict(os.environ)
    if extra.get("HOT"):
        from app.config import WHISPER_PROMPT

        # O vocabulário do câmpus, o mesmo do initial_prompt, como hotwords.
        env["PEGASUS_WHISPER_HOTWORDS"] = WHISPER_PROMPT
    env.update({k: v for k, v in extra.items() if k != "HOT"})
    return env


def _processos_gpu() -> list[tuple[int, str, int]]:
    """(pid, nome, MiB) dos processos na GPU. A listagem completa, porque a GPU0 com
    defeito faz o `nvidia-smi -i` falhar."""
    try:
        saida = subprocess.run(
            [
                "nvidia-smi",
                "--query-compute-apps=pid,process_name,used_memory",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    linhas = []
    for linha in saida.splitlines():
        partes = [p.strip() for p in linha.split(",")]
        if len(partes) == 3 and partes[0].isdigit() and partes[2].isdigit():
            linhas.append((int(partes[0]), partes[1], int(partes[2])))
    return linhas


def rodar(nome: str, pasta: Path, wav: Path | None) -> dict:
    descricao, extra, args = CONFIGURACOES[nome]
    saida = pasta / f"{nome}{'_wav' if wav else ''}.json"
    if wav:
        cmd = [sys.executable, "-m", "scripts.bateria_wav", str(wav), "-o", str(saida)]
    else:
        cmd = [sys.executable, "-m", "scripts.avaliar", "--voz", "--arquivo", *ARQUIVOS]
        cmd += [*args, "-o", str(saida)]
    proc = subprocess.Popen(cmd, env=_ambiente(extra), stdout=subprocess.DEVNULL)
    pico = 0
    ollama = False
    while proc.poll() is None:
        for pid, processo, mib in _processos_gpu():
            if pid == proc.pid:
                pico = max(pico, mib)
            if "ollama" in processo.lower():
                ollama = True
        if ollama:
            proc.terminate()
            proc.wait(30)
            break
        time.sleep(1)
    info = {"nome": nome, "descricao": descricao, "gpu_mib": pico, "arquivo": str(saida)}
    if ollama:
        info["interrompido"] = "o Ollama do SciTech Ear carregou na GPU"
    elif proc.returncode:
        info["interrompido"] = f"a bateria saiu com {proc.returncode}"
    (pasta / f"{nome}{'_wav' if wav else ''}.gpu.json").write_text(json.dumps(info))
    return info


def _simples(texto: str) -> list[str]:
    t = unicodedata.normalize("NFKD", texto.casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^\w]+", " ", t).split()


def wer(certo: str, ouvido: str) -> float:
    """Taxa de erro de palavras (sem acento, maiúsculas e pontuação)."""
    a, b = _simples(certo), _simples(ouvido)
    if not a:
        return float(bool(b))
    anterior = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        atual = [i]
        for j, y in enumerate(b, 1):
            atual.append(min(anterior[j] + 1, atual[j - 1] + 1, anterior[j - 1] + (x != y)))
        anterior = atual
    return anterior[-1] / len(a)


def resumir(arquivo: Path) -> dict:
    casos = json.loads(arquivo.read_text())["casos"]
    por: dict[str, list[bool]] = {}
    for c in casos:
        por.setdefault(c["categoria"], []).append(bool(c["ok"]))
    stt = [c["stt_ms"] for c in casos if c.get("stt_ms") is not None]
    # Latência até o 1º áudio, sem o VAD (igual em todas): transcrição + o resto do turno.
    total = [
        c["stt_ms"] + c["primeiro_audio_ms"]
        for c in casos
        if c.get("stt_ms") is not None and c.get("primeiro_audio_ms") is not None
    ]
    erros = [wer(c["texto"], c.get("ouvido") or "") for c in casos if "ouvido" in c]
    return {
        "ok": sum(c["ok"] for c in casos),
        "n": len(casos),
        "categorias": {k: (sum(v), len(v)) for k, v in sorted(por.items())},
        "transcricao_exata": sum(e == 0 for e in erros),
        "wer": round(statistics.mean(erros), 3) if erros else None,
        "confianca": round(
            statistics.mean(c["confianca"] for c in casos if c.get("confianca") is not None), 3
        )
        if any(c.get("confianca") is not None for c in casos)
        else None,
        "stt_ms": round(statistics.median(stt)) if stt else None,
        "stt_p90": round(sorted(stt)[int(len(stt) * 0.9)]) if stt else None,
        "primeiro_audio_ms": round(statistics.median(total)) if total else None,
    }


def tabela(pasta: Path) -> None:
    linhas = []
    for info_arq in sorted(pasta.glob("*.gpu.json")):
        info = json.loads(info_arq.read_text())
        arq = Path(info["arquivo"])
        if not arq.exists():
            print(f"{info['nome']}: sem resultado ({info.get('interrompido', '?')})")
            continue
        linhas.append((info, resumir(arq)))
    if not linhas:
        return
    categorias = sorted({k for _, r in linhas for k in r["categorias"]})
    print("| | " + " | ".join(i["nome"] for i, _ in linhas) + " |")
    print("|---" * (len(linhas) + 1) + "|")

    def linha(rotulo, valores):
        print(f"| {rotulo} | " + " | ".join(str(v) for v in valores) + " |")

    for cat in categorias:
        linha(
            cat,
            [
                f"{r['categorias'].get(cat, (0, 0))[0]}/{r['categorias'].get(cat, (0, 0))[1]}"
                for _, r in linhas
            ],
        )
    linha("**total**", [f"**{r['ok']}/{r['n']}**" for _, r in linhas])
    linha("transcrição exata", [f"{r['transcricao_exata']}/{r['n']}" for _, r in linhas])
    linha("WER", [r["wer"] for _, r in linhas])
    linha("confiança média", [r["confianca"] for _, r in linhas])
    linha("Whisper (mediana / p90, ms)", [f"{r['stt_ms']} / {r['stt_p90']}" for _, r in linhas])
    linha("1º áudio sem VAD (mediana, ms)", [r["primeiro_audio_ms"] for _, r in linhas])
    linha("GPU do processo (MiB)", [i["gpu_mib"] or "—" for i, _ in linhas])
    for info, _ in linhas:
        print(f"- {info['nome']}: {info['descricao']}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("-o", "--pasta", type=Path, help="pasta dos resultados")
    p.add_argument("--so", nargs="*", choices=list(CONFIGURACOES), help="só estas configurações")
    p.add_argument("--wav", type=Path, help="pasta de WAVs gravados pelo app (scripts.bateria_wav)")
    p.add_argument("--tabela", type=Path, help="só monta a tabela de uma pasta de resultados")
    args = p.parse_args()
    if args.tabela:
        tabela(args.tabela.expanduser())
        return
    if not args.pasta:
        p.error("informe -o PASTA")
    pasta = args.pasta.expanduser()
    pasta.mkdir(parents=True, exist_ok=True)
    nomes = args.so or list(CONFIGURACOES)
    if args.wav:  # o ruído somado só vale para a voz do Piper
        nomes = [n for n in nomes if "--ruido" not in CONFIGURACOES[n][2]]
    for nome in nomes:
        if any("ollama" in proc.lower() for _, proc, _ in _processos_gpu()):
            print("o Ollama do SciTech Ear está na GPU: parando antes de", nome)
            break
        inicio = time.perf_counter()
        info = rodar(nome, pasta, args.wav)
        print(
            f"{nome}: {round(time.perf_counter() - inicio)} s, GPU {info['gpu_mib']} MiB"
            + (f" — {info['interrompido']}" if "interrompido" in info else ""),
            flush=True,
        )
        if "Ollama" in info.get("interrompido", ""):
            break
    tabela(pasta)


if __name__ == "__main__":
    main()
