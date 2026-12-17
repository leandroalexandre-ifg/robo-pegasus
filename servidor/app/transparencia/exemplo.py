"""Dados fictícios da transparência, para os testes e a bateria de avaliação.

Os valores e os nomes são inventados (não são do câmpus): servem para conferir as
regras da fala sem depender da coleta real. As datas são relativas a `hoje`, para o
dado nunca ficar desatualizado. Há um fornecedor aprovado ("Limpeza Exemplo"), um
não aprovado ("Vigilância Fictícia"), um MEI e pagamentos a estudantes (CPF).
"""

import shutil
from datetime import date, timedelta
from pathlib import Path

from app import toml_simples
from app.transparencia import PASTA, banco
from app.transparencia.portal import Documento, favorecido

UG = "158432"
APROVADO = ("11111111000111", "LIMPEZA EXEMPLO LTDA", "Limpeza Exemplo")
NAO_APROVADO = ("22222222000122", "VIGILANCIA FICTICIA S.A.", "Vigilância Fictícia")
MEI_NOME = "FULANO DE TAL 12345678901"


def _doc(n: int, dia: date, valor: float, grupo: str, elemento: str, cod: str, nome: str):
    tipo, cnpj, razao = favorecido(cod, nome)
    return Documento(
        codigo=f"{UG}26429{dia.year}OB{n:06d}",
        ug=UG,
        fase=3,
        data=dia,
        grupo=grupo,
        elemento=elemento,
        acao=None,
        especie=None,
        tipo_favorecido=tipo,
        cnpj=cnpj,
        razao_social=razao,
        valor=valor,
    )


def documentos(hoje: date) -> list[Documento]:
    """Pagamentos do ano corrente (até `hoje` - 3 dias) e do ano anterior inteiro."""
    ref = hoje - timedelta(days=3)
    if ref.year != hoje.year:  # começo de janeiro: o exemplo fica no ano anterior
        ref = date(hoje.year, 1, 1)
    anterior = date(ref.year - 1, 6, 15)
    estudante = "***.456.789-**"
    linhas = [
        # (dia, valor, grupo, elemento, código do favorecido, nome)
        (ref, 6_000_000.0, "3", "37", NAO_APROVADO[0], NAO_APROVADO[1]),
        (ref, 3_500_000.0, "3", "37", APROVADO[0], APROVADO[1]),
        (ref, 1_234_567.0, "4", "52", "33333333000133", "EQUIPAMENTOS MODELO LTDA"),
        (ref, 80_000.0, "3", "39", "44444444000144", MEI_NOME),
        (ref, 1_500_000.0, "3", "18", estudante, "ESTUDANTE"),
        (ref, 300_000.0, "3", "20", estudante, "ESTUDANTE"),
        (ref, 12_000.0, "3", "36", "***.111.222-**", "PESSOA"),
        (anterior, 9_870_000.0, "3", "39", APROVADO[0], APROVADO[1]),
    ]
    return [_doc(i, *linha) for i, linha in enumerate(linhas, 1)]


def criar(destino: Path, hoje: date) -> tuple[Path, Path]:
    """Cria em `destino` o banco e a pasta de configuração; devolve (banco, pasta)."""
    pasta = destino / "transparencia"
    pasta.mkdir(parents=True, exist_ok=True)
    for nome in ("unidades.toml", "intermediarios.toml", "beneficios.toml"):
        shutil.copy(PASTA / nome, pasta / nome)
    fornecedores = [
        {"id": APROVADO[0], "texto": APROVADO[2], "razao_social": APROVADO[1], "revisado": True},
        {
            "id": NAO_APROVADO[0],
            "texto": NAO_APROVADO[2],
            "razao_social": NAO_APROVADO[1],
            "revisado": False,
        },
    ]
    toml_simples.escrever(
        pasta / "fornecedores.toml", {"fornecedores": fornecedores}, {"descartados": []}
    )
    caminho = destino / "transparencia.db"
    caminho.unlink(missing_ok=True)
    con = banco.abrir(caminho)
    docs = documentos(hoje)
    por_dia: dict[date, list[Documento]] = {}
    for d in docs:
        por_dia.setdefault(d.data, []).append(d)
    # Ano anterior inteiro coletado (todos os dias), para valer como ano completo.
    ano_anterior = min(por_dia).year
    dia = date(ano_anterior, 1, 1)
    while dia.year == ano_anterior:
        banco.gravar(con, UG, 3, dia, por_dia.get(dia, []))
        dia += timedelta(days=1)
    for dia, lista in por_dia.items():
        if dia.year != ano_anterior:
            banco.gravar(con, UG, 3, dia, lista)
    for d in docs:  # tudo do exercício, menos 1 milhão de restos a pagar na vigilância
        rap = 1_000_000.0 if d.cnpj == NAO_APROVADO[0] else 0.0
        banco.gravar_restos(con, d.codigo, d.valor - rap, rap)
    con.close()
    return caminho, pasta
