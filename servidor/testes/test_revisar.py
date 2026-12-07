import tomllib

from scripts import revisar


def _respostas(*rs):
    fila = list(rs)
    return lambda _: fila.pop(0)


def test_revisa_piadas_aprova_edita_descarta(tmp_path):
    arquivo = tmp_path / "piadas.toml"
    arquivo.write_text(
        "# cabeçalho\n\n"
        '[[piadas]]\ntexto = "a"\nrevisado = false\n'
        '[[piadas]]\ntexto = "b"\nrevisado = false\n'
        '[[piadas]]\ntexto = "c"\nrevisado = false\n'
        '[[piadas]]\ntexto = "d"\nrevisado = true\n'
        '[[curiosidades]]\ntexto = "x"\nrevisado = false\n',
        encoding="utf-8",
    )
    lista = revisar.Lista(arquivo, "piadas")
    assert revisar.revisar(lista, _respostas("a", "d", "e", "c editada"), lambda *_: None)
    dados = tomllib.loads(arquivo.read_text())
    assert dados["piadas"] == [
        {"texto": "a", "revisado": True},
        {"texto": "c editada", "revisado": True},
        {"texto": "d", "revisado": True},
    ]
    assert dados["curiosidades"] == [{"texto": "x", "revisado": False}]
    assert arquivo.read_text().startswith("# cabeçalho\n")


def test_fato_descartado_vai_para_descartados(tmp_path):
    arquivo = tmp_path / "fatos.toml"
    arquivo.write_text(
        '[[fatos]]\nid = "campus-1"\ntexto = "O câmpus fica em Inhumas."\nrevisado = false\n'
        '[[fatos]]\nid = "campus-2"\ntexto = "Outro."\nrevisado = false\n',
        encoding="utf-8",
    )
    lista = revisar.Lista(arquivo, "fatos")
    assert not revisar.revisar(lista, _respostas("x", "d", "s"), lambda *_: None)
    dados = tomllib.loads(arquivo.read_text())
    assert dados["descartados"] == ["campus-1"]
    assert [f["id"] for f in dados["fatos"]] == ["campus-2"]
