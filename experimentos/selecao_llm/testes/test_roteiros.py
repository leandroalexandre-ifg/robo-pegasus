"""Roteiros da 1ª janela sobre o simulador do systemd (test_janela.Sistema)."""

import pytest

from scripts import janela, roteiros
from testes.test_janela import PROC_EXP, TURNO, criar  # noqa: F401 (fixture)


class SinalDoOperador:
    """O `dormir` que, quando o roteiro marca que está pronto, faz o que o SIGTERM faz
    no processo da janela: levanta Interrompida no passo em curso."""

    def __init__(self, a):
        self.a = a

    def __call__(self, _):
        estado = janela.ler_estado(self.a) or {}
        if any(m["marco"].endswith("_pronto_para_interromper") for m in estado.get("marcos", [])):
            raise janela.Interrompida("SIGTERM do operador")


def test_ciclo_a_sobe_a_b1_com_a_revisao_fixa_e_recupera_pelo_sinal(criar):  # noqa: F811
    a, s = criar()
    a.dormir = SinalDoOperador(a)
    final = janela.executar_janela(a, roteiros.ciclo_a(), 20, TURNO, "CA")
    assert final["terminal"] == janela.RESTAURADA and final["encerrada"]
    [vllm] = [c for c in s.comandos if c.startswith("systemd-run --user --unit pegasus-exp-vllm")]
    assert f"--revision {roteiros.REVISAO_9B}" in vllm
    assert "--gpu-memory-utilization 0.80" in vllm and "--port 8111" in vllm
    assert "--property=EnvironmentFile=" in vllm and "experimento.env" in vllm
    marcos = [m["marco"] for m in final["marcos"]]
    assert marcos == ["vllm_B1_iniciado", "vllm_B1_saudavel", "ciclo_a_pronto_para_interromper"]
    assert any("interrompida: SIGTERM do operador" in e for e in final["eventos"])
    assert not any(u.startswith("pegasus-exp-") for u in s.unidades)
    assert not any(u.startswith("pegasus-sup-") and e == "active" for u, e in s.unidades.items())


def test_ciclo_a_sem_sinal_termina_pelo_fluxo_normal(criar):  # noqa: F811
    a, s = criar()
    final = janela.executar_janela(a, roteiros.ciclo_a(), 20, TURNO, "CA")
    assert final["terminal"] == janela.RESTAURADA
    assert any("nenhuma interrupção" in e for e in final["eventos"])


def test_r3_vllm_que_nao_fica_saudavel_vai_ao_r5_e_r6(criar):  # noqa: F811
    a, s = criar()
    s.saude_ok = False

    def morre():  # o processo do vLLM experimental sai com erro e a unidade é coletada
        s.unidades.pop("pegasus-exp-vllm")
        s.gpu.pop(PROC_EXP[0])

    s.quando("8111/health", morre)
    final = janela.executar_janela(a, roteiros.ciclo_b(), 5, TURNO, "CB")
    assert final["terminal"] == janela.RESTAURADA
    assert any("R3: pegasus-exp-vllm descarregada" in e for e in final["eventos"])


def test_os_comandos_b0_e_b1_so_diferem_na_fracao():
    b0, b1 = roteiros.comando_vllm("B0"), roteiros.comando_vllm("B1")
    diferencas = [(x, y) for x, y in zip(b0, b1, strict=True) if x != y]
    assert diferencas == [("0.45", "0.80")]
    assert b0[b0.index("--revision") + 1] == "b7b02b9b0e128b5961be3226ce85d71cd52a94a7"


def test_principal_com_tempo_roda_todos_os_blocos_e_troca_para_a_b0(criar):  # noqa: F811
    a, s = criar()
    final = janela.executar_janela(a, roteiros.principal(), 170, TURNO, "JP")
    assert final["terminal"] == janela.RESTAURADA and not final.get("cortes")
    medicoes = [c for c in s.comandos if " -m scripts." in c and not c.startswith("systemd-run")]
    assert [m.split(" -m ")[1].split()[0] for m in medicoes] == [
        "scripts.validar_instrumentacao",
        "scripts.cache_marcadores",
        "scripts.bateria_isolada",
        "scripts.bateria_isolada",
    ]
    vllms = [c for c in s.comandos if c.startswith("systemd-run --user --unit pegasus-exp-vllm")]
    assert len(vllms) == 2 and "0.45" in vllms[1]
    assert any(c.startswith("systemd-run --user --unit pegasus-exp-api") for c in s.comandos)
    assert final["f1_visao"]["avaliada"] is False  # sem as imagens da AU8
    casos = (a.exp / "execucoes" / "JP" / "f1_casos.json").read_text()
    assert '"visao"' not in casos


@pytest.mark.parametrize(("duracao", "cortado"), [(50, "3a_instrumentacao"), (70, "3b_cache")])
def test_principal_sem_tempo_corta_o_bloco_e_os_seguintes(criar, duracao, cortado):  # noqa: F811
    a, s = criar()
    passado = [0.0]
    a.relogio = lambda: 1_800_000_000.0 + passado[0]
    # cada medição gasta o tempo previsto do bloco
    s.quando("scripts.validar_instrumentacao", lambda: passado.__setitem__(0, passado[0] + 3600))
    final = janela.executar_janela(a, roteiros.principal(), duracao, TURNO, "JP")
    assert final["terminal"] == janela.RESTAURADA
    assert final["cortes"][0]["bloco"] == cortado
    assert not any("scripts.bateria_isolada" in c for c in s.comandos)
