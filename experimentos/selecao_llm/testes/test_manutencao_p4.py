"""Manutenção da P4 sobre o simulador do systemd (test_janela.Sistema), com git, journal
por execução e propriedades das unidades. Nenhum comando real é executado."""

import json

import pytest

from scripts import manutencao_p4 as m
from scripts.exclusividade import Estado
from testes.test_janela import PROC_PRODUCAO, TURNO, Sistema, criar  # noqa: F401

ORIGINAL, P4, REVERSAO = m.COMMIT_ORIGINAL, m.COMMIT_P4, m.COMMIT_REVERSAO
PAIS = {P4: ORIGINAL, REVERSAO: P4}


class Producao(Sistema):
    """O Sistema da janela mais o que a manutenção consulta."""

    def __init__(self, tmp_path, **kwargs):
        super().__init__(tmp_path, **kwargs)
        self.head = ORIGINAL
        self.ramos = {m.BRANCHES[P4]: P4, m.BRANCHES[REVERSAO]: REVERSAO}
        self.saude_ok = True
        self.health_falha_ate = 0  # consultas ao /health que falham antes de responder
        self.reinicia_sozinho = False
        self.kv = {ORIGINAL: 15701, P4: 15701, REVERSAO: 15701}
        self.erros_llm = 0
        self.mainpid = {"pegasus-llm": 1000, "pegasus-api": 2000, "pegasus-busca": 3000}
        self.invocacao = {u: f"{i:032x}" for i, u in enumerate(self.mainpid, start=1)}
        self.nrestarts = {u: 0 for u in self.mainpid}
        self.health = 0
        self.config_llm = ORIGINAL  # o commit com que o vLLM em execução subiu
        self.memoria_llm = PROC_PRODUCAO["pegasus-llm"][1]
        self.root_modelo = "RedHatAI/Qwen3.5-9B-FP8-dynamic"  # na produção, o nome

    def _executar(self, comando):
        texto = " ".join(comando)
        if texto.startswith("git"):
            self.comandos.append(texto)
            return self._git(comando[3:])
        if texto.startswith("bash -c git"):
            self.comandos.append(texto)
            return 0, "d4" * 32 + "  -\n"
        if comando[:3] == ["systemctl", "--user", "show"] and "--value" in comando:
            self.comandos.append(texto)
            u, prop = self.chave(comando[3]), comando[4].split("=", 1)[1]
            ativa = self.unidades.get(u) == "active"
            if prop == "InvocationID":
                return 0, (self.invocacao[u] + "\n") if ativa else "\n"
            if prop == "MainPID":
                return 0, f"{self.mainpid[u] if ativa else 0}\n"
            if prop == "NRestarts":
                return 0, f"{self.nrestarts[u]}\n"
        if comando[:3] == ["systemctl", "--user", "show"] and len(comando) > 4:
            resposta = super()._executar(comando)
            u = self.chave(comando[3])
            mainpid = self.mainpid.get(u, 1) if self.unidades.get(u) == "active" else 0
            return resposta[0], resposta[1].replace("MainPID=1", f"MainPID={mainpid}")
        if comando[:3] == ["systemctl", "--user", "reset-failed"]:
            self.comandos.append(texto)
            return 0, ""
        if comando[:3] == ["systemctl", "--user", "start"] and comando[3] == "pegasus-llm":
            r = super()._executar(comando)
            self.mainpid["pegasus-llm"] += 1
            self.invocacao["pegasus-llm"] = f"{self.mainpid['pegasus-llm']:032x}"
            self.nrestarts["pegasus-llm"] = 0
            self.config_llm = self.head
            self.health = 0
            pid = PROC_PRODUCAO["pegasus-llm"][0]
            self.gpu[pid] = (self.memoria_llm, "pegasus-llm")
            return r
        if texto.startswith("curl") and "/health" in texto:
            self.comandos.append(texto)
            self.health += 1
            if self.reinicia_sozinho:
                self.nrestarts["pegasus-llm"] = 1
            ok = self.saude_ok and self.health > self.health_falha_ate
            return (0 if ok else 7), ""
        if texto.startswith("curl") and "chat/completions" in texto:
            self.comandos.append(texto)
            corpo = json.loads(comando[comando.index("-d") + 1])
            conteudo = corpo["messages"][0]["content"]
            if "tools" in corpo:
                msg = {"content": None, "tool_calls": [{"function": {"name": "calcular"}}]}
            elif isinstance(conteudo, list):
                msg = {"content": "Vermelho."}
            else:
                msg = {"content": "Azul."}
            return 0, json.dumps({"choices": [{"message": msg}]})
        if texto.startswith("curl") and "status" in texto:
            self.comandos.append(texto)
            disponivel = self.unidades["pegasus-llm"] == "active" and self.health > 0
            return 0, json.dumps(
                {"versao_protocolo": 1, "ativacao": "palavra", "llm": {"disponivel": disponivel}}
            )
        if texto.startswith("journalctl"):
            self.comandos.append(texto)
            return self._journal(comando)
        return super()._executar(comando)

    def _git(self, args):
        if args == ["rev-parse", "HEAD"]:
            return 0, self.head + "\n"
        if args == ["status", "--porcelain"]:
            return 0, ""
        if args[:2] == ["fetch", "origin"]:
            return 0, ""
        if args[0] == "rev-parse" and args[1].startswith("origin/"):
            return 0, self.ramos[args[1].removeprefix("origin/")] + "\n"
        if args[0] == "rev-parse" and args[1].endswith("^"):
            return 0, PAIS[args[1][:-1]] + "\n"
        if args[:2] == ["diff", "--name-only"]:
            return 0, m.PERFIL + "\n"
        if args[:2] == ["merge", "--ff-only"]:
            if PAIS.get(args[2]) != self.head:
                return 1, ""
            self.head = args[2]
            self.hash_llm = "d4" * 32 if self.head == P4 else "aaa"
            return 0, ""
        raise AssertionError(f"git inesperado: {args}")

    def _journal(self, comando):
        u = comando[comando.index("-u") + 1]
        invocacao = comando[comando.index("-u") + 2].split("=", 1)[1]
        if invocacao != self.invocacao.get(u) or self.unidades.get(u) != "active":
            return 1, ""
        padrao = comando[comando.index("-g") + 1]
        revisao = m.REVISAO if self.config_llm == P4 else "main"
        if padrao == "non-default args":
            extra = f", 'revision': '{m.REVISAO}'" if self.config_llm == P4 else ""
            return 0, f"INFO non-default args: {{'model': 'RedHatAI/x', 'port': 8101{extra}}}\n"
        if padrao.startswith("Initializing"):
            return 0, (
                "INFO Initializing a V1 LLM engine (v0.33.0) with config: model='x', "
                f"revision={revisao}, tokenizer_revision={revisao}, x=1\n"
            )
        if padrao.startswith("GPU KV"):
            return 0, f"INFO GPU KV cache size: {self.kv[self.config_llm]:,} tokens\n"
        if padrao == m._ERROS:
            n = self.erros_llm if u == "pegasus-llm" else 0
            return (0, "ERROR x\n" * n) if n else (1, "")
        raise AssertionError(f"journal inesperado: {padrao}")


@pytest.fixture
def prod(tmp_path, criar):  # noqa: F811
    from testes import test_janela

    original = test_janela.Sistema
    test_janela.Sistema = Producao
    try:
        a, s = criar()
    finally:
        test_janela.Sistema = original
    refs = a.producao / "modelos" / "hub" / "models--RedHatAI--x" / "refs"
    refs.mkdir(parents=True)
    (refs / "main").write_text(m.REVISAO)
    saida = tmp_path / "manutencao"
    saida.mkdir()
    a.turnos.parent.mkdir(parents=True, exist_ok=True)
    return a, s, saida


def _registrar(a, saida):
    r = m.registrar(a)
    (saida / m.REGISTRO).write_text(json.dumps(r))
    return r


def _tempos(saida):
    return [linha.split()[1] for linha in (saida / "tempos_p4.txt").read_text().splitlines()]


def test_registro_original_completo(prod):
    a, s, saida = prod
    r = _registrar(a, saida)
    assert r["git_head"] == ORIGINAL and r["exclusividade"] == "LIVRE"
    assert r["engine"] == ["main", "main"] and r["kv_tokens"] == 15701
    assert r["revisao_modelo"]["comprovada"] is False
    assert r["memoria"] == {"pegasus-llm": 15196, "pegasus-api": 2402}
    assert r["erros"] == {"pegasus-llm": 0, "pegasus-api": 0}
    assert all(v is not None for k, v in r.items() if k != "api")


def test_p4_aprovada_so_reinicia_o_llm_e_espera_o_painel(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.health_falha_ate = 3
    assert m.aplicar(a, saida, TURNO) == 10
    v = json.loads((saida / "verificacao_p4.json").read_text())
    falhas = {k: x for k, x in {**v["comparacao"], **v["funcionais"]}.items() if not x["ok"]}
    assert not falhas and v["veredito"] == "aguardando_painel"
    assert v["comparacao"]["revisao_no_engine"]["observado"] == [m.REVISAO, m.REVISAO]
    assert "não comprovada" in v["revisao_original"]["nota"]
    c = s.comandos
    # 3.1: só o pegasus-llm; nada de pegasus-ligar/pegasus-status; busca e API intactas
    assert not any("pegasus-ligar" in x or "pegasus-status" in x for x in c)
    assert not any("pegasus-api" in x or "pegasus-busca" in x for x in c if " stop " in x)
    assert s.iniciadas("pegasus-api") == 0 and s.iniciadas("pegasus-busca") == 0
    # 3.5: commit conferido e aplicado por hash, só por fast-forward
    assert f"merge --ff-only {P4}" in " | ".join(c) and s.head == P4
    assert _tempos(saida) == ["producao_parada", "producao_restaurada"]
    # 3.2: painel confirma; aprovado
    assert m.registrar_painel(saida, True, "", "t")["veredito"] == "aprovado"


def test_exclusividade_antes_durante_e_depois_da_subida(prod):
    a, s, saida = prod
    _registrar(a, saida)
    momentos = []
    original = a.verificar

    def verificar(modo):
        momentos.append(len(s.comandos))
        return original(modo)

    a.verificar = verificar
    s.health_falha_ate = 4
    assert m.aplicar(a, saida, TURNO) == 10
    start = next(i for i, x in enumerate(s.comandos) if x == "systemctl --user start pegasus-llm")
    stop = next(i for i, x in enumerate(s.comandos) if "stop pegasus-llm" in x)
    assert any(i <= stop for i in momentos)  # antes de parar
    assert any(stop < i <= start for i in momentos)  # antes de subir
    assert sum(i > start for i in momentos) >= 5 + 1  # a cada espera e logo depois


def test_conflito_antes_de_parar_nao_toca_a_producao(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.verificacoes = [Estado.CONFLITO]
    assert m.aplicar(a, saida, TURNO) == 3
    assert not any(" stop " in x or " start " in x or "merge" in x for x in s.comandos)
    assert "nao_iniciada.json" in {p.name for p in saida.iterdir()}


def test_commit_que_nao_confere_nao_toca_a_producao(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.ramos[m.BRANCHES[P4]] = "f" * 40  # a branch andou: não é o commit revisado
    assert m.aplicar(a, saida, TURNO) == 3
    assert not any(" stop " in x or "merge" in x for x in s.comandos)


def test_conflito_durante_a_espera_para_o_llm_e_nao_tenta_mais(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.health_falha_ate = 10
    s.verificacoes = [Estado.LIVRE, Estado.LIVRE, Estado.LIVRE, Estado.INCONCLUSIVO]
    assert m.aplicar(a, saida, TURNO) == 2
    assert s.unidades["pegasus-llm"] == "inactive"
    assert s.iniciadas("pegasus-llm") == 1  # nenhuma nova subida
    assert json.loads((saida / "interrompida.json").read_text())["llm_parado"] is True
    assert s.unidades["pegasus-api"] == s.unidades["pegasus-busca"] == "active"


def test_subida_que_nao_responde_vai_ao_rollback_no_limite_e_valida(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.saude_ok = False
    relogio = [0.0]  # segundos simulados: só o dormir avança
    a.agora = lambda: relogio[0]
    a.dormir = lambda x: relogio.__setitem__(0, relogio[0] + x)
    decisao = []

    def volta():  # o original sobe normalmente
        decisao.append(relogio[0])
        s.saude_ok = True

    s.quando(f"merge --ff-only {REVERSAO}", volta)
    assert m.aplicar(a, saida, TURNO) == 1
    assert s.head == REVERSAO and s.iniciadas("pegasus-llm") == 2
    v = json.loads((saida / "verificacao_rollback.json").read_text())
    falhas = {k: x for k, x in {**v["comparacao"], **v["funcionais"]}.items() if not x["ok"]}
    assert not falhas, falhas
    assert v["comparacao"]["revisao_no_engine"]["observado"] == ["main", "main"]
    assert v["comparacao"]["hash_do_perfil"]["observado"] == "aaa"  # igual ao original
    assert _tempos(saida) == [
        "producao_parada",
        "rollback_parada",
        "rollback_restaurada",
    ]
    # 3.3: a reversão começou no limite de 120 s de subida, não depois
    assert decisao == [m.LIMITE_SUBIDA_S]
    antes = s.comandos[: next(i for i, x in enumerate(s.comandos) if REVERSAO in x)]
    assert sum("/health" in x for x in antes) == m.LIMITE_SUBIDA_S // m.INTERVALO_S + 1


def test_reinicio_pelo_systemd_dispara_o_rollback_sem_esperar(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.reinicia_sozinho = True
    s.health_falha_ate = 10**6

    def volta():
        s.reinicia_sozinho = False
        s.health_falha_ate = 0

    s.quando(f"merge --ff-only {REVERSAO}", volta)
    assert m.aplicar(a, saida, TURNO) == 1
    assert sum("/health" in x for x in s.comandos) <= 3


@pytest.mark.parametrize(
    ("estrago", "criterio"),
    [
        (lambda s: s.kv.update({P4: 12000}), "kv_cache"),
        (lambda s: setattr(s, "erros_llm", 1), "sem_erros_novos"),
        (lambda s: setattr(s, "memoria_llm", 17000), "vram_por_unidade"),
    ],
)
def test_validacao_reprovada_faz_rollback_e_o_registra(prod, estrago, criterio):
    a, s, saida = prod
    _registrar(a, saida)
    estrago(s)

    def conserta():
        s.erros_llm = 0
        s.memoria_llm = PROC_PRODUCAO["pegasus-llm"][1]

    s.quando(f"merge --ff-only {REVERSAO}", conserta)
    assert m.aplicar(a, saida, TURNO) == 1
    v = json.loads((saida / "verificacao_p4.json").read_text())
    assert v["veredito"] == "reprovado" and not v["comparacao"][criterio]["ok"]
    assert s.head == REVERSAO


def test_resultado_desconhecido_reprova(prod):
    a, s, saida = prod
    original = _registrar(a, saida)
    atual = dict(original, kv_tokens=None, memoria=None, engine=None)
    c = m.comparar(
        original, atual, {"git_head": ORIGINAL, "revisao": None, "perfil_sha256": "aaa"}, {}
    )
    assert not c["kv_cache"]["ok"] and not c["vram_por_unidade"]["ok"]
    assert not c["revisao_no_engine"]["ok"] and not c["llm_estavel"]["ok"]


def test_painel_com_falha_reprova(prod):
    a, s, saida = prod
    _registrar(a, saida)
    assert m.aplicar(a, saida, TURNO) == 10
    assert m.registrar_painel(saida, False, "sem resposta", "t")["veredito"] == "reprovado"
