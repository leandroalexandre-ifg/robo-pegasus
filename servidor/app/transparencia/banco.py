"""Banco local (SQLite) da transparência: documentos de despesa por UG, sem dados pessoais.

Escrito só pelo coletor; a API abre somente para leitura. Os valores são guardados
por documento (empenho, liquidação e pagamento) para a coleta poder repetir os dias
recentes sem somar duas vezes. No pagamento, `exercicio` e `rap` separam o pago do
orçamento do ano e os restos a pagar pagos no ano (de /despesas/empenhos-impactados);
o "pago no ano" é a soma dos dois, que é o `valor` do documento. Pagamento sem
empenho ligado no portal (a consulta volta vazia) fica com `sem_empenho = 1`, sem a
separação, e a coleta não o consulta de novo.
"""

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from app.transparencia.portal import EMPRESA, MEI, PESSOA, Documento

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS documentos (
    codigo TEXT NOT NULL,
    fase INTEGER NOT NULL,
    ug TEXT NOT NULL,
    data TEXT NOT NULL,
    grupo TEXT,
    elemento TEXT,
    acao TEXT,
    especie TEXT,
    tipo_favorecido TEXT NOT NULL,
    cnpj TEXT,
    razao_social TEXT,
    valor REAL NOT NULL,
    exercicio REAL,
    rap REAL,
    sem_empenho INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (codigo, fase)
);
CREATE INDEX IF NOT EXISTS documentos_ug_fase_data ON documentos (ug, fase, data);
CREATE TABLE IF NOT EXISTS dias (
    ug TEXT NOT NULL,
    fase INTEGER NOT NULL,
    data TEXT NOT NULL,
    documentos INTEGER NOT NULL,
    coletado_em TEXT NOT NULL,
    PRIMARY KEY (ug, fase, data)
);
"""
PAGAMENTO = 3


def abrir(caminho: Path) -> sqlite3.Connection:
    """Conexão de escrita (coletor): cria o banco e as tabelas se faltarem."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(_ESQUEMA)
    colunas = {c[1] for c in con.execute("PRAGMA table_info(documentos)")}
    if "sem_empenho" not in colunas:  # banco criado antes de 2026-12-17
        with con:
            con.execute("ALTER TABLE documentos ADD COLUMN sem_empenho INTEGER NOT NULL DEFAULT 0")
    return con


def ler(caminho: Path) -> sqlite3.Connection | None:
    """Conexão só de leitura (API); None se o banco ainda não existe."""
    if not caminho.exists():
        return None
    return sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)


def gravar(con: sqlite3.Connection, ug: str, fase: int, dia: date, docs: list[Documento]) -> None:
    """Os documentos de um dia e fase (substitui a coleta anterior do mesmo dia)."""
    with con:
        antigos = {
            codigo: (exercicio, rap, sem_empenho)
            for codigo, exercicio, rap, sem_empenho in con.execute(
                "SELECT codigo, exercicio, rap, sem_empenho FROM documentos "
                "WHERE ug=? AND fase=? AND data=?",
                (ug, fase, dia.isoformat()),
            )
        }
        con.execute(
            "DELETE FROM documentos WHERE ug=? AND fase=? AND data=?", (ug, fase, dia.isoformat())
        )
        con.executemany(
            "INSERT OR REPLACE INTO documentos VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    d.codigo,
                    d.fase,
                    ug,
                    d.data.isoformat(),
                    d.grupo,
                    d.elemento,
                    d.acao,
                    d.especie,
                    d.tipo_favorecido,
                    d.cnpj,
                    d.razao_social,
                    d.valor,
                    *antigos.get(d.codigo, (None, None, 0)),
                )
                for d in docs
            ],
        )
        con.execute(
            "INSERT OR REPLACE INTO dias VALUES (?,?,?,?,?)",
            (ug, fase, dia.isoformat(), len(docs), datetime.now().isoformat(timespec="seconds")),
        )


def dia_coletado(con: sqlite3.Connection, ug: str, fase: int, dia: date) -> bool:
    linha = con.execute(
        "SELECT 1 FROM dias WHERE ug=? AND fase=? AND data=?", (ug, fase, dia.isoformat())
    ).fetchone()
    return linha is not None


def sem_restos(con: sqlite3.Connection, ug: str) -> list[str]:
    """Pagamentos ainda sem a separação entre exercício e restos a pagar (menos os
    sem empenho ligado, que não têm o que separar)."""
    return [
        c
        for (c,) in con.execute(
            "SELECT codigo FROM documentos WHERE ug=? AND fase=? AND exercicio IS NULL "
            "AND valor > 0 AND sem_empenho = 0 ORDER BY data",
            (ug, PAGAMENTO),
        )
    ]


def gravar_restos(con: sqlite3.Connection, codigo: str, exercicio: float, rap: float) -> None:
    with con:
        con.execute(
            "UPDATE documentos SET exercicio=?, rap=? WHERE codigo=? AND fase=?",
            (exercicio, rap, codigo, PAGAMENTO),
        )


def marcar_sem_empenho(con: sqlite3.Connection, codigo: str) -> None:
    """Pagamento sem empenho ligado no portal: a coleta não consulta mais a separação."""
    with con:
        con.execute(
            "UPDATE documentos SET sem_empenho=1 WHERE codigo=? AND fase=?", (codigo, PAGAMENTO)
        )


def empresas(con: sqlite3.Connection) -> list[tuple[str, str]]:
    """(CNPJ, razão social) de todas as empresas pagas, para a lista de revisão."""
    return list(
        con.execute(
            "SELECT cnpj, MAX(razao_social) FROM documentos WHERE tipo_favorecido=? "
            "AND cnpj IS NOT NULL GROUP BY cnpj",
            (EMPRESA,),
        )
    )


# ---- Consultas da conversa (só pagamento) -------------------------------------------


def referencia(con: sqlite3.Connection, ug: str) -> date | None:
    """A data do pagamento mais recente da UG no portal (não a data da coleta)."""
    (maxima,) = con.execute(
        "SELECT MAX(data) FROM documentos WHERE ug=? AND fase=?", (ug, PAGAMENTO)
    ).fetchone()
    return date.fromisoformat(maxima) if maxima else None


def ano_completo(con: sqlite3.Connection, ug: str, ano: int) -> bool:
    """O ano inteiro foi coletado (1º de janeiro a 31 de dezembro, pagamento)."""
    (n,) = con.execute(
        "SELECT COUNT(*) FROM dias WHERE ug=? AND fase=? AND data BETWEEN ? AND ?",
        (ug, PAGAMENTO, f"{ano}-01-01", f"{ano}-12-31"),
    ).fetchone()
    return n >= (date(ano, 12, 31) - date(ano, 1, 1)).days + 1


def _filtro(campo: str, valores: Iterable[str] | None) -> tuple[str, list[str]]:
    if valores is None:
        return "", []
    valores = list(valores)
    if not valores:
        return " AND 0", []
    return f" AND {campo} IN ({','.join('?' * len(valores))})", valores


# Código de ação orçamentária conhecido (como portal.documento guarda: "20RL", "2994").
_ACAO = "[0-9A-Z][0-9A-Z][0-9A-Z][0-9A-Z]"


@dataclass(frozen=True)
class Pago:
    total: float  # exercício + restos a pagar (o que a fala usa)
    exercicio: float | None  # None se algum pagamento ainda não foi separado
    rap: float | None


def pago(
    con: sqlite3.Connection,
    ug: str,
    ano: int,
    grupos: Iterable[str] | None = None,
    elementos: Iterable[str] | None = None,
    sem_acoes: Iterable[str] = (),
    sem_grupo_com_acao: bool = False,
) -> Pago:
    """O que a UG pagou no ano, com filtro opcional de grupo e elemento; as ações
    `sem_acoes` (folha, aposentadoria) ficam de fora. Com `sem_grupo_com_acao`, o filtro
    de grupo também aceita documentos sem grupo de ação conhecida (código de 4 letras ou
    números, como 20RL); "Múltiplo" e "Sem informação" continuam fora."""
    f_grupo, p_grupo = _filtro("grupo", grupos)
    if sem_grupo_com_acao and f_grupo:
        f_grupo = f" AND ({f_grupo[5:]} OR (grupo IS NULL AND acao GLOB '{_ACAO}'))"
    f_elem, p_elem = _filtro("elemento", elementos)
    f_acao, p_acao = _exclusao("acao", sem_acoes)
    total, exercicio, rap, pendentes = con.execute(
        "SELECT COALESCE(SUM(valor),0), SUM(exercicio), SUM(rap), "
        "SUM(CASE WHEN exercicio IS NULL AND valor > 0 THEN 1 ELSE 0 END) "
        "FROM documentos WHERE ug=? AND fase=? AND data BETWEEN ? AND ?"
        f"{f_grupo}{f_elem}{f_acao}",
        (ug, PAGAMENTO, f"{ano}-01-01", f"{ano}-12-31", *p_grupo, *p_elem, *p_acao),
    ).fetchone()
    if pendentes:
        return Pago(total, None, None)
    return Pago(total, exercicio or 0.0, rap or 0.0)


def _exclusao(campo: str, valores: Iterable[str]) -> tuple[str, list[str]]:
    """Tira os `valores` do campo; um campo vazio (NULL) continua."""
    valores = list(valores)
    if not valores:
        return "", []
    marcas = ",".join("?" * len(valores))
    return f" AND ({campo} IS NULL OR {campo} NOT IN ({marcas}))", valores


def maiores_empresas(
    con: sqlite3.Connection,
    ug: str,
    ano: int,
    n: int,
    sem_elementos: Iterable[str] = (),
    sem_cnpj: Iterable[str] = (),
) -> list[tuple[str, float]]:
    """(CNPJ, total pago) das n empresas que mais receberam no ano, fora os elementos
    `sem_elementos` (auxílios e bolsas) e os CNPJ `sem_cnpj` (bancos intermediários)."""
    f_elem, p_elem = _exclusao("elemento", sem_elementos)
    f_cnpj, p_cnpj = _exclusao("cnpj", sem_cnpj)
    return list(
        con.execute(
            "SELECT cnpj, SUM(valor) AS v FROM documentos WHERE ug=? AND fase=? "
            "AND data BETWEEN ? AND ? AND tipo_favorecido=? AND cnpj IS NOT NULL"
            f"{f_elem}{f_cnpj} GROUP BY cnpj HAVING v > 0 ORDER BY v DESC LIMIT ?",
            (ug, PAGAMENTO, f"{ano}-01-01", f"{ano}-12-31", EMPRESA, *p_elem, *p_cnpj, n),
        )
    )


def pago_a_fornecedores(
    con: sqlite3.Connection,
    ug: str,
    ano: int,
    elementos_pf: Iterable[str],
    sem_elementos: Iterable[str] = (),
    sem_cnpj: Iterable[str] = (),
) -> float:
    """Total pago a fornecedores: empresas, MEI e pessoas físicas dos elementos de
    serviços de terceiros (`elementos_pf`). Ficam de fora os elementos `sem_elementos`
    (auxílios e bolsas, em qualquer favorecido) e os CNPJ `sem_cnpj` (bancos que recebem
    em nome de estudantes ou da conta vinculada, em qualquer elemento)."""
    f_pf, p_pf = _filtro("elemento", elementos_pf)
    f_elem, p_elem = _exclusao("elemento", sem_elementos)
    f_cnpj, p_cnpj = _exclusao("cnpj", sem_cnpj)
    (total,) = con.execute(
        "SELECT COALESCE(SUM(valor),0) FROM documentos WHERE ug=? AND fase=? "
        "AND data BETWEEN ? AND ? AND (tipo_favorecido IN (?,?) "
        f"OR (tipo_favorecido=?{f_pf})){f_elem}{f_cnpj}",
        (
            ug,
            PAGAMENTO,
            f"{ano}-01-01",
            f"{ano}-12-31",
            EMPRESA,
            MEI,
            PESSOA,
            *p_pf,
            *p_elem,
            *p_cnpj,
        ),
    ).fetchone()
    return total
