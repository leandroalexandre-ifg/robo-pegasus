"""Leitura das respostas da API de dados do Portal da Transparência.

Só o necessário para os totais: data, fase, grupo, elemento, ação, espécie, valor e,
de empresas (CNPJ que não é de MEI), o CNPJ e a razão social. O campo `observacao`
e o nome de pessoas físicas e de MEI nunca são guardados: auxílio estudantil e
bolsas são pagos a estudantes, e a razão social de um MEI traz o nome e o CPF do dono.

Os campos da API são textos (grupo e elemento podem vir como "3 - Outras Despesas
Correntes" ou só com a descrição); os códigos saem do número no começo ou, sem ele,
da descrição conhecida.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

URL = "https://api.portaldatransparencia.gov.br/api-de-dados"
FASES = {1: "empenho", 2: "liquidacao", 3: "pagamento"}

# Favorecidos: "empresa" (CNPJ, pode ser citada depois de aprovada), "mei" (CNPJ de
# microempreendedor individual ou empresário individual), "pessoa" (CPF) e "outro"
# (UG, código interno, sem código).
EMPRESA, MEI, PESSOA, OUTRO = "empresa", "mei", "pessoa", "outro"

_GRUPOS = {
    "pessoal e encargos sociais": "1",
    "juros e encargos da divida": "2",
    "outras despesas correntes": "3",
    "investimentos": "4",
    "inversoes financeiras": "5",
    "amortizacao da divida": "6",
}
_ELEMENTOS = {
    "outros beneficios assistenciais do servidor e do militar": "08",
    "vencimentos e vantagens fixas pessoal civil": "11",
    "obrigacoes patronais": "13",
    "diarias civil": "14",
    "auxilio financeiro a estudantes": "18",
    "auxilio financeiro a pesquisadores": "20",
    "material de consumo": "30",
    "passagens e despesas com locomocao": "33",
    "outros servicos de terceiros pessoa fisica": "36",
    "locacao de mao de obra": "37",
    "outros servicos de terceiros pessoa juridica": "39",
    "servicos de tecnologia da informacao e comunicacao pessoa juridica": "40",
    "auxilio alimentacao": "46",
    "obrigacoes tributarias e contributivas": "47",
    "auxilio transporte": "49",
    "obras e instalacoes": "51",
    "equipamentos e material permanente": "52",
    "despesas de exercicios anteriores": "92",
    "indenizacoes e restituicoes": "93",
}
_ANULACAO = re.compile(r"anulac|cancelament|estorno")
# Razão social de MEI: "NOME DO DONO 12345678901" (termina no CPF); empresário
# individual e MEI também aparecem com estas marcas.
_RAZAO_MEI = re.compile(r"\d{11}\s*$|\bmei\b|microempreendedor|empresario individual")


def _simples(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _numero(texto: str | None) -> str | None:
    if m := re.match(r"\s*(\d+)", texto or ""):
        return m[1]
    return None


def grupo(texto: str | None) -> str | None:
    """ "3 - Outras Despesas Correntes", "Investimentos" ou a natureza "33903700" → "3"."""
    if not texto or not texto.strip():
        return None
    if n := _numero(texto):
        # Natureza completa (categoria, grupo, modalidade, elemento…): o grupo é o 2º dígito.
        return n[1] if len(n) >= 6 else n.lstrip("0") or "0"
    return _GRUPOS.get(_simples(texto))


def elemento(texto: str | None) -> str | None:
    """ "37 - Locação de Mão-de-Obra", a descrição ou a natureza "339037" → "37"."""
    if not texto or not texto.strip():
        return None
    if n := _numero(texto):
        return n[4:6] if len(n) >= 6 else n.zfill(2)
    return _ELEMENTOS.get(_simples(texto))


def valor(texto: str | float | int | None) -> float:
    """ "1.234,56", "1234.56", "-10,00" ou número → float (0.0 se vazio ou sem número,
    como o "-" que o portal usa em alguns documentos)."""
    if texto is None:
        return 0.0
    if isinstance(texto, int | float):
        return float(texto)
    t = texto.strip().replace("R$", "").replace(" ", "")
    if not re.search(r"\d", t):
        return 0.0
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return float(t)


def data(texto: str) -> date:
    """ "31/12/2026" ou "2026-12-31" → date."""
    texto = texto.strip()[:10]
    if "/" in texto:
        d, m, a = texto.split("/")
        return date(int(a), int(m), int(d))
    return date.fromisoformat(texto)


def favorecido(cod: str | None, nome: str | None) -> tuple[str, str | None, str | None]:
    """(tipo, CNPJ, razão social): CNPJ e razão social só de empresa que não é MEI."""
    bruto = (cod or "").strip()
    digitos = re.sub(r"\D", "", bruto)
    if "*" in bruto or len(digitos) == 11:
        return PESSOA, None, None
    if len(digitos) != 14:
        return OUTRO, None, None
    razao = " ".join((nome or "").split())
    if not razao or _RAZAO_MEI.search(_simples(razao)):
        return MEI, None, None
    return EMPRESA, digitos, razao


@dataclass(frozen=True)
class Documento:
    codigo: str
    ug: str
    fase: int
    data: date
    grupo: str | None
    elemento: str | None
    acao: str | None
    especie: str | None
    tipo_favorecido: str
    cnpj: str | None
    razao_social: str | None
    valor: float  # negativo nas anulações


def documento(item: dict, ug: str, fase: int) -> Documento:
    """Um item de /despesas/documentos, já sem dados pessoais."""
    tipo, cnpj, razao = favorecido(item.get("codigoFavorecido"), item.get("nomeFavorecido"))
    especie = (item.get("especie") or "").strip() or None
    v = abs(valor(item.get("valor")))
    if especie and _ANULACAO.search(_simples(especie)):
        v = -v
    acao = (item.get("acao") or "").strip()
    return Documento(
        codigo=str(item["documento"]).strip(),
        ug=str(item.get("codigoUg") or ug).strip(),
        fase=fase,
        data=data(item["data"]),
        grupo=grupo(item.get("grupo")),
        elemento=elemento(item.get("elemento")),
        acao=(m[1] if (m := re.match(r"\s*([0-9A-Z]{4})\b", acao)) else acao or None),
        especie=especie,
        tipo_favorecido=tipo,
        cnpj=cnpj,
        razao_social=razao,
        valor=v,
    )


def restos(itens: list[dict]) -> tuple[float, float]:
    """(pago do exercício, restos a pagar pagos) de /despesas/empenhos-impactados."""
    exercicio = sum(valor(i.get("valorPago")) for i in itens)
    rap = sum(valor(i.get("valorRestoPago")) for i in itens)
    return exercicio, rap
