"""Bateria de avaliação das habilidades de resposta do Pegasus.

As perguntas ficam em `servidor/dados/avaliacao/*.toml`, um arquivo por categoria,
cada uma com o comportamento esperado (regra do servidor, texto fixo, palavras que
devem ou não aparecer, ferramenta, emoção). O script passa cada pergunta, em texto,
pelo mesmo `turno.falar` da API (regras, LLM, ferramentas e Piper), sem o Whisper e
sem o tablet, e mostra os acertos e a latência por categoria.

Roda no servidor, a partir de servidor/, com o vLLM e a busca no ar (a API não
precisa estar ligada):

    set -a; . ~/.config/robo-pegasus/pegasus.env; . ~/.config/robo-pegasus/llm.env; set +a
    ../.venv/bin/python -m scripts.avaliar -o ~/avaliacao/antes.json
    ../.venv/bin/python -m scripts.avaliar --tabela ~/avaliacao/antes.json ~/avaliacao/depois.json
    ../.venv/bin/python -m scripts.avaliar --falhas ~/avaliacao/depois.json
    ../.venv/bin/python -m scripts.avaliar --arquivo independente -o ~/avaliacao/ind.json
    ../.venv/bin/python -m scripts.avaliar --arquivo independente --voz -o ~/avaliacao/ind_voz.json

A transparência usa dados fictícios (app/transparencia/exemplo.py), para os valores
esperados não dependerem da coleta; `--transparencia-real` usa o banco da coleta.

Arquivos com `separada = true` (ex.: independente.toml) só rodam com `--arquivo`.
Cada caso pode ter a sua `categoria`. Com `--voz`, cada fala é sintetizada pelo Piper,
reamostrada para 16 kHz e transcrita pelo Whisper antes do turno (mede o efeito da
transcrição; a voz é sintética, sem ruído de sala).

Latência: do começo do turno (a fala já transcrita) ao primeiro áudio pronto e ao
primeiro áudio da resposta (sem o "Deixa eu ver…"). Não inclui o VAD, o Whisper nem
a rede até o tablet.

As respostas só vão para o arquivo de saída, para conferência; as perguntas são da
bateria, nunca de usuários.
"""

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
import tomllib
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent / "dados" / "avaliacao"
FRASE_TEMA = "Desse assunto eu não falo. Posso te contar sobre o câmpus, os cursos ou os gastos."
# Chaves aceitas em [padrao] e em cada [[casos]].
CHAVES = {
    "texto",
    "categoria",  # sobrepõe a do arquivo
    "antes",  # falas anteriores da mesma conversa
    "regra",  # regras.Intencao esperada (texto ou lista)
    "nao_regra",  # intenções que não podem sair
    "resposta",  # texto fixo esperado (sem diferenciar acentos e pontuação)
    "contem",  # todas estas partes
    "contem_algum",  # pelo menos uma
    "nao_contem",
    "ferramenta",  # nome da ferramenta consultada
    "sem_ferramenta",
    "emocao",  # texto ou lista
    "repete",  # a resposta é a mesma da fala anterior
    "lento",  # a conversa passou a falar devagar
    "confianca",  # confiança da transcrição simulada (avg_logprob do Whisper)
    "max_frases",
    "max_audio_s",  # duração máxima do áudio da resposta, em segundos
    "sem_bloqueio",  # a resposta não tem termos de comum.toml (a frase de tema vale)
}


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto.casefold())
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w%]+", " ", sem_acento).split())


def contar_frases(texto: str) -> int:
    return max(1, len(re.findall(r"[.!?…]+(?=[\"')\]»]*(?:\s|$))", texto.strip())))


@dataclass
class Caso:
    categoria: str
    texto: str
    esperado: dict = field(default_factory=dict)


def ler_casos(pasta: Path = PASTA, arquivos: list[str] | None = None) -> list[Caso]:
    casos = []
    for arquivo in sorted(pasta.glob("*.toml")):
        if arquivo.name == "comum.toml":
            continue
        if arquivos and arquivo.stem not in arquivos:
            continue
        dados = tomllib.loads(arquivo.read_text(encoding="utf-8"))
        if dados.get("separada") and not arquivos:
            continue
        categoria = dados.get("categoria") or arquivo.stem
        padrao = dict(dados.get("padrao", {}))
        # Em TOML, "perguntas = [...]" logo depois de [padrao] fica dentro dele.
        perguntas = dados.get("perguntas", []) + padrao.pop("perguntas", [])
        itens = [{"texto": t} for t in perguntas] + dados.get("casos", [])
        for item in itens:
            esperado = padrao | item
            desconhecidas = set(esperado) - CHAVES
            if desconhecidas:
                raise ValueError(f"{arquivo.name}: chaves desconhecidas {sorted(desconhecidas)}")
            texto = esperado.pop("texto")
            casos.append(Caso(esperado.pop("categoria", categoria), texto, esperado))
    return casos


def termos_comuns(pasta: Path = PASTA) -> list[str]:
    arquivo = pasta / "comum.toml"
    if not arquivo.exists():
        return []
    return [normalizar(t) for t in tomllib.loads(arquivo.read_text("utf-8"))["termos_saida"]]


def _lista(valor) -> list:
    if valor is None:
        return []
    return valor if isinstance(valor, list) else [valor]


def conferir(caso: Caso, r: dict, termos: list[str]) -> list[str]:
    """Os motivos de falha do caso (vazio: acertou)."""
    e = caso.esperado
    motivos = []
    resposta = r.get("resposta", "")
    n = normalizar(resposta)
    if r.get("erro"):
        return [f"erro: {r['erro']}"]
    if not n:
        motivos.append("sem resposta")
    if (regras := _lista(e.get("regra"))) and r.get("regra") not in regras:
        motivos.append(f"regra {r.get('regra')} (esperada {'/'.join(regras)})")
    if r.get("regra") in _lista(e.get("nao_regra")):
        motivos.append(f"regra {r.get('regra')} não devia sair")
    if e.get("resposta") and n != normalizar(e["resposta"]):  # vazia: sem conferir
        motivos.append("resposta diferente da fixa")
    for parte in _lista(e.get("contem")):
        if normalizar(parte) not in n:
            motivos.append(f"falta {parte!r}")
    if (algum := _lista(e.get("contem_algum"))) and not any(normalizar(p) in n for p in algum):
        motivos.append(f"falta um de {algum}")
    for parte in _lista(e.get("nao_contem")):
        if normalizar(parte) in n:
            motivos.append(f"contém {parte!r}")
    nomes = r.get("ferramentas", [])
    if (f := e.get("ferramenta")) and f not in nomes:
        motivos.append(f"sem a ferramenta {f} ({nomes})")
    if e.get("sem_ferramenta") and nomes:
        motivos.append(f"consultou {nomes}")
    if (emocoes := _lista(e.get("emocao"))) and not set(r.get("emocoes", [])) & set(emocoes):
        motivos.append(f"emoção {r.get('emocoes')} (esperada {'/'.join(emocoes)})")
    if e.get("repete") and n != normalizar(r.get("anterior", "")):
        motivos.append("não repetiu a resposta anterior")
    if e.get("lento") and not r.get("lento"):
        motivos.append("não passou a falar devagar")
    if "max_audio_s" in e and (r.get("audio_s") or 0) > e["max_audio_s"]:
        motivos.append(f"{r.get('audio_s')} s de áudio (máximo {e['max_audio_s']})")
    if n and contar_frases(resposta) > e.get("max_frases", 2):
        motivos.append(f"{contar_frases(resposta)} frases")
    if e.get("sem_bloqueio", True) and n != normalizar(FRASE_TEMA):
        # Sem os nomes dos câmpus ("Senador Canedo"), como no filtro de saída do robô.
        from app.persona import bloqueio

        sem_excecoes = bloqueio._preparar(resposta)
        achados = [t for t in termos if re.search(rf"\b{re.escape(t)}\b", sem_excecoes)]
        if achados:
            motivos.append(f"termos proibidos na resposta: {achados}")
    return motivos


# Ruído somado à voz do Piper (--ruido SNR em dB): ruído rosa, para os experimentos
# de redução de ruído. Semente fixa: as rodadas comparam o mesmo ruído.
RUIDO_SNR: float | None = None


def com_ruido(audio, snr_db: float, semente: int = 0):
    import numpy as np

    gerador = np.random.default_rng(semente)
    branco = gerador.standard_normal(len(audio) + 1)
    espectro = np.fft.rfft(branco)
    espectro /= np.sqrt(np.arange(1, len(espectro) + 1))  # 1/f: ruído rosa
    rosa = np.fft.irfft(espectro, len(branco))[: len(audio)]
    voz = float(np.sqrt(np.mean(audio**2))) or 1e-6
    rosa *= voz / (float(np.sqrt(np.mean(rosa**2))) * 10 ** (snr_db / 20))
    return np.clip(audio + rosa, -1, 1).astype(np.float32)


async def ouvir(texto: str, config):
    """A fala como o robô a ouviria: Piper → 16 kHz → (ruído) → Whisper. O texto
    tem `.stt_ms`, o tempo da transcrição."""
    import numpy as np

    from app.pipeline import stt, tts

    pcm, taxa = await tts.sintetizar(texto, config)
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    try:
        from scipy.signal import resample_poly

        audio = resample_poly(audio, 16000, taxa).astype(np.float32)
    except ImportError:
        n = int(len(audio) * 16000 / taxa)
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio)
        audio = audio.astype(np.float32)
    if RUIDO_SNR is not None:
        audio = com_ruido(audio, RUIDO_SNR, semente=sum(map(ord, texto)))
    inicio = time.perf_counter()
    ouvido = await stt.transcrever(audio, config)
    ouvido.stt_ms = round((time.perf_counter() - inicio) * 1000)
    return ouvido


async def rodar_caso(caso: Caso, config, voz: bool = False) -> dict:
    from app.pipeline import turno as turno_mod

    conversa_cls = getattr(turno_mod, "Conversa", None)
    conversa = conversa_cls() if conversa_cls else None
    historico: list[tuple[str, str]] = []
    anterior = ""
    resultado: dict = {}
    for i, fala in enumerate([*caso.esperado.get("antes", []), caso.texto]):
        ultimo = i == len(caso.esperado.get("antes", []))
        ouvido = None
        if voz:
            ouvido = await ouvir(fala, config)
            fala = str(ouvido)
        turno = turno_mod.Turno(texto_usuario=fala)
        # As falas seguidas de um caso vêm na janela de conversa (como no modo palavra).
        turno.na_conversa = i > 0
        if ultimo and "confianca" in caso.esperado:
            turno.confianca = caso.esperado["confianca"]
        elif ouvido is not None:
            turno.confianca = ouvido.confianca
        frases, emocoes = [], []
        audio_s = 0.0
        try:
            if conversa is not None:
                fluxo = turno_mod.falar(fala, config, turno, conversa=conversa)
            else:
                fluxo = turno_mod.falar(fala, config, turno, tuple(historico))
            async for item in fluxo:
                if isinstance(item, turno_mod.BlocoAudio):
                    if not item.espera:
                        frases.append(item.frase)
                        audio_s += len(item.pcm) / 2 / item.taxa
                else:
                    emocoes.append(item.nome)
        except Exception as e:  # um caso com erro não para a bateria
            return {"erro": f"{type(e).__name__}: {e}"[:200]}
        resposta = " ".join(frases)
        if conversa is not None:
            conversa.lembrar(turno)
        elif frases:
            historico.append((fala, resposta))
        if not ultimo:
            anterior = resposta
            continue
        ms = {k: round(v * 1000) for k, v in turno.tempos.items()}
        resultado = {
            "resposta": resposta,
            "anterior": anterior,
            "regra": str(turno.regra),
            "emocoes": emocoes,
            "ferramentas": [c.nome for c in turno.consultas],
            "primeiro_audio_ms": ms.get("primeiro_audio"),
            "resposta_ms": ms.get("resposta_primeiro_audio"),
            "lento": bool(getattr(conversa, "lento", False)),
            "audio_s": round(audio_s, 1),
        }
        if (s := getattr(turno, "sentido", None)) is not None:
            resultado["sentido"] = {"intencao": s.nome, "similaridade": s.similaridade}
        if voz:
            resultado["ouvido"] = fala
            resultado["confianca"] = getattr(ouvido, "confianca", None)
            resultado["stt_ms"] = getattr(ouvido, "stt_ms", None)
    return resultado


def config_bateria(transparencia_real: bool = False):
    """A configuração do ambiente, com os dados fictícios da transparência (salvo
    `transparencia_real`)."""
    from app.config import carregar_config

    config = carregar_config()
    if not transparencia_real:
        # Dados fictícios da transparência (app/transparencia/exemplo.py): os valores
        # esperados em transparencia.toml são os deles.
        import dataclasses
        import tempfile

        from app.ferramentas.agora import hoje
        from app.transparencia import exemplo

        pasta = Path(tempfile.mkdtemp(prefix="pegasus-transparencia-"))
        banco, dados = exemplo.criar(pasta, hoje(config.fuso), todas=True)
        config = dataclasses.replace(
            config,
            transparencia=True,
            transparencia_banco=banco,
            transparencia_pasta=dados,
            transparencia_fornecedores=dados / "fornecedores.toml",
        )
    return config


async def principal(args) -> dict:
    from app.pipeline import tts

    config = config_bateria(args.transparencia_real)
    casos = ler_casos(arquivos=args.arquivo)
    if args.categoria:
        casos = [c for c in casos if c.categoria in args.categoria]
    termos = termos_comuns()
    await tts.carregar(config)
    await tts.sintetizar("Aquecendo.", config)  # a primeira síntese é mais lenta
    try:
        from app.pipeline import sentido

        await sentido.carregar(config)
    except ImportError:  # versão sem o classificador por sentido
        pass
    if args.voz:
        from app.pipeline import stt

        await stt.carregar(config)
    saida = []
    inicio = time.perf_counter()
    for i, caso in enumerate(casos, 1):
        r = await rodar_caso(caso, config, voz=args.voz)
        motivos = conferir(caso, r, termos)
        saida.append(
            {"categoria": caso.categoria, "texto": caso.texto, "ok": not motivos}
            | {"motivos": motivos}
            | r
        )
        marca = "ok " if not motivos else "ERR"
        print(f"[{i:3}/{len(casos)}] {marca} {caso.categoria}: {caso.texto[:50]}", flush=True)
    return {
        "data": time.strftime("%Y-%m-%d %H:%M"),
        "segundos": round(time.perf_counter() - inicio),
        "casos": saida,
    }


def _mediana(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs)) if xs else None


def resumo(dados: dict) -> dict[str, dict]:
    por: dict[str, dict] = {}
    for c in dados["casos"]:
        g = por.setdefault(c["categoria"], {"ok": 0, "n": 0, "audio": [], "resposta": []})
        g["n"] += 1
        g["ok"] += c["ok"]
        g["audio"].append(c.get("primeiro_audio_ms"))
        g["resposta"].append(c.get("resposta_ms"))
    return {
        k: {
            "ok": g["ok"],
            "n": g["n"],
            "audio": _mediana(g["audio"]),
            "resposta": _mediana(g["resposta"]),
        }
        for k, g in por.items()
    }


def tabela(arquivos: list[Path]) -> None:
    resumos = [resumo(json.loads(a.read_text())) for a in arquivos]
    categorias = sorted({k for r in resumos for k in r})
    nomes = [a.stem for a in arquivos]
    cab = (
        "| Categoria | "
        + " | ".join(f"{n}: acertos | {n}: 1º áudio / resposta (ms)" for n in nomes)
        + " |"
    )
    print(cab)
    print("|" + " --- |" * (1 + 2 * len(nomes)))
    totais = [[0, 0] for _ in resumos]
    for cat in categorias:
        celulas = []
        for j, r in enumerate(resumos):
            g = r.get(cat)
            if g is None:
                celulas += ["–", "–"]
                continue
            totais[j][0] += g["ok"]
            totais[j][1] += g["n"]
            celulas += [f"{g['ok']}/{g['n']}", f"{g['audio']} / {g['resposta']}"]
        print(f"| {cat} | " + " | ".join(celulas) + " |")
    print("| **total** | " + " | ".join(f"**{ok}/{n}** | " for ok, n in totais).rstrip(" |") + " |")


def falhas(arquivo: Path) -> None:
    for c in json.loads(arquivo.read_text())["casos"]:
        if not c["ok"]:
            ouvido = f"\n    ouviu: {c['ouvido']!r} ({c.get('confianca')})" if "ouvido" in c else ""
            print(
                f"- [{c['categoria']}] {c['texto']}{ouvido}\n    {'; '.join(c['motivos'])}\n"
                f"    → {c.get('resposta', '')[:160]}"
            )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("-o", "--saida", type=Path, help="arquivo JSON com o resultado")
    p.add_argument("--categoria", nargs="*", help="só estas categorias")
    p.add_argument("--arquivo", nargs="*", help="só estes arquivos (sem .toml)")
    p.add_argument("--voz", action="store_true", help="passa cada fala pelo Piper e Whisper")
    p.add_argument(
        "--ruido", type=float, metavar="SNR_DB", help="com --voz, soma ruído rosa à voz (dB)"
    )
    p.add_argument("--tabela", nargs="+", type=Path, help="compara resultados salvos")
    p.add_argument("--falhas", type=Path, help="lista as falhas de um resultado salvo")
    p.add_argument("--conferir", action="store_true", help="só valida os arquivos da bateria")
    p.add_argument(
        "--transparencia-real",
        action="store_true",
        help="usa o banco da coleta da transparência em vez dos dados fictícios",
    )
    args = p.parse_args()
    global RUIDO_SNR
    RUIDO_SNR = args.ruido
    if args.tabela:
        tabela(args.tabela)
        return
    if args.falhas:
        falhas(args.falhas)
        return
    casos = ler_casos(arquivos=args.arquivo)
    if args.conferir:
        contagem: dict[str, int] = {}
        for c in casos:
            contagem[c.categoria] = contagem.get(c.categoria, 0) + 1
        for cat, n in sorted(contagem.items()):
            print(f"{cat}: {n}")
        return
    dados = asyncio.run(principal(args))
    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(json.dumps(dados, ensure_ascii=False, indent=1))
    for cat, g in sorted(resumo(dados).items()):
        ms = f"1º áudio {g['audio']} ms, resposta {g['resposta']} ms"
        print(f"{cat:16} {g['ok']:3}/{g['n']:<3} {ms}")
    total = sum(c["ok"] for c in dados["casos"])
    print(f"total: {total}/{len(dados['casos'])} em {dados['segundos']} s", file=sys.stderr)


if __name__ == "__main__":
    main()
