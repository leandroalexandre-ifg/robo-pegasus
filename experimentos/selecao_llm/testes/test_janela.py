"""Janela e recuperação (E2, §4.3), com comandos e verificações simulados.

Nenhum comando real é executado: o executor falso só registra e responde.
"""

import pytest

from scripts import janela
from scripts.comum import UUID_5090
from scripts.exclusividade import Estado, Resultado

PRODUCAO = [(100, 15196), (101, 2402)]  # vLLM e API de produção
EXPERIMENTAL = [(200, 20000)]


class Sistema:
    """Estado simulado: processos na 5090, unidades e o que foi executado."""

    def __init__(self, verificacoes=None, llm_ativo=True, hash_llm="aaa"):
        self.gpu = list(PRODUCAO)
        self.comandos: list[str] = []
        self.verificacoes = list(verificacoes or [])
        self.llm_ativo = llm_ativo
        self.hash_llm = hash_llm
        self.exp_cgroup = {200}

    def verificar(self):
        estado = self.verificacoes.pop(0) if self.verificacoes else Estado.LIVRE
        return Resultado(estado, [] if estado == Estado.LIVRE else ["simulado"])

    def executor(self, comando, limite):
        texto = " ".join(comando)
        self.comandos.append(texto)
        if "--query-gpu" in texto:
            return 0, f"{UUID_5090}, NVIDIA GeForce RTX 5090, 1 MiB, 32607 MiB\n"
        if "--query-compute-apps" in texto:
            return 0, "".join(f"{UUID_5090}, {p}, python, {m} MiB\n" for p, m in self.gpu)
        if texto.endswith("pegasus-desligar"):
            self.gpu = [g for g in self.gpu if g not in PRODUCAO]
            return 0, ""
        if texto.endswith("pegasus-ligar"):
            self.gpu = [*self.gpu, *PRODUCAO]
            return 0, ""
        if "stop pegasus-exp-*" in texto:
            self.gpu = [g for g in self.gpu if g[0] not in self.exp_cgroup]
            return 0, ""
        if "list-units" in texto:
            return 0, "pegasus-exp-vllm.service loaded active running x\n"
        if "ControlGroup" in texto:
            return 0, "/user.slice/app.slice/pegasus-exp-vllm.service\n"
        if "is-active pegasus-llm" in texto:
            return (0, "active") if self.llm_ativo else (3, "activating")
        if texto.startswith("readlink"):
            return 0, "/x/servidor/llm/qwen3.5-9b.env\n"
        if texto.startswith("sha256sum"):
            caminho = comando[1]
            return 0, f"{self.hash_llm if caminho.endswith('9b.env') else 'bbb'}  {caminho}\n"
        if "systemctl --user show" in texto:
            return 0, "Id=pegasus-llm.service\nActiveState=active\n"
        if texto.startswith("journalctl"):
            return 0, "INFO non-default args: {'model': 'x'}\n"
        if texto.startswith("git"):
            return 0, "05558ce\n"
        if texto.startswith("curl"):
            return 0, '{"llm": {"disponivel": true}}'
        return 0, ""


@pytest.fixture
def amb(tmp_path, monkeypatch):
    monkeypatch.setattr(janela, "ler_cgroup", lambda caminho: {200})

    def criar(**kwargs):
        s = Sistema(**kwargs)
        relogio = iter(range(10**6))
        a = janela.Ambiente(
            executor=s.executor,
            verificar=s.verificar,
            dormir=lambda _: None,
            agora=lambda: float(next(relogio)),
            exp=tmp_path / "exp",
            producao=tmp_path / "producao",
            python="python",
        )
        a.exp.mkdir()
        return a, s

    return criar


def _estado(amb_, s):
    return janela.registrar_estado(amb_)


def _indice(comandos, trecho):
    return next(i for i, c in enumerate(comandos) if trecho in c)


def test_janela_completa_na_ordem_certa(amb):
    a, s = amb()
    executados = []

    def passo(ambiente):
        executados.append("passo")
        s.gpu.append(EXPERIMENTAL[0])

    r = janela.executar_janela(a, [passo], 60, "teste")
    assert executados == ["passo"]
    assert r["r6"] == janela.RESTAURADA and r["r7"]["ok"]
    c = s.comandos
    assert _indice(c, "pegasus-sup-guarda") < _indice(c, "pegasus-desligar")
    assert _indice(c, "--on-active=4500s") >= 0  # 60 min + 15 min de folga
    assert _indice(c, "stop pegasus-exp-*") < _indice(c, "pegasus-ligar")
    # a supervisão só para depois da restauração e da verificação funcional
    assert _indice(c, "pegasus-ligar") < _indice(c, "stop pegasus-sup-guarda.timer")
    assert not any("stop pegasus-sup-*" in x for x in c)


def test_conflito_antes_da_janela_nao_desliga_a_producao(amb):
    a, s = amb(verificacoes=[Estado.CONFLITO])
    r = janela.executar_janela(a, [lambda _: None], 60, "teste")
    assert r["resultado"] == "cancelada_antes"
    assert not any("pegasus-desligar" in c for c in s.comandos)
    assert (a.exp / "ALERTA").exists()


def test_interrupcao_no_meio_faz_r5_e_r6_com_verificacao(amb):
    a, s = amb()

    def passo(ambiente):
        s.gpu.append(EXPERIMENTAL[0])
        raise janela.Interrompida("sinal")

    r = janela.executar_janela(a, [passo, lambda _: pytest.fail("não roda")], 60, "teste")
    assert r["interrompida"] == "sinal"
    assert r["r6"] == janela.RESTAURADA
    assert _indice(s.comandos, "stop pegasus-exp-*") < _indice(s.comandos, "pegasus-ligar")


@pytest.mark.parametrize("estado", [Estado.CONFLITO, Estado.INCONCLUSIVO])
def test_r6_sem_livre_nao_sobe_e_avisa(amb, estado):
    a, s = amb()
    registro = _estado(a, s)
    s.verificacoes = [estado]
    s.comandos.clear()
    assert janela.restaurar(a, registro, "teste") == janela.NAO_RESTAURADA
    assert not any("pegasus-ligar" in c for c in s.comandos)
    assert estado in (a.exp / "ALERTA").read_text()


def test_conflito_na_janela_mantem_a_producao_desligada(amb):
    # LIVRE no início; conflito na verificação do R6.
    a, s = amb(verificacoes=[Estado.LIVRE, Estado.CONFLITO])
    r = janela.executar_janela(a, [lambda _: None], 60, "teste")
    assert r["r6"] == janela.NAO_RESTAURADA and "r7" not in r
    assert not any(c.endswith("pegasus-ligar") for c in s.comandos)


def test_conflito_logo_depois_da_subida_desliga_o_pegasus(amb):
    a, s = amb()
    registro = _estado(a, s)
    s.verificacoes = [Estado.LIVRE, Estado.CONFLITO]
    assert janela.restaurar(a, registro, "teste") == janela.DESLIGADA_POR_CONFLITO
    assert s.comandos[-1].endswith("pegasus-desligar")


def test_r6_nao_sobe_se_a_inferencia_nao_saiu_da_gpu(amb):
    a, s = amb()
    registro = _estado(a, s)
    assert janela.restaurar(a, registro, "teste", gpu_livre=False) == janela.NAO_RESTAURADA
    assert not any("pegasus-ligar" in c for c in s.comandos)


def test_r6_nao_sobe_com_o_llm_env_trocado(amb):
    a, s = amb()
    registro = _estado(a, s)
    s.hash_llm = "outro"
    assert janela.restaurar(a, registro, "teste") == janela.NAO_RESTAURADA
    assert not any("pegasus-ligar" in c for c in s.comandos)


def test_r6_nao_sobe_o_que_ja_estava_desligado(amb):
    a, s = amb()
    registro = _estado(a, s) | {"producao_ativa": False}
    assert janela.restaurar(a, registro, "teste") == janela.MANTIDA_DESLIGADA
    assert not any("pegasus-ligar" in c for c in s.comandos)


def test_segunda_restauracao_nao_liga_de_novo(amb):
    a, s = amb()
    registro = _estado(a, s)
    assert janela.restaurar(a, registro, "trap") == janela.RESTAURADA
    assert janela.restaurar(a, registro, "guarda") == janela.RESTAURADA
    assert sum(c.endswith("pegasus-ligar") for c in s.comandos) == 1


def test_r6_espera_o_llm_e_avisa_se_nao_ficar_ativo(amb):
    a, s = amb(llm_ativo=False)
    registro = _estado(a, s)
    assert janela.restaurar(a, registro, "teste") == janela.NAO_RESTAURADA
    assert "não ficou ativo" in (a.exp / "ALERTA").read_text()


def test_vigia_cancela_o_experimento_e_nao_insiste(amb):
    a, s = amb()
    registro = _estado(a, s)
    a.fase.write_text("experimento")
    s.gpu = [EXPERIMENTAL[0]]
    s.verificacoes = [Estado.CONFLITO, Estado.CONFLITO, Estado.CONFLITO]
    assert janela.passo_vigia(a, registro) == "cancelou"
    assert a.cancelar.exists()
    assert any("stop pegasus-exp-*" in c for c in s.comandos)
    assert not any(c.endswith("pegasus-ligar") for c in s.comandos)
    assert janela.passo_vigia(a, registro) == "ja_cancelado"
    assert (a.exp / "ALERTA").read_text().count("vigia: ") == 1


def test_vigia_depois_da_restauracao_desliga_o_pegasus(amb):
    a, s = amb()
    registro = _estado(a, s)
    a.fase.write_text(janela.RESTAURADA)
    s.verificacoes = [Estado.INCONCLUSIVO]
    assert janela.passo_vigia(a, registro) == "desligou_producao"
    assert s.comandos[-1].endswith("pegasus-desligar")


def test_unidade_fora_dos_prefixos_e_recusada(amb):
    a, _ = amb()
    with pytest.raises(ValueError):
        janela.iniciar_unidade(a, "pegasus-llm", ["x"])
    with pytest.raises(ValueError):
        janela.iniciar_unidade(a, "scitechear-api", ["x"])


def test_r5_para_so_a_inferencia(amb):
    a, s = amb()
    s.gpu.append(EXPERIMENTAL[0])
    assert janela.limpar_inferencia(a)
    paradas = [c for c in s.comandos if " stop " in c]
    assert paradas == ["systemctl --user stop pegasus-exp-*"]


def test_r0_registra_hashes_sem_ler_conteudo(amb):
    a, s = amb()
    registro = _estado(a, s)
    assert registro["sha256"]["llm_env"] == "aaa"
    assert registro["sha256"]["pegasus_env"] == "bbb"
    assert registro["producao_ativa"] is True
    assert registro["args_vllm"] == "{'model': 'x'}"
    assert {p["pid"] for p in registro["processos_5090"]} == {100, 101}
