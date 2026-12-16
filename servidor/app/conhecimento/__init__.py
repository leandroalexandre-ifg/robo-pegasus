"""Base de conhecimento do câmpus: fatos revisados, recuperados por BM25.

Os fatos ficam em dados/conhecimento/<fonte>/fatos.toml (gerados pelo coletor) e
fatos_manuais.toml (escritos à mão; um fato manual com o mesmo id substitui o
coletado). Só entram os fatos com revisado = true (scripts/revisar.py) e texto não
vazio; os ids em `descartados` nunca entram.

Quem decide se a fala é sobre o câmpus é `assunto.e_do_campus` (regras.py, intenção
CONHECIMENTO); o llm.py chama `encaminhamento.setor` e depois `buscar`."""

import logging
import tomllib
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from app.conhecimento.bm25 import Indice

log = logging.getLogger(__name__)

PASTA = Path(__file__).resolve().parent.parent.parent / "dados" / "conhecimento"
ARQUIVOS = ("fatos.toml", "fatos_manuais.toml")  # o segundo vale sobre o primeiro
LIMITE_TEXTO = 400


class BaseInvalida(ValueError):
    pass


@dataclass(frozen=True)
class Fato:
    id: str
    texto: str
    fonte: str
    tema: str = ""
    url: str = ""
    data_coleta: str = ""
    revisado: bool = False
    resumo: bool = False  # entra no resumo do câmpus ("o que você sabe do câmpus?")


def _ler_arquivo(caminho: Path, fonte: str) -> tuple[list[Fato], set[str]]:
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise BaseInvalida(f"{caminho}: TOML inválido: {e}") from None
    descartados = set(dados.get("descartados", []))
    fatos = []
    for item in dados.get("fatos", []):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise BaseInvalida(f"{caminho}: cada [[fatos]] precisa de um id")
        texto = item.get("texto", "")
        if not isinstance(texto, str) or len(texto) > LIMITE_TEXTO:
            raise BaseInvalida(f"{caminho}: {item['id']}: texto de até {LIMITE_TEXTO}")
        if not isinstance(item.get("revisado", False), bool):
            raise BaseInvalida(f"{caminho}: {item['id']}: revisado deve ser true ou false")
        if not isinstance(item.get("resumo", False), bool):
            raise BaseInvalida(f"{caminho}: {item['id']}: resumo deve ser true ou false")
        data = item.get("data_coleta", "")
        fatos.append(
            Fato(
                id=item["id"],
                texto=texto.strip(),
                fonte=fonte,
                tema=str(item.get("tema", "")),
                url=str(item.get("url", "")),
                data_coleta=data.isoformat() if isinstance(data, date) else str(data),
                revisado=item.get("revisado", False),
                resumo=item.get("resumo", False),
            )
        )
    return fatos, descartados


def ler(pasta: Path | None = None, so_revisados: bool = True) -> list[Fato]:
    """Todos os fatos da base, com os manuais valendo sobre os coletados."""
    pasta = pasta or PASTA
    if not pasta.is_dir():
        return []
    fatos: dict[str, Fato] = {}
    for dir_fonte in sorted(p for p in pasta.iterdir() if p.is_dir()):
        descartados: set[str] = set()
        for nome in ARQUIVOS:
            if (caminho := dir_fonte / nome).exists():
                lidos, fora = _ler_arquivo(caminho, dir_fonte.name)
                descartados |= fora
                fatos.update({f.id: f for f in lidos})
        for id_ in descartados:
            fatos.pop(id_, None)
    return [f for f in fatos.values() if f.texto and (f.revisado or not so_revisados)]


@cache
def _indice(pasta: Path) -> tuple[list[Fato], Indice]:
    fatos = ler(pasta)
    log.info("base de conhecimento: %d fatos revisados", len(fatos))
    return fatos, Indice([f"{f.tema} {f.texto}" for f in fatos])


def buscar(texto: str, k: int = 3, minimo: float = 0.5, pasta: Path | None = None) -> list[Fato]:
    """Os até `k` fatos revisados mais parecidos com a fala (ordem do BM25), só os que
    têm pelo menos a fração `minimo` das palavras distintivas da pergunta."""
    fatos, indice = _indice(pasta or PASTA)
    return [fatos[i] for i, _, cobertura in indice.buscar(texto, k) if cobertura >= minimo]


def recarregar() -> None:
    _indice.cache_clear()
