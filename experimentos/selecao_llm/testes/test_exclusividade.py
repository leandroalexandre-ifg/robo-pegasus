"""verificar_exclusividade (E2, §4.2), com comandos simulados."""

import pytest

from scripts.comum import UUID_5090
from scripts.exclusividade import Estado, verificar_exclusividade

GPU0 = "GPU-00000000-0000-0000-0000-000000000000"


def _executor(unidades="inactive\ninactive\n", gpus=None, apps="", falha=None):
    gpus = f"{UUID_5090}, NVIDIA GeForce RTX 5090, 17613 MiB, 32607 MiB\n" if gpus is None else gpus

    def executar(comando, limite):
        texto = " ".join(comando)
        if falha and falha in texto:
            raise TimeoutError(texto)
        if "is-active" in texto:
            return 3, unidades
        if "--query-gpu" in texto:
            return 0, gpus
        if "--query-compute-apps" in texto:
            return 0, apps
        raise AssertionError(f"comando inesperado: {texto}")

    return executar


def _pids(*pids):
    return lambda executor: set(pids)


def _apps(*pids):
    return "".join(f"{UUID_5090}, {p}, python, 1000 MiB\n" for p in pids)


def test_livre_sem_processos():
    r = verificar_exclusividade(_executor(), _pids())
    assert r.estado == Estado.LIVRE and not r.motivos


def test_livre_com_processos_do_pegasus():
    r = verificar_exclusividade(_executor(apps=_apps(10, 11)), _pids(10, 11, 12))
    assert r.estado == Estado.LIVRE


@pytest.mark.parametrize(
    "estado", ["active", "activating", "deactivating", "reloading", "refreshing", "failed"]
)
def test_qualquer_estado_que_nao_seja_inactive_impede(estado):
    r = verificar_exclusividade(_executor(unidades=f"inactive\n{estado}\n"), _pids())
    assert r.estado == Estado.CONFLITO
    assert any(estado in m for m in r.motivos)


@pytest.mark.parametrize("saida", ["", "inactive\n", "???\ninactive\n"])
def test_saida_do_systemctl_que_nao_se_interpreta_e_inconclusiva(saida):
    r = verificar_exclusividade(_executor(unidades=saida), _pids())
    assert r.estado == Estado.INCONCLUSIVO


@pytest.mark.parametrize("falha", ["is-active", "--query-gpu", "--query-compute-apps"])
def test_timeout_de_qualquer_consulta_e_inconclusivo(falha):
    r = verificar_exclusividade(_executor(falha=falha), _pids())
    assert r.estado == Estado.INCONCLUSIVO


def test_5090_ausente_da_listagem_e_inconclusivo():
    r = verificar_exclusividade(_executor(gpus=f"{GPU0}, outra, 0 MiB, 1 MiB\n"), _pids())
    assert r.estado == Estado.INCONCLUSIVO


def test_processo_alheio_na_5090_e_conflito_mesmo_com_memoria_livre():
    r = verificar_exclusividade(_executor(apps=_apps(10, 99)), _pids(10))
    assert r.estado == Estado.CONFLITO
    assert "PID 99" in r.motivos[0]


def test_processo_em_outra_gpu_nao_conta():
    apps = f"{GPU0}, 99, python, 1000 MiB\n"
    assert verificar_exclusividade(_executor(apps=apps), _pids()).estado == Estado.LIVRE


def test_sem_os_pids_do_pegasus_e_inconclusivo():
    r = verificar_exclusividade(_executor(apps=_apps(10)), lambda executor: None)
    assert r.estado == Estado.INCONCLUSIVO


def test_conflito_prevalece_sobre_inconclusivo():
    r = verificar_exclusividade(_executor(unidades="active\n", apps=_apps(1)), _pids(1))
    assert r.estado == Estado.INCONCLUSIVO  # saída com uma linha só: não se interpreta
    r = verificar_exclusividade(
        _executor(unidades="active\ninactive\n", falha="--query-gpu"), _pids()
    )
    assert r.estado == Estado.CONFLITO
