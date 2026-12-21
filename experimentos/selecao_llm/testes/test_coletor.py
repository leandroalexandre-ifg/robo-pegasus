"""Coletor de métricas: leitura, integridade, energia e coleta com fontes simuladas.

Nenhuma medição real: o nvidia-smi e o /metrics são falsos.
"""

import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest

from scripts import coletor
from scripts.comum import UUID_5090

LINHA = f"{UUID_5090}, 2026/12/20 22:47:52.945, 5.69, 17613, 3, 34"


# --- leitura -----------------------------------------------------------------------------


def test_linha_da_gpu_so_da_5090_e_sem_na():
    assert coletor.ler_linha_gpu(LINHA) == {
        "potencia_w": 5.69,
        "memoria_mib": 17613,
        "uso_pct": 3,
        "temperatura_c": 34,
    }
    assert coletor.ler_linha_gpu(LINHA.replace(UUID_5090, "GPU-outra")) is None
    assert coletor.ler_linha_gpu(f"{UUID_5090}, x, [N/A], 1, 2, 3") is None


def test_processos_vazio_invalido_e_outra_gpu():
    assert coletor.ler_processos("") == {}
    assert coletor.ler_processos(f"{UUID_5090}, 10, 2402\nGPU-outra, 11, 5\n") == {"10": 2402}
    assert coletor.ler_processos(f"{UUID_5090}, 10, [N/A]\n") is None
    assert coletor.ler_processos("No running processes found\n") is None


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


def test_metrica_indisponivel_e_ausente_nunca_zero():
    amostras = [
        {"m": 0, "vllm:num_requests_running": 2.0},
        {"m": 1, "erro": "http 500"},
        {"m": 2},  # a métrica não veio
    ]
    assert coletor.serie(amostras, "vllm:num_requests_running") == [2.0, None, None]


# --- análise -----------------------------------------------------------------------------


def test_energia_trapezoidal_repouso_e_estimativa_por_operacao():
    amostras = [(0.0, 100.0), (0.2, 100.0), (0.4, 200.0), (0.6, 200.0)]
    e = coletor.energia(amostras, repouso_w=50.0)
    assert e.gpu_inteira_wh == pytest.approx((20 + 30 + 40) / 3600)
    assert e.incremental_wh == pytest.approx((90 - 50 * 0.6) / 3600)
    assert e.valida and e.lacunas_s == 0
    por_op = coletor.energia_por_operacao(e, 3)
    assert por_op["estimado_wh_por_operacao"] == pytest.approx(e.incremental_wh / 3)
    assert por_op["base"] == "incremental"
    assert coletor.energia_por_operacao(e, 0)["estimado_wh_por_operacao"] is None


def test_lacuna_acima_de_1s_nao_entra_e_invalida_acima_de_1pct():
    amostras = [(0.0, 100.0), (0.2, 100.0), (2.2, 100.0), (2.4, 100.0)]
    e = coletor.energia(amostras)
    assert e.lacunas_s == pytest.approx(2.0)
    assert e.gpu_inteira_wh == pytest.approx(40 / 3600)
    assert not e.valida
    assert coletor.energia_por_operacao(e, 3)["estimado_wh_por_operacao"] is None


def test_integridade_frequencia_obtida_e_lacunas():
    amostras = [{"m": 10 + i * 0.2} for i in range(51)]  # 5 Hz por 10 s
    r = coletor.integridade(amostras, 10.0, 20.0)
    assert r.frequencia_hz == pytest.approx(5.0)
    assert r.valida and r.lacuna_inicial_s == pytest.approx(0) and r.invalidas == 0


def test_integridade_lacunas_inicial_final_e_invalidas():
    amostras = [{"m": 13 + i * 0.2} for i in range(26)] + [{"m": 15.1, "erro": "timeout"}]
    r = coletor.integridade(amostras, 10.0, 20.0)
    assert r.lacuna_inicial_s == pytest.approx(3.0) and r.lacuna_final_s == pytest.approx(2.0)
    assert r.invalidas == 1 and not r.valida


def test_integridade_sem_amostras_ou_prematura_e_invalida():
    assert not coletor.integridade([], 0, 10).valida
    amostras = [{"m": i * 0.2} for i in range(51)]
    assert not coletor.integridade(amostras, 0, 10, prematuro=True).valida


def test_picos_ignoram_amostras_com_erro():
    amostras = [
        {"processos": {"10": 100, "11": 5}},
        {"erro": "timeout"},
        {"processos": {"10": 90, "11": 9}},
    ]
    assert coletor.picos(amostras) == {10: 100, 11: 9}


# --- coleta com fontes simuladas ---------------------------------------------------------


def _g(tmp_path):
    return coletor.Gravador(tmp_path, time.time, time.monotonic)


def test_gpu_grava_amostras_brutas_invalidas_e_fim(tmp_path):
    async def linhas():
        for i in range(10):
            await asyncio.sleep(0.01)
            yield LINHA if i != 3 else f"{UUID_5090}, x, [N/A], 1, 2, 3"
        await asyncio.sleep(10)  # não chega aqui: o prazo acaba antes

    g = _g(tmp_path)
    asyncio.run(coletor.coletar_gpu(g, time.monotonic() + 0.3, linhas))
    gpu = coletor.ler_jsonl(tmp_path / "gpu.jsonl")
    assert sum(a.get("invalida", False) for a in gpu) == 1
    assert all("bruto" in a and "m" in a and "t" in a for a in gpu if "erro" not in a)
    eventos = [e["evento"] for e in coletor.ler_jsonl(tmp_path / "eventos.jsonl")]
    assert eventos[0] == "inicio" and "encerramento_prematuro" not in eventos


def test_gpu_detecta_encerramento_prematuro(tmp_path):
    async def linhas():
        yield LINHA  # o nvidia-smi morreu depois de uma linha

    g = _g(tmp_path)
    asyncio.run(coletor.coletar_gpu(g, time.monotonic() + 5, linhas))
    eventos = [e["evento"] for e in coletor.ler_jsonl(tmp_path / "eventos.jsonl")]
    assert "encerramento_prematuro" in eventos
    assert coletor.resumo(tmp_path)["gpu"]["encerramento_prematuro"] is True
    assert coletor.resumo(tmp_path)["gpu"]["valida"] is False


def test_gpu_sem_resposta_grava_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(coletor, "LIMITE_NVIDIA_S", 0.05)

    async def travado():
        await asyncio.sleep(10)
        yield LINHA

    g = _g(tmp_path)
    asyncio.run(coletor.coletar_gpu(g, time.monotonic() + 0.2, travado))
    gpu = coletor.ler_jsonl(tmp_path / "gpu.jsonl")
    assert gpu and all(a.get("erro") == "timeout" for a in gpu)


def test_processos_a_5hz_com_falhas_registradas(tmp_path):
    respostas = iter(
        [(0, f"{UUID_5090}, 10, 2402\n"), TimeoutError(), (6, ""), (0, "lixo\n")]
        + [(0, f"{UUID_5090}, 10, 2500\n")] * 50
    )

    async def consultar():
        r = next(respostas)
        if isinstance(r, Exception):
            raise r
        return r

    g = _g(tmp_path)
    inicio = time.monotonic()
    asyncio.run(coletor.coletar_processos(g, inicio + 2.0, 5.0, consultar))
    amostras = coletor.ler_jsonl(tmp_path / "processos.jsonl")
    erros = [a["erro"] for a in amostras if "erro" in a]
    assert erros[0] == "TimeoutError" and len(erros) == 3
    # tentativas a 5 Hz; a frequência das amostras válidas é menor, e é a registrada
    tentativas = coletor.integridade([{"m": a["m"]} for a in amostras], inicio, inicio + 2.0)
    assert tentativas.frequencia_hz == pytest.approx(5.0, rel=0.3)
    r = coletor.integridade(amostras, inicio, inicio + 2.0)
    assert r.invalidas == 3 and r.frequencia_hz < tentativas.frequencia_hz
    validas = [a for a in amostras if "erro" not in a]
    assert coletor.picos(validas) == {10: 2500}


def test_metrics_http_sem_sucesso_e_erro_nao_zero(tmp_path):
    respostas = iter([500, 200, 503])

    def tratar(request):
        codigo = next(respostas, 200)
        corpo = 'vllm:num_requests_running{engine="0",model_name="m"} 4.0\n'
        return httpx.Response(codigo, text=corpo if codigo == 200 else "erro")

    g = _g(tmp_path)

    async def rodar():
        await coletor.coletar_metricas(
            g, "http://x/metrics", time.monotonic() + 2.5, httpx.MockTransport(tratar)
        )

    asyncio.run(rodar())
    amostras = coletor.ler_jsonl(tmp_path / "metrics.jsonl")
    assert amostras[0]["erro"] == "http 500" and amostras[2]["erro"] == "http 503"
    assert coletor.serie(amostras, "vllm:num_requests_running")[:3] == [None, 4.0, None]


def test_metrics_fora_do_ar(tmp_path):
    def tratar(request):
        raise httpx.ConnectError("recusada")

    g = _g(tmp_path)
    asyncio.run(
        coletor.coletar_metricas(
            g, "http://x/metrics", time.monotonic() + 0.5, httpx.MockTransport(tratar)
        )
    )
    [a] = coletor.ler_jsonl(tmp_path / "metrics.jsonl")
    assert a["erro"] == "ConnectError"


def test_resumo_a_partir_dos_brutos(tmp_path):
    # Mudança do 5º parecer: o resumo exige o manifesto e o id da coleta em cada
    # registro (séries de coletas diferentes não se misturam).
    (tmp_path / "manifesto.json").write_text(json.dumps({"coleta": "C1"}))
    (tmp_path / "eventos.jsonl").write_text(
        "\n".join(
            json.dumps(e)
            for e in (
                {"c": "C1", "m": 0.0, "fonte": "gpu", "evento": "inicio"},
                {"c": "C1", "m": 10.0, "fonte": "gpu", "evento": "fim"},
            )
        )
    )
    (tmp_path / "gpu.jsonl").write_text(
        "\n".join(json.dumps({"c": "C1", "m": i * 0.2, "potencia_w": 5.0}) for i in range(51))
    )
    r = coletor.resumo(tmp_path)["gpu"]
    assert r["valida"] and r["frequencia_hz"] == pytest.approx(5.0)


# --- 5º parecer ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "campos",
    ["nan, 1, 2, 3", "inf, 1, 2, 3", "-5.0, 1, 2, 3", "5.0, 1, 101, 3", "5.0, -1, 2, 3"],
)
def test_numeros_nao_finitos_ou_impossiveis_sao_invalidos(campos):
    assert coletor.ler_linha_gpu(f"{UUID_5090}, x, {campos}") is None


def test_prometheus_nao_finito_fica_ausente():
    texto = "vllm:num_requests_running NaN\nvllm:num_requests_waiting +Inf\n"
    assert coletor.ler_prometheus(texto) == {}


def test_pasta_de_coleta_nao_e_reutilizada(tmp_path):
    g = _g(tmp_path)
    g.gravar("gpu.jsonl", potencia_w=1.0)
    with pytest.raises(FileExistsError):
        _g(tmp_path)
    manifesto = json.loads((tmp_path / "manifesto.json").read_text())
    assert manifesto["coleta"] == g.coleta
    assert coletor.ler_jsonl(tmp_path / "gpu.jsonl")[0]["c"] == g.coleta


def test_series_de_outra_coleta_sao_recusadas(tmp_path):
    g = _g(tmp_path)
    g.gravar("eventos.jsonl", fonte="gpu", evento="inicio")
    with (tmp_path / "gpu.jsonl").open("a") as f:
        f.write(json.dumps({"c": "outra", "m": 1.0, "potencia_w": 5.0}) + "\n")
    with pytest.raises(coletor.SeriesMisturadas):
        coletor.resumo(tmp_path)
    (tmp_path / "manifesto.json").unlink()
    with pytest.raises(coletor.SeriesMisturadas, match="manifesto"):
        coletor.resumo(tmp_path)


# --- Parecer dos ensaios E0/E1: limite de lacuna por fonte ----------------------------------

E1_METRICS = Path(__file__).parent / "dados" / "e1_metrics_instantes.json"


def test_limite_de_lacuna_pela_frequencia_nominal():
    assert coletor.limite_de_lacuna(5.0) == pytest.approx(1.0)  # E2 §15.1, sem mudança
    assert coletor.limite_de_lacuna(1.0) == pytest.approx(2.0)


def test_metrics_reais_da_e1_sem_falsa_lacuna():
    # Instantes relativos do /metrics da E1 (120 amostras, intervalos de 0,964 a 1,003 s).
    d = json.loads(E1_METRICS.read_text())
    amostras = [{"m": m} for m in d["m"]]
    antigo = coletor.integridade(amostras, d["inicio"], d["fim"])  # limite de 1 s
    assert antigo.lacunas_internas_s > 100 and not antigo.valida  # o defeito reproduzido
    r = coletor.integridade(amostras, d["inicio"], d["fim"], limite_s=coletor.limite_de_lacuna(1))
    assert r.lacunas_internas_s == 0 and r.fracao_lacunas == 0 and r.valida
    assert r.frequencia_hz == pytest.approx(1.0, abs=0.01) and r.limite_lacuna_s == 2.0


def test_metrics_a_1hz_com_perda_real_continua_lacuna():
    # Uma amostra perdida (intervalo de 2,0 s) não é lacuna; duas seguidas (3 s) são.
    m = [float(i) for i in range(60)] + [62.0 + i for i in range(58)]
    r = coletor.integridade([{"m": x} for x in m], 0.0, 120.0, limite_s=2.0)
    assert r.lacunas_internas_s == pytest.approx(3.0) and not r.valida


def test_resumo_usa_o_limite_de_cada_fonte(tmp_path):
    (tmp_path / "manifesto.json").write_text(json.dumps({"coleta": "C1", "processos_hz": 1.0}))
    eventos = []
    for fonte in ("gpu", "processos", "metrics"):
        eventos += [
            {"c": "C1", "m": 0.0, "fonte": fonte, "evento": "inicio"},
            {"c": "C1", "m": 10.0, "fonte": fonte, "evento": "fim"},
        ]
    (tmp_path / "eventos.jsonl").write_text("\n".join(json.dumps(e) for e in eventos))
    (tmp_path / "gpu.jsonl").write_text(
        "\n".join(json.dumps({"c": "C1", "m": i * 0.2, "potencia_w": 5.0}) for i in range(51))
    )
    lenta = "\n".join(json.dumps({"c": "C1", "m": i * 1.002, "http": 200}) for i in range(10))
    (tmp_path / "processos.jsonl").write_text(lenta)
    (tmp_path / "metrics.jsonl").write_text(lenta)
    r = coletor.resumo(tmp_path)
    assert r["gpu"]["limite_lacuna_s"] == 1.0 and r["gpu"]["valida"]
    for fonte in ("processos", "metrics"):
        assert r[fonte]["limite_lacuna_s"] == 2.0
        assert r[fonte]["lacunas_internas_s"] == 0 and r[fonte]["valida"]


def test_resumo_sem_frequencia_de_processos_no_manifesto_e_erro(tmp_path):
    (tmp_path / "manifesto.json").write_text(json.dumps({"coleta": "C1"}))
    (tmp_path / "eventos.jsonl").write_text(
        json.dumps({"c": "C1", "m": 0.0, "fonte": "processos", "evento": "inicio"})
    )
    (tmp_path / "processos.jsonl").write_text(json.dumps({"c": "C1", "m": 0.1}))
    with pytest.raises(ValueError, match="frequência"):
        coletor.resumo(tmp_path)
