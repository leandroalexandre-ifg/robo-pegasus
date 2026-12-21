"""experimento_env: o arquivo vem do resumo do log da API, nunca do pegasus.env."""

import stat

import pytest

from app.config import carregar_config
from scripts import experimento_env as ee

# A linha real do log da produção (2026-12-17 23:34:52), sem tokens nem chaves.
LOG = (
    '2026-12-17 23:34:52,799 INFO pegasus: configuração: {"ativacao": "palavra", '
    '"tablets": ["teste-1", "tablet-01", "bateria"], "max_sessoes": 4, '
    '"conversa_s": 8.0, "emocao_modo": "paralelo", '
    '"llm_modelo": "RedHatAI/Qwen3.5-9B-FP8-dynamic", "api": "127.0.0.1:8100", '
    '"voz": "pt_BR-faber-medium", "persona": "/x/servidor/persona.toml", '
    '"ferramentas": ["data_hora", "clima", "wikipedia", "busca_web", "calcular"], '
    '"fuso": "America/Sao_Paulo", "transparencia": "ligada", "cidade": "Inhumas", '
    '"campus_local": "inhumas", "vad_silencio_ms": 750, "vad_previa_ms": 300, '
    '"memoria_turnos": 6, "memoria_s": 180.0, "log_turnos": "/x (30 dias)", '
    '"whisper": "large-v3, cuda (GPUGPU-6ce94312-98a9-6091-6f22-a379d666ab14), '
    'int8_float16", "sentido": "desligado", "emocao_espera_ms": 1000}\n'
)


def _ler(texto):
    return dict(
        linha.split("=", 1) for linha in texto.splitlines() if linha and not linha.startswith("#")
    )


def test_a_configuracao_da_api_experimental_reproduz_o_resumo_da_producao(tmp_path):
    texto, origens = ee.conteudo(ee.resumo_do_log("outra linha\n" + LOG), tmp_path, tmp_path)
    env = _ler(texto)
    config = carregar_config(env)
    assert config.ativacao == "palavra" and config.emocao_modo == "paralelo"
    assert config.llm_modelo == "RedHatAI/Qwen3.5-9B-FP8-dynamic"
    assert list(config.ferramentas) == ["data_hora", "clima", "wikipedia", "busca_web", "calcular"]
    assert config.transparencia and config.campus_local == "inhumas"
    assert config.whisper_modelo == "large-v3" and config.whisper_precisao == "int8_float16"
    assert config.vad_silencio_s == 0.75 and config.memoria_turnos == 6
    # isolamento
    assert config.api_porta == 8110 and config.llm_url == "http://127.0.0.1:8111/v1"
    assert config.max_sessoes == 8 and config.instrumentacao
    assert str(config.log_pasta).startswith(str(tmp_path))
    assert env["HF_HUB_OFFLINE"] == "1" and env["CUDA_VISIBLE_DEVICES"].startswith("GPU-")
    assert env["PYTHONPATH"] == str(tmp_path / "repo" / "servidor")
    assert [n for n, _ in config.tablets] == ee.TABLETS
    assert origens["PEGASUS_TABLETS"] == "tokens novos"
    assert origens["PEGASUS_ATIVACAO"] == "produção (log da API)"


def test_resumo_sem_campo_ou_sem_linha_e_recusado():
    with pytest.raises(ee.ResumoInvalido):
        ee.resumo_do_log("nada aqui\n")
    with pytest.raises(ee.ResumoInvalido, match="whisper"):
        ee.funcionais({**ee.resumo_do_log(LOG), "whisper": "large-v3"})
    resumo = ee.resumo_do_log(LOG)
    del resumo["cidade"]
    with pytest.raises(ee.ResumoInvalido, match="cidade"):
        ee.funcionais(resumo)


def test_gravado_com_modo_600_e_sem_sobrescrever(tmp_path):
    arquivo = tmp_path / "cfg" / "experimento.env"
    texto, _ = ee.conteudo(ee.resumo_do_log(LOG), tmp_path, tmp_path)
    sha = ee.gravar(arquivo, texto)
    assert stat.S_IMODE(arquivo.stat().st_mode) == 0o600 and len(sha) == 64
    with pytest.raises(FileExistsError):
        ee.gravar(arquivo, texto)
    assert ee.gravar(arquivo, texto, substituir=True) == sha


def test_tokens_novos_e_distintos():
    valores = ee.tablets().split(",")
    tokens = [v.split(":", 1)[1] for v in valores]
    assert len(set(tokens)) == len(ee.TABLETS) and all(len(t) >= 32 for t in tokens)
