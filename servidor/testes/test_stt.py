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


def test_confianca_media_ponderada_pela_duracao():
    from types import SimpleNamespace as S

    class Modelo:
        def transcribe(self, audio, **_):
            segmentos = [
                S(text=" Qual é ", start=0.0, end=1.0, avg_logprob=-0.2),
                S(text="a capital?", start=1.0, end=4.0, avg_logprob=-1.0),
            ]
            return iter(segmentos), None

    texto = stt._transcrever(Modelo(), np.zeros(160, np.float32), carregar_config({}))
    assert texto == "Qual é a capital?"
    assert abs(texto.confianca - (-0.8)) < 1e-9

    class Mudo:
        def transcribe(self, audio, **_):
            return iter([]), None

    vazio = stt._transcrever(Mudo(), np.zeros(160, np.float32), carregar_config({}))
    assert vazio == "" and vazio.confianca is None


def test_confianca_sobrevive_a_correcao_da_grafia(monkeypatch):
    async def carregar(config):
        return object()

    monkeypatch.setattr(stt, "carregar", carregar)
    monkeypatch.setattr(stt, "_transcrever", lambda *_: stt.Transcricao("oi Guiânia", -0.4))
    texto = asyncio.run(stt.transcrever(np.zeros(160, dtype=np.float32), carregar_config({})))
    assert texto == "oi Goiânia" and texto.confianca == -0.4


def test_transcricao_corrige_o_inicio_da_fala(monkeypatch):
    async def carregar(config):
        return object()

    monkeypatch.setattr(stt, "carregar", carregar)
    monkeypatch.setattr(stt, "_transcrever", lambda *_: stt.Transcricao("Que a gente criou?", -0.3))
    texto = asyncio.run(stt.transcrever(np.zeros(160, np.float32), carregar_config({})))
    assert texto == "quem te criou?" and texto.confianca == -0.3
