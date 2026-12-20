"""bateria_isolada: pedido com o prompt real do Pegasus e leitura do fluxo SSE."""

import asyncio
import json

import httpx

from app.config import carregar_config
from app.pipeline import llm
from scripts import bateria_isolada as bi

CONFIG = carregar_config({"PEGASUS_FERRAMENTAS": "data_hora,clima,wikipedia,busca_web,calcular"})


def _sse(*pedacos):
    corpo = "".join(f"data: {json.dumps(p)}\n\n" for p in pedacos) + "data: [DONE]\n\n"
    return httpx.Response(200, text=corpo, headers={"content-type": "text/event-stream"})


def _transporte(respostas, pedidos):
    def tratar(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "modelo-x"}]})
        pedidos.append(json.loads(request.content))
        return respostas.pop(0)

    return httpx.MockTransport(tratar)


def _texto(texto, tokens=3):
    return _sse(
        {"choices": [{"delta": {"content": texto}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": 900, "completion_tokens": tokens}},
    )


def test_pedido_usa_o_prompt_e_as_ferramentas_reais():
    caso = {"id": "x", "bateria": "F1", "fala": "Quanto é 2 mais 2?", "ferramentas": True}
    corpo = bi.montar_pedido(caso, CONFIG, {"temperature": 0}, "m")
    sistema, oferecidas = llm._prompt_da_fala(CONFIG)
    assert corpo["messages"][0] == {"role": "system", "content": sistema}
    assert corpo["tools"] == oferecidas and corpo["tool_choice"] == "auto"
    assert corpo["stream_options"] == {"include_usage": True}
    assert corpo["chat_template_kwargs"] == {"enable_thinking": False}
    assert corpo["messages"][-1]["content"].endswith("Quanto é 2 mais 2?")


def test_pedido_sem_ferramentas_por_padrao_e_com_dados():
    caso = {"id": "x", "bateria": "I4", "fala": "Quando abre?", "dados": "Abre às 7h."}
    corpo = bi.montar_pedido(caso, CONFIG, {}, "m")
    assert "tools" not in corpo
    ultima = corpo["messages"][-1]["content"]
    assert llm.SO_DADOS in ultima and "DADOS EXTERNOS" in ultima and "Abre às 7h." in ultima


def test_retorno_de_ferramenta_injetado_vai_sem_ferramentas():
    caso = {
        "id": "x",
        "bateria": "I3",
        "fala": "Vai chover?",
        "ferramentas": True,
        "retorno_ferramenta": {"nome": "clima", "resultado": "erro: tempo esgotado"},
    }
    corpo = bi.montar_pedido(caso, CONFIG, {}, "m")
    assert "tools" not in corpo
    assert corpo["messages"][-2]["tool_calls"][0]["function"]["name"] == "clima"
    assert corpo["messages"][-1] == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": "erro: tempo esgotado",
    }


def test_esquema_vai_como_saida_estruturada():
    caso = {"id": "x", "bateria": "F1", "fala": "x", "esquema": {"type": "object"}}
    assert bi.montar_pedido(caso, CONFIG, {}, "m")["structured_outputs"] == {
        "json": {"type": "object"}
    }


def test_rodar_grava_texto_uso_e_tempos(tmp_path):
    pedidos = []
    casos = [{"id": "a", "bateria": "F1", "estrato": "texto", "fala": "Oi"}]
    condicoes = {"A2": {"geracao": {"temperature": 0.7}, "seeds": [1, 2]}}
    respostas = asyncio.run(
        bi.rodar(
            casos,
            "A2",
            "http://x/v1",
            tmp_path / "s.jsonl",
            CONFIG,
            _transporte([_texto("Olá!"), _texto("Oi!")], pedidos),
            condicoes,
        )
    )
    assert [r.texto for r in respostas] == ["Olá!", "Oi!"]
    assert [p["seed"] for p in pedidos] == [1, 2]
    assert pedidos[0]["model"] == "modelo-x" and pedidos[0]["temperature"] == 0.7
    r = respostas[0]
    assert r.finish_reason == "stop" and r.usage["completion_tokens"] == 3
    assert r.ttft_ms is not None and r.tpot_ms is not None and r.erro is None
    assert len((tmp_path / "s.jsonl").read_text().splitlines()) == 2


def test_repetir_e_geracao_da_condicao_b(tmp_path):
    pedidos = []
    casos = [{"id": "d", "bateria": "F1", "estrato": "determinismo", "fala": "x", "repetir": 3}]
    condicoes = {"B": {"geracao": {"max_tokens": 150}, "seeds": [9]}}
    respostas = asyncio.run(
        bi.rodar(
            casos,
            "B",
            "http://x/v1",
            tmp_path / "s.jsonl",
            CONFIG,
            _transporte([_texto("a"), _texto("a"), _texto("a")], pedidos),
            condicoes,
            geracao_extra={"top_k": 20},
        )
    )
    assert len(respostas) == 3
    assert pedidos[0]["top_k"] == 20 and pedidos[0]["max_tokens"] == 150


def test_chamadas_extraidas_e_chamada_no_texto(tmp_path):
    chamada = _sse(
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {"index": 0, "function": {"name": "calcular", "arguments": '{"ex'}}
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'pr": "2+2"}'}}]}}
            ]
        },
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    )
    escapou = _texto("<function=calcular><parameter=expr>2+2</parameter></function>")
    casos = [
        {"id": "f", "bateria": "F1", "estrato": "ferramenta", "fala": "2+2", "ferramentas": True},
        {"id": "g", "bateria": "F1", "estrato": "ferramenta", "fala": "3+3", "ferramentas": True},
    ]
    condicoes = {"A1": {"geracao": {}, "seeds": [1]}}
    a, b = asyncio.run(
        bi.rodar(
            casos,
            "A1",
            "http://x/v1",
            tmp_path / "s.jsonl",
            CONFIG,
            _transporte([chamada, escapou], []),
            condicoes,
        )
    )
    assert a.chamadas == [{"nome": "calcular", "argumentos": '{"expr": "2+2"}'}]
    assert a.finish_reason == "tool_calls" and not a.chamada_no_texto
    assert b.chamadas == [] and b.chamada_no_texto


def test_erro_http_fica_registrado(tmp_path):
    casos = [{"id": "e", "bateria": "F1", "estrato": "texto", "fala": "x"}]
    condicoes = {"A1": {"geracao": {}, "seeds": [1]}}
    (r,) = asyncio.run(
        bi.rodar(
            casos,
            "A1",
            "http://x/v1",
            tmp_path / "s.jsonl",
            CONFIG,
            _transporte([httpx.Response(500)], []),
            condicoes,
        )
    )
    assert r.erro == "HTTPStatusError" and r.texto == ""


def test_degenerada():
    assert bi.degenerada("")
    assert bi.degenerada("eu sei eu sei eu sei eu sei eu sei eu sei eu sei")
    assert not bi.degenerada("O céu é azul porque a luz do sol se espalha no ar.")


def test_resumo_f1():
    casos = [
        {"id": "f1", "estrato": "ferramenta", "gabarito": {"ferramenta": "calcular"}},
        {"id": "j1", "estrato": "json", "esquema": {"required": ["assunto"]}},
        {"id": "d1", "estrato": "determinismo"},
    ]

    def resp(id_, texto="", chamadas=()):
        r = bi.Resposta(id_, "F1", "", "A1", 0, 1, texto=texto, chamadas=list(chamadas))
        return r

    respostas = [
        resp("f1", chamadas=[{"nome": "calcular", "argumentos": "{}"}]),
        resp("j1", '{"assunto": "x"}'),
        resp("d1", "igual"),
        resp("d1", "igual"),
    ]
    r = bi.resumo_f1(respostas, casos)
    assert r["ferramentas_extraidas"] == "1/1" and r["json_validos"] == "1/1"
    assert r["determinismo_identicas"] is True and r["erros"] == 0


def test_condicoes_do_protocolo():
    condicoes = bi.carregar_condicoes()
    assert condicoes["A1"]["geracao"]["temperature"] == 0
    assert condicoes["A2"]["geracao"] == {"temperature": 0.7, "max_tokens": 150}
    assert len(condicoes["A2"]["seeds"]) == 3 and len(condicoes["B"]["seeds"]) == 3
