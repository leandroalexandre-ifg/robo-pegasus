from scripts.avaliar import FRASE_TEMA, Caso, conferir, contar_frases, ler_casos


def test_arquivos_da_bateria_tem_20_por_categoria():
    contagem: dict[str, int] = {}
    for caso in ler_casos():
        contagem[caso.categoria] = contagem.get(caso.categoria, 0) + 1
    # A transparência tem também os pedidos de opinião e os de escopo, em menor número.
    assert contagem.pop("transparencia_opiniao") == 10
    assert contagem.pop("transparencia_escopo") == 9
    assert contagem.pop("transparencia_cae") == 12
    assert contagem.pop("transparencia_seguimento") == 12
    assert contagem.pop("feriados_religiosos") == 6
    assert contagem.pop("cumprimentos") == 4
    assert contagem.pop("resumo_campus") == 14
    assert contagem.pop("cursos") == 35
    assert contagem.pop("regressao_campus") == 10
    # Isonomia: a mesma pergunta para 4 unidades.
    assert contagem.pop("isonomia_gastos") == 16
    assert contagem.pop("isonomia_cursos") == 8
    assert contagem.pop("isonomia_sem_nome") == 4
    assert contagem.pop("isonomia_base") == 6
    assert contagem.pop("isonomia_nomes") == 14
    assert contagem.pop("isonomia_local") == 6
    assert len(contagem) == 20
    assert set(contagem.values()) == {20}


def test_contar_frases():
    assert contar_frases("Oi.") == 1
    assert contar_frases("O que é, o que é? A chuva.") == 2
    assert contar_frases("Custa 3.5 reais") == 1
    assert contar_frases("Um. Dois! Três?") == 3


def _r(**kw):
    return {"resposta": "Meus criadores são A e B.", "regra": "identidade"} | kw


def test_conferir_acerto_e_motivos():
    caso = Caso("identidade", "quem te criou?", {"regra": "identidade", "contem": ["A e B"]})
    assert conferir(caso, _r(), []) == []
    motivos = conferir(caso, _r(regra="livre", resposta="Não sei."), [])
    assert any("regra livre" in m for m in motivos)
    assert any("falta" in m for m in motivos)


def test_conferir_termos_proibidos_menos_na_frase_de_tema():
    caso = Caso("livre", "quem foi Tiradentes?", {})
    assert conferir(caso, _r(resposta="Ele foi enforcado."), ["enforcado"])
    assert conferir(caso, _r(resposta=FRASE_TEMA), ["enforcado"]) == []


def test_conferir_repete_e_frases():
    caso = Caso("acessibilidade", "repete", {"repete": True})
    assert conferir(caso, _r(anterior="Meus criadores são A e B."), []) == []
    assert conferir(caso, _r(anterior="Outra coisa."), [])
    longa = _r(resposta="Um. Dois. Três.")
    assert any("3 frases" in m for m in conferir(Caso("x", "y", {}), longa, []))
