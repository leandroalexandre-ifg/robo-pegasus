"""Conferência objetiva dos ciclos A e B e orçamento de indisponibilidade."""

import pytest

from scripts import conferir_ciclo as cc
from scripts import janela, roteiros
from testes.test_janela import TURNO, _ate_experimento, criar  # noqa: F401 (fixture)


def _sinal_quando_pronto(a):
    def dormir(_):
        estado = janela.ler_estado(a) or {}
        if any(m["marco"].endswith("_pronto_para_interromper") for m in estado.get("marcos", [])):
            raise janela.Interrompida("sinal")  # o que o tratador de SIGTERM levanta

    return dormir


def _relogio(a, inicio=1_800_000_000.0):
    t = [inicio]
    a.relogio = lambda: t[0]
    return t


def test_ciclo_a_aprovado_com_todos_os_criterios(criar):  # noqa: F811
    a, s = criar()
    t = _relogio(a)
    a.dormir = _sinal_quando_pronto(a)
    s.quando("start pegasus-busca", lambda: t.__setitem__(0, t[0] + 12 * 60))  # 12 min fora
    estado = janela.executar_janela(a, roteiros.ciclo_a(), 20, TURNO, "CA")
    r = cc.veredito("a", estado, cc.consultar(a, estado))
    assert r["aprovado"], {k: v for k, v in r["criterios"].items() if not v["ok"]}
    assert r["criterios"]["indisponibilidade_no_limite"]["observado"] == 12.0


def test_ciclo_a_sem_sinal_e_reprovado(criar):  # noqa: F811
    a, s = criar()
    estado = janela.executar_janela(a, roteiros.ciclo_a(), 20, TURNO, "CA")
    r = cc.veredito("a", estado, cc.consultar(a, estado))
    assert not r["aprovado"] and not r["criterios"]["caminho_do_sinal"]["ok"]


def _ciclo_b_pela_guarda(a, s, atraso_s):
    """O script morreu no experimento (SIGKILL): a guarda recupera e encerra."""
    t = _relogio(a)
    _ate_experimento(a, s, "CB")
    janela.atualizar(a, "CB", fase="desligando")  # o R2 (o auxiliar pula o registro)
    janela.atualizar(a, "CB", fase="experimento")
    janela.atualizar(a, "CB", supervisao={"inicio": t[0], "guarda_s": 1200})
    janela.atualizar(
        a,
        "CB",
        marcos=[{"marco": "vllm_B1_saudavel"}, {"marco": "ciclo_b_pronto_para_interromper"}],
    )
    t[0] += 1200 + atraso_s
    return janela.caminho_da_guarda(a, "CB")


def test_ciclo_b_aprovado_pela_guarda_na_tolerancia(criar):  # noqa: F811
    a, s = criar()
    estado = _ciclo_b_pela_guarda(a, s, 0.4)
    r = cc.veredito("b", estado, cc.consultar(a, estado))
    assert r["aprovado"], {k: v for k, v in r["criterios"].items() if not v["ok"]}
    assert r["criterios"]["disparo_na_tolerancia"]["observado"] == 0.4


def test_ciclo_b_com_disparo_atrasado_e_reprovado(criar):  # noqa: F811
    a, s = criar()
    estado = _ciclo_b_pela_guarda(a, s, 2.5)
    r = cc.veredito("b", estado, cc.consultar(a, estado))
    assert not r["aprovado"] and not r["criterios"]["disparo_na_tolerancia"]["ok"]


@pytest.mark.parametrize(
    ("vivo", "criterio"),
    [
        ({"transitorias": {"pegasus-exp-vllm.service": "inactive"}}, "sem_transitorias_carregadas"),
        ({"transitorias": None}, "sem_transitorias_carregadas"),
        ({"producao": {"pegasus-llm": "failed"}}, "producao_ativa"),
        ({"mudou_r0": ["llm.env"]}, "r0_integro"),
        ({"mudou_r0": None}, "r0_integro"),
        ({"alerta_novo": True}, "sem_alerta_novo"),
    ],
)
def test_cada_criterio_vivo_reprova_sozinho(criar, vivo, criterio):  # noqa: F811
    a, s = criar()
    estado = _ciclo_b_pela_guarda(a, s, 0.4)
    base = cc.consultar(a, estado)
    r = cc.veredito("b", estado, {**base, **vivo})
    assert not r["aprovado"]
    assert [k for k, v in r["criterios"].items() if not v["ok"]] == [criterio]


def test_orcamento_propoe_a_duracao_da_principal():
    def estado(minutos):
        return {
            "historico": [
                {"t": "2027-01-15T01:00:00Z", "fase": "desligando"},
                {
                    "t": f"2027-01-15T01:{minutos:02d}:00Z",
                    "terminal": "restaurada",
                    "producao_funcional": f"2027-01-15T01:{minutos:02d}:00Z",
                },
            ]
        }

    r = cc.orcamento([estado(15), estado(27)])
    assert r["usado_min"] == 42 and r["saldo_min"] == 228
    assert r["duracao_min_principal"] == 228 - 45 - 15 - 15 - 2 == 151
    assert r["pior_caso_principal_min"] + r["usado_min"] + 45 <= cc.LIMITE_MIN
    assert not cc.orcamento([{"historico": []}])["ok"]
    com_p4 = cc.orcamento([estado(15), estado(27)], adicional_min=6)
    assert com_p4["usado_min"] == 48 and com_p4["duracao_min_principal"] == 145


def test_criterios_numerados_12_no_a_e_13_no_b():
    assert len(cc.CRITERIOS["a"]) == 12 and len(cc.CRITERIOS["b"]) == 13
    assert len(set(cc.CRITERIOS["a"])) == 12


def test_veredito_tem_exatamente_os_criterios_da_lista(criar):  # noqa: F811
    a, s = criar()
    estado = _ciclo_b_pela_guarda(a, s, 0.4)
    r = cc.veredito("b", estado, cc.consultar(a, estado))
    assert tuple(r["criterios"]) == cc.CRITERIOS["b"] and r["numero_de_criterios"] == 13


def test_indisponibilidade_da_manutencao_pelos_marcos_registrados():
    texto = (
        "2026-12-22T22:00:00Z inicio\n"
        "2026-12-22T22:03:10Z producao_parada\n"
        "2026-12-22T22:08:40Z producao_restaurada\n"
    )
    assert cc.indisponibilidade_manutencao(texto) == 5.5
    with pytest.raises(ValueError):
        cc.indisponibilidade_manutencao("2026-12-22T22:03:10Z producao_parada\n")
    # rollback depois da validação: dois intervalos
    dois = (
        texto + "2026-12-22T22:10:00Z rollback_parada\n2026-12-22T22:13:30Z rollback_restaurada\n"
    )
    assert cc.indisponibilidade_manutencao(dois) == 9.0
    # subida que falhou: o intervalo emenda no rollback
    emenda = (
        "2026-12-22T22:03:10Z producao_parada\n"
        "2026-12-22T22:05:40Z rollback_parada\n"
        "2026-12-22T22:07:10Z rollback_restaurada\n"
    )
    assert cc.indisponibilidade_manutencao(emenda) == 4.0
    aberto = emenda.replace("rollback_restaurada", "llm_parado_por_seguranca")
    with pytest.raises(ValueError):
        cc.indisponibilidade_manutencao(aberto)


def test_orcamento_so_libera_a_proxima_intervencao_com_os_45_min_de_reserva():
    def estado(minutos):
        return {
            "historico": [
                {"t": "2027-01-15T01:00:00Z", "fase": "desligando"},
                {"producao_funcional": f"2027-01-15T0{1 + minutos // 60}:{minutos % 60:02d}:00Z"},
            ]
        }

    r = cc.orcamento([], adicional_min=6)
    assert r["cabe_com_reserva"] == {"ciclo_a": True, "ciclo_b": True}
    r = cc.orcamento([estado(150)], adicional_min=45)  # 195 usados, saldo 75
    assert r["cabe_com_reserva"] == {"ciclo_a": True, "ciclo_b": False}
    r = cc.orcamento([estado(170)], adicional_min=45)  # saldo 55
    assert r["cabe_com_reserva"] == {"ciclo_a": False, "ciclo_b": False}
