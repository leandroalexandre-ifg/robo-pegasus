"""Partes puras das medições da 1ª janela: P4, instrumentação e marcadores de cache."""

import json
import random

import httpx
import pytest

from scripts import cache_marcadores as cm
from scripts import validar_instrumentacao as vi
from scripts import validar_p4 as p4
from scripts.roteiros import MODELO_9B, REVISAO_9B

# --- P4 ---------------------------------------------------------------------------------


def test_manifesto_versionado_tem_a_revisao_fixada_inteira():
    tabela = p4.hashes_do_manifesto(p4.MANIFESTO.read_text(encoding="utf-8"))
    assert {"model.safetensors", "config.json", "tokenizer.json", "chat_template.jinja"} <= set(
        tabela
    )
    assert all(len(h) == 64 for h in tabela.values())
    with pytest.raises(ValueError):
        p4.hashes_do_manifesto("abc  outra/config.json")


def test_integridade_acusa_divergente_ausente_e_extra(tmp_path):
    (tmp_path / "a").write_text("1")
    (tmp_path / "b").write_text("2")
    (tmp_path / "intruso").write_text("3")
    r = p4.integridade({"a": p4.sha256(tmp_path / "a"), "b": "0" * 64, "c": "1" * 64}, tmp_path)
    assert not r["ok"]
    assert set(r["divergentes"]) == {"b", "c"} and r["divergentes"]["c"] is None
    assert r["extras"] == ["intruso"]
    (tmp_path / ".gitattributes").write_text("*.safetensors filter=lfs")
    r = p4.integridade({"a": p4.sha256(tmp_path / "a"), "b": p4.sha256(tmp_path / "b")}, tmp_path)
    assert r["extras"] == ["intruso"] and set(r["ocultos"]) == {".gitattributes"}
    (tmp_path / "intruso").unlink()
    r = p4.integridade({"a": p4.sha256(tmp_path / "a"), "b": p4.sha256(tmp_path / "b")}, tmp_path)
    assert r["ok"] and len(r["ocultos"][".gitattributes"]) == 64


PERFIL_ANTES = f'PEGASUS_MODELO="{MODELO_9B}"\nPEGASUS_LLM_ARGS="--max-model-len 8192"\n'
PERFIL_DEPOIS = PERFIL_ANTES.replace("8192", f"8192 --revision {REVISAO_9B}")


def test_configuracao_exige_o_nome_da_api_e_a_revisao_so_depois():
    destino = str(p4.PERFIL)
    assert p4.configuracao("antes", PERFIL_ANTES, destino)["ok"]
    assert not p4.configuracao("antes", PERFIL_DEPOIS, destino)["ok"]
    assert p4.configuracao("depois", PERFIL_DEPOIS, destino)["ok"]
    assert not p4.configuracao("depois", PERFIL_ANTES, destino)["ok"]
    assert not p4.configuracao("depois", PERFIL_DEPOIS, "/outro/perfil.env")["ok"]
    sem_nome = PERFIL_DEPOIS.replace(MODELO_9B, f"/modelos/snapshots/{REVISAO_9B}")
    assert not p4.configuracao("depois", sem_nome, destino)["ok"]
    tok = PERFIL_DEPOIS.replace('"\n', ' --tokenizer-revision main"\n', 2)
    assert not p4.configuracao("depois", tok, destino)["ok"]


def _log(revisao, tokenizer):
    return (
        "INFO Initializing a V1 LLM engine (v0.33.0) with config: "
        f"model='{MODELO_9B}', revision={revisao}, tokenizer_revision={tokenizer}, x=1\n"
    )


def test_revisao_carregada_pelo_log_do_engine_e_pelos_args():
    args = f"{{'model': '{MODELO_9B}', 'revision': '{REVISAO_9B}'}}"
    modelos = {"id": MODELO_9B, "root": MODELO_9B}
    assert p4.revisao_carregada("depois", _log(REVISAO_9B, REVISAO_9B), args, modelos)["ok"]
    assert not p4.revisao_carregada("depois", _log(REVISAO_9B, "main"), args, modelos)["ok"]
    assert not p4.revisao_carregada("depois", _log("main", "main"), None, modelos)["ok"]
    antes = p4.revisao_carregada("antes", _log("main", "main"), None, modelos)
    assert antes["ok"] is None and antes["engine"] == ["main", "main"]


def test_compatibilidade_exige_o_mesmo_id_e_a_api_com_o_llm():
    ok = {"llm": {"disponivel": True}}
    assert p4.compatibilidade({"id": MODELO_9B}, ok)["ok"]
    assert not p4.compatibilidade({"id": f"/x/snapshots/{REVISAO_9B}"}, ok)["ok"]
    assert not p4.compatibilidade({"id": MODELO_9B}, {"llm": {"disponivel": False}})["ok"]
    assert not p4.compatibilidade(None, ok)["ok"]


def test_pedidos_de_validacao_sem_raciocinio_e_com_imagem_sintetica():
    pytest.importorskip("PIL")
    pedidos = p4.pedidos_de_validacao()
    assert set(pedidos) == {"texto", "ferramenta", "visao"}
    for corpo in pedidos.values():
        assert corpo["model"] == MODELO_9B and corpo["temperature"] == 0
        assert corpo["chat_template_kwargs"] == {"enable_thinking": False}
    url = pedidos["visao"]["messages"][0]["content"][0]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,")


@pytest.mark.parametrize(
    ("nome", "mensagem", "ok"),
    [
        ("texto", {"content": "Azul."}, True),
        ("texto", {"content": "Verde."}, False),
        ("visao", {"content": "Vermelho."}, True),
        ("ferramenta", {"content": None, "tool_calls": [{"function": {"name": "calcular"}}]}, True),
        ("ferramenta", {"content": "<function=calcular>"}, False),
    ],
)
def test_avaliar_resposta(nome, mensagem, ok):
    assert p4.avaliar_resposta(nome, 200, {"choices": [{"message": mensagem}]})["ok"] is ok
    assert not p4.avaliar_resposta(nome, 400, None)["ok"]


def test_memoria_a_5_por_cento_da_linha_de_base():
    antes = [{"memoria": "15196 MiB"}, {"memoria": "2402 MiB"}]
    assert p4.memoria([{"memoria": "15500 MiB"}, {"memoria": "2402 MiB"}], antes)["ok"]
    assert not p4.memoria([{"memoria": "19000 MiB"}, {"memoria": "2402 MiB"}], antes)["ok"]
    assert p4.memoria(None, antes)["ok"] is None


# --- instrumentação ---------------------------------------------------------------------


def _turno(caminho="livre", chamadas=(("principal", False),), ms=None, **resultado):
    componentes = [
        {"nome": f"llm:{f}", "auxiliar": aux, "prompt_tokens": 100, "completion_tokens": 10}
        for f, aux in chamadas
    ]
    so_aux = bool(componentes) and all(c["auxiliar"] for c in componentes)
    return {
        "tipo": resultado.pop("tipo", "turno"),
        "ms": ms or {},
        "execucao": {
            "caminho_principal": caminho,
            "resultado": {"falha": None, "origem_texto": "llm", **resultado},
            "componentes": componentes,
            "indicadores": {
                "sem_chamada_llm": not componentes,
                "so_auxiliares": so_aux and resultado.get("origem_texto") != "llm",
            },
        },
    }


def test_cenarios_cobrem_os_caminhos_da_janela():
    ids = [c["id"] for c in vi.CENARIOS]
    assert len(ids) == len(set(ids))
    assert {"livre", "clima", "palavrao", "interrupcao", "busca_sem_searxng"} <= set(ids)


def test_cenario_coerente_passa_e_cada_desvio_reprova():
    livre = vi.CENARIOS[0]
    assert vi.avaliar_cenario(livre, [_turno()])["ok"]
    assert not vi.avaliar_cenario(livre, [_turno(caminho="conhecimento")])["ok"]
    assert not vi.avaliar_cenario(livre, [_turno(), _turno()])["ok"]
    incoerente = _turno()
    incoerente["execucao"]["indicadores"]["sem_chamada_llm"] = True
    assert not vi.avaliar_cenario(livre, [incoerente])["ok"]


def test_regra_sem_llm_e_deixa_eu_ver():
    palavrao = next(c for c in vi.CENARIOS if c["id"] == "palavrao")
    regra = _turno(caminho="seguranca:palavrao", chamadas=(), origem_texto="servidor")
    assert vi.avaliar_cenario(palavrao, [regra])["ok"]
    clima = next(c for c in vi.CENARIOS if c["id"] == "clima")
    bons = {
        "intermediario_audio": 300,
        "intermediario_envio": 310,
        "resposta_primeiro_audio": 1900,
    }
    turno = _turno(caminho="ferramenta", chamadas=(("ferramenta", False),), ms=bons)
    assert vi.avaliar_cenario(clima, [turno])["ok"]
    sem = _turno(caminho="ferramenta", chamadas=(("ferramenta", False),))
    assert not vi.avaliar_cenario(clima, [sem])["ok"]
    invertido = dict(bons, intermediario_audio=2000)
    turno = _turno(caminho="ferramenta", chamadas=(("ferramenta", False),), ms=invertido)
    assert not vi.avaliar_cenario(clima, [turno])["ok"]


def test_interrupcao_exige_o_registro_interrompido():
    cenario = next(c for c in vi.CENARIOS if c["id"] == "interrupcao")
    assert vi.avaliar_cenario(cenario, [_turno(tipo="interrompido", interrompido=True)])["ok"]
    assert not vi.avaliar_cenario(cenario, [_turno(tipo="interrompido")])["ok"]


def test_tokens_com_tolerancia_zero():
    regs = [_turno(chamadas=(("principal", False), ("emocao", True)))]
    antes = {m: 0.0 for m in vi.METRICAS_TOKENS}
    depois = {
        "vllm:prompt_tokens_total": 200.0,
        "vllm:generation_tokens_total": 20.0,
        "vllm:request_success_total": 2.0,
    }
    assert vi.comparar_tokens(antes, depois, regs)["ok"]
    assert not vi.comparar_tokens(antes, dict(depois, **{"vllm:prompt_tokens_total": 201.0}), regs)[
        "ok"
    ]
    sem_uso = _turno()
    sem_uso["execucao"]["componentes"][0]["prompt_tokens"] = None
    assert not vi.comparar_tokens(antes, depois, [sem_uso])["ok"]


def test_tokens_dos_tablets_sem_imprimir(tmp_path):
    env = tmp_path / "experimento.env"
    env.write_text("X=1\nPEGASUS_TABLETS=exp-1:aaa,exp-2:bbb,bateria:ccc\n")
    assert vi.tokens_dos_tablets(env) == {"exp-1": "aaa", "exp-2": "bbb", "bateria": "ccc"}


# --- marcadores de cache ----------------------------------------------------------------


def test_marcador_tem_exatamente_16_tokens_e_e_reproduzivel():
    def contar(texto):
        return len(texto.split()) + texto.count("ã")

    a = cm.marcador(contar, random.Random(cm.SEMENTE))
    b = cm.marcador(contar, random.Random(cm.SEMENTE))
    assert a == b and contar(a) == 16


def test_criterio_frios_sem_e_quentes_com_reaproveitamento():
    frio = {"hits": 0, "cached_tokens": 0}
    quente = {"hits": 832, "cached_tokens": 832}
    assert cm.avaliar([frio] * 20, [frio] + [quente] * 19)["ok"]
    r = cm.avaliar([frio] * 19 + [{"hits": 0, "cached_tokens": 16}], [frio] + [quente] * 19)
    assert not r["ok"] and r["frios_com_reaproveitamento"] == [19]
    r = cm.avaliar([frio] * 20, [frio] + [quente] * 18 + [frio])
    assert not r["ok"] and r["quentes_sem_reaproveitamento"] == [19]
    assert not cm.avaliar([frio] * 19, [frio] + [quente] * 19)["ok"]


def test_executar_contra_um_vllm_simulado():
    """Cache de prefixo simulado: reaproveita quando o marcador já foi visto."""
    vistos: set[str] = set()
    hits = [0.0]

    def responder(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/tokenize":
            texto = json.loads(req.content)["prompt"]
            return httpx.Response(200, json={"count": len(texto.split())})
        if req.url.path == "/metrics":
            return httpx.Response(200, text=f"vllm:prefix_cache_hits_total {hits[0]}\n")
        marca = json.loads(req.content)["messages"][0]["content"].split("\n")[0]
        cached = 832 if marca in vistos else 0
        vistos.add(marca)
        hits[0] += cached
        uso = {"prompt_tokens": 900, "prompt_tokens_details": {"cached_tokens": cached}}
        return httpx.Response(200, json={"usage": uso})

    r = cm.executar(cm.Cliente("http://vllm", httpx.MockTransport(responder)))
    assert r["ok"], r
    assert len(r["frios"]) == 20 and r["quentes"][1]["hits"] == 832


def test_3_6_linha_de_base_com_a_revisao_ja_fixada():
    """Condicionante 3.6: depois da P4, a linha de base passiva antes de uma janela
    (fase antes) com --revisao-esperada <commit> exige a revisão, em vez de recusá-la."""
    destino = str(p4.PERFIL)
    assert p4.configuracao("antes", PERFIL_DEPOIS, destino, REVISAO_9B)["ok"]
    assert not p4.configuracao("antes", PERFIL_ANTES, destino, REVISAO_9B)["ok"]
    assert p4.configuracao("depois", PERFIL_ANTES, destino, None)["ok"]  # rollback
    args = f"{{'model': '{MODELO_9B}', 'revision': '{REVISAO_9B}'}}"
    modelos = {"id": MODELO_9B, "root": MODELO_9B}
    r = p4.revisao_carregada("antes", _log(REVISAO_9B, REVISAO_9B), args, modelos, REVISAO_9B)
    assert r["ok"] is True
    r = p4.revisao_carregada("antes", _log("main", "main"), None, modelos, REVISAO_9B)
    assert r["ok"] is False
