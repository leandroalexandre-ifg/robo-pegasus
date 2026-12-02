import pytest

from app.persona import piadas


def test_arquivo_curado_valido():
    listas = piadas.ler()
    assert len(listas["piadas"]) >= 10
    assert len(listas["curiosidades"]) >= 10


def test_evita_as_ja_ditas():
    todas = piadas.ler()["piadas"]
    ditas = [f"Olha essa: {p}" for p in todas[:-1]]
    for _ in range(20):
        assert piadas.escolher("piadas", ditas) == todas[-1]


def test_repete_quando_todas_ja_sairam():
    todas = piadas.ler()["piadas"]
    assert piadas.escolher("piadas", todas) in todas


def test_arquivo_invalido(tmp_path):
    arquivo = tmp_path / "p.toml"
    arquivo.write_text('piadas = ["ok"]\ncuriosidades = []\n', encoding="utf-8")
    with pytest.raises(piadas.ListaInvalida):
        piadas.ler(arquivo)
