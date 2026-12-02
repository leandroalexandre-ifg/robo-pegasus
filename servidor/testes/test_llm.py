import asyncio
from types import SimpleNamespace as NS

import pytest

from app.config import carregar_config
from app.pipeline import llm
from app.pipeline.emocao import Emocao


class _Fluxo:
    """Imita o AsyncStream do SDK da OpenAI e registra se foi fechado."""

    def __init__(self, pedacos):
        self._pedacos = pedacos
        self.lidos = 0
        self.fechado = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.fechado = True
        return False

    def __aiter__(self):
        return self._gerar()

    async def _gerar(self):
        for p in self._pedacos:
            self.lidos += 1
            yield p


def _texto(t):
    return NS(choices=[NS(delta=NS(content=t))])


def _chamada(nome, args, id_="c1"):
    funcao = NS(name=nome, arguments=args)
    tool_calls = [NS(index=0, id=id_, function=funcao)]
    return NS(choices=[NS(delta=NS(content=None, tool_calls=tool_calls))])


def _resposta_ferramenta(*chamadas):
    tool_calls = [NS(function=NS(name=n, arguments=a)) for n, a in chamadas]
    return NS(choices=[NS(message=NS(content="", tool_calls=tool_calls or None))])


@pytest.fixture
def cliente(monkeypatch):
    respostas, pedidos = [], []

    async def create(**kwargs):
        pedidos.append(kwargs)
        return respostas.pop(0)

    falso = NS(chat=NS(completions=NS(create=create)))

    async def preparar(config):
        return falso, "modelo-teste"

    monkeypatch.setattr(llm, "_preparar", preparar)
    return respostas, pedidos


def _gerar(modo="paralelo"):
    config = carregar_config({"PEGASUS_EMOCAO_MODO": modo})

    async def coletar():
        return [x async for x in llm.gerar("oi", config)]

    return asyncio.run(coletar())


def _escolher():
    return asyncio.run(llm.escolher_emocao("oi", carregar_config({})))


def test_texto_vai_sem_ferramentas(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Que "), _texto("bom!")]))
    assert _gerar() == ["Que ", "bom!"]
    assert "tools" not in pedidos[0]
    assert pedidos[0]["stream"] is True
    assert pedidos[0]["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}


def test_imitacao_de_chamada_encerra_a_fala_e_fecha_o_fluxo(cliente):
    respostas, _ = cliente
    pedacos = [_texto("Que bom!"), _texto("\n<tool_use>"), _texto('{"name": "x"}')]
    pedacos += [_texto("resto")] * 50
    fluxo = _Fluxo(pedacos)
    respostas.append(fluxo)
    assert "".join(_gerar()) == "Que bom!\n"
    assert fluxo.fechado
    assert fluxo.lidos < len(pedacos)


def test_escolher_emocao_obriga_a_ferramenta(cliente):
    respostas, pedidos = cliente
    respostas.append(_resposta_ferramenta(("definir_emocao", '{"emocao": "triste"}')))
    assert _escolher() == Emocao("triste")
    pedido = pedidos[0]
    assert pedido["tools"][0]["function"]["name"] == "definir_emocao"
    assert pedido["tool_choice"] == {"type": "function", "function": {"name": "definir_emocao"}}
    assert "stream" not in pedido


@pytest.mark.parametrize(
    "chamadas",
    [
        (),
        (("definir_emocao", '{"emocao": "eufórico"}'),),
        (("definir_emocao", "{}"),),
        (("outra", '{"emocao": "feliz"}'),),
    ],
)
def test_escolher_emocao_sem_emocao_valida_devolve_none(cliente, chamadas):
    respostas, _ = cliente
    respostas.append(_resposta_ferramenta(*chamadas))
    assert _escolher() is None


def test_modo_antes_oferece_a_ferramenta_e_pede_a_chamada_no_prompt(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Oi!")]))
    assert _gerar("antes") == ["Oi!"]
    assert pedidos[0]["tools"][0]["function"]["name"] == "definir_emocao"
    assert pedidos[0]["tool_choice"] == "auto"
    assert "definir_emocao" in pedidos[0]["messages"][0]["content"]


def test_modo_paralelo_nao_menciona_a_ferramenta_no_prompt(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Oi!")]))
    _gerar("paralelo")
    assert "definir_emocao" not in pedidos[0]["messages"][0]["content"]


def test_modo_antes_so_ferramenta_pede_a_fala_em_segunda_rodada(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_chamada("definir_emocao", '{"emocao": "triste"}', id_="abc")]))
    respostas.append(_Fluxo([_texto("Sinto "), _texto("muito.")]))
    assert _gerar("antes") == [Emocao("triste"), "Sinto ", "muito."]
    assert len(pedidos) == 2
    segunda = pedidos[1]
    assert "tools" not in segunda and "tool_choice" not in segunda
    assert segunda["messages"][-2]["tool_calls"][0]["id"] == "abc"
    assert segunda["messages"][-1] == {"role": "tool", "tool_call_id": "abc", "content": "ok"}


def test_modo_antes_texto_e_depois_ferramenta_nao_pede_segunda_rodada(cliente):
    respostas, pedidos = cliente
    fim = _chamada("definir_emocao", '{"emocao": "feliz"}')
    respostas.append(_Fluxo([_texto("Que bom!"), fim]))
    assert _gerar("antes") == ["Que bom!", Emocao("feliz")]
    assert len(pedidos) == 1


def test_modo_antes_emocao_invalida_e_ignorada(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_chamada("definir_emocao", '{"emocao": "eufórico"}')]))
    respostas.append(_Fluxo([_texto("Oi.")]))
    assert _gerar("antes") == ["Oi."]
    assert len(pedidos) == 2  # a fala ainda vem, na segunda rodada


def test_historico_entra_antes_da_fala_atual(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Leandro.")]))
    config = carregar_config({"PEGASUS_EMOCAO_MODO": "paralelo"})
    historico = [("Meu nome é Leandro.", "Prazer, Leandro!"), ("Tudo bem?", "Tudo ótimo.")]

    async def coletar():
        return [x async for x in llm.gerar("Qual é o meu nome?", config, historico)]

    asyncio.run(coletar())
    papeis = [(m["role"], m["content"]) for m in pedidos[0]["messages"][1:]]
    assert papeis == [
        ("user", "Meu nome é Leandro."),
        ("assistant", "Prazer, Leandro!"),
        ("user", "Tudo bem?"),
        ("assistant", "Tudo ótimo."),
        ("user", "Qual é o meu nome?"),
    ]


def test_escolher_emocao_tambem_ve_o_historico(cliente):
    respostas, pedidos = cliente
    respostas.append(_resposta_ferramenta(("definir_emocao", '{"emocao": "feliz"}')))
    historico = [("Ganhei!", "Parabéns!")]
    asyncio.run(llm.escolher_emocao("De novo!", carregar_config({}), historico))
    assert [m["content"] for m in pedidos[0]["messages"][1:]] == [
        "Ganhei!",
        "Parabéns!",
        "De novo!",
    ]


def test_cliente_sem_novas_tentativas_e_com_limite(monkeypatch):
    monkeypatch.setattr(llm, "_cliente", None)
    monkeypatch.setattr(llm, "_modelo", None)
    config = carregar_config({"PEGASUS_MODELO": "m", "PEGASUS_LLM_LIMITE_MS": "7000"})
    cliente, _ = asyncio.run(llm._preparar(config))
    assert cliente.max_retries == 0
    assert cliente.timeout.read == 7.0
    assert cliente.timeout.connect == llm.LIMITE_CONEXAO_S


# Ferramentas de rede


@pytest.fixture(autouse=True)
def sem_wikidata(monkeypatch):
    """Por padrão o Wikidata não tem o dado (e nenhum teste vai à rede)."""
    from app.ferramentas import wikidata
    from app.ferramentas.rede import Resultado

    pedidos, respostas = [], []

    async def consultar(pedido):
        pedidos.append(pedido)
        return respostas.pop(0) if respostas else Resultado('{"erro": "sem o dado"}')

    monkeypatch.setattr(wikidata, "wikidata", consultar)
    return pedidos, respostas


def _gerar_com(
    ferramentas="clima,wikipedia,busca_web", modo="paralelo", fala="Quem foi Santos Dumont?"
):
    config = carregar_config({"PEGASUS_EMOCAO_MODO": modo, "PEGASUS_FERRAMENTAS": ferramentas})

    async def coletar():
        return [x async for x in llm.gerar(fala, config)]

    return asyncio.run(coletar())


@pytest.fixture
def vereditos(monkeypatch):
    """Vereditos da conferência de divergência, um por chamada (padrão: concordam)."""
    pedidos, respostas = [], []

    async def conferir(pergunta, termos, busca, config):
        pedidos.append((pergunta, termos, busca.texto))
        return respostas.pop(0) if respostas else None

    monkeypatch.setattr(llm, "conferir", conferir)
    return pedidos, respostas


@pytest.fixture
def consultas(monkeypatch, vereditos):
    from app import ferramentas

    feitas, respostas = [], []

    async def executar(chamadas, config):
        feitas.append(chamadas)
        return respostas.pop(0)

    monkeypatch.setattr(ferramentas, "executar", executar)
    return feitas, respostas


def _consulta(nome="wikipedia", ok=True, fonte="a Wikipédia", texto="Verbete X: dados."):
    from app.ferramentas import Consulta

    return Consulta(nome, ok, texto, fonte if ok else None, 300)


def test_ferramentas_oferecidas_e_prompt(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Oi!")]))
    assert _gerar_com() == ["Oi!"]
    nomes = [t["function"]["name"] for t in pedidos[0]["tools"]]
    assert nomes == ["clima", "wikipedia", "busca_web"]
    assert "ferramentas" in pedidos[0]["messages"][0]["content"]


def test_so_data_hora_nao_oferece_ferramentas(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Oi!")]))
    _gerar_com("data_hora")
    assert "tools" not in pedidos[0]


def test_chamada_de_rede_espera_consulta_e_nao_cita_a_fonte(cliente, consultas):
    from app.ferramentas import Consulta, Espera

    respostas, pedidos = cliente
    feitas, resultados = consultas
    resultados.append([_consulta()])
    respostas.append(_Fluxo([_chamada("wikipedia", '{"assunto": "Santos Dumont"}', id_="w1")]))
    respostas.append(_Fluxo([_texto("Ele foi"), _texto(" um inventor.")]))
    itens = _gerar_com()
    assert itens[0] == Espera("wikipedia")
    assert isinstance(itens[1], Consulta)
    assert itens[2:] == ["Ele foi", " um inventor."]
    assert feitas == [[("wikipedia", '{"assunto": "Santos Dumont"}')]]
    segunda = pedidos[1]
    assert "tools" not in segunda
    assert "continue_final_message" not in segunda["extra_body"]
    assert segunda["messages"][-1]["role"] == "tool"
    assert segunda["messages"][-1]["tool_call_id"] == "w1"


def test_falha_na_consulta_nao_cita(cliente, consultas):
    respostas, pedidos = cliente
    consultas[1].append([_consulta(ok=False, texto='{"erro": "consulta indisponível agora"}')])
    respostas.append(_Fluxo([_chamada("clima", "{}")]))
    respostas.append(_Fluxo([_texto("Não consegui ver o tempo agora.")]))
    textos = [x for x in _gerar_com() if isinstance(x, str)]
    assert textos == ["Não consegui ver o tempo agora."]
    assert "continue_final_message" not in pedidos[1]["extra_body"]


def test_ferramenta_desligada_nao_e_executada(cliente, consultas):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_chamada("busca_web", '{"consulta": "x"}')]))
    respostas.append(_Fluxo([_texto("Não consigo buscar isso.")]))
    itens = _gerar_com("clima")
    assert itens == ["Não consigo buscar isso."]  # sem Espera nem Consulta
    assert consultas[0] == []
    assert pedidos[1]["messages"][-1]["content"] == '{"erro": "ferramenta indisponível"}'
    assert "tools" not in pedidos[1]


def test_modo_antes_emocao_e_consulta_na_mesma_rodada(cliente, consultas):
    from app.ferramentas import Espera

    respostas, pedidos = cliente
    consultas[1].append([_consulta("clima", fonte="a previsão do tempo")])
    chamadas = [
        NS(index=0, id="e", function=NS(name="definir_emocao", arguments='{"emocao": "feliz"}')),
        NS(index=1, id="c", function=NS(name="clima", arguments="{}")),
    ]
    respostas.append(_Fluxo([NS(choices=[NS(delta=NS(content=None, tool_calls=chamadas))])]))
    respostas.append(_Fluxo([_texto(" faz sol.")]))
    itens = _gerar_com(modo="antes")
    assert Espera("clima") in itens and Emocao("feliz") in itens
    assert [x for x in itens if isinstance(x, str)] == [" faz sol."]
    ferramentas = [m for m in pedidos[1]["messages"] if m["role"] == "tool"]
    assert [m["content"] for m in ferramentas] == ["ok", "Verbete X: dados."]


def test_texto_antes_da_chamada_de_rede_volta_ao_modelo(cliente, consultas):
    respostas, pedidos = cliente
    consultas[1].append([_consulta("busca_web", fonte="uma busca na internet")])
    respostas.append(_Fluxo([_texto("Vou verificar."), _chamada("busca_web", "{}")]))
    respostas.append(_Fluxo([_texto(" foi 2 a 1.")]))
    itens = _gerar_com()
    assert [x for x in itens if isinstance(x, str)] == [
        "Vou verificar.",
        " foi 2 a 1.",
    ]
    chamada = pedidos[1]["messages"][-2]
    assert chamada["content"] == "Vou verificar." and chamada["tool_calls"]


def test_pergunta_recente_obriga_a_busca(cliente, consultas):
    respostas, pedidos = cliente
    consultas[1].append([_consulta("busca_web", fonte="uma busca na internet")])
    respostas.append(_Fluxo([_chamada("busca_web", '{"consulta": "presidente da França"}')]))
    respostas.append(_Fluxo([_texto(" é Fulano.")]))
    _gerar_com(fala="Quem é o atual presidente da França?")
    assert pedidos[0]["tool_choice"] == {"type": "function", "function": {"name": "busca_web"}}
    assert [t["function"]["name"] for t in pedidos[0]["tools"]] == [
        "clima",
        "wikipedia",
        "busca_web",
    ]
    assert "tools" not in pedidos[1]


def test_pergunta_sem_termo_de_atualidade_deixa_a_escolha(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Oi!")]))
    _gerar_com(fala="Me conta sobre você.")
    assert pedidos[0]["tool_choice"] == "auto"


def test_sem_busca_ligada_nao_obriga(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Oi!")]))
    _gerar_com("clima,wikipedia", fala="Quem é o atual presidente da França?")
    assert pedidos[0]["tool_choice"] == "auto"


def _busca_e_resposta(cliente, consultas, *textos):
    respostas, _ = cliente
    consultas[1].append([_consulta("busca_web", fonte="uma busca na internet", texto="R1. R2.")])
    respostas.append(_Fluxo([_chamada("busca_web", '{"consulta": "dólar hoje"}')]))
    respostas.append(_Fluxo([_texto(t) for t in textos]))


def test_resultados_divergentes_nao_sao_afirmados(cliente, consultas, vereditos):
    from app.ferramentas import FALA_DIVERGENTE, Divergencia

    _busca_e_resposta(cliente, consultas, " o dólar está a", " cinco reais.")
    vereditos[1].append(Divergencia())
    itens = _gerar_com(fala="Qual é a cotação do dólar hoje?")
    assert Divergencia() in itens
    assert [x for x in itens if isinstance(x, str)] == [FALA_DIVERGENTE]
    assert vereditos[0] == [("Qual é a cotação do dólar hoje?", "dólar hoje", "R1. R2.")]


def test_sem_conferencia_conclusiva_a_resposta_e_do_llm(cliente, consultas, vereditos):
    from app.ferramentas import Divergencia

    _busca_e_resposta(cliente, consultas, " o dólar está a", " cinco reais.")
    itens = _gerar_com(fala="Qual é a cotação do dólar hoje?")
    assert Divergencia() not in itens
    textos = [x for x in itens if isinstance(x, str)]
    assert textos == [" o dólar está a", " cinco reais."]


def test_falha_na_conferencia_segue_a_resposta(cliente, consultas, monkeypatch):
    async def falha(*_):
        raise TimeoutError

    monkeypatch.setattr(llm, "conferir", falha)
    _busca_e_resposta(cliente, consultas, " cinco reais.")
    textos = [x for x in _gerar_com(fala="Qual é a cotação do dólar hoje?") if isinstance(x, str)]
    assert textos == [" cinco reais."]


def test_wikipedia_nao_e_conferida(cliente, consultas, vereditos):
    respostas, _ = cliente
    consultas[1].append([_consulta()])
    respostas.append(_Fluxo([_chamada("wikipedia", '{"assunto": "x"}')]))
    respostas.append(_Fluxo([_texto(" ele foi.")]))
    _gerar_com()
    assert vereditos[0] == []


def test_wikipedia_desempata_e_a_fala_usa_so_ela(cliente, consultas, vereditos):
    respostas, pedidos = cliente
    _busca_e_resposta(cliente, consultas, " é Fulano.")
    wiki = _consulta(texto="Verbete: o presidente é Fulano.")
    vereditos[1].append(llm._Desempate(wiki, "R1. R2."))
    respostas.append(_Fluxo([_texto(" o presidente é Fulano.")]))
    itens = _gerar_com(fala="Quem é o atual presidente da França?")
    assert wiki in itens  # vai para o registro do turno
    textos = [x for x in itens if isinstance(x, str)]
    assert textos == [" o presidente é Fulano."]
    ferramenta = [m for m in pedidos[-1]["messages"] if m["role"] == "tool"]
    assert [m["content"] for m in ferramenta] == ["Verbete: o presidente é Fulano."]


def test_fontes_concordantes_a_fala_e_a_resposta_extraida(cliente, consultas, vereditos):
    _busca_e_resposta(cliente, consultas, " é Dorival Júnior.")
    vereditos[1].append(llm._Consenso("O técnico é Ancelotti."))
    itens = _gerar_com(fala="Quem é o atual técnico da seleção?")
    textos = [x for x in itens if isinstance(x, str)]
    assert textos == ["O técnico é Ancelotti."]


def _extracao(cliente, *jsons):
    respostas, pedidos = cliente
    for j in jsons:
        respostas.append(NS(choices=[NS(message=NS(content=j))]))
    return pedidos


def _busca(dominios=("a.com", "b.com", "c.com")):
    from app.ferramentas import Consulta

    return Consulta(
        "busca_web", True, "1. … 2. … 3. …", "uma busca", 300, {"dominios": list(dominios)}
    )


def _conferir(config_extra=None, busca=None):
    config = carregar_config({"PEGASUS_FERRAMENTAS": TODAS} | (config_extra or {}))
    return asyncio.run(
        llm.conferir("Quem é o presidente?", "presidente", busca or _busca(), config)
    )


@pytest.fixture
def wikipedia(monkeypatch):
    from app import ferramentas

    pedidas, resposta = [], [_consulta(texto="Verbete: Fulano é o presidente.")]

    async def consultar(nome, argumentos, config):
        pedidas.append((nome, argumentos))
        return resposta[0]

    monkeypatch.setattr(ferramentas, "_consultar", consultar)
    return pedidas, resposta


def test_extracao_com_saida_restrita_e_fontes_concordantes(cliente, wikipedia):
    pedidos = _extracao(
        cliente,
        '{"respostas": [{"fonte": 1, "resposta": "Emmanuel Macron"}, '
        '{"fonte": 2, "resposta": "Macron"}, {"fonte": 3, "resposta": ""}], "assunto": "x"}',
    )
    assert _conferir() == llm._Consenso("O presidente é Emmanuel Macron.")
    pedido = pedidos[0]
    assert pedido["temperature"] == 0
    assert pedido["extra_body"]["structured_outputs"] == {"json": llm._ESQUEMA_EXTRACAO}
    assert "tools" not in pedido
    assert wikipedia[0] == []


def test_uma_fonte_so_nao_diverge(cliente, wikipedia):
    _extracao(cliente, '{"respostas": [{"fonte": 1, "resposta": "Fulano"}], "assunto": ""}')
    assert _conferir() is None


def test_mesmo_dominio_conta_uma_vez(cliente, wikipedia):
    _extracao(
        cliente,
        '{"respostas": [{"fonte": 1, "resposta": "Fulano"}, {"fonte": 2, "resposta": "Beltrano"}],'
        ' "assunto": ""}',
    )
    assert _conferir(busca=_busca(("a.com", "a.com"))) is None


def test_divergencia_desempatada_pela_wikipedia(cliente, wikipedia):
    _extracao(
        cliente,
        '{"respostas": [{"fonte": 1, "resposta": "Fulano"}, {"fonte": 2, "resposta": "Beltrano"}],'
        ' "assunto": "Presidente da França"}',
        '{"respostas": [{"fonte": 1, "resposta": "Fulano de Tal"}], "assunto": ""}',
    )
    veredito = _conferir()
    assert isinstance(veredito, llm._Desempate)
    assert veredito.wikipedia == wikipedia[1][0]
    assert wikipedia[0] == [("wikipedia", '{"assunto": "Presidente da França"}')]


def test_wikipedia_que_nao_coincide_mantem_a_divergencia(cliente, wikipedia):
    from app.ferramentas import Divergencia

    _extracao(
        cliente,
        '{"respostas": [{"fonte": 1, "resposta": "Fulano"}, {"fonte": 2, "resposta": "Beltrano"}],'
        ' "assunto": "x"}',
        '{"respostas": [{"fonte": 1, "resposta": "Sicrano"}], "assunto": ""}',
    )
    assert _conferir() == Divergencia()


def test_sem_wikipedia_ligada_a_divergencia_vale(cliente, wikipedia):
    from app.ferramentas import Divergencia

    _extracao(
        cliente,
        '{"respostas": [{"fonte": 1, "resposta": "5,41"}, {"fonte": 2, "resposta": "5,43"}],'
        ' "assunto": "x"}',
    )
    assert _conferir({"PEGASUS_FERRAMENTAS": "busca_web"}) == Divergencia()
    assert wikipedia[0] == []


# Regras do servidor (app/pipeline/regras.py)

TODAS = "clima,wikipedia,busca_web,calcular"


def test_conta_obriga_calcular_e_o_servidor_monta_a_fala(cliente, consultas):
    respostas, pedidos = cliente
    feitas, resultado = consultas
    texto = '{"expressao": "7 * 8", "resultado": "56"}'
    resultado.append([_consulta("calcular", fonte=None, texto=texto)])
    respostas.append(_Fluxo([_chamada("calcular", '{"expressao": "7 * 8"}')]))
    itens = _gerar_com(TODAS, fala="Quanto é sete vezes oito?")
    assert pedidos[0]["tool_choice"] == {"type": "function", "function": {"name": "calcular"}}
    assert "calcular" in pedidos[0]["messages"][0]["content"]
    assert feitas == [[("calcular", '{"expressao": "7 * 8"}')]]
    assert len(pedidos) == 1  # sem a segunda requisição: o 9B erra os números por extenso
    assert [x for x in itens if isinstance(x, str)] == ["7 vezes 8 dá 56."]


def test_conta_que_falhou_volta_ao_llm(cliente, consultas):
    respostas, pedidos = cliente
    erro = '{"erro": "não consegui calcular: divisão por zero"}'
    consultas[1].append([_consulta("calcular", ok=False, texto=erro)])
    respostas.append(_Fluxo([_chamada("calcular", '{"expressao": "1 / 0"}')]))
    respostas.append(_Fluxo([_texto("Não dá para dividir por zero.")]))
    itens = _gerar_com(TODAS, fala="Quanto é um dividido por zero?")
    assert len(pedidos) == 2
    assert [x for x in itens if isinstance(x, str)] == ["Não dá para dividir por zero."]


@pytest.mark.parametrize(
    ("args", "fala", "historico", "esperado"),
    [
        ('{"cidade": "São Paulo"}', "Vai chover amanhã?", (), "{}"),
        ('{"cidade": "Curitiba"}', "Vai fazer frio em Curitiba?", (), '{"cidade": "Curitiba"}'),
        ('{"cidade": "Goiânia"}', "vai chover em goiania?", (), '{"cidade": "Goiânia"}'),
        ('{"cidade": "Lisboa"}', "E amanhã?", (("E em Lisboa?", "Sol."),), '{"cidade": "Lisboa"}'),
        ("{}", "Vai chover?", (), "{}"),
    ],
)
def test_clima_so_com_cidade_dita(args, fala, historico, esperado):
    assert llm._cidade_dita(args, fala, historico) == esperado


def test_clima_com_dados_tem_a_fala_montada_pelo_servidor(cliente, consultas):
    from test_clima_fala import DADOS  # testes/ entra no sys.path pelo pytest

    from app.ferramentas import Consulta

    respostas, pedidos = cliente
    consulta = Consulta("clima", True, "DADOS", "a previsão do tempo", 300, DADOS)
    consultas[1].append([consulta])
    respostas.append(_Fluxo([_chamada("clima", "{}")]))
    itens = _gerar_com(TODAS, fala="Vai chover amanhã?")
    assert len(pedidos) == 1  # sem a segunda requisição
    assert [x for x in itens if isinstance(x, str)] == [
        "Amanhã em Goiânia deve chover: a chance de chuva é de 97%, com trovoadas."
    ]


def test_clima_obrigatorio_descarta_cidade_inventada(cliente, consultas):
    respostas, pedidos = cliente
    feitas, resultado = consultas
    resultado.append([_consulta("clima", fonte="a previsão do tempo")])
    respostas.append(_Fluxo([_chamada("clima", '{"cidade": "São Paulo"}')]))
    respostas.append(_Fluxo([_texto(" não vai chover.")]))
    _gerar_com(TODAS, fala="Vai chover amanhã?")
    assert feitas == [[("clima", "{}")]]


def test_clima_obrigatorio(cliente, consultas):
    respostas, pedidos = cliente
    consultas[1].append([_consulta("clima", fonte="a previsão do tempo")])
    respostas.append(_Fluxo([_chamada("clima", "{}")]))
    respostas.append(_Fluxo([_texto(" não vai chover.")]))
    _gerar_com(TODAS, fala="Vai chover amanhã?")
    assert pedidos[0]["tool_choice"] == {"type": "function", "function": {"name": "clima"}}


def test_regra_sem_a_ferramenta_ligada_deixa_a_escolha(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Cinquenta e seis.")]))
    _gerar_com("wikipedia", fala="Quanto é sete vezes oito?")
    assert pedidos[0]["tool_choice"] == "auto"


def test_fala_emocional_vai_sem_ferramentas_e_triste(cliente):
    respostas, pedidos = cliente
    respostas.append(_Fluxo([_texto("Sinto muito pelo seu cachorro.")]))
    itens = _gerar_com(TODAS, fala="O meu cachorro morreu ontem.")
    assert itens[0] == Emocao("triste")
    assert "tools" not in pedidos[0]
    fala = pedidos[0]["messages"][-1]["content"]
    assert llm.ACOLHER in fala and fala.endswith("O meu cachorro morreu ontem.")
    assert (
        pedidos[0]["messages"][0]["content"]
        == llm._prompt_da_fala(
            carregar_config({"PEGASUS_FERRAMENTAS": TODAS, "PEGASUS_EMOCAO_MODO": "paralelo"})
        )[0]
    )


def test_piada_sai_da_lista_sem_o_llm(cliente):
    from app.persona import piadas

    _, pedidos = cliente
    itens = _gerar_com(TODAS, fala="Me conta uma piada!")
    assert pedidos == []
    assert itens[0] == Emocao("feliz")
    assert itens[1] in piadas.ler()["piadas"]


def test_curiosidade_sai_da_lista_sem_o_llm(cliente):
    from app.persona import piadas

    _, pedidos = cliente
    itens = _gerar_com(TODAS, fala="Me conta uma curiosidade.")
    assert pedidos == []
    assert itens == [Emocao("surpreso"), itens[1]]
    assert itens[1] in piadas.ler()["curiosidades"]


# Cargos pelo Wikidata


def test_cargo_respondido_pelo_wikidata_sem_o_llm(cliente, sem_wikidata):
    from app.ferramentas import Consulta, Espera
    from app.ferramentas.rede import Resultado

    respostas, pedidos = cliente
    fala = "O prefeito de Goiânia é Sandro Mabel."
    sem_wikidata[1].append(Resultado("{}", "a Wikipédia", {"fala": fala}))
    itens = _gerar_com(fala="Quem é o atual prefeito de Goiânia?")
    assert itens[0] == Espera("wikidata")
    assert isinstance(itens[1], Consulta) and itens[1].nome == "wikidata" and itens[1].ok
    assert itens[2:] == [fala]
    assert pedidos == []  # nenhuma requisição ao LLM
    assert sem_wikidata[0][0].lugar == "Goiânia"


def test_cargo_sem_o_dado_vai_para_a_busca(cliente, consultas, sem_wikidata):
    from app.ferramentas import Consulta, Espera

    respostas, pedidos = cliente
    consultas[1].append([_consulta("busca_web", fonte="uma busca na internet")])
    respostas.append(_Fluxo([_chamada("busca_web", '{"consulta": "prefeito de Inhumas"}')]))
    respostas.append(_Fluxo([_texto("O prefeito é Fulano.")]))
    itens = _gerar_com(fala="Quem é o prefeito de Inhumas?")
    assert itens[0] == Espera("wikidata")
    assert itens[1].nome == "wikidata"
    assert pedidos[0]["tool_choice"] == {"type": "function", "function": {"name": "busca_web"}}
    assert [x for x in itens if isinstance(x, str)] == ["O prefeito é Fulano."]
    assert [x.nome for x in itens if isinstance(x, Consulta)] == ["wikidata", "busca_web"]


def test_falha_do_wikidata_vai_para_a_busca(cliente, consultas, monkeypatch):
    from app.ferramentas import wikidata

    async def lento(_):
        await asyncio.sleep(5)

    monkeypatch.setattr(wikidata, "wikidata", lento)
    respostas, _ = cliente
    consultas[1].append([_consulta("busca_web", fonte="uma busca na internet")])
    respostas.append(_Fluxo([_chamada("busca_web", "{}")]))
    respostas.append(_Fluxo([_texto("É Fulano.")]))
    config = carregar_config({"PEGASUS_FERRAMENTAS": TODAS, "PEGASUS_WIKIPEDIA_LIMITE_MS": "50"})

    async def coletar():
        return [x async for x in llm.gerar("quem é o prefeito de Goiânia?", config)]

    itens = asyncio.run(coletar())
    from app.ferramentas import Consulta

    [wd] = [x for x in itens if isinstance(x, Consulta) and x.nome == "wikidata"]
    assert not wd.ok and wd.ms < 1000
    assert itens[-1] == "É Fulano."


def test_sem_wikipedia_ligada_nao_consulta_o_wikidata(cliente, sem_wikidata):
    respostas, _ = cliente
    respostas.append(_Fluxo([_texto("Não sei.")]))
    _gerar_com("clima", fala="Quem é o prefeito de Goiânia?")
    assert sem_wikidata[0] == []
