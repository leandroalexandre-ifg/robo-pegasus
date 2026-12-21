"""verificar_exclusividade (E2, §4.2), só com comandos simulados.

Reescrito no 4º parecer porque a interface mudou (modo e PIDs pelo cgroup das
unidades autorizadas); as expectativas da versão anterior continuam todas aqui.
"""

import pytest

from scripts.comum import UUID_5090
from scripts.exclusividade import Estado, Indeterminado, verificar_exclusividade

GPU0 = "GPU-00000000-0000-0000-0000-000000000000"
LINHA_5090 = f"{UUID_5090}, NVIDIA GeForce RTX 5090, 17613 MiB, 32607 MiB\n"
# PIDs por unidade (cgroup simulado). Mudança do 5º parecer: os caminhos passaram de
# "/u/X.service" ao formato real do systemd --user, porque agora o cgroup precisa ser o
# da própria unidade no gerenciador do usuário.
RAIZ = "/user.slice/user-1000.slice/user@1000.service/app.slice"
CGROUPS = {
    f"{RAIZ}/pegasus-llm.service": {10},
    f"{RAIZ}/pegasus-api.service": {11},
    f"{RAIZ}/pegasus-exp-vllm.service": {20},
    f"{RAIZ}/pegasus-sup-vigia.service": {30},
}
UNIDADES = {
    "pegasus-llm": "active",
    "pegasus-api": "active",
    "pegasus-busca": "active",
    "pegasus-exp-vllm": "active",
    "pegasus-sup-vigia": "active",
}


class Sistema:
    def __init__(self, **kw):
        self.scitech = kw.get("scitech", (3, "inactive\ninactive\n"))
        self.gpus = kw.get("gpus", (0, LINHA_5090))
        self.apps = kw.get("apps", (0, ""))
        self.unidades = kw.get("unidades", dict(UNIDADES))
        self.list_units = kw.get("list_units")
        self.show = kw.get("show")
        self.falha = kw.get("falha")
        self.comandos = []

    def __call__(self, comando, limite):
        texto = " ".join(comando)
        self.comandos.append(texto)
        if self.falha and self.falha in texto:
            raise TimeoutError(texto)
        if "is-active" in texto:
            return self.scitech
        if "--query-gpu" in texto:
            return self.gpus
        if "--query-compute-apps" in texto:
            return self.apps
        if "list-units" in texto:
            if self.list_units is not None:
                return self.list_units
            linhas = [f"{u}.service loaded {e} running x" for u, e in self.unidades.items()]
            return 0, "\n".join(linhas) + "\n"
        if " show " in texto:
            if self.show is not None:
                return self.show
            unidade = comando[3]
            estado = self.unidades[unidade]
            cgroup = f"{RAIZ}/{unidade}.service" if estado != "inactive" else ""
            return 0, f"ControlGroup={cgroup}\nActiveState={estado}\n"
        raise AssertionError(f"comando inesperado: {texto}")


def ler(caminho):
    if caminho not in CGROUPS:
        raise Indeterminado(caminho)
    return CGROUPS[caminho]


def _apps(*pids, uuid=UUID_5090):
    return 0, "".join(f"{uuid}, {p}, 1000 MiB, python\n" for p in pids)


def _v(sistema, modo="inicio"):
    return verificar_exclusividade(sistema, modo, ler)


def test_livre_sem_processos():
    r = _v(Sistema())
    assert r.estado == Estado.LIVRE and not r.motivos


def test_livre_com_processos_da_producao_no_inicio():
    assert _v(Sistema(apps=_apps(10, 11))).estado == Estado.LIVRE


@pytest.mark.parametrize(
    "estado", ["active", "activating", "deactivating", "reloading", "refreshing", "failed"]
)
def test_qualquer_estado_que_nao_seja_inactive_impede(estado):
    # Mudança do 5º parecer: com uma unidade ativa, o systemd sai com 0 ("pelo menos
    # uma ativa"); antes o teste usava 3 para todas, seguindo a regra errada.
    codigo = 0 if estado == "active" else 3
    r = _v(Sistema(scitech=(codigo, f"inactive\n{estado}\n")))
    assert r.estado == Estado.CONFLITO
    assert any(estado in m for m in r.motivos)


@pytest.mark.parametrize("saida", ["", "inactive\n", "???\ninactive\n", "inactive\n\n"])
def test_saida_do_systemctl_que_nao_se_interpreta_e_inconclusiva(saida):
    assert _v(Sistema(scitech=(3, saida))).estado == Estado.INCONCLUSIVO


@pytest.mark.parametrize("codigo", [1, 4, 5, 127])
def test_codigo_inesperado_do_is_active_e_inconclusivo(codigo):
    assert _v(Sistema(scitech=(codigo, "inactive\ninactive\n"))).estado == Estado.INCONCLUSIVO


def test_codigo_incoerente_com_a_saida_e_inconclusivo():
    # código 0 diz "pelo menos uma ativa", mas a saída diz inactive: não se confia
    assert _v(Sistema(scitech=(0, "inactive\ninactive\n"))).estado == Estado.INCONCLUSIVO
    # código 3 diz "nenhuma ativa", mas a saída tem uma active
    assert _v(Sistema(scitech=(3, "active\ninactive\n"))).estado == Estado.INCONCLUSIVO


def test_uma_unidade_ativa_com_codigo_zero_e_conflito():
    # Comportamento real do systemd com várias unidades (5º parecer).
    r = _v(Sistema(scitech=(0, "active\ninactive\n")))
    assert r.estado == Estado.CONFLITO


@pytest.mark.parametrize("falha", ["is-active", "--query-gpu", "--query-compute-apps"])
def test_timeout_de_qualquer_consulta_e_inconclusivo(falha):
    assert _v(Sistema(falha=falha, apps=_apps(10))).estado == Estado.INCONCLUSIVO


@pytest.mark.parametrize(
    "gpus",
    [
        (0, f"{GPU0}, outra, 0 MiB, 1 MiB\n"),  # 5090 ausente
        (0, ""),  # listagem vazia
        (0, LINHA_5090 * 2),  # duas vezes
        (0, "No devices were found\n"),  # mensagem no lugar da tabela
        (0, f"{UUID_5090}, nome\n"),  # campos faltando
        (9, LINHA_5090),  # código de erro
    ],
)
def test_listagem_de_gpus_invalida_e_inconclusiva(gpus):
    assert _v(Sistema(gpus=gpus)).estado == Estado.INCONCLUSIVO


@pytest.mark.parametrize(
    "apps",
    [
        (6, ""),  # código de erro com saída vazia não é "sem processos"
        (0, f"{UUID_5090}, abc, 1000 MiB, python\n"),  # PID não numérico
        (0, f"{UUID_5090}, 10, [N/A], python\n"),  # memória indisponível
        (0, f"{UUID_5090}, 10\n"),  # campos faltando
        (0, "GPU-5090, 10, 1000 MiB, python\n"),  # UUID malformado
        (0, f"{UUID_5090}, 0, 1000 MiB, python\n"),  # PID zero
    ],
)
def test_linha_de_processo_invalida_e_inconclusiva(apps):
    assert _v(Sistema(apps=apps)).estado == Estado.INCONCLUSIVO


def test_saida_vazia_legitima_so_com_codigo_zero():
    assert _v(Sistema(apps=(0, ""))).estado == Estado.LIVRE
    assert _v(Sistema(apps=(0, "\n"))).estado == Estado.LIVRE


def test_nome_de_processo_com_virgula_nao_quebra_a_linha():
    r = _v(Sistema(apps=(0, f"{UUID_5090}, 10, 1000 MiB, python, -m, vllm\n")))
    assert r.estado == Estado.LIVRE and r.processos_5090[0]["pid"] == 10


def test_processo_alheio_na_5090_e_conflito_mesmo_com_memoria_livre():
    r = _v(Sistema(apps=_apps(10, 99)))
    assert r.estado == Estado.CONFLITO
    assert "PID 99" in r.motivos[0]


def test_processo_em_outra_gpu_nao_conta():
    assert _v(Sistema(apps=_apps(99, uuid=GPU0))).estado == Estado.LIVRE


def test_supervisao_nunca_e_consumidora_autorizada():
    for modo in ("inicio", "experimento", "restauracao"):
        assert _v(Sistema(apps=_apps(30)), modo).estado == Estado.CONFLITO


def test_experimental_remanescente_impede_a_restauracao():
    r = _v(Sistema(apps=_apps(10, 20)), "restauracao")
    assert r.estado == Estado.CONFLITO and "PID 20" in r.motivos[0]


def test_no_experimento_so_a_inferencia_experimental_e_autorizada():
    assert _v(Sistema(apps=_apps(20)), "experimento").estado == Estado.LIVRE
    assert _v(Sistema(apps=_apps(10)), "experimento").estado == Estado.CONFLITO


def test_unidade_em_transicao_com_cgroup_vale_pelo_cgroup():
    sistema = Sistema(apps=_apps(10))
    sistema.unidades["pegasus-llm"] = "activating"
    assert _v(sistema).estado == Estado.LIVRE


def test_falha_no_cgroup_e_inconclusiva():
    def quebrado(caminho):
        raise Indeterminado("sem permissão")

    r = verificar_exclusividade(Sistema(apps=_apps(10)), "inicio", quebrado)
    assert r.estado == Estado.INCONCLUSIVO


@pytest.mark.parametrize(
    "kw",
    [
        {"list_units": (1, "")},  # list-units falhou
        {"show": (1, "")},  # show falhou
        {"show": (0, "ActiveState=active\n")},  # sem ControlGroup
        {"show": (0, "ControlGroup=\nActiveState=active\n")},  # ativa sem cgroup
    ],
)
def test_falha_ao_obter_as_unidades_autorizadas_e_inconclusiva(kw):
    assert _v(Sistema(apps=_apps(10), **kw)).estado == Estado.INCONCLUSIVO


def test_sem_processos_nao_consulta_os_cgroups():
    sistema = Sistema()
    _v(sistema)
    assert not any("list-units" in c for c in sistema.comandos)


def test_conflito_prevalece_sobre_inconclusivo():
    r = _v(Sistema(scitech=(0, "active\ninactive\n"), falha="--query-gpu"))  # código real
    assert r.estado == Estado.CONFLITO


def test_nenhuma_combinacao_inconclusiva_da_livre():
    casos = [
        Sistema(falha="is-active"),
        Sistema(gpus=(0, "")),
        Sistema(apps=(1, "")),
        Sistema(apps=_apps(10), list_units=(1, "")),
    ]
    assert all(_v(s).estado != Estado.LIVRE for s in casos)


def test_modo_desconhecido():
    with pytest.raises(ValueError):
        verificar_exclusividade(Sistema(), "qualquer")


def test_so_consulta_o_scitech_pelo_is_active():
    sistema = Sistema(apps=_apps(10, 11))
    _v(sistema)
    do_scitech = [c for c in sistema.comandos if "scitechear" in c]
    assert do_scitech == ["systemctl --user is-active scitechear-api scitechear-worker"]


# --- 5º parecer: o cgroup precisa ser o da própria unidade ------------------------------


@pytest.mark.parametrize(
    "cgroup",
    [
        f"{RAIZ}/pegasus-api.service",  # o de outra unidade do Pegasus
        f"{RAIZ}/scitechear-api.service",  # o de uma unidade alheia
        "/system.slice/pegasus-llm.service",  # fora do gerenciador do usuário
        "/user.slice/user-1000.slice/user@1001.service/app.slice/pegasus-llm.service",
        f"{RAIZ}/pegasus-llm.service/../x",
    ],
)
def test_cgroup_que_nao_e_o_da_unidade_e_inconclusivo(cgroup):
    sistema = Sistema(apps=_apps(10), show=(0, f"ControlGroup={cgroup}\nActiveState=active\n"))
    r = _v(sistema)
    assert r.estado == Estado.INCONCLUSIVO and any("cgroup" in m for m in r.motivos)


def test_cgroup_da_unidade_aceita_fatias_intermediarias():
    from scripts.exclusividade import cgroup_da_unidade

    assert cgroup_da_unidade("pegasus-llm", f"{RAIZ}/pegasus-llm.service")
    assert cgroup_da_unidade(
        "pegasus-exp-vllm", "/user.slice/user-7.slice/user@7.service/pegasus-exp-vllm.service"
    )
    assert not cgroup_da_unidade("pegasus-llm", f"{RAIZ}/pegasus-llm-x.service")
