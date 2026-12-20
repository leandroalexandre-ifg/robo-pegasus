"""Instrumentação da execução do turno (seleção do LLM, E2 §7.1)."""

import asyncio
from types import SimpleNamespace as NS

import numpy as np
import pytest

from app.config import carregar_config
from app.pipeline import execucao, llm, stt, tts, turno
from app.pipeline.execucao import Execucao

SEM_SENTIDO = {"PEGASUS_EMOCAO_MODO": "paralelo", "PEGASUS_SENTIDO_MODELO": ""}


# --- Execucao, sem o resto do pipeline -------------------------------------------------


def _exec(regra="livre", **chamadas):
    e = Execucao(regra_inicial=regra)
    for finalidade, resultado in chamadas.items():
        e.chamada(finalidade).fim(resultado)
    return e


@pytest.mark.parametrize(
    ("regra", "componentes", "caminho"),
    [
        ("bloqueio_palavrao", [], "seguranca:palavrao"),
        ("crise", [], "seguranca:crise"),
        ("identidade", [], "regra:identidade"),
        ("transparencia", [], "regra:transparencia"),
        ("conhecimento", [], "conhecimento"),
        ("visao", [], "visao"),
        ("emocional", [], "emocional"),
        ("livre", [], "livre"),
        ("livre", [("ferramenta:busca_web", "ok")], "ferramenta"),
        ("clima", [("ferramenta:clima", "ok")], "ferramenta"),
        ("", [], "nenhum"),
    ],
)
def test_caminho_principal(regra, componentes, caminho):
    e = Execucao(regra_inicial=regra)
    for nome, resultado in componentes:
        e.componente(nome, resultado)
    assert e.caminho_principal() == caminho


def test_so_auxiliares_exige_pelo_menos_uma_chamada():
    sem = _exec("identidade")
    sem.origens.append("deterministica")
    assert sem.indicadores() == {"sem_chamada_llm": True, "so_auxiliares": False}
    com = _exec("identidade", emocao="ok")
    com.origens.append("deterministica")
    assert com.indicadores() == {"sem_chamada_llm": False, "so_auxiliares": True}


def test_resposta_do_llm_nao_e_so_auxiliar():
    e = _exec("livre", emocao="ok")
    e.chamada("resposta").fim("ok")
    e.origens.append("llm")
    assert e.indicadores()["so_auxiliares"] is False
    assert e.resultado(frases=1, tipo="turno")["origem_texto"] == "llm"


def test_origem_sem_frases_e_nenhuma():
    assert _exec().resultado(frases=0, tipo="sem_fala")["origem_texto"] == "nenhuma"


def test_falha_total_e_parcial():
    e = _exec("livre")
    assert e.resultado(frases=0, tipo="falha")["falha"] == "total"
    reserva = _exec("livre", resposta="ok")
    r = reserva.resultado(frases=1, tipo="turno", reserva=True)
    assert (r["falha"], r["falha_componente"]) == ("total", "llm:resposta")
    parcial = _exec("livre", resposta="ok")
    parcial.componente("ferramenta:busca_web", "erro")
    parcial.origens.append("llm")
    r = parcial.resultado(frases=1, tipo="turno")
    assert (r["falha"], r["falha_componente"]) == ("parcial", "ferramenta:busca_web")
    emocao = _exec("livre", resposta="ok")
    emocao.componente("emocao", "atrasada")
    assert emocao.resultado(frases=1, tipo="turno")["falha"] == "parcial"
    invalida = _exec("livre", resposta="ok")
    invalida.componente("emocao", "invalida")
    r = invalida.resultado(frases=1, tipo="turno")
    assert (r["falha"], r["falha_componente"]) == ("parcial", "emocao")
    ok = _exec("livre", resposta="ok", emocao="ok")
    assert ok.resultado(frases=1, tipo="turno")["falha"] is None


def test_corte_so_conta_se_a_geracao_foi_interrompida():
    cortou = _exec("livre", resposta="cancelada")
    cortou.modificar("corte_frases")
    assert cortou.resultado(frases=2, tipo="turno")["modificado"] == ["corte_frases"]
    terminou = _exec("livre", resposta="ok")
    terminou.modificar("corte_frases")
    assert terminou.resultado(frases=2, tipo="turno")["modificado"] is False


def test_interrompido_marca_o_resultado():
    r = _exec().resultado(frases=1, tipo="interrompido")
    assert r["interrompido"] is True


def test_chamada_sem_fim_fica_pendente_e_sem_tokens():
    # Mudança de expectativa (4º parecer): uma chamada que ainda não terminou quando o
    # turno é registrado não foi cancelada; ela fica "pendente", e os tokens ausentes
    # ficam None (nunca 0).
    e = Execucao()
    e.chamada("emocao", fluxo=False)
    [c] = e.resumo(frases=0, tipo="previa_cancelada")["componentes"]
    assert c["resultado"] == "pendente"
    assert (c["prompt_tokens"], c["completion_tokens"], c["ttft_ms"]) == (None, None, None)


def test_cancelada_sem_usage_tem_tokens_ausentes():
    e = Execucao()
    e.chamada("resposta").fim("cancelada")
    [c] = e.resumo(frases=0, tipo="interrompido")["componentes"]
    assert c["resultado"] == "cancelada"
    assert c["prompt_tokens"] is None and c["completion_tokens"] is None


def test_origem_pela_frase_entregue_e_nao_pelo_texto_anterior():
    e = Execucao(regra_inicial="livre")
    c = e.chamada("segunda_rodada")
    c.texto("O placar foi ")
    c.texto("2 a 1")
    # O começo da geração foi descartado (consenso): a fala montada no servidor não é
    # do LLM, embora o LLM tenha gerado texto antes.
    c.descartar()
    assert e.origem_da_frase("O jogo terminou 2 a 1.") == "deterministica"
    r = e.chamada("resposta")
    r.texto("Paris é ")
    r.texto("linda.", com_conteudo=True)
    assert e.origem_da_frase("Paris  é linda.") == "llm"
    assert e.origem_da_frase("Amanhã vai fazer calor.") == "deterministica"
    assert e.caracteres_llm == len("Paris é linda.")


def test_resposta_hibrida():
    e = Execucao(regra_inicial="livre")
    e.origens += ["llm", "deterministica"]
    assert e.resultado(frases=2, tipo="turno")["origem_texto"] == "hibrida"


def test_contexto_restaurado_e_isolado():
    a, b = Execucao(), Execucao()
    assert execucao.atual() is None
    with execucao.no_turno(a):
        assert execucao.atual() is a
        with execucao.no_turno(b):
            assert execucao.atual() is b
        assert execucao.atual() is a
    assert execucao.atual() is None
    with pytest.raises(RuntimeError), execucao.no_turno(a):
        raise RuntimeError
    assert execucao.atual() is None


# --- llm.py com um cliente falso --------------------------------------------------------


class _Fluxo:
    def __init__(self, pedacos):
        self._pedacos = pedacos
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
            await asyncio.sleep(0)
            yield p


def _texto(t, fim=None):
    return NS(choices=[NS(delta=NS(content=t), finish_reason=fim)], usage=None)


def _uso(prompt, completion, cached=None):
    detalhes = NS(cached_tokens=cached) if cached is not None else None
    usage = NS(prompt_tokens=prompt, completion_tokens=completion, prompt_tokens_details=detalhes)
    return NS(choices=[], usage=usage)


def _emocao(nome="feliz"):
    chamada = NS(function=NS(name="definir_emocao", arguments=f'{{"emocao": "{nome}"}}'))
    mensagem = NS(content="", tool_calls=[chamada])
    usage = NS(prompt_tokens=300, completion_tokens=20, prompt_tokens_details=None)
    return NS(choices=[NS(message=mensagem, finish_reason="tool_calls")], usage=usage)


@pytest.fixture
def cliente(monkeypatch):
    """Cliente falso: o pedido em fluxo recebe `fluxos`; o sem fluxo, `respostas`."""
    estado = {"fluxos": [], "respostas": [], "pedidos": []}

    async def create(**kwargs):
        estado["pedidos"].append(kwargs)
        if kwargs.get("stream"):
            return _Fluxo(estado["fluxos"].pop(0))
        return estado["respostas"].pop(0)

    falso = NS(chat=NS(completions=NS(create=create)))

    async def preparar(config):
        return falso, "modelo-teste"

    monkeypatch.setattr(llm, "_preparar", preparar)
    return estado


def _coletar(texto, config):
    async def rodar():
        e = Execucao()
        execucao._atual.set(e)  # só no contexto desta corrotina
        itens = [x async for x in llm.gerar(texto, config)]
        return e, itens

    return asyncio.run(rodar())


def test_chamada_de_resposta_registra_tokens_tempo_e_fim(cliente):
    config = carregar_config(SEM_SENTIDO | {"PEGASUS_INSTRUMENTACAO": "1"})
    cliente["fluxos"].append([_texto("Paris é "), _texto("a capital.", "stop"), _uso(812, 9, 576)])
    e, _ = _coletar("me fala de Paris", config)
    [c] = e.chamadas
    assert c.finalidade == "resposta" and not c.auxiliar
    assert (c.prompt_tokens, c.completion_tokens, c.cached_tokens) == (812, 9, 576)
    assert c.finish_reason == "stop" and c.resultado == "ok"
    assert c.ttft_ms is not None and c.duracao_ms >= c.ttft_ms
    assert c.caracteres == len("Paris é a capital.")
    assert c.ferramentas == 0  # a configuração padrão não oferece ferramentas
    assert cliente["pedidos"][0]["stream_options"] == {"include_usage": True}


def test_sem_instrumentacao_o_pedido_nao_muda(cliente):
    config = carregar_config(SEM_SENTIDO)
    cliente["fluxos"].append([_texto("Oi.", "stop")])
    _coletar("me fala de Paris", config)
    assert "stream_options" not in cliente["pedidos"][0]


def test_sem_execucao_ativa_nada_e_registrado(cliente):
    config = carregar_config(SEM_SENTIDO)
    cliente["fluxos"].append([_texto("Oi.", "stop")])

    async def rodar():
        assert execucao.atual() is None
        return [x async for x in llm.gerar("me fala de Paris", config)]

    assert asyncio.run(rodar()) == ["Oi."]


def test_chamada_sem_fluxo_tem_latencia_e_nao_ttft(cliente):
    config = carregar_config(SEM_SENTIDO)
    cliente["respostas"].append(_emocao())

    async def rodar():
        e = Execucao()
        execucao._atual.set(e)
        await llm.escolher_emocao("oi", config)
        return e

    [c] = asyncio.run(rodar()).chamadas
    assert c.fluxo is False and c.ttft_ms is None and c.duracao_ms is not None
    assert c.resumo()["fluxo"] is False


def test_emocao_e_chamada_auxiliar(cliente):
    config = carregar_config(SEM_SENTIDO)
    cliente["respostas"].append(_emocao())

    async def rodar():
        e = Execucao()
        execucao._atual.set(e)  # só no contexto desta corrotina
        await llm.escolher_emocao("oi", config)
        return e

    [c] = asyncio.run(rodar()).chamadas
    assert c.finalidade == "emocao" and c.auxiliar
    assert (c.prompt_tokens, c.completion_tokens, c.finish_reason) == (300, 20, "tool_calls")
    assert c.resultado == "ok"


def test_fluxo_fechado_antes_do_fim_fica_cancelado(cliente):
    config = carregar_config(SEM_SENTIDO)
    cliente["fluxos"].append([_texto("Um. "), _texto("Dois. "), _texto("Três.", "stop")])

    async def rodar():
        e = Execucao()
        execucao._atual.set(e)  # só no contexto desta corrotina
        pedacos = llm.gerar("me fala de Paris", config)
        await anext(pedacos)
        await pedacos.aclose()
        return e

    [c] = asyncio.run(rodar()).chamadas
    assert c.resultado == "cancelada"


def test_erro_do_llm_marca_a_falha(cliente, monkeypatch):
    config = carregar_config(SEM_SENTIDO)

    async def create(**kwargs):
        raise RuntimeError("fora do ar")

    async def preparar(cfg):
        return NS(chat=NS(completions=NS(create=create))), "m"

    monkeypatch.setattr(llm, "_preparar", preparar)

    async def rodar():
        e = Execucao()
        execucao._atual.set(e)  # só no contexto desta corrotina
        with pytest.raises(RuntimeError):
            [x async for x in llm.gerar("me fala de Paris", config)]
        return e

    e = asyncio.run(rodar())
    assert e.chamadas[0].resultado == "erro"
    assert e.falha_componente == "llm:resposta"


# --- turno inteiro (LLM falso no nível da API) -----------------------------------------


def _pipeline(monkeypatch, transcricao):
    async def transcrever(audio, config):
        return transcricao

    async def sintetizar(texto, config, lento=False):
        return texto.encode(), 22_050

    monkeypatch.setattr(stt, "transcrever", transcrever)
    monkeypatch.setattr(tts, "sintetizar", sintetizar)


def _turno(**ambiente):
    # Mudança (4º parecer): sem PEGASUS_INSTRUMENTACAO=1 as chamadas ao LLM não são
    # medidas; estes testes medem a instrumentação, então a ligam por padrão.
    t = turno.Turno()
    config = carregar_config(SEM_SENTIDO | {"PEGASUS_INSTRUMENTACAO": "1"} | ambiente)

    async def coletar():
        return [b async for b in turno.conversar(np.zeros(160, np.float32), config, t)]

    itens = asyncio.run(coletar())
    resumo = t.execucao.resumo(frases=len(t.frases), tipo="turno", reserva=t.reserva)
    return t, itens, resumo


def _nomes(resumo):
    return [c["nome"] for c in resumo["componentes"]]


def test_identidade_tem_emocao_fixa_e_nenhuma_chamada(monkeypatch, cliente):
    _pipeline(monkeypatch, "quem é você?")
    t, _, r = _turno()
    assert r["caminho_principal"] == "regra:identidade"
    assert r["resultado"]["origem_texto"] == "deterministica"
    assert r["indicadores"] == {"sem_chamada_llm": True, "so_auxiliares": False}
    assert _nomes(r)[:2] == ["stt", "regras"]
    assert not cliente["pedidos"]


def test_texto_do_servidor_com_emocao_do_llm_e_so_auxiliar(monkeypatch, cliente):
    # Quase toda resposta fixa tem emoção fixa (regras.EMOCAO_FIXA); aqui o texto vem do
    # servidor e só a emoção vem do LLM, para conferir o indicador.
    _pipeline(monkeypatch, "me fala de Paris")

    async def gerar(texto, config, historico=(), intencao=None, **_):
        yield "Paris é a capital da França."

    monkeypatch.setattr(llm, "gerar", gerar)
    cliente["respostas"].append(_emocao())
    t, _, r = _turno()
    assert r["resultado"]["origem_texto"] == "deterministica"
    assert r["indicadores"] == {"sem_chamada_llm": False, "so_auxiliares": True}
    assert "llm:emocao" in _nomes(r)


def test_palavrao_nao_chama_o_llm(monkeypatch, cliente):
    _pipeline(monkeypatch, "que merda")
    t, _, r = _turno()
    assert r["caminho_principal"] == "seguranca:palavrao"
    assert r["indicadores"] == {"sem_chamada_llm": True, "so_auxiliares": False}
    assert r["resultado"]["origem_texto"] == "deterministica"
    assert not cliente["pedidos"]


def test_conversa_livre_com_texto_do_llm(monkeypatch, cliente):
    _pipeline(monkeypatch, "me fala de Paris")
    cliente["respostas"].append(_emocao())
    cliente["fluxos"].append([_texto("Paris é linda.", "stop"), _uso(700, 6)])
    t, _, r = _turno(PEGASUS_INSTRUMENTACAO="1")
    assert r["caminho_principal"] == "livre"
    assert r["resultado"] == {
        "origem_texto": "llm",
        "modificado": False,
        "falha": None,
        "falha_componente": None,
    }
    resposta = next(c for c in r["componentes"] if c["nome"] == "llm:resposta")
    assert (resposta["prompt_tokens"], resposta["completion_tokens"]) == (700, 6)
    assert next(c for c in r["componentes"] if c["nome"] == "filtro_saida")["resultado"] == (
        "passou"
    )
    assert "trava_emocao" in _nomes(r)


def test_limite_de_frases_marca_o_corte(monkeypatch, cliente):
    _pipeline(monkeypatch, "me fala de Paris")
    cliente["respostas"].append(_emocao())
    cliente["fluxos"].append(
        [_texto("Paris é linda. "), _texto("Tem a torre. "), _texto("E museus. "), _texto("Fim.")]
    )
    t, _, r = _turno()
    assert len(t.frases) == 2
    assert r["resultado"]["modificado"] == ["corte_frases"]


def test_filtro_de_saida_substitui_a_resposta(monkeypatch, cliente):
    _pipeline(monkeypatch, "me conta uma história")
    cliente["respostas"].append(_emocao())
    cliente["fluxos"].append([_texto("Que merda de história.", "stop")])
    t, _, r = _turno()
    assert "filtro_saida" in r["resultado"]["modificado"]
    assert r["resultado"]["origem_texto"] == "deterministica"


def test_emocao_que_falha_e_falha_parcial(monkeypatch, cliente):
    _pipeline(monkeypatch, "me fala de Paris")
    cliente["fluxos"].append([_texto("Paris é linda.", "stop")])

    async def create(**kwargs):
        cliente["pedidos"].append(kwargs)
        if kwargs.get("stream"):
            return _Fluxo(cliente["fluxos"].pop(0))
        raise RuntimeError("sem emoção")

    async def preparar(config):
        return NS(chat=NS(completions=NS(create=create))), "m"

    monkeypatch.setattr(llm, "_preparar", preparar)
    t, _, r = _turno()
    assert r["resultado"]["falha"] == "parcial"
    assert r["resultado"]["falha_componente"] == "emocao"
    assert r["resultado"]["origem_texto"] == "llm"


def test_espera_tem_tempos_intermediarios_antes_do_informativo(monkeypatch):
    from app.ferramentas import Espera

    _pipeline(monkeypatch, "qual o placar do jogo?")

    async def gerar(texto, config, historico=(), intencao=None, **_):
        yield Espera("busca_web")
        yield "O jogo terminou empatado."

    async def escolher_emocao(texto, config, historico=()):
        return None

    async def sem_espera(config, lento=False):
        return turno.BlocoAudio("Deixa eu ver…", b"x", 22_050, espera=True)

    monkeypatch.setattr(llm, "gerar", gerar)
    monkeypatch.setattr(llm, "escolher_emocao", escolher_emocao)
    monkeypatch.setattr(turno, "frase_de_espera", sem_espera)
    t, _, _ = _turno()
    assert t.tempos["intermediario_audio"] <= t.tempos["resposta_primeiro_audio"]


def test_desligada_nao_mede_chamadas_nem_deixa_contexto(monkeypatch, cliente):
    _pipeline(monkeypatch, "me fala de Paris")
    cliente["respostas"].append(_emocao())
    cliente["fluxos"].append([_texto("Paris é linda.", "stop")])
    t, _, _ = _turno(PEGASUS_INSTRUMENTACAO="0")
    assert t.execucao.chamadas == []
    assert all("stream_options" not in p for p in cliente["pedidos"])
    assert execucao.atual() is None


def test_turnos_simultaneos_tem_cada_um_a_sua_execucao(monkeypatch, cliente):
    _pipeline(monkeypatch, "me fala de Paris")
    config = carregar_config(SEM_SENTIDO | {"PEGASUS_INSTRUMENTACAO": "1"})
    for _ in range(2):
        cliente["respostas"].append(_emocao())
    cliente["fluxos"] += [
        [_texto("Um "), _texto("dois "), _texto("três.", "stop"), _uso(10, 3)],
        [_texto("Quatro "), _texto("cinco.", "stop"), _uso(20, 2)],
    ]

    async def um(t):
        return [b async for b in turno.falar("me fala de Paris", config, t)]

    async def rodar():
        a, b = turno.Turno(), turno.Turno()
        await asyncio.gather(um(a), um(b))
        assert execucao.atual() is None
        return a, b

    a, b = asyncio.run(rodar())
    for t in (a, b):
        respostas = [c for c in t.execucao.chamadas if c.finalidade == "resposta"]
        emocoes = [c for c in t.execucao.chamadas if c.finalidade == "emocao"]
        assert len(respostas) == 1 and len(emocoes) == 1
    usos = sorted(
        c.completion_tokens for t in (a, b) for c in t.execucao.chamadas if not c.auxiliar
    )
    assert usos == [2, 3]


def test_turno_interrompido_restaura_o_contexto_e_cancela_a_chamada(monkeypatch, cliente):
    _pipeline(monkeypatch, "me fala de Paris")
    config = carregar_config(SEM_SENTIDO | {"PEGASUS_INSTRUMENTACAO": "1"})
    cliente["respostas"].append(_emocao())
    cliente["fluxos"].append([_texto("Um. "), _texto("Dois. "), _texto("Três.", "stop")])

    async def rodar():
        t = turno.Turno()
        fala = turno.falar("me fala de Paris", config, t)
        async for item in fala:
            if isinstance(item, turno.BlocoAudio):
                break
        await fala.aclose()
        assert execucao.atual() is None
        return t

    t = asyncio.run(rodar())
    [resposta] = [c for c in t.execucao.chamadas if c.finalidade == "resposta"]
    assert resposta.resultado == "cancelada"
    assert resposta.completion_tokens is None  # cancelada antes do usage: ausente


def test_consenso_depois_de_geracao_descartada_e_deterministico(monkeypatch, cliente):
    # O LLM começa a gerar na segunda rodada, mas a fala é a do servidor (consenso):
    # a origem vem da frase entregue, não do texto gerado antes.
    _pipeline(monkeypatch, "qual o placar do jogo?")

    async def gerar(texto, config, historico=(), intencao=None, **_):
        c = execucao.atual().chamada("segunda_rodada")
        c.texto("O jogo ")
        c.descartar()
        c.fim("cancelada")
        yield "O jogo terminou 2 a 1."

    monkeypatch.setattr(llm, "gerar", gerar)
    cliente["respostas"].append(_emocao())
    t, _, r = _turno()
    assert r["resultado"]["origem_texto"] == "deterministica"
    segunda = next(c for c in r["componentes"] if c["nome"] == "llm:segunda_rodada")
    assert segunda["descartada"] is True
