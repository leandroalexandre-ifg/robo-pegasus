"""Coleta da despesa executada das UGs (Portal da Transparência) para o banco local.

    python -m scripts.coletar_transparencia --teste            # 1º teste: chave e UG
    python -m scripts.coletar_transparencia                    # ano atual e anterior
    python -m scripts.coletar_transparencia --anos 2026 --dias 30

Roda no servidor, a partir de servidor/, com a chave no ambiente:

    set -a; . ~/.config/robo-pegasus/pegasus.env; set +a
    ../.venv/bin/python -m scripts.coletar_transparencia --teste

Com PEGASUS_TRANSPARENCIA desligada (o padrão), só o --teste roda. Para uma coleta de
conferência sem ligar a API: `PEGASUS_TRANSPARENCIA=1 ../.venv/bin/python -m
scripts.coletar_transparencia`.

A chave (PEGASUS_TRANSPARENCIA_CHAVE) vai só no cabeçalho `chave-api-dados` e nunca é
impressa. Para cada UG de dados/transparencia/unidades.toml, fase (empenho,
liquidação, pagamento) e dia: busca /despesas/documentos (um dia por consulta, todas
as páginas). Dias já coletados são pulados, menos os últimos `--dias` (o portal ainda
pode acrescentar documentos). Depois, cada pagamento ainda sem separação consulta
/despesas/empenhos-impactados para separar o pago do exercício dos restos a pagar.

Nada pessoal é gravado (ver app/transparencia/portal.py). Empresas novas entram na
revisão dos fornecedores, fora do Git (~/.local/state/robo-pegasus/fornecedores.toml),
com revisado = false (python -m scripts.revisar fornecedores); MEI, empresário
individual e pessoa física nunca entram.

Com --teste, consulta só alguns dias recentes de pagamento e mostra o código HTTP,
quantos documentos e as somas por grupo e elemento, sem nomes e sem gravar nada.
"""

import argparse
import os
import sys
import time
import tomllib
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import httpx

from app import toml_simples, transparencia
from app.config import caminho_fornecedores, carregar_config
from app.ferramentas.rede import USER_AGENT
from app.persona import bloqueio
from app.transparencia import banco, portal

CHAVE = "PEGASUS_TRANSPARENCIA_CHAVE"


class Portal:
    """Cliente da API com limite de requisições por minuto e novas tentativas."""

    def __init__(self, chave: str, por_minuto: int, cliente: httpx.Client | None = None):
        self.intervalo = 60.0 / max(1, por_minuto)
        self._ultima = 0.0
        self.requisicoes = 0
        self.cliente = cliente or httpx.Client(
            base_url=portal.URL,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "chave-api-dados": chave,
            },
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=False,
        )

    def obter(self, caminho: str, params: dict) -> tuple[int, object]:
        for tentativa in range(4):
            espera = self._ultima + self.intervalo - time.monotonic()
            if espera > 0:
                time.sleep(espera)
            self._ultima = time.monotonic()
            self.requisicoes += 1
            try:
                r = self.cliente.get(caminho, params=params)
            except httpx.TransportError:
                time.sleep(5 * (tentativa + 1))
                continue
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(15 * (tentativa + 1))
                continue
            if r.status_code != 200:
                return r.status_code, None
            return 200, r.json()
        return 0, None


def documentos_do_dia(api: Portal, ug: str, gestao: str, fase: int, dia: date):
    """Todos os documentos de um dia (todas as páginas); None se a consulta falhou."""
    itens: list[dict] = []
    pagina = 1
    while True:
        codigo, dados = api.obter(
            "/despesas/documentos",
            {
                "unidadeGestora": ug,
                "gestao": gestao,
                "dataEmissao": dia.strftime("%d/%m/%Y"),
                "fase": fase,
                "pagina": pagina,
            },
        )
        if codigo != 200 or not isinstance(dados, list):
            return None, codigo
        if not dados:
            return itens, codigo
        itens.extend(dados)
        pagina += 1


def separar(api: Portal, con, ug: str) -> tuple[int, int, int]:
    """Separa exercício e RAP dos pagamentos pendentes da UG. Sem empenho ligado (a
    consulta volta vazia): marca `sem_empenho` e não consulta mais. Falha: tenta de novo
    na próxima coleta. Devolve (separados, sem empenho, falhas)."""
    separados = sem_empenho = falhas = 0
    for codigo_doc in banco.sem_restos(con, ug):
        codigo, itens = api.obter(
            "/despesas/empenhos-impactados",
            {"codigoDocumento": codigo_doc, "fase": banco.PAGAMENTO, "pagina": 1},
        )
        if codigo == 200 and isinstance(itens, list) and itens:
            banco.gravar_restos(con, codigo_doc, *portal.restos(itens))
            separados += 1
        elif codigo == 200 and isinstance(itens, list):
            banco.marcar_sem_empenho(con, codigo_doc)
            sem_empenho += 1
        else:
            falhas += 1
    print(
        f"UG {ug}: {separados} pagamentos separados em exercício e RAP, {sem_empenho} sem "
        f"empenho ligado, {falhas} com falha (de novo na próxima coleta)",
        flush=True,
    )
    return separados, sem_empenho, falhas


def _dias(inicio: date, fim: date):
    dia = inicio
    while dia <= fim:
        yield dia
        dia += timedelta(days=1)


def novas_empresas(con, caminho: Path) -> int:
    """Acrescenta à revisão dos fornecedores (`caminho`, fora do Git) as empresas que
    ainda não estão lá. Sem o arquivo, ele é criado com o cabeçalho do modelo."""
    dados = tomllib.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}
    fornecedores = list(dados.get("fornecedores", []))
    conhecidos = {str(f["id"]) for f in fornecedores} | set(dados.get("descartados", []))
    novas = 0
    for cnpj, razao in banco.empresas(con):
        if cnpj in conhecidos:
            continue
        item = {"id": cnpj, "texto": razao.title(), "razao_social": razao, "revisado": False}
        if bloqueio.saida(razao) or bloqueio.dados(razao):
            item["alerta"] = "o nome cai no filtro de saída: não aprove sem trocar o texto"
        fornecedores.append(item)
        novas += 1
    if novas:
        cab = toml_simples.cabecalho(caminho) or toml_simples.cabecalho(
            transparencia.EXEMPLO_FORNECEDORES
        )
        caminho.parent.mkdir(parents=True, exist_ok=True)
        toml_simples.escrever(
            caminho,
            {"fornecedores": fornecedores},
            {"descartados": dados.get("descartados", [])},
            cab,
        )
    return novas


def teste(api: Portal, ug: str, gestao: str, dias: int) -> None:
    """Consulta os últimos dias de pagamento e mostra só códigos, contagens e somas."""
    hoje = date.today()
    soma_grupo: dict[str, float] = defaultdict(float)
    soma_elemento: dict[str, float] = defaultdict(float)
    tipos: Counter = Counter()
    sem_grupo = sem_elemento = 0
    total = 0.0
    n = 0
    codigos: Counter = Counter()
    exemplo_rap = None
    for dia in _dias(hoje - timedelta(days=dias), hoje):
        itens, codigo = documentos_do_dia(api, ug, gestao, banco.PAGAMENTO, dia)
        codigos[codigo] += 1
        if itens is None:
            if codigo in (401, 403):
                break
            continue
        for item in itens:
            d = portal.documento(item, ug, banco.PAGAMENTO)
            n += 1
            total += d.valor
            soma_grupo[d.grupo or "?"] += d.valor
            soma_elemento[d.elemento or "?"] += d.valor
            tipos[d.tipo_favorecido] += 1
            sem_grupo += d.grupo is None
            sem_elemento += d.elemento is None
            if exemplo_rap is None and d.valor > 0:
                exemplo_rap = d.codigo
    print(f"HTTP por dia consultado: {dict(codigos)}")
    print(f"UG {ug}: {n} pagamentos de {hoje - timedelta(days=dias)} a {hoje}")
    print(f"soma paga: R$ {total:,.2f}")
    print("por grupo:", {k: round(v, 2) for k, v in sorted(soma_grupo.items())})
    print("por elemento:", {k: round(v, 2) for k, v in sorted(soma_elemento.items())})
    print(f"favorecidos por tipo: {dict(tipos)}")
    print(f"sem grupo reconhecido: {sem_grupo}; sem elemento reconhecido: {sem_elemento}")
    if exemplo_rap:
        codigo, itens = api.obter(
            "/despesas/empenhos-impactados",
            {"codigoDocumento": exemplo_rap, "fase": 3, "pagina": 1},
        )
        if codigo == 200 and isinstance(itens, list):
            exercicio, rap = portal.restos(itens)
            print(
                f"empenhos-impactados (1 pagamento): HTTP 200, "
                f"exercício R$ {exercicio:,.2f}, RAP R$ {rap:,.2f}"
            )
        else:
            print(f"empenhos-impactados: HTTP {codigo}")
    print(f"requisições: {api.requisicoes}")


def coletar(
    api: Portal,
    caminho: Path,
    pasta: Path,
    anos: list[int],
    recentes: int,
    fornecedores: Path | None = None,
) -> None:
    """Coleta os anos no banco `caminho`, com as definições de `pasta`; as empresas novas
    vão para a revisão `fornecedores` (padrão: o local da configuração, fora do Git)."""
    if fornecedores is None:
        fornecedores = caminho_fornecedores()
    d = transparencia.definicoes(pasta)
    hoje = date.today()
    con = banco.abrir(caminho)
    try:
        for unidade in d.unidades:
            for fase in portal.FASES:
                for ano in anos:
                    fim = min(date(ano, 12, 31), hoje)
                    novos = falhas = 0
                    for dia in _dias(date(ano, 1, 1), fim):
                        recente = (hoje - dia).days <= recentes
                        if not recente and banco.dia_coletado(con, unidade.codigo, fase, dia):
                            continue
                        itens, codigo = documentos_do_dia(api, unidade.codigo, d.gestao, fase, dia)
                        if itens is None:
                            falhas += 1
                            if codigo in (401, 403):
                                raise SystemExit(f"chave recusada pelo portal (HTTP {codigo})")
                            continue
                        try:
                            docs = [portal.documento(i, unidade.codigo, fase) for i in itens]
                        except (KeyError, ValueError) as e:
                            # O dia fica sem registro e é tentado de novo na próxima coleta.
                            print(f"{dia} {portal.FASES[fase]}: documento ilegível ({e!r})")
                            falhas += 1
                            continue
                        banco.gravar(con, unidade.codigo, fase, dia, docs)
                        novos += len(docs)
                    print(
                        f"UG {unidade.codigo} {portal.FASES[fase]} {ano}: {novos} documentos"
                        f" ({falhas} dias com falha)",
                        flush=True,
                    )
            separar(api, con, unidade.codigo)
        print(f"empresas novas para revisar: {novas_empresas(con, fornecedores)}")
        print(f"requisições: {api.requisicoes}")
    finally:
        con.close()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--teste", action="store_true", help="só testa a chave e a UG, sem gravar")
    p.add_argument("--anos", nargs="*", type=int, help="anos a coletar (padrão: atual e anterior)")
    p.add_argument("--dias", type=int, default=30, help="dias recentes sempre recoletados")
    p.add_argument("--por-minuto", type=int, default=60, help="requisições por minuto")
    args = p.parse_args()
    chave = os.environ.get(CHAVE, "").strip()
    if not chave:
        sys.exit(f"{CHAVE} não está no ambiente (pegasus.env)")
    config = carregar_config()
    if not args.teste and not config.transparencia:
        # O --teste não grava nada e serve justamente para decidir se liga.
        sys.exit(
            "transparência desligada (PEGASUS_TRANSPARENCIA): a coleta não roda. Para uma "
            "coleta de conferência sem ligar a API: PEGASUS_TRANSPARENCIA=1 antes do comando"
        )
    api = Portal(chave, args.por_minuto)
    d = transparencia.definicoes(config.transparencia_pasta)
    if args.teste:
        teste(api, d.padrao.codigo, d.gestao, dias=10)
        return
    hoje = date.today()
    anos = args.anos or [hoje.year - 1, hoje.year]
    coletar(
        api,
        config.transparencia_banco,
        config.transparencia_pasta,
        anos,
        args.dias,
        config.transparencia_fornecedores,
    )


if __name__ == "__main__":
    main()
