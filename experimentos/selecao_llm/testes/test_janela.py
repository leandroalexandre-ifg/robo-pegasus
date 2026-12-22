"""Janela e recuperação (E2, §4.3), com um sistema simulado.

Nenhum comando real é executado: o executor falso só registra e responde. Reescrito
no 4º parecer porque a interface mudou (máquina de estados persistida, modos da
verificação, passos com Contexto); os comportamentos da versão anterior continuam
cobertos aqui.

5º parecer: o simulador ganhou cgroups, ganchos (`quando`) para controlar a ordem das
operações nos testes de corrida, conflito a partir de um comando (`conflito_depois_de`)
e a sessão no turno de teste. Expectativas alteradas, cada uma justificada no teste.
"""

import itertools
import json
import threading
import time

import pytest

from scripts import janela
from scripts.comum import UUID_5090
from scripts.exclusividade import Estado, Resultado

PROC_PRODUCAO = {"pegasus-llm": (100, 15196), "pegasus-api": (101, 2402)}
PROC_EXP = (200, 20000)
TURNO = ["turno-teste"]
RAIZ = "/user.slice/user-1000.slice/user@1000.service/app.slice"
SNAPSHOT = "/m/models--x--qwen/snapshots/" + "a" * 40
VLLM = ["/x/venv/bin/vllm"]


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
        self.turno_sessao = "ab12"
        self.status_ok = True
        self.root_modelo = SNAPSHOT
        self.conflito_depois_de: str | None = None
        self.ganchos: dict[str, list] = {}
        # P2 (parecer da E2): com `coletar`, transitórias paradas são descarregadas, como
        # o systemd faz com --collect; `resistem` ignoram o stop; `extras` são processos
        # fora da GPU no cgroup de uma unidade; `orfaos` sobrevivem ao stop da unidade.
        self.coletar = False
        self.resistem: set[str] = set()
        self.extras: dict[int, str] = {}
        self.orfaos: set[int] = set()
        self.stop_codigo: dict[str, int] = {}  # unidade → código do stop, sem efeito
        # Checkpoint B: as criadas com `systemd-run --collect` são descarregadas depois do
        # stop (como no systemd); `sem_cgroup` responde ControlGroup vazio e
        # `sem_campo_cgroup` omite o campo, qualquer que seja o estado.
        self.com_collect: set[str] = set()
        self.sem_cgroup: set[str] = set()
        self.sem_campo_cgroup: set[str] = set()
        # Roteiros (preparação dos ciclos): /health do vLLM experimental e medições.
        self.saude_ok = True
        # Correção do ciclo A: o vLLM da produção fica `active` no systemd logo no start,
        # mas só responde ao /health depois de `carga_llm` consultas (a carga do modelo,
        # ~50 s no servidor); `api_sem_llm` deixa a API sem o LLM com o vLLM saudável;
        # MainPID e NRestarts por unidade, para o reinício inesperado (`reiniciar`).
        self.carga_llm = 0
        self.carregando = 0
        self.api_sem_llm = False
        self.mainpid = {u: 1000 + i for i, u in enumerate(self.unidades)}
        self.nrestarts = dict.fromkeys(self.unidades, 0)

    def reiniciar(self, unidade):
        """O systemd reiniciou a unidade sozinho (Restart=on-failure)."""
        with self.trava:
            self.mainpid[unidade] += 100
            self.nrestarts[unidade] += 1

    def llm_pronto(self):
        return self.unidades.get("pegasus-llm") == "active" and self.carregando == 0

    @staticmethod
    def chave(unidade):
        return unidade.removesuffix(".service")

    def vivo(self, pid):
        with self.trava:
            return pid in self.gpu or pid in self.extras

    def quando(self, trecho, funcao):
        """Roda `funcao` (fora da trava do simulador) logo antes do primeiro comando
        com `trecho`: controla a ordem das operações nos testes de corrida."""
        self.ganchos.setdefault(trecho, []).append(funcao)

    def ler(self, caminho):
        unidade = caminho.rsplit("/", 1)[-1].removesuffix(".service")
        with self.trava:
            pids = {pid for pid, (_, u) in self.gpu.items() if u == unidade}
            return pids | {pid for pid, u in self.extras.items() if u == unidade}

    def verificar(self, modo):
        """CONFLITO na restauração com processo experimental na GPU; LIVRE no resto,
        salvo os estados forçados em `verificacoes`."""
        with self.trava:
            if self.verificacoes:
                estado = self.verificacoes.pop(0)
            elif self.conflito_depois_de and any(
                self.conflito_depois_de in c for c in self.comandos
            ):
                estado = Estado.CONFLITO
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
        texto = " ".join(comando)
        for trecho in list(self.ganchos):
            if trecho in texto:
                for funcao in self.ganchos.pop(trecho):
                    funcao()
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
            if "--collect" in comando:
                self.com_collect.add(nome)
                if nome.endswith("guarda"):
                    self.com_collect.add(f"{nome}.timer")
            if nome.endswith("guarda"):
                self.unidades[f"{nome}.timer"] = "active"
                self.unidades[nome] = "inactive"  # o serviço do timer, ainda sem rodar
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
            codigo = 0
            for alvo in comando[3:]:
                if alvo == "pegasus-exp-*":
                    if self.exp_resiste:
                        continue
                    alvos = [u for u in self.unidades if u.startswith("pegasus-exp-")]
                else:
                    u = self.chave(alvo)
                    if alvo in self.stop_codigo:
                        codigo = self.stop_codigo[alvo]
                        continue
                    if u not in self.unidades:  # systemd: unidade não carregada
                        codigo = 5
                        continue
                    if u in self.resistem or (self.exp_resiste and u.startswith("pegasus-exp-")):
                        continue
                    alvos = [u]
                for u in alvos:
                    transitoria = u.startswith(("pegasus-exp-", "pegasus-sup-"))
                    if transitoria and (self.coletar or u in self.com_collect):
                        del self.unidades[u]
                    else:
                        self.unidades[u] = "inactive"
                    self.gpu = {p: v for p, v in self.gpu.items() if v[1] != u}
                    self.extras = {
                        p: v for p, v in self.extras.items() if v != u or p in self.orfaos
                    }
            return codigo, ""
        if comando[:3] == ["systemctl", "--user", "start"]:
            u = comando[3]
            if u == "pegasus-llm" and self.unidades.get(u) != "active":
                self.carregando = self.carga_llm
            self.unidades[u] = "active"
            if u in PROC_PRODUCAO:
                self.gpu[PROC_PRODUCAO[u][0]] = (PROC_PRODUCAO[u][1], u)
            return 0, ""
        if comando[:3] == ["systemctl", "--user", "is-active"]:
            estados = [self.unidades.get(u, "inactive") for u in comando[3:]]
            # systemd: 0 se pelo menos uma está ativa (5º parecer; antes, "todas")
            codigo = 0 if "active" in estados else 3
            return codigo, "".join(f"{e}\n" for e in estados)
        if comando[:3] == ["systemctl", "--user", "show"] and "--property=InvocationID" in comando:
            ativa = self.unidades.get(self.chave(comando[3])) == "active"
            return 0, ("0123456789abcdef0123456789abcdef\n" if ativa else "\n")
        if comando[:3] == ["systemctl", "--user", "show"]:
            u = self.chave(comando[3])
            carga = "loaded" if u in self.unidades else "not-found"
            estado = self.unidades.get(u, "inactive")
            sem_cgroup = estado == "inactive" or u.endswith(".timer") or u in self.sem_cgroup
            cgroup = "" if sem_cgroup else f"{RAIZ}/{u}.service"
            campo = "" if u in self.sem_campo_cgroup else f"ControlGroup={cgroup}\n"
            pid = self.mainpid.get(u, 1) if estado == "active" else 0
            return 0, (
                f"LoadState={carga}\nActiveState={estado}\nSubState=running\nMainPID={pid}\n"
                f"NRestarts={self.nrestarts.get(u, 0)}\n" + campo
            )
        if texto.startswith("curl") and "8101/health" in texto:
            if self.unidades.get("pegasus-llm") != "active":
                return 7, "000"
            if self.carregando:
                self.carregando -= 1
                return 7, "000"
            return 0, "200"
        if texto.startswith("curl") and "/health" in texto:
            return (0 if self.saude_ok else 7), ""
        if " -m scripts." in texto:  # medição de um bloco da janela principal
            return 0, "{}"
        if texto.startswith("readlink"):
            return 0, "/x/servidor/llm/qwen3.5-9b.env\n"
        if texto.startswith("sha256sum"):
            caminho = comando[1]
            return 0, f"{self.hash_llm if caminho.endswith('9b.env') else 'bbb'}  {caminho}\n"
        if texto.startswith("journalctl"):
            if "_SYSTEMD_INVOCATION_ID=0123456789abcdef0123456789abcdef" not in comando:
                return 1, ""  # sem a execução atual, nada (journalctl -g sem linhas: 1)
            return 0, "INFO non-default args: {'model': 'x'}\n"
        if texto.startswith("git"):
            return 0, "05558ce\n"
        if texto.startswith("curl") and "status" in texto:
            if not self.status_ok:
                return 7, ""
            disponivel = self.llm_pronto() and not self.api_sem_llm
            return 0, json.dumps({"llm": {"disponivel": disponivel}})
        if texto.startswith("curl") and "models" in texto:
            return 0, json.dumps({"data": [{"id": "qwen", "root": self.root_modelo}]})
        if texto == "turno-teste":
            if self.turno_registra:
                registro = {"sessao": self.turno_sessao, "tipo": "turno", "teste": True}
                with self.turnos.open("a") as f:
                    f.write(json.dumps(registro) + "\n")
            return 0, f"Conectado: sessão {self.turno_sessao}, áudio de saída a 22050 Hz\n"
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
            diretorio=tmp_path / "repo" / "experimentos" / "selecao_llm",
            python="/x/venv/bin/python",  # absoluto (5º parecer; antes "python")
            turnos=s.turnos,
            ler_cgroup=s.ler,
            pid_vivo=s.vivo,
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
    janela.iniciar_inferencia(a, janela_id, "pegasus-exp-vllm", VLLM)
    return r0


def _i(comandos, trecho):
    return next(i for i, c in enumerate(comandos) if trecho in c)


def _nunca(ctx):
    pytest.fail("este passo não deveria rodar")


# --- janela completa ---------------------------------------------------------------------


def test_janela_completa_na_ordem_certa(criar):
    a, s = criar()

    def passo(ctx):
        ctx.iniciar("pegasus-exp-vllm", VLLM)

    final = janela.executar_janela(a, [passo], 60, TURNO, "J1")
    assert final["terminal"] == janela.RESTAURADA and final["encerrada"]
    assert final["r7"]["resultado"] == "sucesso"
    c = s.comandos
    # supervisão iniciada e conferida antes de desligar a produção
    assert _i(c, "--unit pegasus-sup-guarda") < _i(c, "is-active pegasus-sup-guarda.timer")
    assert _i(c, "is-active pegasus-sup-guarda.timer") < _i(c, "stop pegasus-api")
    assert _i(c, "--on-active=4500s") >= 0
    assert "--property=Restart=no" in c[_i(c, "--unit pegasus-exp-vllm")]
    for unidade in ("pegasus-exp-vllm", "pegasus-sup-guarda", "pegasus-sup-vigia"):
        comando = c[_i(c, f"--unit {unidade}")]
        assert "--working-directory=" in comando and "--setenv=PEGASUS_EXP=" in comando
    assert "/x/venv/bin/python -m scripts.janela vigia" in c[_i(c, "--unit pegasus-sup-vigia")]
    assert "--setenv=CUDA_VISIBLE_DEVICES=" in c[_i(c, "--unit pegasus-sup-vigia")]
    assert not any("pegasus-status" in x for x in c)  # R7 sem o pegasus-status
    # R5 antes do R6; subida na ordem; supervisão parada só depois do R7
    # Revisão final (P2): o R5 para pelo nome exato (antes, "stop pegasus-exp-*").
    assert _i(c, "stop pegasus-exp-vllm.service") < _i(c, "start pegasus-busca")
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
        ctx.iniciar("pegasus-exp-vllm", VLLM)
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
            ctx.iniciar("pegasus-exp-vllm", VLLM)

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
            janela.iniciar_inferencia(a, "J1", f"pegasus-exp-api{i}", ["/x/api"])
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
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-api2", ["/x/api"])
    assert not any("--unit pegasus-exp-api2" in c for c in s.comandos)


def test_inferencia_so_inicia_na_fase_de_experimento(criar):
    a, s = criar()
    janela.escrever_atomico(a.arquivo_estado, {"janela": "J1", "fase": "desligando"})
    with pytest.raises(janela.Cancelada):
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-vllm", VLLM)
    with pytest.raises(janela.Cancelada):
        janela.iniciar_inferencia(a, "OUTRA", "pegasus-exp-vllm", VLLM)


def test_inicio_da_inferencia_com_codigo_de_erro_levanta(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.falhar.add("--unit pegasus-exp-api")
    with pytest.raises(RuntimeError):
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-api", ["/x/api"])


def test_unidade_fora_do_prefixo_e_recusada(criar):
    a, _ = criar()
    for nome in ("pegasus-llm", "scitechear-api", "pegasus-sup-x"):
        with pytest.raises(ValueError):
            janela.iniciar_inferencia(a, "J1", nome, ["/x"])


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
    # Mudança do 5º parecer: a exclusividade agora é verificada antes de cada subida e
    # durante a espera, então o conflito é provocado pelo comando (depois de subir a
    # API), e não pela posição na lista de verificações.
    a, s = criar()
    _ate_experimento(a, s)
    s.conflito_depois_de = "start pegasus-api"
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert "systemctl --user stop pegasus-api pegasus-llm pegasus-busca" in s.comandos
    assert all(e == "inactive" for u, e in s.unidades.items() if u in janela.ORDEM_SUBIDA)


def test_falha_ao_subir_uma_unidade_para_as_iniciadas(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.falhar.add("start pegasus-api")
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA and "pegasus-api" in final["motivo"]
    assert "systemctl --user stop pegasus-api pegasus-llm pegasus-busca" in s.comandos
    assert s.unidades["pegasus-llm"] == "inactive"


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
        # Revisão final (P2): stop pelo nome exato (antes, "stop pegasus-exp-*").
        ("falhar", "stop pegasus-exp-vllm.service"),
        ("timeout", "stop pegasus-exp-vllm.service"),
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


def test_vigia_primeiro_depois_o_fim_da_janela(criar):
    # Mudança do 5º parecer: a versão anterior rodava as duas threads sem ordem e
    # aceitava RESTAURADA depois de um conflito. Agora a ordem é controlada e um
    # conflito visto pela vigia nunca termina em produção restaurada.
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.CONFLITO]
    assert janela.passo_vigia(a, "J1") == "cancelou"
    janela.recuperar(a, "J1", "fim")
    estado = janela.ler_estado(a)
    assert estado["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert sum(h.get("fase") == "recuperacao" for h in estado["historico"]) == 1
    assert s.iniciadas("pegasus-llm") == 0


def test_fim_da_janela_primeiro_e_vigia_durante_a_subida(criar):
    a, s = criar()
    _ate_experimento(a, s)
    vigia = {}

    def vigia_em_outra_thread():
        def rodar():
            with s.trava:
                s.verificacoes = [Estado.CONFLITO]
            vigia["resultado"] = janela.passo_vigia(a, "J1")

        t = threading.Thread(target=rodar)
        t.start()
        t.join()

    s.quando("start pegasus-llm", vigia_em_outra_thread)
    final = janela.recuperar(a, "J1", "fim")
    assert vigia["resultado"] == "impediu"
    assert final["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert s.iniciadas("pegasus-api") == 0  # parou de subir
    assert s.unidades["pegasus-llm"] == "inactive" and s.unidades["pegasus-busca"] == "inactive"
    assert janela.ler_estado(a)["impedimento"]


# --- vigia ---------------------------------------------------------------------------------


def test_vigia_no_experimento_cancela_e_nao_insiste(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.CONFLITO, Estado.CONFLITO]  # vigia e R6
    assert janela.passo_vigia(a, "J1") == "cancelou"
    estado = janela.ler_estado(a)
    # Mudança do 5º parecer: o impedimento gravado pela vigia prevalece no R6, então o
    # terminal é desligada_por_conflito (antes, nao_restaurada pela 2ª verificação).
    assert estado["cancelada"] == "vigia"
    assert estado["terminal"] == janela.DESLIGADA_POR_CONFLITO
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
    assert r0["modelo"] == {"id": "qwen", "root": SNAPSHOT}  # simulador com snapshot (5º)
    assert r0["api"] == {"llm": {"disponivel": True}}
    assert "aaa" in r0["sha256"].values()
    assert janela.r0_incompleto(r0) == []
    assert not any(c.startswith(("cat ", "head ")) for c in s.comandos)


def test_r7_turno_que_falha_e_falha(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.falhar.add("turno-teste")
    final = janela.recuperar(a, "J1", "fim")
    # Correção do ciclo A: antes, `restaurada` com o R7 em falha; agora a restauração
    # funcional exige o R7 em sucesso.
    assert final["terminal"] == janela.RESTAURACAO_NAO_VALIDADA
    assert final["r7"]["resultado"] == "falha"
    assert final["r7"]["checagens"]["turno_de_teste"] is False
    assert "R7" in a.alerta.read_text()


def test_r7_turno_sem_registro_de_teste_e_falha(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.turno_registra = False
    # Mudança do 5º parecer: o turno é correlacionado pela sessão, não pelo horário; um
    # registro de teste de outra sessão não conta.
    outra = {"sessao": "ffff", "tipo": "turno", "teste": True}
    s.turnos.write_text(json.dumps(outra) + "\n")
    final = janela.recuperar(a, "J1", "fim")
    assert final["r7"]["checagens"]["turno_de_teste"] is False


def test_r7_status_indisponivel_e_inconclusivo(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.status_ok = False
    final = janela.recuperar(a, "J1", "fim")
    # Correção do ciclo A: a API que não responde agora esgota a prontidão (antes, o R7
    # só registrava "inconclusivo" e a janela terminava `restaurada`).
    assert final["r7"]["resultado"] == "falha"
    assert final["r7"]["checagens"]["pronta_no_prazo"] is False
    assert final["r7"]["checagens"]["llm_disponivel"] is None
    assert final["terminal"] == janela.RESTAURACAO_NAO_VALIDADA


def test_escrita_atomica_nao_deixa_temporarios(tmp_path):
    destino = tmp_path / "x.json"
    janela.escrever_atomico(destino, {"janela": "J1"})
    janela.escrever_atomico(destino, {"janela": "J1", "fase": "experimento"})
    assert json.loads(destino.read_text())["fase"] == "experimento"
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


# --- 5º parecer: regressões dos quatro cenários do auditor ----------------------------------


def test_cenario_1_conflito_da_vigia_no_experimento_nunca_termina_restaurado(criar):
    """1.1: vigia vê CONFLITO no experimento; a verificação seguinte daria LIVRE."""
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.CONFLITO]
    assert janela.passo_vigia(a, "J1") == "cancelou"
    estado = janela.ler_estado(a)
    assert estado["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert "vigia" in estado["impedimento"]["motivo"]
    assert s.iniciadas("pegasus-llm") == 0
    # nenhum caminho automático remove o impedimento, mesmo com LIVRE agora
    for motivo in ("guarda", "fim da janela", "trap"):
        assert janela.recuperar(a, "J1", motivo)["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert janela.passo_vigia(a, "J1") == "terminal"
    assert s.iniciadas("pegasus-llm") == 0
    # só o coordenador, e fica no histórico
    final = janela.recuperar(a, "J1", "autorizada", janela.COORDENADOR, TURNO)
    assert final["terminal"] == janela.RESTAURADA and final["impedimento"] is None
    assert final["impedimento_removido"]["por"] == janela.COORDENADOR
    assert s.iniciadas("pegasus-llm") == 1


def test_impedimento_sem_terminal_tambem_bloqueia_a_recuperacao_automatica(criar):
    a, s = criar()
    _ate_experimento(a, s)
    janela.impedir(a, "J1", "teste")
    final = janela.recuperar(a, "J1", "guarda")
    assert final["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert s.iniciadas("pegasus-llm") == 0
    assert not any(u.startswith("pegasus-exp-") for _, u in s.gpu.values())  # R5 rodou


def test_cenario_2_literal_desligada_por_conflito_so_com_unidades_paradas(criar):
    """1.2, como o auditor reproduziu: [LIVRE, CONFLITO] e falha no stop da produção."""
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.LIVRE, Estado.CONFLITO]
    s.falhar.add("stop pegasus-api pegasus-llm pegasus-busca")
    final = janela.recuperar(a, "J1", "teste")
    # o conflito agora é visto antes da primeira subida: nada subiu, nada a parar
    assert final["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert all(s.unidades[u] == "inactive" for u in janela.ORDEM_SUBIDA)


def test_cenario_2_conflito_depois_da_subida_com_stop_falhando(criar):
    a, s = criar()
    s.conflito_depois_de = "start pegasus-api"
    s.quando("start pegasus-api", lambda: s.falhar.add("stop pegasus-api"))
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.DESLIGAMENTO_NAO_CONFIRMADO
    assert final["impedimento"] and "não confirmado" in final["motivo"]
    assert all(s.unidades[u] == "active" for u in janela.ORDEM_SUBIDA)  # continuam no ar
    assert "desligamento não confirmado" in a.alerta.read_text()
    starts = sum(s.iniciadas(u) for u in janela.ORDEM_SUBIDA)
    assert janela.recuperar(a, "J1", "guarda")["terminal"] == janela.DESLIGAMENTO_NAO_CONFIRMADO
    assert janela.passo_vigia(a, "J1") == "terminal"
    assert sum(s.iniciadas(u) for u in janela.ORDEM_SUBIDA) == starts
    with pytest.raises(janela.JanelaOcupada, match="recuperação do coordenador pendente"):
        janela.executar_janela(a, [], 60, TURNO, "J2")


def test_r2_nao_confirmado_nao_inicia_experimento(criar):
    a, s = criar()
    s.falhar.add("stop pegasus-api pegasus-llm pegasus-busca")
    final = janela.executar_janela(a, [_nunca], 60, TURNO, "J1")
    assert not any(h.get("fase") == "experimento" for h in final["historico"])
    assert not any("--unit pegasus-exp-" in c for c in s.comandos)


def test_vigia_depois_da_restauracao_com_stop_falhando_nao_confirma(criar):
    a, s = criar()
    _ate_experimento(a, s)
    janela.recuperar(a, "J1", "fim")
    s.verificacoes = [Estado.CONFLITO]
    s.falhar.add("stop pegasus-api")
    assert janela.passo_vigia(a, "J1") == "desligamento_nao_confirmado"
    estado = janela.ler_estado(a)
    assert estado["terminal"] == janela.DESLIGAMENTO_NAO_CONFIRMADO and estado["impedimento"]


def test_pids_desconhecidos_nao_confirmam_o_desligamento(criar):
    a, s = criar()

    def quebrado(caminho):
        raise janela.Indeterminado("sem permissão")

    a.ler_cgroup = quebrado
    ok, motivo = janela.parar_confirmado(a, ["pegasus-llm"])
    assert not ok and "PIDs" in motivo


def test_cenario_3_vigia_na_recuperacao_verifica_no_modo_da_etapa(criar):
    """1.3: na recuperação a vigia não fica só aguardando."""
    a, s = criar()
    _ate_experimento(a, s)
    resultados = []

    def vigia():  # no R5 o processo experimental ainda está na GPU: modo experimento
        resultados.append((janela.ler_estado(a)["etapa"], janela.passo_vigia(a, "J1")))

    s.quando("stop pegasus-exp-vllm.service", vigia)  # P2: nome exato
    s.quando("start pegasus-busca", vigia)
    final = janela.recuperar(a, "J1", "fim")
    assert resultados == [("r5", "livre"), ("r6", "livre")]
    assert final["terminal"] == janela.RESTAURADA


def test_cenario_3_conflito_durante_a_espera_da_subida(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.quando(
        "is-active pegasus-busca pegasus-llm pegasus-api", lambda: janela.impedir(a, "J1", "vigia")
    )
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.DESLIGADA_POR_CONFLITO
    assert all(s.unidades[u] == "inactive" for u in janela.ORDEM_SUBIDA)


def test_cenario_3_guarda_durante_o_r2_espera_e_o_experimento_nao_comeca(criar):
    """A guarda dispara no meio do R2: o cancelamento é gravado na hora, a recuperação
    espera o R2 terminar e a janela nunca passa ao experimento."""
    a, s = criar()
    erros = []

    def guarda():
        try:
            janela.recuperar(a, "J1", "guarda")
        except Exception as e:  # noqa: BLE001
            erros.append(e)

    t = threading.Thread(target=guarda)

    def disparar_guarda():
        t.start()
        while not (janela.ler_estado(a) or {}).get("cancelada"):  # condição, não tempo
            time.sleep(0.001)

    s.quando("stop pegasus-api pegasus-llm pegasus-busca", disparar_guarda)
    final = janela.executar_janela(a, [_nunca], 60, TURNO, "J1")
    t.join()
    assert erros == []
    assert final["terminal"] == janela.RESTAURADA
    assert not any(h.get("fase") == "experimento" for h in final["historico"])
    c = s.comandos
    assert _i(c, "stop pegasus-api pegasus-llm pegasus-busca") < _i(c, "start pegasus-busca")
    assert s.iniciadas("pegasus-llm") == 1


def test_cenario_4_nova_janela_nao_apaga_recuperacao_pendente(criar):
    """1.4: janela encerrada em nao_restaurada bloqueia a próxima e o R0 fica."""
    a, s = criar()

    def muda_arquivo(ctx):
        s.hash_llm = "mudou"

    final = janela.executar_janela(a, [muda_arquivo], 60, TURNO, "J1")
    assert final["terminal"] == janela.NAO_RESTAURADA and final["encerrada"]
    with pytest.raises(janela.JanelaOcupada, match="J1"):
        janela.executar_janela(a, [], 60, TURNO, "J2")
    estado = janela.ler_estado(a)
    assert estado["janela"] == "J1" and (a.exp / "execucoes" / "J1" / "r0.json").exists()
    assert not (a.exp / "execucoes" / "J2").exists()
    s.hash_llm = "aaa"
    assert janela.recuperar(a, "J1", "ok", janela.COORDENADOR, TURNO)["terminal"] == (
        janela.RESTAURADA
    )
    assert janela.executar_janela(a, [], 60, TURNO, "J2")["terminal"] == janela.RESTAURADA


def test_guarda_atrasada_de_janela_anterior_nao_age(criar):
    a, s = criar()
    janela.executar_janela(a, [], 60, TURNO, "J1")
    assert janela.recuperar(a, "J1", "guarda")["terminal"] == janela.RESTAURADA  # nada faz

    def passo(ctx):
        antes = list(s.comandos)
        for origem in (janela.AUTOMATICO, janela.COORDENADOR):
            with pytest.raises(janela.EstadoInconsistente):
                janela.recuperar(a, "J1", "guarda atrasada", origem)
        assert s.comandos == antes

    final = janela.executar_janela(a, [passo], 60, TURNO, "J2")
    assert final["janela"] == "J2" and final["terminal"] == janela.RESTAURADA
    assert s.iniciadas("pegasus-llm") == 2  # uma por janela


def test_falha_ao_encerrar_a_supervisao_bloqueia_a_proxima_janela(criar):
    a, s = criar()
    s.falhar.add("stop pegasus-sup-guarda.timer")
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.RESTAURADA and final["supervisao_encerrada"] is False
    assert "R8" in a.alerta.read_text()
    with pytest.raises(janela.JanelaOcupada, match="supervisão"):
        janela.executar_janela(a, [], 60, TURNO, "J2")


def test_estado_ilegivel_bloqueia_a_janela(criar):
    a, s = criar()
    a.exp.mkdir(parents=True)
    a.arquivo_estado.write_text("{quebrado")
    with pytest.raises(janela.JanelaOcupada, match="ilegível"):
        janela.executar_janela(a, [], 60, TURNO, "J1")


# --- 5º parecer: ajustes operacionais ---------------------------------------------------------


def test_integridade_do_checkout_conferida_antes_da_subida(criar):
    a, s = criar()
    _ate_experimento(a, s)
    (a.producao / "modelos" / "hub" / "models--x--qwen" / "refs").mkdir(parents=True)
    (a.producao / "modelos" / "hub" / "models--x--qwen" / "refs" / "main").write_text("b" * 40)
    final = janela.recuperar(a, "J1", "fim")
    assert final["terminal"] == janela.NAO_RESTAURADA and "refs_modelos" in final["motivo"]
    assert s.iniciadas("pegasus-busca") == 0


def test_inferencia_nao_inicia_com_a_producao_ativa(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.unidades["pegasus-busca"] = "active"
    with pytest.raises(janela.Cancelada, match="produção"):
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-api", ["/x/api"])


def test_verificacao_antes_de_cada_inferencia(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.verificacoes = [Estado.INCONCLUSIVO]
    with pytest.raises(janela.Cancelada):
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-api", ["/x/api"])
    assert janela.ler_estado(a)["impedimento"]
    assert not any("--unit pegasus-exp-api" in c for c in s.comandos)
    with pytest.raises(janela.Cancelada):  # o impedimento vale para as próximas
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-api", ["/x/api"])


def test_comando_e_interpretador_precisam_de_caminho_absoluto(criar):
    a, s = criar()
    _ate_experimento(a, s)
    with pytest.raises(ValueError):
        janela.iniciar_inferencia(a, "J1", "pegasus-exp-api", ["vllm"])
    a.python = "python"
    with pytest.raises(ValueError):
        janela.iniciar_supervisao(a, "J1", 60)


def test_revisao_nao_comprovada_pede_decisao_antes_de_desligar(criar):
    a, s = criar()
    s.root_modelo = "RedHatAI/Qwen3.5-9B-FP8-dynamic"  # carregado pelo nome
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    assert final["terminal"] == janela.ABORTADA_ANTES and "revisão" in final["motivo"]
    assert not any("stop pegasus-api" in c for c in s.comandos)
    a2, s2 = criar()
    s2.root_modelo = "RedHatAI/Qwen3.5-9B-FP8-dynamic"
    final = janela.executar_janela(a2, [], 60, TURNO, "J2", aceitar_revisao_nao_comprovada=True)
    assert final["terminal"] == janela.RESTAURADA


def test_revisao_comprovada_pelo_snapshot():
    r0 = {"modelo": {"root": SNAPSHOT}, "args_vllm": None}
    assert janela.revisao_do_modelo(r0) == {
        "revisao": "a" * 40,
        "comprovada": True,
        "fonte": "root",
    }
    r0 = {"modelo": {"root": "x"}, "args_vllm": f"{{'model': '{SNAPSHOT}'}}"}
    assert janela.revisao_do_modelo(r0)["fonte"] == "args"
    assert not janela.revisao_do_modelo({"modelo": {"root": "x"}, "args_vllm": ""})["comprovada"]


def test_r7_turno_sem_sessao_identificada_e_falha(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.turno_sessao = ""  # o cliente não mostrou a sessão
    final = janela.recuperar(a, "J1", "fim")
    assert final["r7"]["checagens"]["turno_de_teste"] is False


def test_r7_correlaciona_pela_sessao_do_cliente(criar):
    a, s = criar()
    _ate_experimento(a, s)
    final = janela.recuperar(a, "J1", "fim")
    assert final["r7"]["sessao_de_teste"] == "ab12"
    assert final["r7"]["resultado"] == "sucesso"
    assert "pegasus_status" not in final["r7"]["checagens"]


def test_r7_com_unidade_que_nao_ficou_ativa_e_falha(criar):
    a, s = criar()
    r0 = _ate_experimento(a, s)
    janela.recuperar(a, "J1", "fim")
    s.unidades["pegasus-busca"] = "failed"
    r7 = janela.verificacao_funcional(a, r0, TURNO)
    assert r7["checagens"]["unidades_ativas"] is False and r7["resultado"] == "falha"


# --- E2: R8 sobre unidades de teste ------------------------------------------------------


def test_r8_com_nomes_de_teste_so_para_as_unidades_de_teste(criar):
    a, s = criar()
    g, v = "pegasus-sup-teste-ab-guarda2", "pegasus-sup-teste-ab-vigia2"
    s.unidades.update({f"{g}.timer": "active", g: "inactive", v: "active"})
    s.unidades.update({f"{janela.GUARDA}.timer": "active", janela.VIGIA: "active"})
    assert janela.encerrar_supervisao(a, guarda=g, vigia=v)
    paradas = [c for c in s.comandos if c.startswith("systemctl --user stop")]
    # P2: uma a uma, pelos nomes exatos (antes: um só stop com as três).
    assert paradas == [
        f"systemctl --user stop {g}.timer",
        f"systemctl --user stop {g}.service",
        f"systemctl --user stop {v}.service",
    ]
    # As unidades reais de supervisão não foram tocadas.
    assert s.unidades[f"{janela.GUARDA}.timer"] == "active" and s.unidades[janela.VIGIA] == "active"


def test_r8_recusa_nomes_fora_do_prefixo_de_supervisao(criar):
    a, s = criar()
    with pytest.raises(ValueError):
        janela.encerrar_supervisao(a, guarda="pegasus-llm", vigia="pegasus-sup-teste-x")
    assert not any("stop" in c for c in s.comandos)


# --- Revisão final (parecer da E2): P1 e P2 ------------------------------------------------

G, V = "pegasus-sup-teste-ab-guarda", "pegasus-sup-teste-ab-vigia"


def _supervisao_de_teste(s, disparou=False):
    s.coletar = True
    s.unidades[V] = "active"
    s.extras[300] = V  # o processo da vigia (fora da GPU)
    if not disparou:
        s.unidades.update({f"{G}.timer": "active", G: "inactive"})


def test_p1_guarda_com_precisao_de_1s(criar):
    a, s = criar()
    assert janela.iniciar_supervisao(a, "J1", 60)[0]
    [guarda] = [c for c in s.comandos if f"--unit {janela.GUARDA} " in c]
    assert "--on-active=4500s --timer-property=AccuracySec=1s --" in guarda
    assert janela.opcoes_timer(60) == ["--on-active=60s", "--timer-property=AccuracySec=1s"]


def test_p2_r8_da_guarda_depois_do_disparo_aceita_o_codigo_5(criar):
    # E2, 2ª execução: o timer disparado some (stop 5, is-active 4). Agora confirma.
    a, s = criar()
    _supervisao_de_teste(s, disparou=True)
    assert janela.encerrar_supervisao(a, guarda_servico=False, guarda=G, vigia=V)
    assert V not in s.unidades and not s.vivo(300)
    assert not a.alerta.exists()


def test_p2_r8_do_fluxo_principal_com_unidades_coletadas(criar):
    # E2, 3ª execução: o stop do timer leva junto o serviço dele (código 5 no seguinte).
    a, s = criar()
    _supervisao_de_teste(s)
    s.quando(f"stop {G}.service", lambda: s.unidades.pop(G))
    assert janela.encerrar_supervisao(a, guarda=G, vigia=V)
    assert not a.alerta.exists()


@pytest.mark.parametrize(
    ("ajuste", "motivo"),
    [
        (lambda s: s.stop_codigo.update({f"{V}.service": 5}), "estado ativa"),  # 5, carregada
        (lambda s: s.stop_codigo.update({f"{V}.service": 1}), "código 1"),
        (lambda s: s.resistem.add(V), "estado ativa"),
        (lambda s: s.falhar.add(f"show {V}.service --property=LoadState"), "desconhecido"),
        (lambda s: s.timeout.add(f"show {V}.service --property=LoadState"), "desconhecido"),
        (lambda s: s.timeout.add(f"stop {V}.service"), "código -1"),
        (lambda s: s.falhar.add(f"show {V}.service --property=ControlGroup"), "PIDs antes"),
        (lambda s: s.orfaos.add(300), "remanescentes: [300]"),
        (lambda s: s.falhar.add("--query-compute-apps"), "consulta da GPU"),
    ],
)
def test_p2_r8_continua_bloqueando(criar, ajuste, motivo):
    a, s = criar()
    _supervisao_de_teste(s)
    ajuste(s)
    assert not janela.encerrar_supervisao(a, guarda=G, vigia=V)
    assert "R8" in a.alerta.read_text() and motivo in a.alerta.read_text()


def test_p2_codigo_5_com_a_unidade_parada_mas_carregada_e_inconsistente(criar):
    a, s = criar()
    _supervisao_de_teste(s)
    s.unidades[V] = "inactive"
    s.stop_codigo[f"{V}.service"] = 5
    ok, motivo = janela.parar_transitorias(a, [f"{V}.service"])
    assert not ok and "estado parada" in motivo


def test_p2_em_transicao_alem_do_prazo_bloqueia(criar):
    a, s = criar()
    _supervisao_de_teste(s)
    s.unidades[V] = "deactivating"
    s.resistem.add(V)
    ok, motivo = janela.parar_transitorias(a, [f"{V}.service"])
    assert not ok and "em_transicao" in motivo


def test_p2_estado_das_transitorias(criar):
    a, s = criar()
    s.unidades.update({"pegasus-sup-a": "active", "pegasus-sup-b": "failed"})
    s.unidades["pegasus-sup-c"] = "activating"
    s.unidades["pegasus-sup-d"] = "estranho"
    assert janela.estado_transitoria(a, "pegasus-sup-a.service") == "ativa"
    assert janela.estado_transitoria(a, "pegasus-sup-b.service") == "parada"
    assert janela.estado_transitoria(a, "pegasus-sup-c.service") == "em_transicao"
    assert janela.estado_transitoria(a, "pegasus-sup-d.service") == "desconhecido"
    assert janela.estado_transitoria(a, "pegasus-sup-x.service") == "descarregada"


def test_p2_unidades_da_producao_nunca_pela_regra_das_transitorias(criar):
    a, s = criar()
    with pytest.raises(ValueError):
        janela.parar_transitorias(a, ["pegasus-llm"])
    with pytest.raises(ValueError):
        janela.estado_transitoria(a, "pegasus-api.service")
    assert not any("stop" in c for c in s.comandos)


def test_p2_r5_para_cada_unidade_experimental_pelo_nome_exato(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.coletar = True
    ok, _ = janela.limpar_inferencia(a)
    assert ok
    assert "systemctl --user stop pegasus-exp-vllm.service" in s.comandos
    assert not any(c.endswith("stop pegasus-exp-*") for c in s.comandos)
    assert PROC_EXP[0] not in s.gpu


def test_p2_r5_com_processo_experimental_remanescente_bloqueia(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.extras[201] = "pegasus-exp-vllm"
    s.orfaos.add(201)
    ok, motivo = janela.limpar_inferencia(a)
    assert not ok and "201" in motivo


# --- Checkpoint B: ControlGroup ausente ou vazio e ausência ao fim do R5 ---------------


@pytest.mark.parametrize(
    ("ajuste", "motivo"),
    [
        # ControlGroup vazio com a unidade ativa: os PIDs não se sabem (antes: conjunto vazio)
        (lambda s: s.sem_cgroup.add("pegasus-exp-vllm"), "ActiveState=active"),
        (lambda s: s.sem_campo_cgroup.add("pegasus-exp-vllm"), "sem ControlGroup"),
    ],
)
def test_b_cgroup_vazio_ou_ausente_com_a_unidade_ativa_bloqueia_o_r5(criar, ajuste, motivo):
    a, s = criar()
    _ate_experimento(a, s)
    ajuste(s)
    ok, por_que = janela.limpar_inferencia(a)
    assert not ok and "PIDs antes da parada" in por_que and motivo in por_que
    assert not any("stop pegasus-exp-vllm" in c for c in s.comandos)  # nada é parado às cegas
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA and final["motivo"].startswith("R5")
    assert s.iniciadas("pegasus-llm") == 0


@pytest.mark.parametrize("estado", ["activating", "deactivating", "estranho"])
def test_b_cgroup_vazio_em_transicao_ou_desconhecido_bloqueia(criar, estado):
    a, s = criar()
    s.unidades["pegasus-sup-x"] = estado
    s.sem_cgroup.add("pegasus-sup-x")
    ok, por_que = janela.parar_transitorias(a, ["pegasus-sup-x.service"])
    assert not ok and f"ActiveState={estado}" in por_que


@pytest.mark.parametrize("estado", ["inactive", "failed"])
def test_b_cgroup_vazio_com_a_unidade_parada_ou_descarregada_vale(criar, estado):
    a, s = criar()
    s.coletar = True
    s.unidades["pegasus-sup-x"] = estado
    s.sem_cgroup.add("pegasus-sup-x")
    assert janela.parar_transitorias(a, ["pegasus-sup-x.service", "pegasus-sup-y.service"])[0]


def test_b_cgroup_ausente_numa_unidade_parada_tambem_bloqueia(criar):
    a, s = criar()
    s.unidades["pegasus-sup-x"] = "inactive"
    s.sem_campo_cgroup.add("pegasus-sup-x")
    ok, por_que = janela.parar_transitorias(a, ["pegasus-sup-x.service"])
    assert not ok and "sem ControlGroup" in por_que


def test_b_r5_confirma_a_ausencia_das_unidades_experimentais(criar):
    a, s = criar()
    _ate_experimento(a, s)
    assert janela.limpar_inferencia(a) == (True, "ok")
    parada = _i(s.comandos, "stop pegasus-exp-vllm.service")
    listagens = [
        i for i, c in enumerate(s.comandos) if "list-units pegasus-exp-*" in c and i > parada
    ]
    assert listagens and not any(u.startswith("pegasus-exp-") for u in s.unidades)


def test_b_r5_com_unidade_ainda_carregada_bloqueia_o_r6(criar):
    # Uma unidade sem --collect fica listada (parada) depois do stop: não é ausência.
    a, s = criar()
    _ate_experimento(a, s)
    s.com_collect.discard("pegasus-exp-vllm")
    final = janela.recuperar(a, "J1", "teste")
    assert final["terminal"] == janela.NAO_RESTAURADA
    assert "ainda carregadas" in final["motivo"] and s.iniciadas("pegasus-llm") == 0


def test_b_r5_com_a_listagem_final_falhando_bloqueia_o_r6(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.quando("stop pegasus-exp-vllm.service", lambda: s.falhar.add("list-units pegasus-exp-"))
    ok, por_que = janela.limpar_inferencia(a)
    assert not ok and "depois do R5" in por_que


def test_b_p4_revisao_comprovada_pelo_argumento_revision():
    sha = "b" * 40
    base = "{'model': 'RedHatAI/Qwen3.5-9B-FP8-dynamic', "
    r0 = {
        "modelo": {"root": "RedHatAI/Qwen3.5-9B-FP8-dynamic"},
        "args_vllm": base + f"'revision': '{sha}'}}",
    }
    assert janela.revisao_do_modelo(r0) == {
        "revisao": sha,
        "comprovada": True,
        "fonte": "args_revision",
    }
    mesma = base + f"'revision': '{sha}', 'tokenizer_revision': '{sha}'}}"
    assert janela.revisao_do_modelo({"modelo": None, "args_vllm": mesma})["comprovada"]


@pytest.mark.parametrize(
    "args",
    [
        "{'model': 'x', 'revision': 'main'}",  # nome de ramo: pode ter mudado
        "{'model': 'x', 'revision': 'b7b02b9'}",  # commit abreviado
        "{'model': 'x', 'revision': '%s', 'tokenizer_revision': 'main'}" % ("b" * 40),
        "{'model': 'x', 'code_revision': '%s'}" % ("b" * 40),
    ],
)
def test_b_p4_revisao_sem_prova(args):
    assert not janela.revisao_do_modelo({"modelo": None, "args_vllm": args})["comprovada"]


# --- Checkpoint B: R8 no caminho da guarda com o script da janela morto ----------------


def test_b_guarda_com_o_script_morto_encerra_e_libera_a_proxima_janela(criar):
    a, s = criar()
    _ate_experimento(a, s)  # o script "morreu" no experimento: ninguém segura janela.lock
    final = janela.caminho_da_guarda(a, "J1")
    assert final["terminal"] == janela.RESTAURADA and final["encerrada"]
    assert final["encerrada_por"] == "guarda" and final["supervisao_encerrada"]
    assert (a.exp / "execucoes" / "J1" / "relatorio_janela.json").exists()
    assert PROC_EXP[0] not in s.gpu and s.iniciadas("pegasus-llm") == 1
    assert janela.executar_janela(a, [], 60, TURNO, "J2")["terminal"] == janela.RESTAURADA


def test_b_guarda_com_o_script_vivo_nao_encerra_por_ele(criar):
    a, s = criar()
    _ate_experimento(a, s)
    with janela._flock(a, "janela.lock"):  # o script da janela ainda está rodando
        final = janela.caminho_da_guarda(a, "J1")
    assert final["terminal"] == janela.RESTAURADA and not final.get("encerrada")


def test_b_guarda_que_nao_restaura_encerra_mas_a_recusa_bloqueia(criar):
    a, s = criar()
    _ate_experimento(a, s)
    s.exp_resiste = True
    final = janela.caminho_da_guarda(a, "J1")
    assert final["terminal"] == janela.NAO_RESTAURADA and final["encerrada"]
    with pytest.raises(janela.JanelaOcupada, match="nao_restaurada"):
        janela.executar_janela(a, [], 60, TURNO, "J2")


def test_b_guarda_atrasada_de_outra_janela_nao_encerra_nada(criar):
    a, s = criar()
    janela.executar_janela(a, [], 60, TURNO, "J1")
    with pytest.raises(janela.EstadoInconsistente):
        janela.caminho_da_guarda(a, "J0")


# --- Preparação dos ciclos: guarda durante uma recuperação normal que passou da folga ----


def test_b_guarda_durante_a_recuperacao_normal_espera_e_nao_age(criar):
    """A recuperação do fim da janela passou dos 15 min de folga e a guarda disparou no
    meio do R6: ela espera a trava de restauração, vê o terminal e não sobe nada de novo;
    o R8 das duas pontas confirma a supervisão parada; quem encerra é o script."""
    a, s = criar()
    resultado = {}

    def guarda():
        resultado["guarda"] = janela.caminho_da_guarda(a, "J1")

    fio = threading.Thread(target=guarda)
    s.quando("start pegasus-llm", fio.start)  # a guarda dispara durante o R6
    final = janela.executar_janela(a, [], 60, TURNO, "J1")
    fio.join(timeout=10)
    assert not fio.is_alive()
    assert final["terminal"] == janela.RESTAURADA and final["encerrada"]
    assert final["supervisao_encerrada"] and "encerrada_por" not in final
    assert s.iniciadas("pegasus-llm") == 1 and s.iniciadas("pegasus-api") == 1
    estado = janela.ler_estado(a)
    assert estado["guarda_disparo"] and estado["terminal"] == janela.RESTAURADA
    assert resultado["guarda"]["terminal"] == janela.RESTAURADA
    assert not any(u.startswith("pegasus-sup-") and e == "active" for u, e in s.unidades.items())
    assert not a.alerta.exists()


def test_b_supervisao_registra_o_instante_previsto_da_guarda(criar):
    a, s = criar()
    final = janela.executar_janela(a, [], 5, TURNO, "J1")
    assert final["supervisao"] == {"inicio": 1_800_000_000.0, "guarda_s": 5 * 60 + 15 * 60}


def test_b_args_do_vllm_vem_da_execucao_atual_e_nao_das_ultimas_linhas(criar):
    """Achado da preparação: com o aquecimento a cada 60 s, a linha da subida fica
    centenas de milhares de linhas para trás; o R0 lê pelo InvocationID, com -g."""
    a, s = criar()
    assert janela.args_do_vllm(a) == "{'model': 'x'}"
    [consulta] = [c for c in s.comandos if c.startswith("journalctl")]
    assert "_SYSTEMD_INVOCATION_ID=" in consulta and " -g " in consulta and " -n " not in consulta
    s.unidades["pegasus-llm"] = "inactive"  # sem execução atual: sem args (o R0 acusa a falta)
    assert janela.args_do_vllm(a) is None
