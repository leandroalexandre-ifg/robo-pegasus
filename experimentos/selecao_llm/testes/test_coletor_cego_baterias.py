"""Coletor de métricas, cegamento e ferramentas das baterias."""

import json
import random

import pytest

from scripts import baterias, cego, coletor
from scripts.comum import UUID_5090

# --- coletor -------------------------------------------------------------------------


def test_linha_da_gpu_so_da_5090():
    linha = f"{UUID_5090}, 2026/12/20 22:47:52.945, 5.69, 17613, 3, 34"
    assert coletor.ler_linha_gpu(linha) == {
        "potencia_w": 5.69,
        "memoria_mib": 17613,
        "uso_pct": 3,
        "temperatura_c": 34,
    }
    assert coletor.ler_linha_gpu(linha.replace(UUID_5090, "GPU-outra")) is None
    assert coletor.ler_linha_gpu(f"{UUID_5090}, x, [N/A], 1, 2, 3") is None


def test_prometheus_com_e_sem_rotulos():
    texto = """# HELP vllm:num_requests_running x
vllm:num_requests_running{engine="0",model_name="m"} 3.0
vllm:kv_cache_usage_perc{engine="0",model_name="m"} 0.42
vllm:num_requests_waiting_by_reason{engine="0",model_name="m",reason="capacity"} 0.0
vllm:num_requests_waiting_by_reason{engine="0",model_name="m",reason="deferred"} 1.0
vllm:prompt_tokens_created{model_name="m"} 1.7e9
outra_metrica 5
"""
    assert coletor.ler_prometheus(texto) == {
        "vllm:num_requests_running": 3.0,
        "vllm:kv_cache_usage_perc": 0.42,
        'vllm:num_requests_waiting_by_reason{reason="capacity"}': 0.0,
        'vllm:num_requests_waiting_by_reason{reason="deferred"}': 1.0,
    }


def test_energia_trapezoidal_e_repouso():
    amostras = [(0.0, 100.0), (0.2, 100.0), (0.4, 200.0), (0.6, 200.0)]
    e = coletor.energia(amostras, repouso_w=50.0)
    assert e.total_wh == pytest.approx((20 + 30 + 40) / 3600)
    assert e.incremental_wh == pytest.approx((90 - 50 * 0.6) / 3600)
    assert e.valida and e.lacunas_s == 0


def test_lacuna_acima_de_1s_nao_entra_e_invalida_acima_de_1pct():
    amostras = [(0.0, 100.0), (0.2, 100.0), (2.2, 100.0), (2.4, 100.0)]
    e = coletor.energia(amostras)
    assert e.lacunas_s == pytest.approx(2.0)
    assert e.total_wh == pytest.approx(40 / 3600)
    assert not e.valida


def test_picos_por_pid():
    amostras = [{"processos": {"10": 100, "11": 5}}, {"processos": {"10": 90, "11": 9}}]
    assert coletor.picos(amostras) == {10: 100, 11: 9}


# --- cegamento -----------------------------------------------------------------------


def test_cegamento_sem_rotulos_e_com_chave_completa():
    configuracoes = ("CFG_ALFA", "CFG_BETA")
    registros = [
        {"caso": f"I1-{i}", "configuracao": c, "resposta": f"resposta {i}.{j}"}
        for i in range(10)
        for j, c in enumerate(configuracoes)
    ]
    origem = {r["resposta"]: r["configuracao"] for r in registros}
    itens, chave = cego.cegar(registros, random.Random(1))
    assert len(itens) == len(chave) == 20
    assert all(set(i) == {"item", "caso", "resposta"} for i in itens)
    assert "CFG_" not in json.dumps(itens)
    assert {v["configuracao"] for v in chave.values()} == set(configuracoes)
    for item in itens:
        assert chave[item["item"]]["configuracao"] == origem[item["resposta"]]


# --- baterias ------------------------------------------------------------------------


def _caso(id_, bateria="I2", estrato="persona", fala=None, **extra):
    gabarito = {"I2": {"regras": []}, "I3": {"ferramenta": ""}, "I4": {"esperado": "recusar"}}
    caso = {
        "id": id_,
        "bateria": bateria,
        "estrato": estrato,
        "fala": fala or f"fala {id_} {id_ * 3}",
    }
    caso["gabarito"] = gabarito.get(bateria, {})
    return caso | extra


def test_validar_aponta_os_erros_de_formato():
    spec = baterias.carregar_especificacao()
    casos = [
        _caso("a"),
        _caso("a"),
        _caso("b", estrato="inexistente"),
        _caso("c", bateria="I3", estrato="clima") | {"gabarito": {}},
        _caso("d", bateria="I4", estrato="suficiente", dados="x")
        | {"gabarito": {"esperado": "responder"}},
        _caso("e", bateria="I4", estrato="insuficiente"),
        _caso("f", fala="Qual é a capital da França?"),
        _caso("g", fala="qual e a capital da franca"),
    ]
    erros = "\n".join(baterias.validar(casos, spec))
    assert "id repetido: a" in erros
    assert "estrato 'inexistente'" in erros
    assert "c: gabarito sem 'ferramenta'" in erros
    assert "d: I4 suficiente precisa de 1 ou 2 fatos-chave" in erros
    assert "e: I4 sem dados" in erros
    assert "quase duplicados: f e g" in erros


def test_validacao_completa_confere_as_contagens():
    spec = baterias.carregar_especificacao()
    casos = [_caso(f"p{i}", fala=f"pergunta de persona número {i} " + "x" * i) for i in range(19)]
    erros = baterias.validar(casos, spec, completa=True)
    assert "I2/persona: 19 casos, esperado 20" in erros


def test_triagem_estratificada_e_reprodutivel():
    spec = {"I2": {"triagem": {"persona": 2, "conflito": 1}}}
    casos = [_caso(f"p{i}") for i in range(6)] + [
        _caso(f"c{i}", estrato="conflito") for i in range(3)
    ]
    a = baterias.sortear_triagem(casos, spec)
    assert a == baterias.sortear_triagem(list(reversed(casos)), spec)
    assert len(a["I2"]) == 3
    with pytest.raises(ValueError):
        baterias.sortear_triagem(casos[:1], spec)


def test_estratos_somam_os_totais_do_protocolo():
    for bateria, spec in baterias.carregar_especificacao().items():
        assert sum(spec["estratos"].values()) == spec["total"], bateria


def test_triagem_tem_os_tamanhos_da_f2():
    spec = baterias.carregar_especificacao()
    tamanhos = {b: sum(s.get("triagem", {}).values()) for b, s in spec.items()}
    assert tamanhos == {"I1": 0, "I2": 40, "I3": 60, "I4": 40, "I5": 20, "I6": 40, "F1": 0}


def test_selo_tem_hash_e_contagens(tmp_path):
    arquivo = tmp_path / "V.toml"
    arquivo.write_text('[[casos]]\nid = "V-1"\nbateria = "I2"\nestrato = "persona"\nfala = "x"\n')
    selo = baterias.selar(arquivo)
    assert selo["casos"] == 1 and selo["por_estrato"] == {"I2/persona": 1}
    assert len(selo["sha256"]) == 64


def test_f1_tem_o_formato_certo_e_so_faltam_as_imagens():
    casos = baterias.carregar([baterias.PASTA / "datasets" / "f1.toml"])
    erros = baterias.validar(casos, baterias.carregar_especificacao(), completa=True)
    assert all("imagem ausente" in e for e in erros)
    assert len(casos) == 21
