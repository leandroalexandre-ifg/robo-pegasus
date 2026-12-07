import tomllib

import pytest

from app.persona import bloqueio, piadas


def test_arquivo_curado_valido():
    listas = piadas.ler()
    assert len(listas["piadas"]) == 100
    assert len(listas["curiosidades"]) == 100


@pytest.mark.parametrize("tipo", piadas.TIPOS)
def test_textos_seguros_e_curtos(tipo):
    for item in piadas.ler()[tipo]:
        # Sem palavrão nem tema proibido, e no máximo 2 frases.
        assert not bloqueio.saida(item.texto), item.texto
        fins = sum(item.texto.count(c) for c in ".?!")
        assert fins <= 2, item.texto


def test_textos_sem_repeticao():
    for tipo in piadas.TIPOS:
        textos = [i.texto for i in piadas.ler()[tipo]]
        assert len(textos) == len(set(textos))


def _arquivo(tmp_path, revisadas):
    linhas = []
    for tipo in piadas.TIPOS:
        for i in range(3):
            revisado = "true" if f"{tipo}{i}" in revisadas else "false"
            linhas.append(f'[[{tipo}]]\ntexto = "{tipo} {i}"\nrevisado = {revisado}\n')
    arquivo = tmp_path / "p.toml"
    arquivo.write_text("\n".join(linhas), encoding="utf-8")
    return arquivo


@pytest.fixture
def lista(tmp_path, monkeypatch):
    def usar(*revisadas):
        monkeypatch.setattr(piadas, "_listas", piadas.ler(_arquivo(tmp_path, revisadas)))

    return usar


def test_so_as_revisadas(lista):
    lista("piadas0", "piadas2")
    for _ in range(20):
        assert piadas.escolher("piadas") in ("piadas 0", "piadas 2")


def test_sem_revisadas_avisa(lista):
    lista()
    assert piadas.escolher("curiosidades") == piadas.SEM_REVISADAS["curiosidades"]


def test_evita_as_ja_ditas(lista):
    lista("piadas0", "piadas1", "piadas2")
    for _ in range(20):
        assert piadas.escolher("piadas", ["Olha: piadas 0", "piadas 1"]) == "piadas 2"


def test_repete_quando_todas_ja_sairam(lista):
    lista("piadas0")
    assert piadas.escolher("piadas", ["piadas 0"]) == "piadas 0"


def test_arquivo_invalido(tmp_path):
    arquivo = tmp_path / "p.toml"
    arquivo.write_text('piadas = ["ok"]\ncuriosidades = []\n', encoding="utf-8")
    with pytest.raises(piadas.ListaInvalida):
        piadas.ler(arquivo)


def test_toml_simples_ida_e_volta(tmp_path):
    from app import toml_simples

    arquivo = tmp_path / "x.toml"
    itens = [
        {"texto": 'Aspas " e barra \\ ok', "revisado": True},
        {"texto": "b", "revisado": False},
    ]
    toml_simples.escrever(arquivo, {"piadas": itens}, topo={"descartados": ["a"]}, cab="# oi\n")
    dados = tomllib.loads(arquivo.read_text())
    assert dados["piadas"] == itens and dados["descartados"] == ["a"]
    assert toml_simples.cabecalho(arquivo) == "# oi\n"
