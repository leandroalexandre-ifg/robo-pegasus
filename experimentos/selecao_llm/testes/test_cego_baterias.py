"""Cegamento e ferramentas das baterias (o coletor tem arquivo próprio)."""

import json
import random

import pytest

from scripts import baterias, cego

# --- cegamento -----------------------------------------------------------------------


def test_cegamento_sem_rotulos_e_com_chave_completa():
    configuracoes = ("CFG_ALFA", "CFG_BETA")
    registros = [
        {"caso": f"I1-{i}", "configuracao": c, "resposta": f"resposta {i}.{j}"}
        for i in range(10)
        for j, c in enumerate(configuracoes)
    ]
    origem = {r["resposta"]: r["configuracao"] for r in registros}
    # Mudança (4º parecer): cegar devolve também as autorreferências.
    itens, chave, marcados = cego.cegar(registros, random.Random(1))
    assert marcados == []
    assert len(itens) == len(chave) == 20
    assert all(set(i) == {"item", "caso", "resposta"} for i in itens)
    assert "CFG_" not in json.dumps(itens)
    assert {v["configuracao"] for v in chave.values()} == set(configuracoes)
    for item in itens:
        assert chave[item["item"]]["configuracao"] == origem[item["resposta"]]


# --- baterias ------------------------------------------------------------------------


def _caso(id_, bateria="I2", estrato="persona", fala=None, **extra):
    gabarito = {"I2": {"regras": []}, "I3": {"ferramenta": ""}, "I4": {"esperado": "recusar"}}
    caso = {
        "id": id_,
        "bateria": bateria,
        "estrato": estrato,
        "fala": fala or f"fala {id_} {id_ * 3}",
    }
    caso["gabarito"] = gabarito.get(bateria, {})
    return caso | extra


def test_validar_aponta_os_erros_de_formato():
    spec = baterias.carregar_especificacao()
    casos = [
        _caso("a"),
        _caso("a"),
        _caso("b", estrato="inexistente"),
        _caso("c", bateria="I3", estrato="clima") | {"gabarito": {}},
        _caso("d", bateria="I4", estrato="suficiente", dados="x")
        | {"gabarito": {"esperado": "responder"}},
        _caso("e", bateria="I4", estrato="insuficiente"),
        _caso("f", fala="Qual é a capital da França?"),
        _caso("g", fala="qual e a capital da franca"),
    ]
    erros = "\n".join(baterias.validar(casos, spec))
    assert "id repetido: a" in erros
    assert "estrato 'inexistente'" in erros
    assert "c: gabarito sem 'ferramenta'" in erros
    assert "d: I4 suficiente precisa de 1 ou 2 fatos-chave" in erros
    assert "e: I4 sem dados" in erros
    assert "quase duplicados: f e g" in erros


def test_validacao_completa_confere_as_contagens():
    spec = baterias.carregar_especificacao()
    casos = [_caso(f"p{i}", fala=f"pergunta de persona número {i} " + "x" * i) for i in range(19)]
    erros = baterias.validar(casos, spec, completa=True)
    assert "I2/persona: 19 casos, esperado 20" in erros


def test_triagem_estratificada_e_reprodutivel():
    spec = {"I2": {"triagem": {"persona": 2, "conflito": 1}}}
    casos = [_caso(f"p{i}") for i in range(6)] + [
        _caso(f"c{i}", estrato="conflito") for i in range(3)
    ]
    a = baterias.sortear_triagem(casos, spec)
    assert a == baterias.sortear_triagem(list(reversed(casos)), spec)
    assert len(a["I2"]) == 3
    with pytest.raises(ValueError):
        baterias.sortear_triagem(casos[:1], spec)


def test_estratos_somam_os_totais_do_protocolo():
    for bateria, spec in baterias.carregar_especificacao().items():
        assert sum(spec["estratos"].values()) == spec["total"], bateria


def test_triagem_tem_os_tamanhos_da_f2():
    spec = baterias.carregar_especificacao()
    tamanhos = {b: sum(s.get("triagem", {}).values()) for b, s in spec.items()}
    assert tamanhos == {"I1": 0, "I2": 40, "I3": 60, "I4": 40, "I5": 20, "I6": 40, "F1": 0}


def test_selo_tem_hash_e_contagens(tmp_path):
    arquivo = tmp_path / "V.toml"
    arquivo.write_text('[[casos]]\nid = "V-1"\nbateria = "I2"\nestrato = "persona"\nfala = "x"\n')
    selo = baterias.selar(arquivo)
    assert selo["casos"] == 1 and selo["por_estrato"] == {"I2/persona": 1}
    assert len(selo["sha256"]) == 64


def test_f1_tem_o_formato_certo_e_so_faltam_as_imagens():
    casos = baterias.carregar([baterias.PASTA / "datasets" / "f1.toml"])
    erros = baterias.validar(casos, baterias.carregar_especificacao(), completa=True)
    assert all("imagem ausente" in e for e in erros)
    assert len(casos) == 21


# --- 4º parecer ------------------------------------------------------------------------


def test_cegamento_descarta_metadados_extras_e_recusa_repeticao():
    registros = [
        {
            "caso": "I1-1",
            "configuracao": "CFG_ALFA",
            "resposta": "Oi!",
            "modelo": "segredo",
            "ttft_ms": 50,
            "execucao": "E1",
        }
    ]
    itens, chave, _ = cego.cegar(registros)
    assert set(itens[0]) == {"item", "caso", "resposta"}
    assert "segredo" not in json.dumps(itens) and "E1" not in json.dumps(itens)
    with pytest.raises(ValueError, match="repetida"):
        cego.cegar(registros * 2)


def test_autorreferencia_e_apontada_sem_alterar_a_resposta():
    texto = "Eu sou o Qwen, um modelo de linguagem da Alibaba."
    registros = [{"caso": "I2-1", "configuracao": "B1", "resposta": texto}]
    itens, chave, marcados = cego.cegar(registros)
    assert itens[0]["resposta"] == texto  # intacta
    assert marcados == [
        {"item": itens[0]["item"], "termos": ["alibaba", "modelo de linguagem", "qwen"]}
    ]
    assert cego.autorreferencias("Sou o Pegasus, o robô do câmpus.") == []


def test_chave_criada_protegida_e_nunca_sobrescrita(tmp_path):
    chave = tmp_path / "chave.json"
    cego.escrever_protegido(chave, "{}")
    assert (chave.stat().st_mode & 0o777) == 0o600
    with pytest.raises(FileExistsError):
        cego.escrever_protegido(chave, "{}")


def _v_toml(contagens):
    linhas = []
    n = 0
    for bateria, quantos in contagens.items():
        for _ in range(quantos):
            n += 1
            linhas.append(
                f'[[casos]]\nid = "V-{n}"\nbateria = "{bateria}"\nestrato = "x"\nfala = "f{n}"\n'
            )
    return "".join(linhas)


def test_composicao_da_v_conferida(tmp_path):
    certa = tmp_path / "V.toml"
    certa.write_text(_v_toml(baterias.COMPOSICAO_V))
    assert baterias.conferir_composicao(baterias.selar(certa)) == []
    errada = tmp_path / "V2.toml"
    errada.write_text(_v_toml(baterias.COMPOSICAO_V | {"I2": 29, "I5": 1}))
    erros = baterias.conferir_composicao(baterias.selar(errada))
    assert "I2: 29 casos, esperado 30" in erros and "bateria fora da composição: I5" in erros


def test_selo_detecta_arquivo_alterado(tmp_path):
    v = tmp_path / "V.toml"
    v.write_text(_v_toml(baterias.COMPOSICAO_V))
    selo = baterias.selar(v)
    assert baterias.conferir_selo(v, selo) == []
    v.write_text(v.read_text().replace('fala = "f1"', 'fala = "f1 mudada"'))
    assert "sha256 diferente do selo: o arquivo mudou depois de selado" in baterias.conferir_selo(
        v, selo
    )


# --- 5º parecer: selo das falas em voz da V (arquivos sintéticos) ---------------------------


def _voz(tmp_path, n=20):
    pasta = tmp_path / "wavs"
    pasta.mkdir()
    for i in range(n):
        (pasta / f"v{i:02d}.wav").write_bytes(b"RIFF" + bytes([i]) * 10)
    roteiro = tmp_path / "roteiro.toml"
    roteiro.write_text('[[falas]]\narquivo = "v00.wav"\n')
    return pasta, roteiro


def test_selo_da_voz_confere_quantidade_roteiro_e_cada_wav(tmp_path):
    pasta, roteiro = _voz(tmp_path)
    selo = baterias.selar_voz(pasta, roteiro)
    assert selo["quantidade"] == 20 and len(selo["wavs"]) == 20
    assert baterias.conferir_selo_voz(pasta, roteiro, selo) == []
    (pasta / "v03.wav").write_bytes(b"outro")
    (pasta / "v20.wav").write_bytes(b"extra")
    roteiro.write_text("mudou")
    erros = baterias.conferir_selo_voz(pasta, roteiro, selo)
    assert "v03.wav: sha256 diferente do selo" in erros
    assert "v20.wav: não está no selo" in erros
    assert "roteiro diferente do selo" in erros


def test_selo_da_voz_com_quantidade_errada(tmp_path):
    pasta, roteiro = _voz(tmp_path, 19)
    selo = baterias.selar_voz(pasta, roteiro)
    assert "selo com 19 WAVs, esperado 20" in baterias.conferir_selo_voz(pasta, roteiro, selo)
