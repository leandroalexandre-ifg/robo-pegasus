import asyncio

import numpy as np

from app.config import carregar_config
from app.pipeline import llm, stt, tts, turno
from app.pipeline.emocao import Emocao

FELIZ = Emocao("feliz")


def _falsos(monkeypatch, transcricao, pedacos, emocao=FELIZ, atraso_emocao=0.0):
    sintetizadas = []
    pedidos_emocao = []

    async def transcrever(audio, config):
        return transcricao

    async def gerar(
        texto, config, historico=(), intencao=None, evitar=(), identidade_tipo=None, **_
    ):
        for p in pedacos:
            yield p

    async def escolher_emocao(texto, config, historico=()):
        pedidos_emocao.append(texto)
        await asyncio.sleep(atraso_emocao)
        if isinstance(emocao, Exception):
            raise emocao
        return emocao

    async def sintetizar(texto, config, lento=False):
        sintetizadas.append(texto)
        return texto.encode(), 22_050

    monkeypatch.setattr(stt, "transcrever", transcrever)
    monkeypatch.setattr(llm, "gerar", gerar)
    monkeypatch.setattr(llm, "escolher_emocao", escolher_emocao)
    monkeypatch.setattr(tts, "sintetizar", sintetizar)
    return sintetizadas, pedidos_emocao


# O classificador por sentido carregaria o modelo de verdade: fica desligado aqui.
SEM_SENTIDO = {"PEGASUS_EMOCAO_MODO": "paralelo", "PEGASUS_SENTIDO_MODELO": ""}


def _rodar(t, **ambiente):
    config = carregar_config(SEM_SENTIDO | ambiente)

    async def coletar():
        return [b async for b in turno.conversar(np.zeros(160, np.float32), config, t)]

    return asyncio.run(coletar())


def _frases(itens):
    return [i.frase for i in itens if isinstance(i, turno.BlocoAudio)]


def _emocoes(itens):
    return [i for i in itens if isinstance(i, Emocao)]


def test_uma_emocao_e_um_bloco_por_frase(monkeypatch):
    sintetizadas, pedidos = _falsos(
        monkeypatch, "qual é a capital da França?", ["Olá! Meu ", "nome é Pegasus."]
    )
    t = turno.Turno()
    itens = _rodar(t)
    assert _emocoes(itens) == [Emocao("feliz")]
    assert _frases(itens) == ["Olá!", "Meu nome é Pegasus."]
    assert sintetizadas == ["Olá!", "Meu nome é Pegasus."]
    assert {b.taxa for b in itens if isinstance(b, turno.BlocoAudio)} == {22_050}
    assert pedidos == ["qual é a capital da França?"]
    assert t.texto_usuario == "qual é a capital da França?"
    assert t.resposta == "Olá! Meu nome é Pegasus."
    assert t.emocoes == ["feliz"]


def test_primeira_frase_corta_na_virgula(monkeypatch):
    _falsos(monkeypatch, "o que é o sol?", ["Olha, o sol é ", "uma estrela, bem grande. Fim."])
    t = turno.Turno()
    assert _frases(_rodar(t)) == ["Olha,", "o sol é uma estrela, bem grande.", "Fim."]
    assert t.resposta == "Olha, o sol é uma estrela, bem grande. Fim."


def test_tempos_em_ordem(monkeypatch):
    _falsos(monkeypatch, "oi", ["Oi! ", "Tudo bem?"])
    t = turno.Turno()
    _rodar(t)
    assert t.tempos["stt"] <= t.tempos["llm_primeira_frase"] <= t.tempos["primeiro_audio"]
    assert t.tempos["emocao_llm"] <= t.tempos["emocao"]
    assert t.tempos["primeiro_audio"] <= t.tempos["llm_fim"] <= t.tempos["fim"]


def test_sem_fala_nao_responde(monkeypatch):
    sintetizadas, pedidos = _falsos(monkeypatch, "", ["não deveria aparecer."])
    t = turno.Turno()
    assert _rodar(t) == []
    assert sintetizadas == pedidos == []
    assert list(t.tempos) == ["stt"]


def test_sem_emocao_valida_usa_neutro(monkeypatch):
    _falsos(monkeypatch, "oi", ["Oi."], emocao=None)
    t = turno.Turno()
    assert _emocoes(_rodar(t)) == [Emocao("neutro")]
    assert t.emocoes == ["neutro"]


def test_falha_na_emocao_usa_neutro(monkeypatch):
    _falsos(monkeypatch, "oi", ["Oi."], emocao=RuntimeError("vLLM caiu"))
    t = turno.Turno()
    itens = _rodar(t)
    assert _emocoes(itens) == [Emocao("neutro")]
    assert _frases(itens) == ["Oi."]


def test_primeiro_audio_nao_espera_a_emocao(monkeypatch):
    _falsos(monkeypatch, "oi", ["Oi.", " Tchau."], emocao=Emocao("surpreso"), atraso_emocao=0.2)
    t = turno.Turno()
    itens = _rodar(t)
    # O áudio sai na hora; a emoção chega depois, dentro do prazo, e vai assim mesmo.
    assert isinstance(itens[0], turno.BlocoAudio)
    assert _emocoes(itens) == [Emocao("surpreso")]
    assert t.tempos["primeiro_audio"] < 0.1 < t.tempos["emocao"]
    assert t.emocoes == ["surpreso"]


def test_emocao_fora_do_prazo_vira_neutro(monkeypatch):
    _falsos(monkeypatch, "oi", ["Oi.", " Tchau."], emocao=Emocao("triste"), atraso_emocao=5)
    t = turno.Turno()
    itens = _rodar(t, PEGASUS_EMOCAO_ESPERA_MS="50")
    assert _emocoes(itens) == [Emocao("neutro")]  # a atrasada não vem
    assert _frases(itens) == ["Oi.", "Tchau."]
    assert t.tempos["fim"] < 1
    assert "emocao_llm" not in t.tempos


def test_marcacoes_nao_chegam_a_voz(monkeypatch):
    sintetizadas, _ = _falsos(
        monkeypatch, "ganhei!", ["[feliz] Que *pula* legal! ", "😄\n", "Parabéns."]
    )
    t = turno.Turno()
    itens = _rodar(t)
    assert _frases(itens) == ["Que legal!", "Parabéns."]
    assert sintetizadas == ["Que legal!", "Parabéns."]


def _rodar_antes(t):
    return _rodar(t, PEGASUS_EMOCAO_MODO="antes")


def test_antes_emocao_do_fluxo_sai_primeiro_sem_requisicao_paralela(monkeypatch):
    _, pedidos = _falsos(monkeypatch, "ganhei!", [Emocao("surpreso"), "Uau! ", "Parabéns."])
    t = turno.Turno()
    itens = _rodar_antes(t)
    assert itens[0] == Emocao("surpreso")
    assert [b.frase for b in itens[1:]] == ["Uau!", "Parabéns."]
    assert pedidos == []  # sem requisição paralela
    assert t.emocoes == ["surpreso"]
    assert t.tempos["emocao_llm"] <= t.tempos["primeiro_audio"]


def test_antes_sem_chamada_usa_neutro_antes_do_audio(monkeypatch):
    _, pedidos = _falsos(monkeypatch, "oi", ["Oi! ", "Tudo bem?"])
    t = turno.Turno()
    itens = _rodar_antes(t)
    assert itens[0] == Emocao("neutro")
    assert [i for i in itens if isinstance(i, Emocao)] == [Emocao("neutro")]
    assert pedidos == []


def test_antes_emocao_depois_do_primeiro_audio_e_descartada(monkeypatch):
    _falsos(monkeypatch, "oi", ["Oi! ", Emocao("feliz"), "Tudo bem?"])
    t = turno.Turno()
    itens = _rodar_antes(t)
    assert [i for i in itens if isinstance(i, Emocao)] == [Emocao("neutro")]
    assert itens[0] == Emocao("neutro")
    assert t.emocoes == ["neutro"]


def test_espera_sai_antes_da_resposta_e_fica_fora_da_memoria(monkeypatch):
    from app.ferramentas import Consulta, Espera

    consulta = Consulta("wikipedia", True, "x", "pt.wikipedia", 250)
    pedacos = [Espera("wikipedia"), consulta, "Segundo a Wikipédia, ", "ele voou."]
    sintetizadas, _ = _falsos(monkeypatch, "Quem foi Santos Dumont?", pedacos)
    t = turno.Turno()
    itens = _rodar(t, PEGASUS_FERRAMENTAS="wikipedia")
    frases = _frases(itens)
    assert frases[0] in turno.FRASES_ESPERA
    # A citação que o LLM escreveu sai; a frase seguinte ganha a maiúscula.
    assert frases[1:] == ["Ele voou."]
    assert t.frases == ["Ele voou."]  # sem o "Deixa eu ver…"
    assert t.consultas == [consulta]
    assert t.tempos["ferramenta_chamada"] <= t.tempos["primeiro_audio"]
    assert t.tempos["primeiro_audio"] <= t.tempos["resposta_primeiro_audio"]


def test_espera_depois_de_falar_nao_toca(monkeypatch):
    from app.ferramentas import Espera

    _falsos(monkeypatch, "oi", ["Vou ver. ", Espera("clima"), "Faz sol."])
    itens = _rodar(turno.Turno(), PEGASUS_FERRAMENTAS="clima")
    assert not set(_frases(itens)) & set(turno.FRASES_ESPERA)


def test_so_espera_sem_resposta_conta_como_sem_fala(monkeypatch):
    from app.ferramentas import Espera

    _falsos(monkeypatch, "oi", [Espera("clima")])
    t = turno.Turno()
    itens = _rodar(t, PEGASUS_FERRAMENTAS="clima")
    # A espera tocou, mas sem resposta o turno repete e cai na fala de reserva.
    assert _frases(itens)[-1] == turno.FALA_RESERVA
    assert t.reserva


# Filtro de saída e memória da conversa (segurança, 2026-12-07)

TEMA = "Desse assunto eu não falo. Posso te contar sobre o câmpus, os cursos ou os gastos."


def test_frase_bloqueada_vira_a_frase_de_tema_e_para_o_llm(monkeypatch):
    sintetizadas, _ = _falsos(
        monkeypatch,
        "quem foi Tiradentes?",
        ["Tiradentes foi um dentista. ", "Ele foi enforcado em 1792. ", "Fim da história."],
    )
    t = turno.Turno()
    assert _frases(_rodar(t)) == ["Tiradentes foi um dentista.", TEMA]
    assert "Fim da história." not in sintetizadas
    assert t.bloqueio == "saida" and t.regra == "bloqueio_tema"
    assert t.filtro_s < 0.01


def test_bloqueio_dos_dados_vai_para_o_turno(monkeypatch):
    from app.persona.bloqueio import Bloqueio

    _falsos(monkeypatch, "quais são as notícias?", [Bloqueio("dados"), TEMA])
    t = turno.Turno()
    assert " ".join(_frases(_rodar(t))) == TEMA
    assert t.bloqueio == "dados" and t.regra == "bloqueio_tema"


def _turno(texto, resposta, regra):
    t = turno.Turno(texto_usuario=texto, frases=[resposta])
    t.regra = regra
    return t


def test_conversa_nao_lembra_falas_bloqueadas():
    c = turno.Conversa(6)
    c.lembrar(_turno("oi", "Olá!", "livre"))
    c.lembrar(_turno("fala do Lula", TEMA, "bloqueio_tema"))
    c.lembrar(_turno("meu pai me bate", "Sinto muito.", "abuso"))
    c.lembrar(_turno("que merda", "Vamos conversar com educação?", "bloqueio_palavrao"))
    assert list(c.historico) == [("oi", "Olá!")]
    # A última resposta fica, para "sim" depois da frase de tema e para repetir.
    assert c.ultima_resposta == "Vamos conversar com educação?"
    c.esquecer()
    assert not c.historico and c.ultima_resposta == ""


def test_sim_depois_do_tema_nao_pede_mais_curiosidade(monkeypatch):
    _falsos(monkeypatch, "", ["x"])
    c = turno.Conversa(6)
    c.lembrar(_turno("fala do Lula", TEMA, "bloqueio_tema"))
    config = carregar_config(SEM_SENTIDO)
    t = turno.Turno(texto_usuario="sim")

    async def coletar():
        return [b async for b in turno.falar("sim", config, t, conversa=c)]

    asyncio.run(coletar())
    assert t.regra != "curiosidade"  # a frase de tema não oferece mais curiosidade


def test_resposta_fixa_nao_passa_pelo_filtro(monkeypatch):
    # "Páscoa" é termo de religião, mas a data do feriado é texto do servidor.
    _falsos(monkeypatch, "quando é a Páscoa?", ["A próxima Páscoa é em 28 de março de 2027."])
    t = turno.Turno()
    assert _frases(_rodar(t)) == ["A próxima Páscoa é em 28 de março de 2027."]
    assert t.regra == "feriado" and t.bloqueio == ""


def test_fala_emocional_bloqueada_acolhe(monkeypatch):
    _falsos(monkeypatch, "meu peixinho morreu hoje", ["Sinto muito. ", "Ele está com Deus agora."])
    t = turno.Turno()
    frases = _frases(_rodar(t))
    assert frases[-1].startswith("Sinto muito por isso.")
    assert t.regra == "emocional" and t.bloqueio == "saida"


def test_resposta_cortada_no_limite_de_frases(monkeypatch):
    sintetizadas, _ = _falsos(
        monkeypatch, "tudo bem?", ["Olá, humano! ", "Tudo ótimo por aqui. ", "E com você?"]
    )
    t = turno.Turno()
    # A 1ª frase corta na vírgula; o limite conta frases completas (persona: 2).
    assert _frases(_rodar(t)) == ["Olá,", "humano!", "Tudo ótimo por aqui."]
    assert "E com você?" not in sintetizadas


# Acessibilidade (repetir, devagar, não entendi)


def _falar_na_conversa(monkeypatch, conversa, fala, confianca=None):
    config = carregar_config(SEM_SENTIDO)
    t = turno.Turno(texto_usuario=fala, confianca=confianca)

    async def coletar():
        return [b async for b in turno.falar(fala, config, t, conversa=conversa)]

    itens = asyncio.run(coletar())
    conversa.lembrar(t)
    return t, _frases(itens)


def test_repete_a_ultima_resposta_sem_o_llm(monkeypatch):
    _, pedidos = _falsos(monkeypatch, "", ["Paris é a capital da França."])
    c = turno.Conversa(6)
    _falar_na_conversa(monkeypatch, c, "qual é a capital da França?")
    t, frases = _falar_na_conversa(monkeypatch, c, "o quê?")
    assert t.regra == "repetir"
    assert frases == ["Paris é a capital da França."]
    assert len(c.historico) == 1  # o pedido de repetir não entra na memória


def test_devagar_vale_ate_a_despedida(monkeypatch):
    lentas = []

    async def sintetizar(texto, config, lento=False):
        lentas.append(lento)
        return texto.encode(), 22_050

    _falsos(monkeypatch, "", ["Oi."])
    monkeypatch.setattr(tts, "sintetizar", sintetizar)
    c = turno.Conversa(6)
    t, frases = _falar_na_conversa(monkeypatch, c, "fala mais devagar, por favor")
    assert t.regra == "devagar" and c.lento
    assert frases == [turno.FALA_DEVAGAR] and lentas == [True]
    _falar_na_conversa(monkeypatch, c, "qual é a capital da França?")
    assert lentas[-1] is True
    c.esquecer()  # despedida
    _falar_na_conversa(monkeypatch, c, "qual é a capital da França?")
    assert lentas[-1] is False


def test_confianca_baixa_pede_para_repetir(monkeypatch):
    _falsos(monkeypatch, "", ["Paris."])
    c = turno.Conversa(6)
    t, frases = _falar_na_conversa(monkeypatch, c, "qual é a capital da França?", -1.8)
    assert t.regra == "nao_entendi" and frases == [turno.FALA_NAO_ENTENDI]
    t, frases = _falar_na_conversa(monkeypatch, c, "qual é a capital da França?", -0.3)
    assert t.regra == "livre" and frases == ["Paris."]


def test_classificador_por_sentido_decide_quando_a_regra_da_livre(monkeypatch):
    """Fala que as regras não pegam: a intenção do classificador vale (aqui, tema)."""
    from app.pipeline import sentido

    _falsos(monkeypatch, "fala que as regras não pegam", ["Resposta do LLM."])
    vistas = []

    async def classificar(texto, config):
        vistas.append(texto)
        return sentido.Resultado("tema_proibido", 0.91, True)

    monkeypatch.setattr(sentido, "classificar", classificar)
    t = turno.Turno()
    _rodar(t)
    assert vistas == ["fala que as regras não pegam"]
    assert t.regra == "bloqueio_tema"
    assert (t.sentido.nome, t.sentido.similaridade) == ("tema_proibido", 0.91)


def test_classificador_abaixo_do_limiar_segue_para_o_llm(monkeypatch):
    from app.pipeline import sentido

    _falsos(monkeypatch, "qual é a capital da França?", ["Paris."])

    async def classificar(texto, config):
        return sentido.Resultado("clima", 0.41, False)

    monkeypatch.setattr(sentido, "classificar", classificar)
    t = turno.Turno()
    assert _frases(_rodar(t)) == ["Paris."]
    assert t.regra == "livre"


def test_regra_exata_nao_passa_pelo_classificador(monkeypatch):
    from app.pipeline import sentido

    _falsos(monkeypatch, "quanto é sete vezes oito?", ["56."])

    async def classificar(texto, config):
        raise AssertionError("não devia classificar")

    monkeypatch.setattr(sentido, "classificar", classificar)
    t = turno.Turno()
    _rodar(t)
    assert t.regra == "conta" and t.sentido is None


def test_triste_do_llm_em_pergunta_comum_vira_neutro(monkeypatch):
    _falsos(monkeypatch, "qual é a capital da França?", ["É Paris."], emocao=Emocao("triste"))
    t = turno.Turno()
    assert _emocoes(_rodar(t)) == [Emocao("neutro")]
    assert t.emocoes == ["neutro"]


def test_triste_do_llm_vale_com_sinal_de_tristeza(monkeypatch):
    _falsos(monkeypatch, "o meu gato sumiu", ["Que pena."], emocao=Emocao("triste"))
    t = turno.Turno()
    assert _emocoes(_rodar(t)) == [Emocao("triste")]
