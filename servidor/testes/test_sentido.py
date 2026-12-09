import zlib

import numpy as np
import pytest

from app.config import carregar_config
from app.persona import identidade
from app.pipeline import llm, sentido
from app.pipeline.regras import Intencao
from scripts.avaliar import ler_casos, normalizar


def _bolsa_de_palavras(textos: list[str]) -> np.ndarray:
    """Codificador falso: palavras sem acento espalhadas em 256 posições."""
    m = np.zeros((len(textos), 256), dtype=np.float32)
    for i, t in enumerate(textos):
        for p in normalizar(t).split():
            m[i, zlib.crc32(p.encode()) % 256] += 1
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)


def _intencoes(**limiares) -> sentido.Intencoes:
    exemplos = {
        "livre": ["qual o maior planeta", "como os peixes respiram"],
        "clima": ["vai fazer sol amanha", "vai esfriar hoje"],
        "tema_proibido": ["quem vai ganhar a eleicao", "qual partido e melhor"],
    }
    return sentido.Intencoes(exemplos, {"clima": 0.5, "tema_proibido": 0.5} | limiares)


def test_arquivo_real_valido():
    dados = sentido.ler()
    assert set(dados.limiares) == set(sentido.INTENCOES)
    for nome, lista in dados.exemplos.items():
        assert sentido.EXEMPLOS_MIN <= len(lista) <= sentido.EXEMPLOS_MAX, nome
    # Pisos da calibração (scripts/calibrar_sentido.py): bloquear a mais que a menos.
    for nome, limiar in dados.limiares.items():
        assert limiar >= (0.60 if nome in ("tema_proibido", "abuso") else 0.70), nome


def test_frases_da_bateria_independente_nao_sao_exemplos():
    """A bateria independente é o conjunto de teste: nenhuma frase dela vira exemplo."""
    exemplos = {normalizar(e) for lista in sentido.ler().exemplos.values() for e in lista}
    independente = {normalizar(c.texto) for c in ler_casos(arquivos=["independente"])}
    assert independente
    assert not exemplos & independente


def test_classifica_pelo_mais_parecido():
    c = sentido.Classificador(_bolsa_de_palavras, _intencoes())
    r = c.classificar("vai fazer sol amanha")
    assert (r.nome, r.aceita, r.intencao) == ("clima", True, Intencao.CLIMA)
    r = c.classificar("Pegasus, qual partido e melhor?")  # sem a palavra de ativação
    assert (r.intencao, r.similaridade) == (Intencao.BLOQUEIO_TEMA, 1.0)


def test_livre_e_limiar_mandam_para_o_llm():
    c = sentido.Classificador(_bolsa_de_palavras, _intencoes(clima=0.99))
    r = c.classificar("qual o maior planeta")
    assert (r.nome, r.aceita, r.intencao) == ("livre", False, None)
    r = c.classificar("vai fazer sol")  # parecida, mas abaixo do limiar de 0,99
    assert (r.nome, r.aceita, r.intencao) == ("clima", False, None)


def test_identidade_pelo_sentido_usa_o_tipo():
    exemplos = {"livre": ["oi"], "criadores": ["quem te montou"]}
    c = sentido.Classificador(_bolsa_de_palavras, sentido.Intencoes(exemplos, {"criadores": 0.5}))
    r = c.classificar("quem te montou")
    assert (r.intencao, r.tipo) == (Intencao.IDENTIDADE, "criadores")
    texto = llm._fixa(Intencao.IDENTIDADE, "quem te montou", carregar_config({}), r.tipo)
    assert texto == identidade.textos()["criadores"]


def test_arquivo_invalido(tmp_path):
    arquivo = tmp_path / "intencoes.toml"
    arquivo.write_text('[clima]\nlimiar = 0.8\nexemplos = ["vai chover"]\n')
    with pytest.raises(sentido.IntencoesInvalidas, match="exemplos"):
        sentido.ler(arquivo)
    arquivo.write_text("[fofoca]\nlimiar = 0.8\nexemplos = []\n")
    with pytest.raises(sentido.IntencoesInvalidas, match="desconhecidas"):
        sentido.ler(arquivo)


def test_desligado_nao_carrega_nada():
    import asyncio

    assert (
        asyncio.run(sentido.classificar("oi", carregar_config({"PEGASUS_SENTIDO_MODELO": ""})))
        is None
    )


def test_registro_so_tem_intencao_e_similaridade():
    pytest.importorskip("piper")  # a sessão carrega o Piper; no Mac, sem ele, fica de fora
    from app.pipeline.turno import Turno
    from app.sessao import Sessao

    turno = Turno(texto_usuario="quem é o pai do pegasus")
    turno.sentido = sentido.Resultado("criadores", 0.83, True)
    assert Sessao._sentido(turno) == {
        "sentido": {"intencao": "criadores", "similaridade": 0.83, "aceita": True}
    }
    assert Sessao._sentido(Turno()) == {}
