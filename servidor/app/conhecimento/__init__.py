"""Base de conhecimento do câmpus: fatos revisados, recuperados por BM25.

Os fatos ficam em dados/conhecimento/<fonte>/fatos.toml (gerados pelo coletor) e
fatos_manuais.toml (escritos à mão; um fato manual com o mesmo id substitui o
coletado). Só entram os fatos com revisado = true (scripts/revisar.py) e texto não
vazio; os ids em `descartados` nunca entram.

Isonomia (2026-12-17): todo fato revisado tem o câmpus a que se refere (`campus`, a
chave de app/campi.py, ou "ifg" para o instituto inteiro), no próprio fato ou, para os
coletados, no `campus` da fonte em fontes.toml. A busca filtra pelos câmpus pedidos.

Quem decide se a fala é sobre o câmpus é `assunto.e_do_campus` (regras.py, intenção
CONHECIMENTO); o llm.py chama `encaminhamento.setor` e depois `buscar`."""

import logging
import tomllib
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from app import campi
from app.conhecimento.bm25 import Indice

log = logging.getLogger(__name__)

PASTA = Path(__file__).resolve().parent.parent.parent / "dados" / "conhecimento"
ARQUIVOS = ("fatos.toml", "fatos_manuais.toml")  # o segundo vale sobre o primeiro
LIMITE_TEXTO = 400
FONTES = "fontes.toml"
TODOS = "ifg"  # fato do instituto inteiro: vale para qualquer câmpus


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
    campus: str = ""  # chave da unidade (app/campi.py) ou TODOS


def _ler_arquivo(caminho: Path, fonte: str, campus: str = "") -> tuple[list[Fato], set[str]]:
    """Os fatos de um arquivo; `campus` é o da fonte, para os que não dizem o seu."""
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
        do_fato = item.get("campus", campus)
        if not isinstance(do_fato, str) or (do_fato and not campus_valido(do_fato)):
            raise BaseInvalida(f"{caminho}: {item['id']}: câmpus desconhecido: {do_fato!r}")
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
                campus=do_fato,
            )
        )
    return fatos, descartados


def campus_valido(campus: str) -> bool:
    return campus == TODOS or campi.por_chave(campus) is not None


def campus_das_fontes(pasta: Path) -> dict[str, str]:
    """O câmpus de cada fonte de fontes.toml (o dos fatos coletados dela)."""
    if not (caminho := pasta / FONTES).exists():
        return {}
    fontes = tomllib.loads(caminho.read_text(encoding="utf-8"))
    return {nome: str(conf.get("campus", "")) for nome, conf in fontes.items()}


def ler(pasta: Path | None = None, so_revisados: bool = True) -> list[Fato]:
    """Todos os fatos da base, com os manuais valendo sobre os coletados. Um fato
    revisado sem câmpus é erro (isonomia: nenhum câmpus é o padrão)."""
    pasta = pasta or PASTA
    if not pasta.is_dir():
        return []
    da_fonte = campus_das_fontes(pasta)
    fatos: dict[str, Fato] = {}
    for dir_fonte in sorted(p for p in pasta.iterdir() if p.is_dir()):
        descartados: set[str] = set()
        for nome in ARQUIVOS:
            if (caminho := dir_fonte / nome).exists():
                campus = da_fonte.get(dir_fonte.name, "")
                lidos, fora = _ler_arquivo(caminho, dir_fonte.name, campus)
                descartados |= fora
                fatos.update({f.id: f for f in lidos})
        for id_ in descartados:
            fatos.pop(id_, None)
    sem_campus = [f.id for f in fatos.values() if f.revisado and f.texto and not f.campus]
    if sem_campus:
        raise BaseInvalida(f"fatos revisados sem câmpus: {', '.join(sorted(sem_campus))}")
    return [f for f in fatos.values() if f.texto and (f.revisado or not so_revisados)]


@cache
def _indice(pasta: Path) -> tuple[list[Fato], Indice]:
    fatos = ler(pasta)
    log.info("base de conhecimento: %d fatos revisados", len(fatos))
    return fatos, Indice([f"{f.tema} {f.texto}" for f in fatos])


def buscar(
    texto: str,
    k: int = 3,
    minimo: float = 0.5,
    pasta: Path | None = None,
    campus: frozenset[str] | None = None,
) -> list[Fato]:
    """Os até `k` fatos revisados mais parecidos com a fala (ordem do BM25), só os que
    têm pelo menos a fração `minimo` das palavras distintivas da pergunta. Com `campus`,
    só os fatos desses câmpus (o filtro vem antes do corte em `k`)."""
    fatos, indice = _indice(pasta or PASTA)
    achados = [
        fatos[i]
        for i, _, cobertura in indice.buscar(texto, len(fatos))
        if cobertura >= minimo and (campus is None or fatos[i].campus in campus)
    ]
    return achados[:k]


def tem_campus(chave: str, pasta: Path | None = None) -> bool:
    """A base tem algum fato revisado desse câmpus."""
    fatos, _ = _indice(pasta or PASTA)
    return any(f.campus == chave for f in fatos)


def recarregar() -> None:
    _indice.cache_clear()
