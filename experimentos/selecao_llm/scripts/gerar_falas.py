"""Falas sintéticas da 1ª janela (Piper na CPU, sem gravação de pessoas; sem AU8).

Gera, em `$EXP/janela/falas/`, os WAVs de 16 kHz do turno de teste do R7 e dos cenários
da validação da instrumentação (`validar_instrumentacao.CENARIOS`), com um
`manifesto.json` (texto, duração e sha256 de cada WAV). Só a CPU: o comando força
`CUDA_VISIBLE_DEVICES` vazio. A voz é a da produção, só lida.

Uso (no servidor, venv experimental, `PYTHONPATH=$EXP/repo/servidor`):
    CUDA_VISIBLE_DEVICES= python -m scripts.gerar_falas [--saida DIR]
"""

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

from scripts.comum import EXP, PRODUCAO
from scripts.validar_instrumentacao import CENARIOS, FALA_LONGA

FALAS = {
    "pergunta_r7": "Oi, Pegasus! Tudo bem com você?",
    **{c["id"]: c["fala"] for c in CENARIOS},
    "longa": FALA_LONGA,
}
TAXA = 16000


def para_16k(pcm: bytes, taxa: int) -> bytes:
    import numpy as np

    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    try:
        from scipy.signal import resample_poly

        saida = resample_poly(audio, TAXA, taxa)
    except ImportError:
        n = int(len(audio) * TAXA / taxa)
        saida = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio)
    return np.clip(saida, -32768, 32767).astype(np.int16).tobytes()


async def gerar(destino: Path) -> dict:
    from app.config import carregar_config
    from app.pipeline import tts
    from app.wav import escrever_wav

    voz = PRODUCAO / "modelos" / "piper" / "pt_BR-faber-medium.onnx"
    config = carregar_config({"PEGASUS_PIPER_VOZ": str(voz)})
    destino.mkdir(parents=True, exist_ok=True)
    manifesto = {}
    for nome, texto in FALAS.items():
        pcm, taxa = await tts.sintetizar(texto, config)
        pcm16 = para_16k(pcm, taxa)
        caminho = destino / f"{nome}.wav"
        escrever_wav(caminho, pcm16, TAXA)
        manifesto[nome] = {
            "texto": texto,
            "duracao_s": round(len(pcm16) / 2 / TAXA, 2),
            "sha256": hashlib.sha256(caminho.read_bytes()).hexdigest(),
        }
    (destino / "manifesto.json").write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return manifesto


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--saida", type=Path, default=EXP / "janela" / "falas")
    args = parser.parse_args()
    if os.environ.get("CUDA_VISIBLE_DEVICES") != "":
        raise SystemExit("rode com CUDA_VISIBLE_DEVICES= (só CPU)")
    manifesto = asyncio.run(gerar(args.saida))
    print(json.dumps({n: (m["duracao_s"], m["sha256"][:16]) for n, m in manifesto.items()}))


if __name__ == "__main__":
    main()
