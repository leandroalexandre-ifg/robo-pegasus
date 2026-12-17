"""Transparência orçamentária: a despesa executada das unidades gestoras (UG) do IFG.

Os dados vêm do Portal da Transparência (CGU), coletados fora da conversa por
scripts/coletar_transparencia.py e guardados num SQLite local (banco.py), já sem
dados pessoais: de pessoa física e MEI fica só o valor. A conversa nunca consulta o
portal: as respostas são montadas pelo servidor (pipeline/transparencia.py) com os
totais do banco, sem o LLM escrever números.

Configuração em dados/transparencia/: unidades.toml (UGs, grupos, elementos e
modalidades, e a definição do total falado), intermediarios.toml (bancos, que recebem em
nome de outros e não são fornecedores) e beneficios.toml (previdência complementar e
planos de saúde dos servidores, que também não são fornecedores). A revisão dos
fornecedores (empresas que podem ser citadas, aprovadas à mão) fica fora do Git, em
~/.local/state/robo-pegasus/fornecedores.toml (PEGASUS_TRANSPARENCIA_FORNECEDORES),
porque a coleta semanal acrescenta empresas a ela; no repositório fica só o modelo
fornecedores.exemplo.toml.

Este dado é a despesa executada (o que a UG pagou). Não é o da Plataforma IFG em
Dados, que mostra as descentralizações de crédito (o orçamento repassado ao câmpus):
ver docs/plano.md, "Transparência orçamentária".
"""

import re
import tomllib
import unicodedata
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

PASTA = Path(__file__).resolve().parents[2] / "dados" / "transparencia"
# Modelo da revisão dos fornecedores: o cabeçalho com as instruções vem dele.
EXEMPLO_FORNECEDORES = PASTA / "fornecedores.exemplo.toml"


@dataclass(frozen=True)
class Unidade:
    codigo: str  # código SIAFI da UG
    nome: str  # como é dito ("câmpus Inhumas")
    apelidos: tuple[str, ...]  # palavras que escolhem a unidade na pergunta
    padrao: bool = False
    # Falso: a coleta inclui a UG, mas a API ainda não responde por ela (aviso de escopo).
    responde: bool = True
    artigo: str = "o"  # "a" para a Reitoria
    # Falso: o ranking não cita nomes (nem aprovados); a fala dá só o total a fornecedores.
    cita_fornecedores: bool = True

    @property
    def o(self) -> str:
        """ "o câmpus Inhumas", "a Reitoria"."""
        return f"{self.artigo} {self.nome}"

    @property
    def do(self) -> str:
        """ "do câmpus Inhumas", "da Reitoria"."""
        return f"d{self.artigo} {self.nome}"


@dataclass(frozen=True)
class Modalidade:
    nome: str
    elementos: tuple[str, ...]


def _simples(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acento.lower()).split())


@dataclass(frozen=True)
class Intermediarios:
    """Favorecidos que não contam como fornecedores, reconhecidos pela raiz do CNPJ (8
    dígitos) ou pelo nome. Duas listas usam esta forma: os bancos (intermediarios.toml),
    que recebem em nome de outros (crédito em conta de estudante, conta vinculada da
    terceirização), e os benefícios dos servidores (beneficios.toml: previdência
    complementar, planos de saúde)."""

    raizes_cnpj: tuple[str, ...] = ()
    nomes: tuple[str, ...] = ()  # expressões sem acento, minúsculas, palavra inteira

    def contem(self, cnpj: str | None, razao_social: str | None) -> bool:
        if cnpj and cnpj[:8] in self.raizes_cnpj:
            return True
        nome = f" {_simples(razao_social or '')} "
        return any(f" {n} " in nome for n in self.nomes)


@dataclass(frozen=True)
class Definicoes:
    gestao: str
    unidades: tuple[Unidade, ...]
    custeio: tuple[str, ...]  # grupos de natureza de despesa
    investimento: tuple[str, ...]
    terceirizados: tuple[str, ...]  # elementos de despesa
    pessoa_fisica: tuple[str, ...]
    modalidades: tuple[Modalidade, ...]
    intermediarios: Intermediarios = field(default_factory=Intermediarios)
    beneficios: Intermediarios = field(default_factory=Intermediarios)
    # Total falado (todas as UGs): só estes grupos, sem as ações de folha, aposentadoria
    # e benefícios dos servidores. O resto continua no banco, fora das falas.
    grupos_falados: tuple[str, ...] = ("3", "4")
    acoes_fora: tuple[str, ...] = ()

    def nao_fornecedor(self, cnpj: str | None, razao_social: str | None) -> bool:
        return self.intermediarios.contem(cnpj, razao_social) or self.beneficios.contem(
            cnpj, razao_social
        )

    @property
    def padrao(self) -> Unidade:
        return next((u for u in self.unidades if u.padrao), self.unidades[0])


def _tupla(valores) -> tuple[str, ...]:
    return tuple(str(v) for v in valores)


@cache
def definicoes(pasta: Path = PASTA) -> Definicoes:
    dados = tomllib.loads((pasta / "unidades.toml").read_text(encoding="utf-8"))
    unidades = tuple(
        Unidade(
            str(u["codigo"]),
            u["nome"],
            _tupla(u.get("apelidos", [])),
            u.get("padrao", False),
            u.get("responde", True),
            u.get("artigo", "o"),
            u.get("cita_fornecedores", True),
        )
        for u in dados["unidades"]
    )
    if not unidades:
        raise ValueError("unidades.toml: nenhuma unidade gestora")
    grupos, elementos = dados.get("grupos", {}), dados.get("elementos", {})
    falado = dados.get("total_falado", {})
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
        intermediarios=_intermediarios(pasta),
        beneficios=_intermediarios(pasta, "beneficios.toml"),
        grupos_falados=_tupla(falado.get("grupos", ["3", "4"])),
        acoes_fora=_tupla(falado.get("acoes_fora", [])),
    )


def _intermediarios(pasta: Path, arquivo: str = "intermediarios.toml") -> Intermediarios:
    caminho = pasta / arquivo
    if not caminho.exists():
        return Intermediarios()
    dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    raizes = []
    for r in dados.get("raizes_cnpj", []):
        digitos = re.sub(r"\D", "", str(r))
        if len(digitos) != 8:
            raise ValueError(f"{arquivo}: raiz de CNPJ com 8 dígitos: {r!r}")
        raizes.append(digitos)
    nomes = tuple(n for n in (_simples(str(x)) for x in dados.get("nomes", [])) if n)
    return Intermediarios(tuple(raizes), nomes)


@cache
def fornecedores_aprovados(caminho: Path) -> dict[str, str]:
    """CNPJ → nome falado, só dos fornecedores revisados, do arquivo de revisão
    (config.transparencia_fornecedores; lido uma vez por processo)."""
    if not caminho.exists():
        return {}
    dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    descartados = set(dados.get("descartados", []))
    return {
        str(f["id"]): f["texto"].strip()
        for f in dados.get("fornecedores", [])
        if f.get("revisado") and str(f.get("texto", "")).strip() and f["id"] not in descartados
    }
