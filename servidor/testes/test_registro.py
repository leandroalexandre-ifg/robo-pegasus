import json
import logging.handlers

import pytest

from app import registro


def test_grava_jsonl_e_rotaciona_por_dia(tmp_path):
    caminho = registro.configurar(tmp_path / "logs", dias=7)
    registro.registrar("turno", sessao="abc", ms={"stt": 45})
    [linha] = caminho.read_text().splitlines()
    dados = json.loads(linha)
    assert dados["tipo"] == "turno"
    assert dados["ms"] == {"stt": 45}
    assert "t" in dados
    [destino] = registro._arquivo.handlers
    assert isinstance(destino, logging.handlers.TimedRotatingFileHandler)
    assert (destino.when, destino.backupCount) == ("MIDNIGHT", 7)
    assert (tmp_path / "logs").stat().st_mode & 0o077 == 0


def test_recusa_campos_fora_da_lista(tmp_path):
    registro.configurar(tmp_path, dias=1)
    with pytest.raises(ValueError, match="texto"):
        registro.registrar("turno", texto="o que o usuário disse")
    with pytest.raises(ValueError, match="tipo"):
        registro.registrar("conversa")
    assert (tmp_path / registro.ARQUIVO).read_text() == ""


def test_reconfigurar_nao_duplica_linhas(tmp_path):
    registro.configurar(tmp_path, dias=1)
    caminho = registro.configurar(tmp_path, dias=1)
    registro.registrar("sem_fala", sessao="x")
    assert len(caminho.read_text().splitlines()) == 1


def test_turnos_de_teste_ficam_fora_do_resumo(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "contagem", registro.collections.Counter())
    monkeypatch.setattr(registro, "contagem_teste", registro.collections.Counter())
    monkeypatch.setattr(registro, "_latencias", registro.collections.deque(maxlen=100))
    caminho = registro.configurar(tmp_path, dias=1)
    registro.registrar("turno", tablet="tablet-01", ms={"fala_ate_primeiro_audio": 700})
    registro.registrar("turno", tablet="bateria", teste=True, ms={"fala_ate_primeiro_audio": 9})
    # Gravado com a marca, mas fora da contagem e das latências.
    linhas = [json.loads(x) for x in caminho.read_text().splitlines()]
    assert [x.get("teste") for x in linhas] == [None, True]
    r = registro.resumo()
    assert r["por_tipo"] == {"turno": 1}
    assert r["teste"] == 1
    assert r["fala_ate_primeiro_audio_ms"]["amostras"] == 1


@pytest.mark.parametrize(
    ("tablet", "teste"),
    [("bateria", True), ("teste-1", True), ("tablet-01", False), ("sala-bateria", False)],
)
def test_tablets_de_teste(tablet, teste):
    assert registro.e_teste(tablet) is teste
