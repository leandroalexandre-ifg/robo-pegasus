"""Bateria com voz real (scripts.bateria_wav) e experimentos de transcrição."""

import wave

import numpy as np

from scripts import bateria_wav
from scripts.experimento_stt import wer


def test_wer_ignora_acento_e_pontuacao():
    assert wer("Me fala do câmpus Jataí.", "me fala do campus jatai") == 0
    assert round(wer("Quem te criou?", "Quem te criou agora?"), 2) == 0.33


def test_alinhamento_marca_falta_e_sobra():
    frases = [
        "Oi, Pegasus.",
        "Me fala do câmpus Jataí.",
        "Me fala do câmpus Uruaçu.",
        "Quem te criou?",
    ]
    ouvidos = ["Oi Pegasus", "Me fala do campus Jataí", "hã", "Quem te criou?"]
    pares = bateria_wav.alinhar(frases, ouvidos)
    assert (0, 0) in pares and (1, 1) in pares and (3, 3) in pares
    assert (2, None) in pares  # Uruaçu faltou
    assert (None, 2) in pares  # "hã" a mais


def test_gravacoes_por_captura_em_ordem(tmp_path):
    for nome in [
        "fala-20261218-101500-002-B.wav",
        "fala-20261218-101000-001-A.wav",
        "fala-20261218-101400-001-B.wav",
        "outro.wav",
    ]:
        (tmp_path / nome).write_bytes(b"")
    por = bateria_wav.gravacoes(tmp_path)
    assert [a.name for a in por["B"]] == [
        "fala-20261218-101400-001-B.wav",
        "fala-20261218-101500-002-B.wav",
    ]
    assert list(por) == ["A", "B"]


def test_le_wav_do_app(tmp_path):
    arquivo = tmp_path / "fala.wav"
    with wave.open(str(arquivo), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(np.array([0, 16384, -16384], dtype=np.int16).tobytes())
    assert np.allclose(bateria_wav.ler_wav(arquivo), [0, 0.5, -0.5])


def test_roteiro_tem_as_20_frases_com_chaves_da_bateria():
    from scripts import avaliar

    casos = bateria_wav.ler_roteiro(bateria_wav.ROTEIRO.parent)
    assert len(casos) == 20
    for caso in casos:
        assert set(caso.esperado) <= avaliar.CHAVES
