"""Transparência orçamentária: a despesa executada das unidades gestoras (UG) do IFG.

Os dados vêm do Portal da Transparência (CGU), coletados fora da conversa por
scripts/coletar_transparencia.py e guardados num SQLite local (banco.py), já sem
dados pessoais: de pessoa física e MEI fica só o valor. A conversa nunca consulta o
portal: as respostas são montadas pelo servidor (pipeline/transparencia.py) com os
totais do banco, sem o LLM escrever números.

Configuração em dados/transparencia/: unidades.toml (UGs, grupos, elementos e
modalidades) e fornecedores.toml (empresas que podem ser citadas, revisadas à mão).

Este dado é a despesa executada (o que a UG pagou). Não é o da Plataforma IFG em
Dados, que mostra as descentralizações de crédito (o orçamento repassado ao câmpus):
ver docs/plano.md, "Transparência orçamentária".
"""

import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PASTA = Path(__file__).resolve().parents[2] / "dados" / "transparencia"


@dataclass(frozen=True)
class Unidade:
    codigo: str  # código SIAFI da UG
    nome: str  # como é dito ("câmpus Inhumas")
    apelidos: tuple[str, ...]  # palavras que escolhem a unidade na pergunta
    padrao: bool = False


@dataclass(frozen=True)
class Modalidade:
    nome: str
    elementos: tuple[str, ...]


@dataclass(frozen=True)
class Definicoes:
    gestao: str
    unidades: tuple[Unidade, ...]
    custeio: tuple[str, ...]  # grupos de natureza de despesa
    investimento: tuple[str, ...]
    terceirizados: tuple[str, ...]  # elementos de despesa
    pessoa_fisica: tuple[str, ...]
    modalidades: tuple[Modalidade, ...]

    @property
    def padrao(self) -> Unidade:
        return next((u for u in self.unidades if u.padrao), self.unidades[0])


def _tupla(valores) -> tuple[str, ...]:
    return tuple(str(v) for v in valores)


@cache
def definicoes(pasta: Path = PASTA) -> Definicoes:
    dados = tomllib.loads((pasta / "unidades.toml").read_text(encoding="utf-8"))
    unidades = tuple(
        Unidade(str(u["codigo"]), u["nome"], _tupla(u.get("apelidos", [])), u.get("padrao", False))
        for u in dados["unidades"]
    )
    if not unidades:
        raise ValueError("unidades.toml: nenhuma unidade gestora")
    grupos, elementos = dados.get("grupos", {}), dados.get("elementos", {})
    return Definicoes(
        gestao=str(dados["gestao"]),
        unidades=unidades,
        custeio=_tupla(grupos.get("custeio", ["3"])),
        investimento=_tupla(grupos.get("investimento", ["4"])),
        terceirizados=_tupla(elementos.get("terceirizados", [])),
        pessoa_fisica=_tupla(elementos.get("pessoa_fisica", [])),
        modalidades=tuple(
            Modalidade(m["nome"], _tupla(m["elementos"])) for m in dados.get("modalidades", [])
        ),
    )


@cache
def fornecedores_aprovados(pasta: Path = PASTA) -> dict[str, str]:
    """CNPJ → nome falado, só dos fornecedores revisados (lido na subida da API)."""
    caminho = pasta / "fornecedores.toml"
    if not caminho.exists():
        return {}
    dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    descartados = set(dados.get("descartados", []))
    return {
        str(f["id"]): f["texto"].strip()
        for f in dados.get("fornecedores", [])
        if f.get("revisado") and str(f.get("texto", "")).strip() and f["id"] not in descartados
    }
