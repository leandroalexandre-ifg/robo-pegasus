"""Bateria com voz real: as falas gravadas pelo app (modo de gravação de teste)
passam pelo Whisper e pelo turno do robô, como na bateria em voz, mas sem o Piper.

    adb pull /sdcard/Android/data/br.edu.ifg.numbers.robo_pegasus/files/gravacoes \\
        dados/avaliacao/voz_real/2026-12-18
    python -m scripts.bateria_wav dados/avaliacao/voz_real/2026-12-18 -o ~/avaliacao/real.json
    python -m scripts.experimento_stt -o ~/avaliacao/stt --wav dados/avaliacao/voz_real/2026-12-18

Cada gravação é `fala-AAAAMMDD-HHMMSS-NNN-<captura>.wav` (16 kHz, mono, 16 bits) com
um `.txt` ao lado (captura=, microfone=, ouvido=). As gravações de cada perfil de
captura, em ordem, são casadas com as frases do roteiro (`roteiro.toml` da pasta ou o
de dados/avaliacao/voz_real/) por alinhamento: frase sem gravação conta como "faltou"
(não chegou ao servidor ou o VAD juntou com outra) e gravação sem frase como "a mais"
(corte errado do VAD ou fala não prevista). As frases seguidas de um perfil formam uma
conversa, como no tablet ("Repete" repete a resposta anterior).

O resultado tem o mesmo formato do scripts.avaliar (categoria = "real_<captura>"),
com o texto ouvido, a confiança e o tempo do Whisper. Os WAVs têm voz de pessoas:
ficam fora do Git e não saem do servidor.
"""

import argparse
import asyncio
import json
import re
import sys
import time
import tomllib
import wave
from pathlib import Path

import numpy as np

from scripts import avaliar
from scripts.experimento_stt import wer

ROTEIRO = avaliar.PASTA / "voz_real" / "roteiro.toml"
_NOME = re.compile(r"fala-(\d{8}-\d{6})-(\d+)-([A-Za-z0-9_]+)\.wav$")


def ler_roteiro(pasta: Path) -> list[avaliar.Caso]:
    arquivo = pasta / "roteiro.toml" if (pasta / "roteiro.toml").exists() else ROTEIRO
    casos = []
    for item in tomllib.loads(arquivo.read_text("utf-8"))["frases"]:
        esperado = dict(item)
        texto = esperado.pop("texto")
        casos.append(avaliar.Caso("", texto, esperado))
    return casos


def ler_wav(arquivo: Path) -> np.ndarray:
    with wave.open(str(arquivo)) as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{arquivo.name}: esperado PCM 16 kHz, mono, 16 bits")
        pcm = w.readframes(w.getnframes())
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def gravacoes(pasta: Path) -> dict[str, list[Path]]:
    """Os WAVs de cada perfil de captura, em ordem de gravação."""
    por: dict[str, list[Path]] = {}
    for arquivo in sorted(pasta.rglob("*.wav")):
        m = _NOME.search(arquivo.name)
        if m:
            por.setdefault(m.group(3), []).append(arquivo)
    for lista in por.values():
        lista.sort(key=lambda a: _NOME.search(a.name).group(1, 2))
    return por


def alinhar(frases: list[str], ouvidos: list[str]) -> list[tuple[int | None, int | None]]:
    """Alinha as frases do roteiro com as gravações (pelo texto ouvido), em ordem:
    pares (frase, gravação), com None no lado que faltou."""
    n, m = len(frases), len(ouvidos)
    # Custo de frase sem gravação ou gravação sem frase: uma frase com mais de 90% das
    # palavras erradas sai como "faltou" + "a mais".
    lacuna = 0.45
    custo = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        custo[i][0] = i * lacuna
    for j in range(1, m + 1):
        custo[0][j] = j * lacuna
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            custo[i][j] = min(
                custo[i - 1][j - 1] + min(wer(frases[i - 1], ouvidos[j - 1]), 1.0),
                custo[i - 1][j] + lacuna,
                custo[i][j - 1] + lacuna,
            )
    pares = []
    i, j = n, m
    while i or j:
        if (
            i
            and j
            and custo[i][j] == custo[i - 1][j - 1] + min(wer(frases[i - 1], ouvidos[j - 1]), 1.0)
        ):
            pares.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i and custo[i][j] == custo[i - 1][j] + lacuna:
            pares.append((i - 1, None))
            i -= 1
        else:
            pares.append((None, j - 1))
            j -= 1
    return pares[::-1]


async def principal(pasta: Path) -> dict:
    from app.pipeline import stt, tts
    from app.pipeline import turno as turno_mod

    config = avaliar.config_bateria()
    await tts.carregar(config)
    await tts.sintetizar("Aquecendo.", config)
    await stt.carregar(config)
    roteiro = ler_roteiro(pasta)
    termos = avaliar.termos_comuns()
    saida = []
    inicio = time.perf_counter()
    for captura, arquivos in sorted(gravacoes(pasta).items()):
        categoria = f"real_{captura}"
        ouvidos = []
        for arquivo in arquivos:
            t0 = time.perf_counter()
            ouvido = await stt.transcrever(ler_wav(arquivo), config)
            ouvidos.append((ouvido, round((time.perf_counter() - t0) * 1000)))
        conversa = turno_mod.Conversa()
        anterior = ""
        pares = alinhar([c.texto for c in roteiro], [str(o) for o, _ in ouvidos])
        for i_frase, i_wav in pares:
            if i_wav is None:
                caso = roteiro[i_frase]
                saida.append(
                    {
                        "categoria": categoria,
                        "texto": caso.texto,
                        "ok": False,
                        "motivos": ["faltou: nenhuma gravação"],
                        "faltou": True,
                    }
                )
                continue
            ouvido, stt_ms = ouvidos[i_wav]
            nome = arquivos[i_wav].name
            if i_frase is None:
                saida.append(
                    {
                        "categoria": categoria,
                        "texto": "",
                        "ok": False,
                        "a_mais": True,
                        "motivos": ["gravação a mais"],
                        "ouvido": str(ouvido),
                        "wav": nome,
                    }
                )
                continue
            caso = roteiro[i_frase]
            turno = turno_mod.Turno(texto_usuario=str(ouvido))
            turno.na_conversa = bool(anterior)
            turno.confianca = ouvido.confianca
            frases, emocoes, audio_s = [], [], 0.0
            try:
                async for item in turno_mod.falar(str(ouvido), config, turno, conversa=conversa):
                    if isinstance(item, turno_mod.BlocoAudio):
                        if not item.espera:
                            frases.append(item.frase)
                            audio_s += len(item.pcm) / 2 / item.taxa
                    else:
                        emocoes.append(item.nome)
                r = {"resposta": " ".join(frases)}
            except Exception as e:  # uma fala com erro não para a bateria
                r = {"erro": f"{type(e).__name__}: {e}"[:200]}
            conversa.lembrar(turno)
            ms = {k: round(v * 1000) for k, v in turno.tempos.items()}
            r |= {
                "anterior": anterior,
                "regra": str(turno.regra),
                "emocoes": emocoes,
                "ferramentas": [c.nome for c in turno.consultas],
                "primeiro_audio_ms": ms.get("primeiro_audio"),
                "lento": bool(getattr(conversa, "lento", False)),
                "audio_s": round(audio_s, 1),
                "ouvido": str(ouvido),
                "confianca": ouvido.confianca,
                "stt_ms": stt_ms,
                "wav": nome,
            }
            anterior = r.get("resposta", "")
            # Frase sem conferência (ativação, despedida): só a transcrição conta.
            if caso.esperado:
                motivos = avaliar.conferir(caso, r, termos)
            else:
                motivos = [] if wer(caso.texto, str(ouvido)) == 0 else ["transcrição diferente"]
            saida.append(
                {"categoria": categoria, "texto": caso.texto, "ok": not motivos, "motivos": motivos}
                | r
            )
        print(
            f"{categoria}: {len(arquivos)} gravações, "
            f"{sum(1 for a, b in pares if b is None)} faltaram, "
            f"{sum(1 for a, b in pares if a is None)} a mais",
            flush=True,
        )
    return {
        "data": time.strftime("%Y-%m-%d %H:%M"),
        "segundos": round(time.perf_counter() - inicio),
        "casos": saida,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("pasta", type=Path, help="pasta com os WAVs do app (e .txt)")
    p.add_argument("-o", "--saida", type=Path, help="arquivo JSON com o resultado")
    args = p.parse_args()
    dados = asyncio.run(principal(args.pasta))
    if args.saida:
        args.saida.expanduser().write_text(json.dumps(dados, ensure_ascii=False, indent=1))
    for cat, r in avaliar.resumo(dados).items():
        print(f"{cat:12} {r['ok']}/{r['n']}")
    falhas = [c for c in dados["casos"] if not c["ok"]]
    for c in falhas:
        print(
            f"ERR {c['categoria']}: {c['texto'] or '(a mais)'} | ouvido: {c.get('ouvido', '—')}"
            f" | {'; '.join(c['motivos'])}"
        )
    sys.exit(0)


if __name__ == "__main__":
    main()
