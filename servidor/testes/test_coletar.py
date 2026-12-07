import asyncio
import tomllib
from types import SimpleNamespace as NS

import pytest

from scripts import coletar_conhecimento as col


def test_texto_do_html_prefere_o_corpo_do_artigo():
    pagina = (
        "<html><nav>Menu Início</nav><div itemprop='articleBody'><h1>Biblioteca</h1>"
        "<p>A Biblioteca Atena abre às 7h.</p></div><footer>Rodapé</footer>"
        "<script>x()</script></html>"
    )
    assert col.texto_do_html(pagina) == "Biblioteca\nA Biblioteca Atena abre às 7h."


def test_sem_dados_pessoais():
    texto = "Fale com fulano@ifg.edu.br ou (62) 3514-9500. CPF 123.456.789-00."
    limpo = col.sem_dados_pessoais(texto)
    assert "@" not in limpo and "3514" not in limpo and "123.456" not in limpo


def test_lista_de_nomes():
    nomes = "\n".join(f"Maria Souza Lima{i} Pereira" for i in range(10))
    assert col.parece_lista_de_nomes(nomes)
    assert not col.parece_lista_de_nomes("O câmpus oferece cursos técnicos e superiores. " * 20)


@pytest.mark.parametrize(
    ("texto", "aceito"),
    [
        ("A Biblioteca Atena abre das 7h às 22h.", True),
        ("O IFG Câmpus Inhumas oferece o curso de Engenharia de Software.", True),
        ("A coordenadora é Maria Aparecida Souza.", False),
        ("Ligue (62) 3514-9500.", False),
        ("O câmpus fica perto da igreja e reza a missa.", False),
        ("", False),
    ],
)
def test_fato_aceitavel(texto, aceito):
    assert col.fato_aceitavel(texto) is aceito


def test_juntar_mantem_revisao_e_nao_traz_descartados(tmp_path):
    arquivo = tmp_path / "campus" / "fatos.toml"
    velho = "O câmpus tem biblioteca."
    descartado = "Fato ruim."
    arquivo.parent.mkdir()
    arquivo.write_text(
        f'descartados = ["{col.id_do_fato("campus", descartado)}"]\n'
        f'[[fatos]]\nid = "{col.id_do_fato("campus", velho)}"\ntexto = "{velho}"\nrevisado = true\n'
        '[[fatos]]\nid = "campus-antigo"\ntexto = "Sumiu do site."\nrevisado = false\n',
        encoding="utf-8",
    )
    resumo = col.Resumo("campus")
    coletados = [
        {"tema": "biblioteca", "texto": velho, "url": "u"},
        {"tema": "x", "texto": descartado, "url": "u"},
        {"tema": "cursos", "texto": "O câmpus tem curso de química.", "url": "u"},
    ]
    col.juntar("campus", arquivo, coletados, resumo)
    dados = tomllib.loads(arquivo.read_text())
    assert [f["texto"] for f in dados["fatos"]] == [velho, "Sumiu do site.", coletados[2]["texto"]]
    assert dados["fatos"][0]["revisado"] is True and dados["fatos"][2]["revisado"] is False
    assert resumo.novos == ["O câmpus tem curso de química."]
    assert resumo.sumidos == ["Sumiu do site."]
    assert len(dados["descartados"]) == 1


class _NavegadorFalso:
    def __init__(self, paginas):
        self.paginas = paginas
        self.pedidas = []

    def baixar(self, url):
        self.pedidas.append(url)
        resultado = self.paginas[url]
        if isinstance(resultado, Exception):
            raise resultado
        return resultado


def test_fonte_para_na_protecao_contra_robos(tmp_path, monkeypatch):
    texto = "O IFG Câmpus Inhumas tem biblioteca. " * 10
    nav = _NavegadorFalso(
        {
            "https://a/1": col.Pagina("https://a/1", texto),
            "https://a/2": col.Bloqueado("https://a/2: proteção contra robôs"),
            "https://a/3": col.Pagina("https://a/3", texto),
        }
    )

    async def extrair(pagina, cliente, modelo):
        return [{"tema": "biblioteca", "texto": "O IFG Câmpus Inhumas tem biblioteca."}]

    monkeypatch.setattr(col, "extrair_fatos", extrair)
    conf = {"urls": ["https://a/1", "https://a/edital-2026", "https://a/2", "https://a/3"]}
    resumo = asyncio.run(col.coletar_fonte("campus", conf, nav, (None, "m"), tmp_path))
    assert nav.pedidas == ["https://a/1", "https://a/2"]
    assert resumo.paginas == 1 and len(resumo.novos) == 1
    assert any("edital" in a for a in resumo.avisos)
    assert any("parou" in a for a in resumo.avisos)
    assert (tmp_path / "campus" / "bruto").is_dir()


def test_extrair_fatos_filtra_a_saida_do_llm():
    class Cliente:
        class chat:  # noqa: N801
            class completions:  # noqa: N801
                @staticmethod
                async def create(**_):
                    conteudo = (
                        '{"fatos": [{"tema": "cursos", "texto": "O câmpus tem curso de química."},'
                        ' {"tema": "x", "texto": "O diretor é João Pedro Alves."}]}'
                    )
                    return NS(choices=[NS(message=NS(content=conteudo))])

    fatos = asyncio.run(col.extrair_fatos(col.Pagina("u", "t"), Cliente(), "m"))
    assert fatos == [{"tema": "cursos", "texto": "O câmpus tem curso de química."}]
