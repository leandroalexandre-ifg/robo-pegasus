"""Texto → fala com Piper, na CPU."""

import asyncio
import threading

from piper import PiperVoice, SynthesisConfig

from app.config import Config
from app.pipeline.voz import para_voz

_voz: PiperVoice | None = None
_trava = asyncio.Lock()


async def carregar(config: Config) -> PiperVoice:
    """Carrega a voz uma única vez por processo."""
    global _voz
    async with _trava:
        if _voz is None:
            _voz = await asyncio.to_thread(PiperVoice.load, config.piper_voz, use_cuda=False)
    return _voz


def _sintetizar(
    voz: PiperVoice, texto: str, parar: threading.Event, escala: float | None = None
) -> bytes:
    blocos = []
    # O Piper gera um bloco por frase do texto.
    blocos_piper = (
        voz.synthesize(texto, SynthesisConfig(length_scale=escala))
        if escala
        else voz.synthesize(texto)
    )
    for bloco in blocos_piper:
        if parar.is_set():
            break
        blocos.append(bloco.audio_int16_bytes)
    return b"".join(blocos)


async def sintetizar(texto: str, config: Config, lento: bool = False) -> tuple[bytes, int]:
    """Devolve PCM 16 bits mono e a taxa de amostragem da voz (22,05 kHz na faber).
    O texto passa antes por para_voz (números, moeda, horas…). Com `lento`, a fala
    dura `config.tts_lento` vezes mais ("fala mais devagar")."""
    voz = await carregar(config)
    texto = para_voz(texto)
    parar = threading.Event()
    escala = (voz.config.length_scale or 1.0) * config.tts_lento if lento else None
    try:
        pcm = await asyncio.to_thread(_sintetizar, voz, texto, parar, escala)
    except asyncio.CancelledError:
        # A thread não pode ser interrompida no meio de um bloco: o turno segue sem
        # esperar por ela, e o aviso a faz parar antes do próximo bloco.
        parar.set()
        raise
    return pcm, voz.config.sample_rate
