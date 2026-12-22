"""Correção do ciclo A (parecer sobre b5aae08): prontidão da produção no R7, terminal
`restauracao_nao_validada` e indisponibilidade até a confirmação funcional.

Na 1ª execução real do ciclo A (21/12/2026), o R7 rodou 1 s depois do `systemctl start`,
com o vLLM ainda carregando (~50 s), e a janela terminou `restaurada` com o R7 em falha.
O simulador deixava o LLM pronto no mesmo instante; aqui ele carrega devagar
(`carga_llm`), a API pode ficar sem o LLM (`api_sem_llm`) e as unidades podem ser
reiniciadas pelo systemd (`reiniciar`).
"""

import re

from scripts import conferir_ciclo as cc
from scripts import janela, roteiros
from testes.test_janela import TURNO, _ate_experimento, criar  # noqa: F401 (fixture)


def _saude(s):
    return [c for c in s.comandos if "8101/health" in c]


def _sinal_uma_vez(a):
    """O SIGTERM do operador depois do marco de pronto: uma vez só (no `finally` os
    sinais ficam ignorados, e a recuperação também usa o `dormir`)."""
    enviado = []

    def dormir(_):
        estado = janela.ler_estado(a) or {}
        marcos = estado.get("marcos", [])
        if not enviado and any(m["marco"].endswith("_pronto_para_interromper") for m in marcos):
            enviado.append(True)
            raise janela.Interrompida("sinal")

    return dormir


def _relogio_controlado(a, s, custo_consulta_s=0.0):
    """Relógio monotônico que só anda no `dormir` e, por consulta ao /health da
    produção, `custo_consulta_s` (o tempo de resposta)."""
    t = [0.0]
    a.agora = lambda: t[0]
    a.dormir = lambda d: t.__setitem__(0, t[0] + d)
    executor = a.executor

    def executar(comando, limite):
        if "8101/health" in " ".join(comando):
            t[0] += custo_consulta_s
        return executor(comando, limite)

    a.executor = executar
    return t


# --- prontidão ----------------------------------------------------------------------------


def test_unidade_ativa_com_vllm_carregando_nao_e_produção_pronta(criar):  # noqa: F811
    """O caso real: `active` no systemd logo no start, /health só depois da carga. O R7
    espera; o turno de teste só roda depois do /health e da API com o LLM."""
    a, s = criar()
    _ate_experimento(a, s)
    s.carga_llm = 10
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.RESTAURADA
    assert final["r7"]["resultado"] == "sucesso"
    assert final["r7"]["checagens"]["pronta_no_prazo"] is True
    turno = s.comandos.index("turno-teste")
    antes_do_turno = [c for c in s.comandos[:turno] if "8101/health" in c]
    assert len(antes_do_turno) == 11  # 10 durante a carga e a primeira com 200
    assert final["prontidao"]["pronta"] and final["producao_funcional"]


def test_recuperacao_apos_carga_demorada_aprova_os_12_criterios(criar):  # noqa: F811
    a, s = criar()
    s.carga_llm = 12
    t = [1_800_000_000.0]
    a.relogio = lambda: t[0]
    a.dormir = _sinal_uma_vez(a)
    estado = janela.executar_janela(a, roteiros.ciclo_a(), 20, TURNO, "CA")
    r = cc.veredito("a", estado, cc.consultar(a, estado))
    assert r["aprovado"], {k: v for k, v in r["criterios"].items() if not v["ok"]}
    assert r["numero_de_criterios"] == 12


def test_api_sem_llm_com_vllm_saudavel_nao_valida_e_nao_derruba_a_producao(criar):  # noqa: F811
    a, s = criar()
    _ate_experimento(a, s)
    s.api_sem_llm = True
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.RESTAURACAO_NAO_VALIDADA
    r7 = final["r7"]
    assert r7["checagens"]["pronta_no_prazo"] is False
    assert r7["prontidao"]["ultimo"]["saude_llm"] is True
    assert r7["prontidao"]["ultimo"]["llm_na_api"] is False
    assert r7["checagens"]["turno_de_teste"] is None
    assert "turno-teste" not in s.comandos  # a falha já estava decidida
    # Estado real registrado e ALERTA; a produção fica como está (nada de parar ou subir
    # de novo) e nenhuma recuperação automática a mais.
    assert r7["servicos"]["saude_llm"] is True and r7["servicos"]["llm_na_api"] is False
    assert {u: v["ActiveState"] for u, v in r7["servicos"]["unidades"].items()} == {
        "pegasus-llm": "active",
        "pegasus-api": "active",
        "pegasus-busca": "active",
    }
    alerta = a.alerta.read_text()
    assert "NÃO validada" in alerta and "serviços" in alerta
    assert "producao_funcional" not in final
    subida = s.comandos.index("systemctl --user start pegasus-api")
    assert not any(c.startswith("systemctl --user stop") for c in s.comandos[subida:])
    assert s.iniciadas("pegasus-llm") == 1
    antes = list(s.comandos)
    assert janela.recuperar(a, "J1", "guarda")["terminal"] == janela.RESTAURACAO_NAO_VALIDADA
    assert s.comandos == antes  # automática: não tenta de novo


def test_prazo_global_de_180_s_com_consultas_limitadas_pelo_que_resta(criar):  # noqa: F811
    a, s = criar()
    _ate_experimento(a, s)
    s.carga_llm = 10_000  # nunca carrega
    t = _relogio_controlado(a, s, custo_consulta_s=3)
    inicio = t[0]
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.RESTAURACAO_NAO_VALIDADA
    pront = final["r7"]["prontidao"]
    assert pront["pronta"] is False and "180 s" in pront["motivo"]
    assert pront["espera_s"] <= janela.LIMITE_PRONTIDAO_S
    # A última consulta é a do registro do estado real, depois da espera.
    limites = [int(re.search(r"--max-time (\d+)", c).group(1)) for c in _saude(s)[:-1]]
    # Ciclos de 8 s (3 de consulta + 5 de espera): a do instante 176 tem só 4 s.
    assert max(limites) == janela.CONSULTA_MAX_S and limites[-1] == 4
    assert t[0] - inicio < janela.LIMITE_PRONTIDAO_S + 60  # o resto do R7, sem nova espera


def test_reinicio_inesperado_durante_a_espera_encerra_sem_esperar_o_prazo(criar):  # noqa: F811
    a, s = criar()
    _ate_experimento(a, s)
    s.carga_llm = 50
    s.quando("8101/health", lambda: s.reiniciar("pegasus-llm"))
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.RESTAURACAO_NAO_VALIDADA
    pront = final["r7"]["prontidao"]
    assert not pront["pronta"] and "reiniciada" in pront["motivo"]
    assert len(_saude(s)) <= 2  # não esperou os 180 s
    assert final["r7"]["checagens"]["unidades_estaveis"] is False


def test_reinicio_inesperado_durante_o_turno_reprova(criar):  # noqa: F811
    a, s = criar()
    _ate_experimento(a, s)
    s.quando("turno-teste", lambda: s.reiniciar("pegasus-api"))
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.RESTAURACAO_NAO_VALIDADA
    assert final["r7"]["checagens"]["unidades_estaveis"] is False
    assert final["r7"]["checagens"]["turno_de_teste"] is True


def test_conflito_durante_a_espera_contem_so_o_pegasus(criar):  # noqa: F811
    a, s = criar()
    _ate_experimento(a, s)
    s.carga_llm = 5
    s.conflito_depois_de = "8101/health"
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert final["impedimento"] and "R7" in final["motivo"]
    assert "turno-teste" not in s.comandos
    assert all(s.unidades[u] == "inactive" for u in ("pegasus-llm", "pegasus-api"))
    paradas = [c for c in s.comandos if c.startswith("systemctl --user stop")]
    assert all(" pegasus-" in c for c in paradas)  # nada fora do Pegasus
    antes = list(s.comandos)
    janela.recuperar(a, "J1", "guarda")
    assert s.comandos == antes


def test_conflito_durante_o_turno_contem_so_o_pegasus(criar):  # noqa: F811
    a, s = criar()
    _ate_experimento(a, s)
    s.conflito_depois_de = "turno-teste"
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert "turno-teste" in s.comandos  # conferido logo depois do turno
    assert s.unidades["pegasus-llm"] == "inactive" and s.unidades["pegasus-api"] == "inactive"


def test_exclusividade_antes_e_depois_do_turno(criar):  # noqa: F811
    a, s = criar()
    _ate_experimento(a, s)
    momentos = []
    verificar = a.verificar

    def anotar(modo):
        momentos.append("turno-teste" in s.comandos)
        return verificar(modo)

    a.verificar = anotar
    assert janela.recuperar(a, "J1", "fim")["terminal"] == janela.RESTAURADA
    assert False in momentos and True in momentos


def test_espera_respeita_o_r0(criar):  # noqa: F811
    """Sem o pegasus-llm no R0, nada de /health; a API só precisa responder."""
    a, s = criar(ativas=("pegasus-api", "pegasus-busca"))
    _ate_experimento(a, s)
    final = janela.recuperar(a, "J1", "fim")
    assert _saude(s) == []
    assert final["r7"]["prontidao"]["pronta"] is True
    assert s.unidades["pegasus-llm"] == "inactive"


def test_restauracao_nao_validada_bloqueia_janelas_e_so_o_coordenador_sai(criar):  # noqa: F811
    a, s = criar()
    s.api_sem_llm = True
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.RESTAURACAO_NAO_VALIDADA and final["encerrada"]
    try:
        janela.executar_janela(a, [], 60, TURNO, "J2")
        raise AssertionError("a janela J2 não podia começar")
    except janela.JanelaOcupada as e:
        assert "J1" in str(e)
    s.api_sem_llm = False
    final = janela.recuperar(a, "J1", "resolvido", janela.COORDENADOR, TURNO)
    assert final["terminal"] == janela.RESTAURADA and final["producao_funcional"]


# --- indisponibilidade (C13 e orçamento) --------------------------------------------------


def test_indisponibilidade_vai_ate_a_confirmacao_funcional(criar):  # noqa: F811
    a, s = criar()
    t = [1_800_000_000.0]
    a.relogio = lambda: t[0]
    a.dormir = _sinal_uma_vez(a)
    s.carga_llm = 1
    s.quando("start pegasus-busca", lambda: t.__setitem__(0, t[0] + 12 * 60))
    s.quando("8101/health", lambda: t.__setitem__(0, t[0] + 60))  # a carga do vLLM
    estado = janela.executar_janela(a, roteiros.ciclo_a(), 20, TURNO, "CA")
    assert cc.indisponibilidade_s(estado) == 13 * 60
    r = cc.veredito("a", estado, cc.consultar(a, estado))
    assert r["criterios"]["indisponibilidade_no_limite"]["observado"] == 13.0


def test_recuperacao_nao_confirmada_nao_conta_como_concluida(criar):  # noqa: F811
    a, s = criar()
    s.api_sem_llm = True
    estado = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert cc.indisponibilidade_s(estado) is None
    r = cc.veredito("a", estado, cc.consultar(a, estado))
    assert not r["criterios"]["indisponibilidade_no_limite"]["ok"]
    assert not r["criterios"]["terminal_restaurada"]["ok"]
    assert not cc.orcamento([estado])["ok"]


def test_janela_historica_sem_marco_funcional_entra_pelos_tempos_medidos():
    """A 1ª execução do ciclo A terminou `restaurada` antes da carga, sem o marco: o
    orçamento não a mede pelo terminal; entram os tempos medidos (2,6 min)."""
    historica = {
        "historico": [
            {"t": "2026-12-22T00:12:01Z", "fase": "desligando"},
            {"t": "2026-12-22T00:13:43Z", "terminal": "restaurada"},
        ]
    }
    assert cc.indisponibilidade_s(historica) is None
    tempos_ciclo_a = (
        "2026-12-22T00:12:01Z producao_parada\n2026-12-22T00:14:37Z producao_restaurada\n"
    )
    assert cc.indisponibilidade_manutencao(tempos_ciclo_a) == 2.6
    r = cc.orcamento([], adicional_min=3.0 + 2.6)
    assert r["usado_min"] == 5.6 and r["saldo_min"] == 264.4
    assert r["cabe_com_reserva"] == {"ciclo_a": True, "ciclo_b": True}
