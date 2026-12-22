"""Conferência objetiva dos ciclos A e B e orçamento de indisponibilidade (1ª janela).

`ciclo a|b --janela ID`: aprovado só se **todos** os critérios valem (plano_janela_1.md,
§4); cada critério sai com o valor observado. Lê o estado persistido da janela (o
relatório e o R0) e faz só consultas de leitura: `list-units` das transitórias,
`is-active` da produção, a integridade do R0 (`readlink`, `sha256sum`, `git`) e o
`ALERTA`.

`orcamento --janelas ID...`: indisponibilidade de cada janela (do início do R2,
`fase = desligando`, até a confirmação funcional da produção, `producao_funcional`,
gravada só com o R7 em sucesso; correção do ciclo A) e o saldo do limite autorizado
(4 h 30 min). Janela sem a confirmação não tem medida: o orçamento recusa e a
indisponibilidade dela entra pelos tempos efetivamente medidos (`--tempos`).
Propõe a `--duracao-min` da janela principal para que, mesmo
pelo caminho da guarda (duração + 15 min de folga + até 15 min de recuperação + 2 min
do R2), sobrem os 45 min de reserva de rollback.

Uso:
    python -m scripts.conferir_ciclo ciclo a --janela ID
    python -m scripts.conferir_ciclo orcamento --tempos tempos_p4.txt --tempos t2.txt \
        --janelas ID_A ID_B
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from scripts import janela

LIMITE_MIN = 270  # AU5: 4 h 30 min de indisponibilidade acumulada
RESERVA_ROLLBACK_MIN = 45
RECUPERACAO_MAX_MIN = 15
R2_MIN = 2
MAX_POR_CICLO_MIN = {"a": 25, "b": 35}
TOLERANCIA_GUARDA_S = 2.0


# Critérios objetivos, um a um, na ordem do plano (plano_janela_1.md, §4). O ciclo A tem
# 12 e o B, 13: a tabela do plano tinha 11 linhas porque uma agrupava C3 a C5.
COMUNS_INICIO = (
    "terminal_restaurada",  # C1
    "r7_sucesso",  # C2
    "sem_impedimento",  # C3
    "encerrada",  # C4
    "supervisao_encerrada",  # C5
    "b1_saudavel_antes_da_interrupcao",  # C6
)
COMUNS_FIM = (
    "sem_transitorias_carregadas",
    "producao_ativa",
    "r0_integro",
    "sem_alerta_novo",
    "indisponibilidade_no_limite",
)
CRITERIOS = {
    "a": (*COMUNS_INICIO, "caminho_do_sinal", *COMUNS_FIM),
    "b": (*COMUNS_INICIO, "caminho_da_guarda", "disparo_na_tolerancia", *COMUNS_FIM),
}


def arquivo_veredito(exp: Path, janela_id: str, ciclo: str) -> Path:
    return exp / "execucoes" / janela_id / f"veredito_ciclo_{ciclo}.json"


def veredito_aprovado(exp: Path, ciclo: str) -> dict | None:
    """O veredito gravado mais recente do ciclo, se aprovado integralmente (todos os
    critérios esperados presentes e verdadeiros); senão None."""
    candidatos = sorted(
        (exp / "execucoes").glob(f"*/veredito_ciclo_{ciclo}.json"),
        key=lambda c: c.stat().st_mtime,
    )
    if not candidatos:
        return None
    v = json.loads(candidatos[-1].read_text(encoding="utf-8"))
    criterios = v.get("criterios", {})
    integral = tuple(criterios) == CRITERIOS[ciclo] and all(
        c.get("ok") is True for c in criterios.values()
    )
    return v if v.get("aprovado") is True and integral else None


def _t(iso: str) -> float:
    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").timestamp()


def indisponibilidade_s(estado: dict) -> float | None:
    """Do início do R2 até a confirmação funcional da produção (`producao_funcional`,
    gravada com o R7 em sucesso). None se a janela não desligou a produção ou se a
    recuperação não foi confirmada: uma recuperação não confirmada nunca conta como
    concluída (antes da correção do ciclo A, o fim era o terminal, gravado mesmo com o
    R7 em falha e antes de o vLLM carregar)."""
    hist = estado.get("historico", [])
    inicio = next((h["t"] for h in hist if h.get("fase") == "desligando"), None)
    fim = next(
        (h["producao_funcional"] for h in reversed(hist) if h.get("producao_funcional")), None
    )
    if inicio is None or fim is None:
        return None
    return _t(fim) - _t(inicio)


def veredito(ciclo: str, estado: dict, vivo: dict) -> dict:
    """Critérios objetivos. `vivo`: transitorias (dict de unidades carregadas ou None),
    producao (dict unidade → estado ou None), mudou_r0 (lista ou None) e
    alerta_novo (bool)."""
    c: dict[str, tuple[bool, object]] = {}
    marcos = [m["marco"] for m in estado.get("marcos", [])]
    r7 = estado.get("r7") or {}
    c["terminal_restaurada"] = (estado.get("terminal") == janela.RESTAURADA, estado.get("terminal"))
    c["r7_sucesso"] = (r7.get("resultado") == "sucesso", r7.get("checagens"))
    c["sem_impedimento"] = (not estado.get("impedimento"), estado.get("impedimento"))
    c["encerrada"] = (bool(estado.get("encerrada")), estado.get("encerrada"))
    c["supervisao_encerrada"] = (
        estado.get("supervisao_encerrada") is True,
        estado.get("supervisao_encerrada"),
    )
    c["b1_saudavel_antes_da_interrupcao"] = (
        "vllm_B1_saudavel" in marcos and f"ciclo_{ciclo}_pronto_para_interromper" in marcos,
        marcos,
    )
    if ciclo == "a":
        eventos = estado.get("eventos", [])
        c["caminho_do_sinal"] = (
            any(e == "interrompida: sinal" for e in eventos) and not estado.get("encerrada_por"),
            [e for e in eventos if e.startswith("interrompida")],
        )
    else:
        sup = estado.get("supervisao") or {}
        disparo = estado.get("guarda_disparo")
        atraso = None
        if disparo is not None and sup:
            atraso = disparo - (sup["inicio"] + sup["guarda_s"])
        c["caminho_da_guarda"] = (
            estado.get("encerrada_por") == "guarda" and estado.get("origem") == janela.AUTOMATICO,
            {"encerrada_por": estado.get("encerrada_por"), "motivo": estado.get("motivo")},
        )
        c["disparo_na_tolerancia"] = (
            atraso is not None and 0 <= atraso <= TOLERANCIA_GUARDA_S,
            None if atraso is None else round(atraso, 3),
        )
    t = vivo.get("transitorias")
    c["sem_transitorias_carregadas"] = (t == {}, t)
    p = vivo.get("producao")
    c["producao_ativa"] = (p is not None and all(v == "active" for v in p.values()), p)
    c["r0_integro"] = (vivo.get("mudou_r0") == [], vivo.get("mudou_r0"))
    c["sem_alerta_novo"] = (vivo.get("alerta_novo") is False, vivo.get("alerta_novo"))
    s = indisponibilidade_s(estado)
    c["indisponibilidade_no_limite"] = (
        s is not None and s <= MAX_POR_CICLO_MIN[ciclo] * 60,
        None if s is None else round(s / 60, 1),
    )
    if tuple(c) != CRITERIOS[ciclo]:  # nunca um critério a menos ou fora de ordem
        raise AssertionError(f"critérios do ciclo {ciclo} fora da lista: {list(c)}")
    return {
        "ciclo": ciclo,
        "numero_de_criterios": len(c),
        "aprovado": all(ok for ok, _ in c.values()),
        "criterios": {k: {"ok": ok, "observado": v} for k, (ok, v) in c.items()},
    }


def indisponibilidade_manutencao(texto: str) -> float:
    """Minutos sem o LLM no registro de tempos da manutenção (linhas `<ISO UTC> <marco>`,
    gravadas pelo `manutencao_p4`): soma os intervalos de cada `*_parada` até o
    `*_restaurada` seguinte, em ordem (com rollback, `producao_parada` pode emendar em
    `rollback_parada`). Registro que termina com o LLM fora, ou sem nenhum intervalo,
    é erro: o orçamento nunca usa estimativa no lugar de medida."""
    fora_desde = None
    total = 0.0
    intervalos = 0
    for linha in texto.splitlines():
        partes = linha.split()
        if len(partes) != 2:
            continue
        instante, marco = _t(partes[0]), partes[1]
        if marco.endswith("_parada") and fora_desde is None:
            fora_desde = instante
        elif marco.endswith("_restaurada") and fora_desde is not None:
            total += instante - fora_desde
            fora_desde = None
            intervalos += 1
    if fora_desde is not None or intervalos == 0:
        raise ValueError("registro de tempos sem restauração do LLM: indisponibilidade aberta")
    return total / 60


def orcamento(
    estados: list[dict], adicional_min: float = 0, limite_min: float = LIMITE_MIN
) -> dict:
    """`adicional_min`: indisponibilidade fora das janelas do script (a manutenção da P4,
    contada por precaução)."""
    usadas = [indisponibilidade_s(e) for e in estados]
    if any(u is None for u in usadas):
        return {"ok": False, "motivo": "janela sem indisponibilidade mensurável", "usadas": usadas}
    usado_min = sum(usadas) / 60 + adicional_min
    saldo = limite_min - usado_min
    duracao = int(
        saldo - RESERVA_ROLLBACK_MIN - janela.FOLGA_GUARDA_S / 60 - RECUPERACAO_MAX_MIN - R2_MIN
    )
    return {
        "ok": duracao > 0,
        "usado_min": round(usado_min, 1),
        "saldo_min": round(saldo, 1),
        "duracao_min_principal": max(duracao, 0),
        "pior_caso_principal_min": max(duracao, 0)
        + janela.FOLGA_GUARDA_S / 60
        + RECUPERACAO_MAX_MIN
        + R2_MIN,
        # Condição 7: a próxima intervenção só cabe se, no seu pior caso aceito, ainda
        # sobram os 45 min de reserva.
        "cabe_com_reserva": {
            "ciclo_a": saldo - RESERVA_ROLLBACK_MIN >= MAX_POR_CICLO_MIN["a"],
            "ciclo_b": saldo - RESERVA_ROLLBACK_MIN >= MAX_POR_CICLO_MIN["b"],
        },
    }


def estado_da_janela(amb: janela.Ambiente, janela_id: str) -> dict:
    """O relatório da janela (ou o estado, se ela não chegou a gravar o relatório)."""
    relatorio = amb.exp / "execucoes" / janela_id / "relatorio_janela.json"
    if relatorio.exists():
        return json.loads(relatorio.read_text(encoding="utf-8"))
    estado = janela.ler_estado(amb) or {}
    if estado.get("janela") != janela_id:
        raise SystemExit(f"janela {janela_id}: sem relatório e sem estado")
    return estado


def consultar(amb: janela.Ambiente, estado: dict) -> dict:
    """Só leituras."""
    exp = janela._estados(amb, janela.PREFIXO_INFERENCIA)
    sup = janela._estados(amb, janela.PREFIXO_SUPERVISAO)
    transitorias = None if exp is None or sup is None else {**exp, **sup}
    r0 = json.loads(Path(estado["r0"]).read_text(encoding="utf-8"))
    inicio = (estado.get("supervisao") or {}).get("inicio", 0)
    return {
        "transitorias": transitorias,
        "producao": janela.estados_individuais(amb, janela.UNIDADES_PRODUCAO),
        "mudou_r0": janela.integridade_do_r0(amb, r0),
        "alerta_novo": amb.alerta.exists() and amb.alerta.stat().st_mtime >= inicio,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="acao", required=True)
    c = sub.add_parser("ciclo")
    c.add_argument("ciclo", choices=("a", "b"))
    c.add_argument("--janela", required=True)
    o = sub.add_parser("orcamento")
    o.add_argument("--janelas", nargs="*", default=[])
    o.add_argument(
        "--tempos",
        "--manutencao",
        dest="manutencao",
        type=Path,
        action="append",
        default=[],
        help="registro de tempos medidos (P4, ou janela sem confirmação funcional)",
    )
    args = parser.parse_args()
    amb = janela.Ambiente()
    if args.acao == "ciclo":
        estado = estado_da_janela(amb, args.janela)
        resultado = veredito(args.ciclo, estado, consultar(amb, estado))
        resultado["janela"] = args.janela
        destino = arquivo_veredito(amb.exp, args.janela, args.ciclo)
        destino.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
        ok = resultado["aprovado"]
    else:
        estados = [estado_da_janela(amb, j) for j in args.janelas]
        adicional = sum(indisponibilidade_manutencao(m.read_text()) for m in args.manutencao)
        resultado = orcamento(estados, adicional)
        resultado["manutencoes_min"] = round(adicional, 1)
        ok = resultado["ok"]
    print(json.dumps(resultado, ensure_ascii=False, indent=1))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
