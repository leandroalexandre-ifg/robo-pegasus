"""Janela e recuperação (E2, §4.3), com um sistema simulado.

Nenhum comando real é executado: o executor falso só registra e responde. Reescrito
no 4º parecer porque a interface mudou (máquina de estados persistida, modos da
verificação, passos com Contexto); os comportamentos da versão anterior continuam
cobertos aqui.
"""

import itertools
import json
import threading

import pytest

from scripts import janela
from scripts.comum import UUID_5090
from scripts.exclusividade import Estado, Resultado

PROC_PRODUCAO = {"pegasus-llm": (100, 15196), "pegasus-api": (101, 2402)}
PROC_EXP = (200, 20000)
TURNO = ["turno-teste"]


class Sistema:
    """Unidades, processos na 5090 e o que foi executado. Seguro para threads."""

    def __init__(self, tmp_path, ativas=("pegasus-llm", "pegasus-api", "pegasus-busca")):
        self.trava = threading.RLock()
        self.unidades = {
            u: ("active" if u in ativas else "inactive")
            for u in ("pegasus-llm", "pegasus-api", "pegasus-busca")
        }
        self.gpu = {
            PROC_PRODUCAO[u][0]: (PROC_PRODUCAO[u][1], u) for u in ativas if u in PROC_PRODUCAO
        }
        self.comandos: list[str] = []
        self.verificacoes: list[Estado] = []
        self.falhar: set[str] = set()  # trechos de comando que saem com código 1
        self.timeout: set[str] = set()  # trechos de comando que estouram o prazo
        self.exp_resiste = False
        self.sup_inativa = False
        self.hash_llm = "aaa"
        self.turnos = tmp_path / "turnos.jsonl"
        self.turno_registra = True
        self.status_ok = True

    def verificar(self, modo):
        """CONFLITO na restauração com processo experimental na GPU; LIVRE no resto,
        salvo os estados forçados em `verificacoes`."""
        with self.trava:
            if self.verificacoes:
                estado = self.verificacoes.pop(0)
            elif modo == "restauracao" and any(
                u.startswith("pegasus-exp-") for _, u in self.gpu.values()
            ):
                estado = Estado.CONFLITO
            else:
                estado = Estado.LIVRE
            return Resultado(estado, modo, [] if estado == Estado.LIVRE else ["simulado"])

    def iniciadas(self, unidade):
        return sum(c == f"systemctl --user start {unidade}" for c in self.comandos)

    def __call__(self, comando, limite):
        with self.trava:
            return self._executar(comando)

    def _executar(self, comando):
        texto = " ".join(comando)
        self.comandos.append(texto)
        if any(t in texto for t in self.timeout):
            raise TimeoutError(texto)
        if any(t in texto for t in self.falhar):
            return 1, ""
        if "--query-gpu" in texto:
            return 0, f"{UUID_5090}, NVIDIA GeForce RTX 5090, 1 MiB, 32607 MiB\n"
        if "--query-compute-apps" in texto:
            return 0, "".join(
                f"{UUID_5090}, {pid}, {mem} MiB, python\n" for pid, (mem, _) in self.gpu.items()
            )
        if comando[:3] == ["systemd-run", "--user", "--unit"]:
            nome = comando[3]
            if nome.endswith("guarda"):
                self.unidades[f"{nome}.timer"] = "active"
            elif nome.startswith("pegasus-sup-"):
                self.unidades[nome] = "inactive" if self.sup_inativa else "active"
            else:
                self.unidades[nome] = "active"
                self.gpu[PROC_EXP[0]] = (PROC_EXP[1], nome)
            return 0, ""
        if comando[:3] == ["systemctl", "--user", "list-units"]:
            prefixo = comando[3].rstrip("*")
            linhas = [
                f"{u}.service loaded {e} x x"
                for u, e in self.unidades.items()
                if u.startswith(prefixo)
            ]
            return 0, "".join(f"{linha}\n" for linha in linhas)
        if comando[:3] == ["systemctl", "--user", "stop"]:
            for alvo in comando[3:]:
                if alvo == "pegasus-exp-*":
                    if self.exp_resiste:
                        continue
                    alvos = [u for u in self.unidades if u.startswith("pegasus-exp-")]
                else:
                    alvos = [alvo]
                for u in alvos:
                    self.unidades[u] = "inactive"
                    self.gpu = {p: v for p, v in self.gpu.items() if v[1] != u}
            return 0, ""
        if comando[:3] == ["systemctl", "--user", "start"]:
            u = comando[3]
            self.unidades[u] = "active"
            if u in PROC_PRODUCAO:
                self.gpu[PROC_PRODUCAO[u][0]] = (PROC_PRODUCAO[u][1], u)
            return 0, ""
        if comando[:3] == ["systemctl", "--user", "is-active"]:
            estados = [self.unidades.get(u, "inactive") for u in comando[3:]]
            codigo = 0 if all(e == "active" for e in estados) else 3
            return codigo, "".join(f"{e}\n" for e in estados)
        if comando[:3] == ["systemctl", "--user", "show"]:
            u = comando[3]
            return 0, f"ActiveState={self.unidades[u]}\nSubState=running\nMainPID=1\n"
        if texto.startswith("readlink"):
            return 0, "/x/servidor/llm/qwen3.5-9b.env\n"
        if texto.startswith("sha256sum"):
            caminho = comando[1]
            return 0, f"{self.hash_llm if caminho.endswith('9b.env') else 'bbb'}  {caminho}\n"
        if texto.startswith("journalctl"):
            return 0, "INFO non-default args: {'model': 'x'}\n"
        if texto.startswith("git"):
            return 0, "05558ce\n"
        if texto.startswith("curl") and "status" in texto:
            if not self.status_ok:
                return 7, ""
            return 0, json.dumps({"llm": {"disponivel": self.unidades["pegasus-llm"] == "active"}})
        if texto.startswith("curl") and "models" in texto:
            return 0, json.dumps({"data": [{"id": "qwen", "root": "/m/qwen"}]})
        if texto == "turno-teste":
            if self.turno_registra:
                registro = {"t": "9999-12-31T23:59:59", "tipo": "turno", "teste": True}
                with self.turnos.open("a") as f:
                    f.write(json.dumps(registro) + "\n")
            return 0, ""
        if texto.endswith("pegasus-status"):
            return 0, ""
        raise AssertionError(f"comando inesperado: {texto}")


@pytest.fixture
def criar(tmp_path):
    def fazer(**kwargs):
        s = Sistema(tmp_path, **kwargs)
        contador = itertools.count()
        trava = threading.Lock()

        def agora():
            with trava:
                return float(next(contador))

        a = janela.Ambiente(
            executor=s,
            verificar=s.verificar,
            dormir=lambda _: None,
            agora=agora,
            relogio=lambda: 1_800_000_000.0,
            exp=tmp_path / "exp",
            producao=tmp_path / "producao",
            python="python",
            turnos=s.turnos,
        )
        return a, s

    return fazer


def _ate_experimento(a, s, janela_id="J1"):
    """Uma janela já no experimento, com R0 gravado e uma unidade experimental na GPU
    (para testar os caminhos de recuperação diretamente)."""
    pasta = a.exp / "execucoes" / janela_id
    pasta.mkdir(parents=True)
    r0 = janela.registrar_estado(a)
    janela.escrever_atomico(pasta / "r0.json", r0)
    janela.escrever_atomico(
        a.arquivo_estado,
        {"janela": janela_id, "fase": "preparacao", "terminal": None, "historico": []},
    )
    janela.atualizar(a, janela_id, r0=str(pasta / "r0.json"), turno_de_teste=TURNO)
    assert janela.desligar_producao(a, r0)[0]
    janela.atualizar(a, janela_id, fase="experimento")
    janela.iniciar_inferencia(a, janela_id, "pegasus-exp-vllm", ["vllm"])
    return r0


def _i(comandos, trecho):
    return next(i for i, c in enumerate(comandos) if trecho in c)


def _nunca(ctx):
    pytest.fail("este passo não deveria rodar")


# --- janela completa ---------------------------------------------------------------------


def test_janela_completa_na_ordem_certa(criar):
    a, s = criar()

    def passo(ctx):
        ctx.iniciar("pegasus-exp-vllm", ["vllm"])

    final = janela.executar_janela(a, [passo], 60, TURNO, "J1")
    assert final["terminal"] == janela.RESTAURADA and final["encerrada"]
    assert final["r7"]["resultado"] == "sucesso"
    c = s.comandos
    # supervisão iniciada e conferida antes de desligar a produção
    assert _i(c, "--unit pegasus-sup-guarda") < _i(c, "is-active pegasus-sup-guarda.timer")
    assert _i(c, "is-active pegasus-sup-guarda.timer") < _i(c, "stop pegasus-api")
    assert _i(c, "--on-active=4500s") >= 0
    assert "--property=Restart=no" in c[_i(c, "--unit pegasus-exp-vllm")]
    # R5 antes do R6; subida na ordem; supervisão parada só depois do R7
    assert _i(c, "stop pegasus-exp-*") < _i(c, "start pegasus-busca")
    assert _i(c, "start pegasus-busca") < _i(c, "start pegasus-llm") < _i(c, "start pegasus-api")
    assert _i(c, "turno-teste") < _i(c, "stop pegasus-sup-guarda.timer")
    assert not any("pegasus-ligar" in x for x in c)
    estado = json.loads(a.arquivo_estado.read_text())
    assert estado["janela"] == "J1" and all(h.get("t") for h in estado["historico"])


def test_restaura_so_as_unidades_que_estavam_ativas(criar):
    a, s = criar(ativas=("pegasus-llm", "pegasus-api"))  # busca desligada no R0
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.RESTAURADA
    assert s.iniciadas("pegasus-busca") == 0 and s.iniciadas("pegasus-llm") == 1


def test_producao_desligada_no_r0_fica_desligada(criar):
    a, s = criar(ativas=())
    final = janela.executar_janela(a, [], 60, None, "J1")
    assert final["terminal"] == janela.MANTIDA_DESLIGADA
    assert not any("systemctl --user start" in c for c in s.comandos)


def test_conflito_antes_da_janela_nao_toca_a_producao(criar):
    a, s = criar()
    s.verificacoes = [Estado.CONFLITO]
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.CANCELADA_ANTES and final["encerrada"]
    assert not any("stop" in c for c in s.comandos)
    assert "cancelada_antes" in a.alerta.read_text()


@pytest.mark.parametrize("falha", ["--unit pegasus-sup-vigia", "--unit pegasus-sup-guarda"])
def test_falha_ao_iniciar_a_supervisao_aborta_antes_de_desligar(criar, falha):
    a, s = criar()
    s.falhar.add(falha)
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.ABORTADA_ANTES
    assert not any("stop pegasus-api" in c for c in s.comandos)


def test_supervisao_que_nao_fica_ativa_aborta_antes_de_desligar(criar):
    a, s = criar()
    s.sup_inativa = True
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.ABORTADA_ANTES and "supervisão" in final["motivo"]
    assert not any("stop pegasus-api" in c for c in s.comandos)


def test_sem_turno_de_teste_nao_desliga_producao_ativa(criar):
    a, s = criar()
    final = janela.executar_janela(a, [], 60, None, "J1")
    assert final["terminal"] == janela.ABORTADA_ANTES and "turno" in final["motivo"]
    assert not any("stop pegasus-api" in c for c in s.comandos)


def test_r0_incompleto_aborta(criar):
    a, s = criar()
    s.falhar.add("rev-parse")
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.ABORTADA_ANTES and "git_head" in final["motivo"]


def test_duas_janelas_nunca_rodam_juntas(criar):
    a, s = criar()
    with janela._flock(a, "janela.lock"), pytest.raises(janela.JanelaOcupada):
        janela.executar_janela(a, [], 60, TURNO, "J2")


def test_janela_anterior_sem_encerramento_impede_outra(criar):
    a, s = criar()
    _ate_experimento(a, s, "J1")
    with pytest.raises(janela.JanelaOcupada):
        janela.executar_janela(a, [], 60, TURNO, "J2")


def test_interrupcao_no_meio_recupera(criar):
    a, s = criar()

    def passo(ctx):
        ctx.iniciar("pegasus-exp-vllm", ["vllm"])
        raise janela.Interrompida("sinal")

    final = janela.executar_janela(a, [passo, _nunca], 60, TURNO, "J1")
    assert final["terminal"] == janela.RESTAURADA


def test_erro_inesperado_no_passo_recupera_e_propaga(criar):
    a, s = criar()

    def passo(ctx):
        raise ZeroDivisionError

    with pytest.raises(ZeroDivisionError):
        janela.executar_janela(a, [passo], 60, TURNO, "J1")
    estado = janela.ler_estado(a)
    assert estado["terminal"] == janela.RESTAURADA and estado["encerrada"]


def test_falha_no_r2_vai_para_a_recuperacao(criar):
    a, s = criar()
    s.falhar.add("stop pegasus-api pegasus-llm pegasus-busca")
    final = janela.executar_janela(a, [_nunca], 60, TURNO, "J1")
    assert final["terminal"] in janela.TERMINAIS and final["encerrada"]


# --- cancelamento ------------------------------------------------------------------------


def test_nada_inicia_depois_do_cancelamento(criar):
    a, s = criar()

    def passo(ctx):
        janela.cancelar(a, ctx.janela, "vigia")  # a vigia cancelou durante a inicialização
        with pytest.raises(janela.Cancelada):
            ctx.iniciar("pegasus-exp-vllm", ["vllm"])

    final = janela.executar_janela(a, [passo, _nunca], 60, TURNO, "J1")
    assert not any("--unit pegasus-exp-vllm" in c for c in s.comandos)
    assert final["terminal"] == janela.RESTAURADA


def test_cancelamento_concorrente_com_a_inicializacao(criar):
    a, s = criar()
    _ate_experimento(a, s)
    barreira = threading.Barrier(2)
    erros = []

    def iniciar(i):
        barreira.wait()
        try:
            janela.iniciar_inferencia(a, "J1", f"pegasus-exp-api{i}", ["api"])
        except janela.Cancelada:
            erros.append(i)

    def cancelar():
        barreira.wait()
        janela.cancelar(a, "J1", "vigia")

    threads = [threading.Thread(target=iniciar, args=(1,)), threading.Thread(target=cancelar)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    cancelamento = next(
        i for i, h in enumerate(janela.ler_estado(a)["historico"]) if h.get("cancelada")
    )
    assert cancelamento >= 0
    # depois do cancelamento, nenhuma inicialização passa
    with pytest.raises(janela.Cancelada):
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-api2", ["api"])
    assert not any("--unit pegasus-exp-api2" in c for c in s.comandos)


def test_inferencia_so_inicia_na_fase_de_experimento(criar):
    a, s = criar()
    janela.escrever_atomico(a.arquivo_estado, {"janela": "J1", "fase": "desligando"})
    with pytest.raises(janela.Cancelada):
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-vllm", ["vllm"])
    with pytest.raises(janela.Cancelada):
        janela.iniciar_inferencia(a, "OUTRA", "pegasus-exp-vllm", ["vllm"])


def test_inicio_da_inferencia_com_codigo_de_erro_levanta(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.falhar.add("--unit pegasus-exp-api")
    with pytest.raises(RuntimeError):
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-api", ["api"])


def test_unidade_fora_do_prefixo_e_recusada(criar):
    a, _ = criar()
    for nome in ("pegasus-llm", "scitechear-api", "pegasus-sup-x"):
        with pytest.raises(ValueError):
            janela.iniciar_inferencia(a, "J1", nome, ["x"])


# --- R5, R6 e estados terminais -----------------------------------------------------------


@pytest.mark.parametrize("estado", [Estado.CONFLITO, Estado.INCONCLUSIVO])
def test_r6_sem_livre_nao_sobe_e_persiste(criar, estado):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [estado]
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA
    assert janela.ler_estado(a)["terminal"] == janela.NAO_RESTAURADA
    assert s.iniciadas("pegasus-llm") == 0
    assert str(estado) in a.alerta.read_text()


def test_recusa_nao_e_revertida_por_caminho_automatico(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.CONFLITO]
    janela.recuperar(a, "J1", "fim da janela")
    # agora a verificação daria LIVRE, mas nenhum caminho automático tenta de novo
    for motivo in ("guarda", "vigia", "trap"):
        assert janela.recuperar(a, "J1", motivo)["terminal"] == janela.NAO_RESTAURADA
    assert janela.passo_vigia(a, "J1") == "terminal"
    assert s.iniciadas("pegasus-llm") == 0


def test_recuperacao_do_coordenador_sai_da_recusa(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.CONFLITO]
    janela.recuperar(a, "J1", "fim da janela")
    final = janela.recuperar(a, "J1", "autorizada", janela.COORDENADOR, TURNO)
    assert final["terminal"] == janela.RESTAURADA and final["origem"] == janela.COORDENADOR
    assert s.iniciadas("pegasus-llm") == 1


def test_coordenador_nao_reexecuta_uma_restauracao_concluida(criar):
    a, s = criar()
    _ate_experimento(a, s)
    janela.recuperar(a, "J1", "fim da janela")
    final = janela.recuperar(a, "J1", "de novo", janela.COORDENADOR)
    assert final["terminal"] == janela.RESTAURADA
    assert s.iniciadas("pegasus-llm") == 1


def test_conflito_logo_depois_da_subida_desliga(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.LIVRE, Estado.CONFLITO]
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert s.comandos[-1] == "systemctl --user stop pegasus-api pegasus-llm pegasus-busca"


def test_falha_ao_subir_uma_unidade_para_as_iniciadas(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.falhar.add("start pegasus-api")
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA and "pegasus-api" in final["motivo"]
    assert s.comandos[-1] == "systemctl --user stop pegasus-api pegasus-llm pegasus-busca"


def test_arquivo_diferente_do_r0_impede_a_subida(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.hash_llm = "outro"
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA and "R0" in final["motivo"]
    assert s.iniciadas("pegasus-llm") == 0


def test_inferencia_que_nao_encerra_impede_o_r6(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.exp_resiste = True
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA and final["motivo"].startswith("R5")
    assert s.iniciadas("pegasus-llm") == 0


@pytest.mark.parametrize(
    ("como", "trecho"),
    [
        ("falhar", "stop pegasus-exp-*"),
        ("timeout", "stop pegasus-exp-*"),
        ("timeout", "list-units"),
    ],
)
def test_falha_ou_timeout_no_r5(criar, como, trecho):
    a, s = criar()
    _ate_experimento(a, s)
    getattr(s, como).add(trecho)
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA
    assert s.iniciadas("pegasus-llm") == 0


def test_timeout_na_subida_e_terminal_persistido(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.timeout.add("start pegasus-llm")
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA
    assert janela.ler_estado(a)["terminal"] == janela.NAO_RESTAURADA


def test_estado_de_outra_janela_e_recusado(criar):
    a, s = criar()
    _ate_experimento(a, s, "J1")
    with pytest.raises(janela.EstadoInconsistente):
        janela.recuperar(a, "J2", "guarda")
    assert s.iniciadas("pegasus-llm") == 0


# --- concorrência: guarda, vigia e finally ao mesmo tempo -----------------------------------


def _concorrentes(a):
    erros = []
    barreira = threading.Barrier(3)

    def caminho(motivo):
        try:
            barreira.wait()
            janela.recuperar(a, "J1", motivo)
        except Exception as e:  # noqa: BLE001 - conferido depois
            erros.append(e)

    threads = [threading.Thread(target=caminho, args=(m,)) for m in ("guarda", "vigia", "fim")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return erros


def test_concorrentes_restauram_uma_vez_so(criar):
    a, s = criar()
    _ate_experimento(a, s)
    assert _concorrentes(a) == []
    estado = janela.ler_estado(a)
    assert estado["terminal"] == janela.RESTAURADA
    assert s.iniciadas("pegasus-llm") == 1 and s.iniciadas("pegasus-api") == 1
    assert sum(h.get("fase") == "recuperacao" for h in estado["historico"]) == 1


def test_concorrentes_nao_revertem_a_recusa(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.CONFLITO]  # só a primeira verificação; depois daria LIVRE
    assert _concorrentes(a) == []
    assert janela.ler_estado(a)["terminal"] == janela.NAO_RESTAURADA
    assert s.iniciadas("pegasus-llm") == 0


def test_vigia_concorrente_com_o_fim_da_janela(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.CONFLITO]  # quem verificar primeiro vê conflito
    threads = [
        threading.Thread(target=janela.passo_vigia, args=(a, "J1")),
        threading.Thread(target=janela.recuperar, args=(a, "J1", "fim")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    estado = janela.ler_estado(a)
    assert estado["terminal"] in (janela.RESTAURADA, janela.NAO_RESTAURADA)
    assert sum(h.get("fase") == "recuperacao" for h in estado["historico"]) == 1
    assert s.iniciadas("pegasus-llm") <= 1


# --- vigia ---------------------------------------------------------------------------------


def test_vigia_no_experimento_cancela_e_nao_insiste(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.CONFLITO, Estado.CONFLITO]  # vigia e R6
    assert janela.passo_vigia(a, "J1") == "cancelou"
    estado = janela.ler_estado(a)
    assert estado["cancelada"] == "vigia" and estado["terminal"] == janela.NAO_RESTAURADA
    assert janela.passo_vigia(a, "J1") == "terminal"
    assert s.iniciadas("pegasus-llm") == 0


def test_vigia_depois_da_restauracao_desliga_e_persiste(criar):
    a, s = criar()
    _ate_experimento(a, s)
    janela.recuperar(a, "J1", "fim")
    s.verificacoes = [Estado.INCONCLUSIVO]
    assert janela.passo_vigia(a, "J1") == "desligou_producao"
    assert janela.ler_estado(a)["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert janela.passo_vigia(a, "J1") == "terminal"
    assert janela.recuperar(a, "J1", "guarda")["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert s.iniciadas("pegasus-llm") == 1


# --- R0 e R7 -------------------------------------------------------------------------------


def test_r0_registra_cada_unidade_e_so_hashes(criar):
    a, s = criar(ativas=("pegasus-llm", "pegasus-api"))
    r0 = janela.registrar_estado(a)
    assert r0["unidades"]["pegasus-busca"]["ActiveState"] == "inactive"
    assert r0["ativas"] == ["pegasus-llm", "pegasus-api"]
    assert r0["modelo"] == {"id": "qwen", "root": "/m/qwen"}
    assert r0["api"] == {"llm": {"disponivel": True}}
    assert "aaa" in r0["sha256"].values()
    assert janela.r0_incompleto(r0) == []
    assert not any(c.startswith(("cat ", "head ")) for c in s.comandos)


def test_r7_turno_que_falha_e_falha(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.falhar.add("turno-teste")
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.RESTAURADA
    assert final["r7"]["resultado"] == "falha"
    assert final["r7"]["checagens"]["turno_de_teste"] is False
    assert "R7" in a.alerta.read_text()


def test_r7_turno_sem_registro_de_teste_e_falha(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.turno_registra = False
    antigo = {"t": "2020-01-01T00:00:00", "tipo": "turno", "teste": True}
    s.turnos.write_text(json.dumps(antigo) + "\n")
    final = janela.recuperar(a, "J1", "fim")
    assert final["r7"]["checagens"]["turno_de_teste"] is False


def test_r7_status_indisponivel_e_inconclusivo(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.status_ok = False
    final = janela.recuperar(a, "J1", "fim")
    assert final["r7"]["resultado"] == "inconclusivo"
    assert final["r7"]["checagens"]["llm_disponivel"] is None


def test_escrita_atomica_nao_deixa_temporarios(tmp_path):
    destino = tmp_path / "x.json"
    janela.escrever_atomico(destino, {"janela": "J1"})
    janela.escrever_atomico(destino, {"janela": "J1", "fase": "experimento"})
    assert json.loads(destino.read_text())["fase"] == "experimento"
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]
