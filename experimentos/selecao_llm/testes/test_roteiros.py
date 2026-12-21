"""Roteiros da 1ª janela sobre o simulador do systemd (test_janela.Sistema)."""

import json

import pytest

from scripts import janela, roteiros
from testes.test_janela import PROC_EXP, TURNO, criar  # noqa: F401 (fixture)


def _aprovados(a, *ciclos):
    """Vereditos gravados com aprovação integral (o que o conferir_ciclo grava)."""
    from scripts import conferir_ciclo as cc

    for ciclo in ciclos:
        destino = cc.arquivo_veredito(a.exp, f"C{ciclo.upper()}", ciclo)
        destino.parent.mkdir(parents=True, exist_ok=True)
        criterios = {k: {"ok": True, "observado": None} for k in cc.CRITERIOS[ciclo]}
        destino.write_text(json.dumps({"ciclo": ciclo, "aprovado": True, "criterios": criterios}))
    return a.exp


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
    final = janela.executar_janela(a, roteiros.ciclo_b(_aprovados(a, "a")), 5, TURNO, "CB")
    assert final["terminal"] == janela.RESTAURADA
    assert any("R3: pegasus-exp-vllm descarregada" in e for e in final["eventos"])


def test_os_comandos_b0_e_b1_so_diferem_na_fracao():
    b0, b1 = roteiros.comando_vllm("B0"), roteiros.comando_vllm("B1")
    diferencas = [(x, y) for x, y in zip(b0, b1, strict=True) if x != y]
    assert diferencas == [("0.45", "0.80")]
    assert b0[b0.index("--revision") + 1] == "b7b02b9b0e128b5961be3226ce85d71cd52a94a7"


def test_principal_com_tempo_roda_todos_os_blocos_e_troca_para_a_b0(criar):  # noqa: F811
    a, s = criar()
    final = janela.executar_janela(a, roteiros.principal(_aprovados(a, "a", "b")), 170, TURNO, "JP")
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
    final = janela.executar_janela(
        a, roteiros.principal(_aprovados(a, "a", "b")), duracao, TURNO, "JP"
    )
    assert final["terminal"] == janela.RESTAURADA
    assert final["cortes"][0]["bloco"] == cortado
    assert not any("scripts.bateria_isolada" in c for c in s.comandos)


def test_ciclo_b_recusa_antes_do_r0_sem_o_ciclo_a_integralmente_aprovado(criar):  # noqa: F811
    """Condição 6: o roteiro do ciclo B nem é montado sem o veredito aprovado do A."""
    from scripts import conferir_ciclo as cc

    a, s = criar()
    with pytest.raises(roteiros.CicloNaoLiberado):
        roteiros.ciclo_b(a.exp)
    _aprovados(a, "a")
    destino = cc.arquivo_veredito(a.exp, "CA", "a")
    v = json.loads(destino.read_text())
    v["criterios"]["sem_alerta_novo"]["ok"] = False  # 11 de 12 não basta
    destino.write_text(json.dumps(v))
    with pytest.raises(roteiros.CicloNaoLiberado):
        roteiros.ciclo_b(a.exp)
    del v["criterios"]["sem_alerta_novo"]  # critério faltando também não
    v["criterios"] = {k: {"ok": True} for k in v["criterios"]}
    destino.write_text(json.dumps(v))
    with pytest.raises(roteiros.CicloNaoLiberado):
        roteiros.ciclo_b(a.exp)
    _aprovados(a, "a")
    assert len(roteiros.ciclo_b(a.exp)) == 3
    assert s.comandos == []  # nada foi executado
    with pytest.raises(roteiros.CicloNaoLiberado):
        roteiros.principal(a.exp)  # falta o B


def test_args_do_vllm_experimental_iguais_aos_da_producao_versionada():
    """O PEGASUS_LLM_ARGS e os argumentos fixos da unidade não passam pelo
    experimento.env: o roteiro os repete, e este teste os prende ao que a produção usa
    (unidade e perfil do repositório), fora a porta, a fração e a revisão."""
    import shlex
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[3] / "servidor"
    unidade = (raiz / "systemd" / "pegasus-llm.service").read_text()
    exec_start = next(lin for lin in unidade.splitlines() if lin.startswith("ExecStart="))
    fixos = shlex.split(exec_start)
    fixos = fixos[fixos.index("--max-model-len") : fixos.index("$PEGASUS_LLM_ARGS")]
    perfil = (raiz / "llm" / "qwen3.5-9b.env").read_text()
    linha = next(lin for lin in perfil.splitlines() if lin.startswith("PEGASUS_LLM_ARGS="))
    do_perfil = shlex.split(linha.partition("=")[2])[0].split()
    if "--revision" in do_perfil:  # depois da P4
        i = do_perfil.index("--revision")
        del do_perfil[i : i + 2]
    assert roteiros.ARGS_PRODUCAO == fixos + do_perfil
