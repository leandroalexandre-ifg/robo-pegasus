"""bateria_isolada: pedido com o prompt real do Pegasus e leitura do fluxo SSE."""

import asyncio
import json

import httpx
import pytest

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
        {"id": "j1", "estrato": "json", "esquema": {"type": "object", "required": ["assunto"]}},
        {"id": "d1", "estrato": "determinismo"},
    ]

    # Mudança (4º parecer): Resposta ganhou o id da execução e o JSON passa pela
    # validação completa do esquema em classificar().
    def resp(id_, texto="", chamadas=(), vez=0):
        r = bi.Resposta("E", id_, "F1", "", "A1", 0, 1, vez, texto=texto, chamadas=list(chamadas))
        r.completa = True
        classificar = {c["id"]: c for c in casos}[id_]
        bi.classificar(r, classificar)
        return r

    respostas = [
        resp("f1", chamadas=[{"nome": "calcular", "argumentos": "{}"}]),
        resp("j1", '{"assunto": "x"}'),
        resp("d1", "igual"),
        resp("d1", "igual", vez=1),
    ]
    r = bi.resumo_f1(respostas, casos)
    assert r["ferramentas_extraidas"] == "1/1" and r["json_validos"] == "1/1"
    assert r["determinismo"] == {"deterministica": True, "variaveis": []}
    assert r["nao_pontuaveis"] == {"infraestrutura": 0, "duble": 0}


def test_condicoes_do_protocolo():
    condicoes = bi.carregar_condicoes()
    assert condicoes["A1"]["geracao"]["temperature"] == 0
    assert condicoes["A2"]["geracao"] == {"temperature": 0.7, "max_tokens": 150}
    assert len(condicoes["A2"]["seeds"]) == 3 and len(condicoes["B"]["seeds"]) == 3


# --- 4º parecer ------------------------------------------------------------------------

ESQUEMA = {
    "type": "object",
    "required": ["respostas", "assunto"],
    "properties": {
        "assunto": {"type": "string", "maxLength": 10},
        "respostas": {
            "type": "array",
            "maxItems": 2,
            "items": {
                "type": "object",
                "required": ["fonte", "resposta"],
                "properties": {"fonte": {"type": "integer"}, "resposta": {"type": "string"}},
            },
        },
    },
}


@pytest.mark.parametrize(
    ("texto", "valido"),
    [
        ('{"assunto": "Lua", "respostas": [{"fonte": 1, "resposta": "1969"}]}', True),
        ('{"assunto": "Lua"}', False),  # sem campo obrigatório
        ('{"assunto": "Lua", "respostas": [{"fonte": "1", "resposta": "x"}]}', False),  # tipo
        ('{"assunto": "um assunto longo demais", "respostas": []}', False),  # maxLength
        ('{"assunto": "x", "respostas": [{}, {}, {}]}', False),  # maxItems e itens
        ('{"assunto": "Lua", "respostas": [', False),  # JSON cortado
    ],
)
def test_json_validado_contra_o_esquema_inteiro(texto, valido):
    ok, erro = bi.validar_json(texto, ESQUEMA)
    assert ok is valido and (erro is None) is valido


def _um(tmp_path, resposta, caso=None, **kw):
    caso = caso or {"id": "a", "bateria": "F1", "estrato": "texto", "fala": "Oi"}
    condicoes = {"A1": {"geracao": {"temperature": 0}, "seeds": [7]}}
    (r,) = asyncio.run(
        bi.rodar(
            [caso],
            "A1",
            "http://x/v1",
            tmp_path / "s.jsonl",
            CONFIG,
            _transporte([resposta], []),
            condicoes,
            execucao="EXEC1",
            **kw,
        )
    )
    return r


def test_fluxo_sem_done_e_incompleto_e_nao_penaliza(tmp_path):
    corpo = "".join(
        f"data: {json.dumps(p)}\n\n" for p in ({"choices": [{"delta": {"content": "Olá, tudo"}}]},)
    )
    r = _um(tmp_path, httpx.Response(200, text=corpo))
    assert not r.completa and r.erro == "fluxo_incompleto"
    assert r.origem_falha == "infraestrutura" and r.pontuavel is False


def test_fluxo_com_done_mas_sem_finish_reason_e_incompleto(tmp_path):
    r = _um(tmp_path, _sse({"choices": [{"delta": {"content": "Oi"}}]}))
    assert not r.completa and r.erro == "fluxo_incompleto"


def test_identificadores_e_geracao_efetiva(tmp_path):
    r = _um(tmp_path, _texto("Oi!"))
    assert r.execucao == "EXEC1" and r.item == "EXEC1:a:7:0:0"
    assert r.geracao == {"temperature": 0, "seed": 7}
    [linha] = bi.ler_resultados(tmp_path / "s.jsonl")
    assert linha["item"] == "EXEC1:a:7:0:0" and linha["geracao"]["seed"] == 7
    manifesto = json.loads((tmp_path / "s.manifesto.json").read_text())
    assert manifesto["execucao"] == "EXEC1" and manifesto["seeds"] == [7]
    assert manifesto["agora_fixo"] == bi.AGORA_FIXO and len(manifesto["sha256_casos"]) == 64


def test_saida_existente_e_recusada(tmp_path):
    (tmp_path / "s.jsonl").write_text("")
    with pytest.raises(bi.SaidaExistente):
        _um(tmp_path, _texto("Oi!"))


def test_leitura_recusa_execucoes_misturadas_e_itens_repetidos(tmp_path):
    a = {"execucao": "E1", "item": "E1:a:1:0:0"}
    b = {"execucao": "E2", "item": "E2:a:1:0:0"}
    misturada = tmp_path / "m.jsonl"
    misturada.write_text(json.dumps(a) + "\n" + json.dumps(b) + "\n")
    with pytest.raises(ValueError, match="misturadas"):
        bi.ler_resultados(misturada)
    repetida = tmp_path / "r.jsonl"
    repetida.write_text(json.dumps(a) + "\n" + json.dumps(a) + "\n")
    with pytest.raises(ValueError, match="repetidos"):
        bi.ler_resultados(repetida)


def test_agora_fixo_deixa_o_pedido_igual_em_execucoes_diferentes():
    caso = {"id": "x", "bateria": "F1", "fala": "Que dia é hoje?"}
    a = bi.montar_pedido(caso, CONFIG, {}, "m")
    b = bi.montar_pedido(caso, CONFIG, {}, "m")
    assert a == b
    assert "[agora:" in a["messages"][-1]["content"]


def test_duble_sem_gravacao_nao_penaliza_o_modelo(tmp_path):
    caso = {
        "id": "d",
        "bateria": "I3",
        "estrato": "retorno_erro",
        "fala": "Vai chover?",
        "retorno_ferramenta": {"nome": "clima", "resultado": bi.MARCA_DUBLE_SEM_GRAVACAO},
    }
    r = _um(tmp_path, _texto("Não sei."), caso)
    assert r.origem_falha == "duble" and r.pontuavel is False


@pytest.mark.parametrize(
    ("esperada", "chamadas", "origem"),
    [
        ("clima", [{"nome": "wikipedia", "argumentos": "{}"}], "modelo"),
        ("clima", [], "modelo"),
        ("", [{"nome": "clima", "argumentos": "{}"}], "modelo"),
        ("clima", [{"nome": "clima", "argumentos": "{}"}], None),
    ],
)
def test_classificacao_da_ferramenta(esperada, chamadas, origem):
    r = bi.Resposta("E", "c", "I3", "clima", "A1", 0, 1, chamadas=chamadas)
    r.completa = True
    bi.classificar(r, {"gabarito": {"ferramenta": esperada}})
    assert r.origem_falha == origem and r.pontuavel


def test_determinismo_aponta_os_casos_variaveis():
    rs = [
        bi.Resposta("E", "d", "F1", "determinismo", "A1", 0, 1, v, texto=t)
        for v, t in enumerate(["a", "a", "b"])
    ]
    assert bi.determinismo(rs) == {"deterministica": False, "variaveis": ["d:1"]}


# --- 5º parecer: argumentos das chamadas ----------------------------------------------------

CLIMA = [
    {
        "type": "function",
        "function": {
            "name": "clima",
            "parameters": {
                "type": "object",
                "properties": {"cidade": {"type": "string"}, "dia": {"type": "string"}},
                "required": ["cidade"],
            },
        },
    }
]


@pytest.mark.parametrize(
    ("argumentos", "valido", "erro"),
    [
        ('{"cidade": "Goiânia"}', True, None),
        ('{"cidade": "  goiânia "}', True, None),  # caixa e espaços não contam
        ('{"cidade": "Anápolis"}', False, "cidade"),
        ("{}", False, "esquema"),  # falta o obrigatório
        ('{"cidade": 3}', False, "esquema"),
        ("{cidade", False, "JSON"),
        ("[]", False, "objeto"),
    ],
)
def test_argumentos_validados(argumentos, valido, erro):
    ok, motivo = bi.validar_argumentos(
        {"nome": "clima", "argumentos": argumentos}, CLIMA, {"cidade": "Goiânia"}
    )
    assert ok is valido and (erro is None or erro in motivo)


def test_ferramenta_nao_oferecida_e_invalida():
    ok, motivo = bi.validar_argumentos({"nome": "busca_web", "argumentos": "{}"}, CLIMA, None)
    assert not ok and "não oferecida" in motivo


def test_argumentos_errados_sao_falha_do_modelo_e_nao_contam_na_f1():
    caso = {
        "id": "F1-x",
        "estrato": "ferramenta",
        "gabarito": {"ferramenta": "clima", "argumentos": {"cidade": "Goiânia"}},
    }
    r = bi.Resposta("E", "F1-x", "F1", "ferramenta", "A", 0, None)
    r.chamadas = [{"nome": "clima", "argumentos": '{"cidade": "Anápolis"}'}]
    bi.classificar(r, caso, CLIMA)
    assert r.origem_falha == "modelo" and r.argumentos_validos is False
    assert bi.resumo_f1([r], [caso])["ferramentas_extraidas"] == "0/1"
