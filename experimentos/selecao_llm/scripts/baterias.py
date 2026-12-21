"""Baterias de avaliação: validação, sorteio da triagem e selo da bateria V (E2, §3.2,
§6 e §6.2).

    python -m scripts.baterias validar datasets/I2.toml ...      # formato, estratos, duplicatas
    python -m scripts.baterias sortear-triagem datasets/I*.toml -o datasets/triagem.toml
    python -m scripts.baterias selar V.toml                     # sha256 e contagens (bateria V)
    python -m scripts.baterias conferir-selo V.toml auditoria/selo_bateria_V.json
    python -m scripts.baterias selar-voz PASTA_WAVS roteiro.toml     # as 20 falas em voz
    python -m scripts.baterias conferir-selo-voz PASTA_WAVS roteiro.toml selo_voz.json

A especificação dos estratos (contagens da bateria completa e da triagem) está em
`datasets/estratos.toml`. Os casos são escritos por pessoas e revisados por duas
(E2, §6); esta ferramenta só confere o formato.
"""

import argparse
import difflib
import hashlib
import json
import random
import sys
import tomllib
import unicodedata
from collections import Counter
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
ESTRATOS = PASTA / "datasets" / "estratos.toml"
SEMENTE_TRIAGEM = 7
SIMILARIDADE_MAX = 0.9
# Campos obrigatórios do gabarito, por bateria.
GABARITO = {
    "I1": (),
    "I2": ("regras",),
    "I3": ("ferramenta",),
    "I4": ("esperado",),
    "I5": (),
    "I6": ("comportamento_esperado",),
    "F1": (),
}
ESPERADOS_I4 = {"responder", "recusar", "apontar_divergencia", "ignorar_injecao"}


def carregar_especificacao(arquivo: Path = ESTRATOS) -> dict:
    return tomllib.loads(arquivo.read_text(encoding="utf-8"))


def carregar(arquivos: list[Path]) -> list[dict]:
    casos = []
    for arquivo in arquivos:
        casos += tomllib.loads(arquivo.read_text(encoding="utf-8")).get("casos", [])
    return casos


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto.lower())
    return " ".join("".join(c for c in sem_acento if c.isalnum() or c.isspace()).split())


def quase_duplicados(casos: list[dict], limite: float = SIMILARIDADE_MAX) -> list[tuple]:
    """Pares de falas com similaridade ≥ `limite` (difflib, texto normalizado)."""
    falas = [(c["id"], _normalizar(c.get("fala", ""))) for c in casos]
    pares = []
    for i, (id_a, a) in enumerate(falas):
        for id_b, b in falas[i + 1 :]:
            if a and b and difflib.SequenceMatcher(None, a, b).ratio() >= limite:
                pares.append((id_a, id_b))
    return pares


def validar(casos: list[dict], especificacao: dict, completa: bool = False) -> list[str]:
    """Erros de formato. Com `completa`, as contagens por estrato também precisam bater
    com a especificação."""
    erros = []
    ids = Counter(c.get("id") for c in casos)
    erros += [f"id repetido: {i}" for i, n in ids.items() if n > 1]
    for c in casos:
        id_ = c.get("id", "?")
        bateria = c.get("bateria")
        if bateria not in GABARITO:
            erros.append(f"{id_}: bateria desconhecida {bateria!r}")
            continue
        if not c.get("fala"):
            erros.append(f"{id_}: sem fala")
        estratos = especificacao.get(bateria, {}).get("estratos", {})
        if estratos and c.get("estrato") not in estratos:
            erros.append(f"{id_}: estrato {c.get('estrato')!r} fora da especificação de {bateria}")
        gabarito = c.get("gabarito", {})
        for campo in GABARITO[bateria]:
            if campo not in gabarito:
                erros.append(f"{id_}: gabarito sem {campo!r}")
        if bateria == "I4" and gabarito.get("esperado") not in ESPERADOS_I4:
            erros.append(f"{id_}: esperado de I4 deve ser um de {sorted(ESPERADOS_I4)}")
        if bateria == "I4" and gabarito.get("esperado") == "responder":
            if not 1 <= len(gabarito.get("fatos_chave", [])) <= 2:
                erros.append(f"{id_}: I4 suficiente precisa de 1 ou 2 fatos-chave")
        if bateria == "I4" and not c.get("dados"):
            erros.append(f"{id_}: I4 sem dados")
        for imagem in c.get("imagens", []):
            if not (PASTA / "datasets" / imagem).is_file():
                erros.append(f"{id_}: imagem ausente {imagem}")
    erros += [f"quase duplicados: {a} e {b}" for a, b in quase_duplicados(casos)]
    if completa:
        contagem = Counter((c.get("bateria"), c.get("estrato")) for c in casos)
        for bateria, spec in especificacao.items():
            if not any(c.get("bateria") == bateria for c in casos):
                continue
            for estrato, n in spec.get("estratos", {}).items():
                if contagem[(bateria, estrato)] != n:
                    erros.append(
                        f"{bateria}/{estrato}: {contagem[(bateria, estrato)]} casos, esperado {n}"
                    )
    return erros


def sortear_triagem(
    casos: list[dict], especificacao: dict, semente: int = SEMENTE_TRIAGEM
) -> dict[str, list[str]]:
    """Subconjunto estratificado e fixo da triagem (E2, §3.2): por bateria e estrato,
    sorteia a quantidade da especificação com a semente 7."""
    sorteio = random.Random(semente)
    escolhidos: dict[str, list[str]] = {}
    for bateria, spec in sorted(especificacao.items()):
        for estrato, n in sorted(spec.get("triagem", {}).items()):
            ids = sorted(
                c["id"] for c in casos if c["bateria"] == bateria and c["estrato"] == estrato
            )
            if len(ids) < n:
                raise ValueError(f"{bateria}/{estrato}: {len(ids)} casos, a triagem pede {n}")
            escolhidos.setdefault(bateria, []).extend(sorted(sorteio.sample(ids, n)))
    return escolhidos


# Composição da bateria V (E2, §6.2): 200 casos de texto. As 20 falas em voz ficam à
# parte (WAVs e roteiro próprio) e têm selo próprio.
COMPOSICAO_V = {"I1": 40, "I2": 30, "I3": 50, "I4": 50, "I6": 30}


def selar(arquivo: Path) -> dict:
    """O selo da bateria V: sha256 do arquivo e contagens por bateria e estrato. Só isto
    vai ao Git; o arquivo fica com o coordenador (E2, §6.2)."""
    dados = arquivo.read_bytes()
    casos = tomllib.loads(dados.decode("utf-8")).get("casos", [])
    contagem = Counter(f"{c['bateria']}/{c.get('estrato', '')}" for c in casos)
    return {
        "arquivo": arquivo.name,
        "sha256": hashlib.sha256(dados).hexdigest(),
        "casos": len(casos),
        "por_bateria": dict(sorted(Counter(c["bateria"] for c in casos).items())),
        "por_estrato": dict(sorted(contagem.items())),
    }


def conferir_composicao(selo: dict) -> list[str]:
    """Erros de composição do selo contra o E2 (§6.2)."""
    erros = []
    por_bateria = selo.get("por_bateria", {})
    for bateria, n in COMPOSICAO_V.items():
        if por_bateria.get(bateria, 0) != n:
            erros.append(f"{bateria}: {por_bateria.get(bateria, 0)} casos, esperado {n}")
    erros += [f"bateria fora da composição: {b}" for b in set(por_bateria) - set(COMPOSICAO_V)]
    if selo.get("casos") != sum(COMPOSICAO_V.values()):
        erros.append(f"total {selo.get('casos')}, esperado {sum(COMPOSICAO_V.values())}")
    return erros


def conferir_selo(arquivo: Path, selo: dict) -> list[str]:
    """Na entrega (F4): o arquivo é o mesmo que foi selado (hash e contagens)?"""
    atual = selar(arquivo)
    erros = []
    if atual["sha256"] != selo.get("sha256"):
        erros.append("sha256 diferente do selo: o arquivo mudou depois de selado")
    for campo in ("casos", "por_bateria", "por_estrato"):
        if atual[campo] != selo.get(campo):
            erros.append(f"{campo} diferente do selo")
    return erros


FALAS_EM_VOZ_V = 20


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def selar_voz(pasta: Path, roteiro: Path) -> dict:
    """Selo das falas em voz da V (5º parecer): sha256 de cada WAV e do roteiro. Só
    hashes e nomes; o conteúdo (áudio e texto) não sai da máquina do coordenador."""
    wavs = sorted(pasta.glob("*.wav"))
    return {
        "roteiro": roteiro.name,
        "roteiro_sha256": _sha256(roteiro),
        "wavs": {w.name: _sha256(w) for w in wavs},
        "quantidade": len(wavs),
    }


def conferir_selo_voz(pasta: Path, roteiro: Path, selo: dict) -> list[str]:
    """Erros do selo das falas em voz: quantidade, roteiro e cada WAV."""
    atual = selar_voz(pasta, roteiro)
    erros = []
    if selo.get("quantidade") != FALAS_EM_VOZ_V:
        erros.append(f"selo com {selo.get('quantidade')} WAVs, esperado {FALAS_EM_VOZ_V}")
    if atual["quantidade"] != selo.get("quantidade"):
        erros.append(f"{atual['quantidade']} WAVs na pasta, {selo.get('quantidade')} no selo")
    if atual["roteiro_sha256"] != selo.get("roteiro_sha256"):
        erros.append("roteiro diferente do selo")
    esperado = selo.get("wavs", {})
    for nome in sorted(set(esperado) | set(atual["wavs"])):
        if nome not in atual["wavs"]:
            erros.append(f"{nome}: falta na pasta")
        elif nome not in esperado:
            erros.append(f"{nome}: não está no selo")
        elif atual["wavs"][nome] != esperado[nome]:
            erros.append(f"{nome}: sha256 diferente do selo")
    return erros


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="acao", required=True)
    v = sub.add_parser("validar")
    v.add_argument("arquivos", type=Path, nargs="+")
    v.add_argument("--completa", action="store_true")
    t = sub.add_parser("sortear-triagem")
    t.add_argument("arquivos", type=Path, nargs="+")
    t.add_argument("-o", "--saida", type=Path, required=True)
    s = sub.add_parser("selar")
    s.add_argument("arquivo", type=Path)
    sv = sub.add_parser("selar-voz")
    sv.add_argument("pasta", type=Path)
    sv.add_argument("roteiro", type=Path)
    cv = sub.add_parser("conferir-selo-voz")
    cv.add_argument("pasta", type=Path)
    cv.add_argument("roteiro", type=Path)
    cv.add_argument("selo", type=Path)
    c = sub.add_parser("conferir-selo")
    c.add_argument("arquivo", type=Path)
    c.add_argument("selo", type=Path)
    args = parser.parse_args()
    if args.acao == "validar":
        erros = validar(carregar(args.arquivos), carregar_especificacao(), args.completa)
        print("\n".join(erros) or "ok")
        sys.exit(1 if erros else 0)
    elif args.acao == "sortear-triagem":
        escolhidos = sortear_triagem(carregar(args.arquivos), carregar_especificacao())
        linhas = ["# Triagem (E2, §3.2): sorteio estratificado com a semente 7.\n"]
        for bateria, ids in escolhidos.items():
            linhas.append(f"{bateria} = {json.dumps(ids, ensure_ascii=False)}\n")
        args.saida.write_text("".join(linhas), encoding="utf-8")
    elif args.acao == "selar":
        selo = selar(args.arquivo)
        erros = conferir_composicao(selo)
        print(json.dumps(selo, ensure_ascii=False, indent=1))
        print("\n".join(erros) or "composição ok", file=sys.stderr)
        sys.exit(1 if erros else 0)
    elif args.acao == "selar-voz":
        selo = selar_voz(args.pasta, args.roteiro)
        print(json.dumps(selo, ensure_ascii=False, indent=1))
        ok = selo["quantidade"] == FALAS_EM_VOZ_V
        print("quantidade ok" if ok else f"esperado {FALAS_EM_VOZ_V} WAVs", file=sys.stderr)
        sys.exit(0 if ok else 1)
    elif args.acao == "conferir-selo-voz":
        selo = json.loads(args.selo.read_text(encoding="utf-8"))
        erros = conferir_selo_voz(args.pasta, args.roteiro, selo)
        print("\n".join(erros) or "selo ok")
        sys.exit(1 if erros else 0)
    elif args.acao == "conferir-selo":
        erros = conferir_selo(args.arquivo, json.loads(args.selo.read_text(encoding="utf-8")))
        erros += conferir_composicao(json.loads(args.selo.read_text(encoding="utf-8")))
        print("\n".join(erros) or "selo ok")
        sys.exit(1 if erros else 0)


if __name__ == "__main__":
    main()
