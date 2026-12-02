import asyncio

import numpy as np

from app.config import carregar_config
from app.pipeline import stt


def test_transcricao_sai_com_a_grafia_corrigida(monkeypatch):
    """O Whisper escreveu "prefeito de Guiânia"; o dicionário corrige para todos os
    caminhos (turno e palavra de ativação), que passam por stt.transcrever."""

    async def carregar(config):
        return object()

    monkeypatch.setattr(stt, "carregar", carregar)
    monkeypatch.setattr(stt, "_transcrever", lambda *_: "quem é o prefeito de Guiânia?")
    texto = asyncio.run(stt.transcrever(np.zeros(160, dtype=np.float32), carregar_config({})))
    assert texto == "quem é o prefeito de Goiânia?"
