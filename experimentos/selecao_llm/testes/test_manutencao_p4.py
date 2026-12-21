"""Manutenção da P4 sobre o simulador do systemd (test_janela.Sistema), com git, journal
por execução e propriedades das unidades. Nenhum comando real é executado."""

import json

import pytest

from scripts import manutencao_p4 as m
from scripts.exclusividade import Estado
from testes.test_janela import PROC_PRODUCAO, TURNO, Sistema, criar  # noqa: F401

ORIGINAL, P4, REVERSAO = m.COMMIT_ORIGINAL, m.COMMIT_P4, m.COMMIT_REVERSAO
PAIS = {P4: ORIGINAL, REVERSAO: P4}
ORIGINAL_SHA, P4_SHA = "a" * 64, "d4" * 32


class Producao(Sistema):
    """O Sistema da janela mais o que a manutenção consulta."""

    def __init__(self, tmp_path, **kwargs):
        super().__init__(tmp_path, **kwargs)
        self.head = ORIGINAL
        self.hash_llm = ORIGINAL_SHA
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
        self.sem_rede = False
        self.ausentes: set[str] = set()
        self.start_falha_depois = None  # o N-ésimo start sai com erro
        self.config_llm = ORIGINAL  # o commit com que o vLLM em execução subiu
        # journal com cursor: o monitor de saúde da API avisa a queda ~7 s depois da
        # parada do LLM e a volta quando o vê de novo; `engine_dead` grava o encerramento
        # conhecido do vLLM parado.
        self.relogio = lambda: 1_800_000_000.0
        self.journal: list[dict] = []
        self.api_fora = False
        self.engine_dead = False
        self.memoria_llm = PROC_PRODUCAO["pegasus-llm"][1]
        self.root_modelo = "RedHatAI/Qwen3.5-9B-FP8-dynamic"  # na produção, o nome
        for u in ("pegasus-api", "pegasus-llm"):
            self.anotar(u, "INFO início")

    def anotar(self, unidade, mensagem, t=None, invocacao=None, pid=None):
        import time as _time

        t = self.relogio() if t is None else t
        if unidade == "pegasus-api" and not mensagem.startswith("INFO início"):
            carimbo = _time.strftime("%Y-%m-%d %H:%M:%S", _time.gmtime(t))
            mensagem = f"{carimbo},000 {mensagem}"
        self.journal.append(
            {
                "unidade": unidade,
                "MESSAGE": mensagem,
                "__REALTIME_TIMESTAMP": str(int(t * 1e6)),
                "_SYSTEMD_INVOCATION_ID": invocacao or self.invocacao[unidade],
                "_PID": pid or self.mainpid[unidade],
                "__CURSOR": f"s={len(self.journal)}",
            }
        )

    def _executar(self, comando):
        texto = " ".join(comando)
        if texto.startswith("git"):
            self.comandos.append(texto)
            return self._git(comando[3:])
        if texto.startswith("bash -c git"):
            self.comandos.append(texto)
            return 0, (ORIGINAL_SHA if REVERSAO in texto else P4_SHA) + "  -\n"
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
        if comando[:3] == ["systemctl", "--user", "stop"] and "pegasus-llm" in comando[3:]:
            ativo = self.unidades.get("pegasus-llm") == "active"
            invocacao, pid = self.invocacao["pegasus-llm"], self.mainpid["pegasus-llm"]
            r = super()._executar(comando)
            if ativo and self.unidades.get("pegasus-llm") != "active":
                if self.engine_dead:
                    for linha in ENGINE_DEAD:
                        self.anotar(
                            "pegasus-llm",
                            f"(APIServer pid={pid}) ERROR 12-21 [async_llm.py:943] {linha}",
                            invocacao=invocacao,
                            pid=pid,
                        )
                if "pegasus-api" not in comando[3:] and not self.api_fora:  # só na transição
                    self.anotar("pegasus-api", m.QUEDA_API)
                    self.api_fora = True
            return r
        if comando[:3] == ["systemctl", "--user", "reset-failed"]:
            self.comandos.append(texto)
            return 0, ""
        if comando[:3] == ["systemctl", "--user", "start"] and comando[3] == "pegasus-llm":
            if (
                self.start_falha_depois is not None
                and self.iniciadas("pegasus-llm") >= self.start_falha_depois
            ):
                self.comandos.append(texto)
                return 1, ""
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
            if disponivel and self.api_fora:
                self.api_fora = False
                self.anotar("pegasus-api", m.VOLTA_API, t=self.relogio() + 0.5)
            return 0, json.dumps(
                {"versao_protocolo": 1, "ativacao": "palavra", "llm": {"disponivel": disponivel}}
            )
        if texto.startswith("journalctl"):
            self.comandos.append(texto)
            if "-n" in comando or any(x.startswith("--after-cursor=") for x in comando):
                return self._journal_cursor(comando)
            return self._journal(comando)
        return super()._executar(comando)

    def _git(self, args):
        if args == ["rev-parse", "HEAD"]:
            return 0, self.head + "\n"
        if args == ["status", "--porcelain"]:
            return 0, ""
        if args[:2] == ["fetch", "origin"]:
            return (1, "") if self.sem_rede else (0, "")
        if args[:2] == ["cat-file", "-e"]:
            return (0, "") if args[2].split("^")[0] not in self.ausentes else (128, "")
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
            self.hash_llm = P4_SHA if self.head == P4 else ORIGINAL_SHA
            return 0, ""
        raise AssertionError(f"git inesperado: {args}")

    def _journal_cursor(self, comando):
        import re as _re

        u = comando[comando.index("-u") + 1]
        da_unidade = [e for e in self.journal if e["unidade"] == u]
        if "-n" in comando:
            return 0, json.dumps({"__CURSOR": da_unidade[-1]["__CURSOR"]}) + "\n"
        cursor = next(x for x in comando if x.startswith("--after-cursor=")).split("=", 1)[1]
        n = int(cursor.split("=")[1])
        padrao = _re.compile(comando[comando.index("-g") + 1])
        linhas = [
            json.dumps({k: v for k, v in e.items() if k != "unidade"})
            for e in da_unidade
            if int(e["__CURSOR"].split("=")[1]) > n and padrao.search(e["MESSAGE"])
        ]
        return (0, "\n".join(linhas) + "\n") if linhas else (1, "")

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
    a.relogio = lambda: 1_800_000_000.0 + a.agora()
    s.relogio = a.relogio
    saida = tmp_path / "manutencao"
    saida.mkdir()
    a.turnos.parent.mkdir(parents=True, exist_ok=True)
    return a, s, saida


def _registrar(a, saida):
    r = m.registrar(a)
    (saida / m.REGISTRO).write_text(json.dumps(r))
    return r


def _painel(s, saida, *respostas):
    """O responsável pelo painel responde, em outro terminal, depois de cada turno de
    teste (um por etapa validada): True/False, ou None para não responder."""
    fila = list(respostas)

    def responder():
        if fila:
            ok = fila.pop(0)
            nome = "rollback" if (saida / "rollback_motivo.json").exists() else "p4"
            if ok is not None:
                m.registrar_painel(saida, ok, "", "t")
                assert (saida / f"painel_{nome}.json").exists()
            s.quando("turno-teste", responder)

    s.quando("turno-teste", responder)


def _relogio(a):
    """Segundos simulados: só o dormir (e os ganchos) avançam."""
    t = [0.0]
    a.agora = lambda: t[0]
    a.dormir = lambda x: t.__setitem__(0, t[0] + x)
    return t


def _tempos(saida):
    return [linha.split()[1] for linha in (saida / "tempos_p4.txt").read_text().splitlines()]


def _estado(saida):
    return json.loads((saida / "estado.json").read_text())


def _momentos(saida):
    linhas = (saida / "exclusividade.jsonl").read_text().splitlines()
    return [json.loads(x)["momento"] for x in linhas]


def test_registro_original_completo(prod):
    a, s, saida = prod
    r = _registrar(a, saida)
    assert r["git_head"] == ORIGINAL and r["exclusividade"] == "LIVRE"
    assert r["engine"] == ["main", "main"] and r["kv_tokens"] == 15701
    assert r["revisao_modelo"]["comprovada"] is False
    assert r["memoria"] == {"pegasus-llm": 15196, "pegasus-api": 2402}
    assert r["erros"] == {"pegasus-llm": 0, "pegasus-api": 0}
    assert all(v is not None for k, v in r.items() if k != "api")


def test_orcamento_tem_reserva_explicita_para_o_rollback():
    """2.1: a fase da P4 termina a tempo de caber o pior caso do rollback no prazo."""
    assert m.RESERVA_ROLLBACK_S == (
        m.LIMITE_PARADA_S
        + m.LIMITE_GIT_S
        + m.LIMITE_START_S
        + m.LIMITE_SUBIDA_S
        + m.LIMITE_API_S
        + 2 * m.VOLTA_MAX_S
    )
    assert 0 < m.PRAZO_TOTAL_S - m.RESERVA_ROLLBACK_S < m.RESERVA_ROLLBACK_S


def test_p4_aprovada_so_reinicia_o_llm_e_o_painel_confirma(prod):
    a, s, saida = prod
    _registrar(a, saida)
    _painel(s, saida, True)
    s.health_falha_ate = 3
    assert m.aplicar(a, saida, TURNO) == 0
    e = _estado(saida)
    assert e["estado"] == "p4_aprovada" and e["codigo"] == 0 and e["coerente"] is True
    assert e["servicos"]["estados"] == dict.fromkeys(
        ("pegasus-llm", "pegasus-api", "pegasus-busca"), "active"
    )
    v = json.loads((saida / "verificacao_p4.json").read_text())
    falhas = {k: x for k, x in {**v["comparacao"], **v["funcionais"]}.items() if not x["ok"]}
    assert not falhas and v["veredito"] == "aprovado"
    assert v["comparacao"]["revisao_no_engine"]["observado"] == [m.REVISAO, m.REVISAO]
    assert "não comprovada" in v["revisao_original"]["nota"]
    c = s.comandos
    # 3.1: só o pegasus-llm; nada de pegasus-ligar/pegasus-status; busca e API intactas
    assert not any("pegasus-ligar" in x or "pegasus-status" in x for x in c)
    assert not any("pegasus-api" in x or "pegasus-busca" in x for x in c if " stop " in x)
    assert s.iniciadas("pegasus-api") == 0 and s.iniciadas("pegasus-busca") == 0
    assert f"merge --ff-only {P4}" in " | ".join(c) and s.head == P4
    assert _tempos(saida) == ["producao_parada", "producao_restaurada"]
    assert e["indisponibilidade_min"] is not None


def test_commits_buscados_e_conferidos_antes_da_interrupcao(prod):
    """2.1: as duas branches são buscadas e os dois commits conferidos localmente antes
    da parada; depois dela nada usa a rede, nem no rollback."""
    a, s, saida = prod
    _registrar(a, saida)
    s.saude_ok = False
    s.quando(f"merge --ff-only {REVERSAO}", lambda: setattr(s, "saude_ok", True))
    _painel(s, saida, True)
    assert m.aplicar(a, saida, TURNO) == 1
    c = s.comandos
    parada = next(i for i, x in enumerate(c) if x == "systemctl --user stop pegasus-llm")
    fetch = [i for i, x in enumerate(c) if " fetch " in x]
    assert fetch and max(fetch) < parada
    assert m.BRANCHES[P4] in c[fetch[0]] and m.BRANCHES[REVERSAO] in c[fetch[0]]
    assert all(any(f"cat-file -e {x}" in y for y in c[:parada]) for x in (P4, REVERSAO))
    prep = json.loads((saida / "preparacao.json").read_text())
    assert prep["perfil_sha256"]["reversao"] == ORIGINAL_SHA


@pytest.mark.parametrize("estrago", ["sem_rede", "reversao_ausente"])
def test_sem_os_commits_locais_nao_comeca(prod, estrago):
    a, s, saida = prod
    _registrar(a, saida)
    if estrago == "sem_rede":
        s.sem_rede = True
    else:
        s.ausentes.add(REVERSAO)
    assert m.aplicar(a, saida, TURNO) == 3
    assert _estado(saida)["estado"] == "nao_iniciada"
    assert not any(" stop " in x or " start " in x or "merge" in x for x in s.comandos)


def test_exclusividade_em_toda_a_supervisao(prod):
    """3.2 e 2.3: antes de parar, antes de subir, em cada volta da subida, logo depois,
    na espera da API, antes de cada teste funcional e na espera do painel."""
    a, s, saida = prod
    _registrar(a, saida)
    s.health_falha_ate = 4
    _painel(s, saida, True)
    assert m.aplicar(a, saida, TURNO) == 0
    momentos = _momentos(saida)
    esperados = [
        "antes da manutenção",
        "antes de parar",
        "antes de subir",
        "espera da subida",
        "logo depois da subida",
        "espera da API",
        "teste funcional texto",
        "teste funcional ferramenta",
        "teste funcional visao",
        "teste funcional turno_api",
        "depois dos testes funcionais",
        "espera do painel (p4)",
    ]
    assert [x for x in esperados if x not in momentos] == []
    assert momentos.count("espera da subida") >= 5


def test_conflito_antes_de_parar_nao_toca_a_producao(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.verificacoes = [Estado.CONFLITO]
    assert m.aplicar(a, saida, TURNO) == 3
    assert not any(" stop " in x or " start " in x or "merge" in x for x in s.comandos)
    assert _estado(saida)["coerente"] is True


def test_commit_que_nao_confere_nao_toca_a_producao(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.ramos[m.BRANCHES[P4]] = "f" * 40  # a branch andou: não é o commit revisado
    assert m.aplicar(a, saida, TURNO) == 3
    assert not any(" stop " in x or "merge" in x for x in s.comandos)


@pytest.mark.parametrize(
    "alvo",
    ["espera da subida", "espera da API", "teste funcional ferramenta", "espera do painel"],
)
def test_conflito_em_qualquer_espera_contem_so_o_pegasus(prod, monkeypatch, alvo):
    """2.2 e 2.3: contenção = parar pegasus-llm e pegasus-api (o Whisper também está na
    5090) com confirmação; busca e SciTech intactos; estado coerente."""
    a, s, saida = prod
    _registrar(a, saida)
    s.health_falha_ate = 2
    _painel(s, saida, None)
    exigir = m.exigir_livre

    def no_alvo(amb, momento, saida=None):
        if momento.startswith(alvo) and not s.verificacoes:
            s.verificacoes = [Estado.INCONCLUSIVO]
        return exigir(amb, momento, saida)

    monkeypatch.setattr(m, "exigir_livre", no_alvo)
    assert m.aplicar(a, saida, TURNO) == 4
    assert _momentos(saida)[-1].startswith(alvo)
    e = _estado(saida)
    assert e["estado"] == "contencao_por_conflito" and e["coerente"] is True
    assert s.unidades["pegasus-llm"] == s.unidades["pegasus-api"] == "inactive"
    assert s.unidades["pegasus-busca"] == "active"
    assert e["servicos"]["processos_5090"] == []
    assert not any("scitech" in x.lower() for x in s.comandos if " stop " in x)


def test_contencao_sem_confirmacao_e_registrada(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.health_falha_ate = 10
    s.verificacoes = [Estado.LIVRE] * 4 + [Estado.CONFLITO]
    s.resistem.add("pegasus-llm")
    assert m.aplicar(a, saida, TURNO) == 5
    assert _estado(saida)["estado"] == "contencao_sem_confirmacao"


def test_subida_que_nao_responde_vai_ao_rollback_no_limite_e_valida(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.saude_ok = False
    relogio = _relogio(a)
    decisao = []

    def volta():
        decisao.append(relogio[0])
        s.saude_ok = True

    s.quando(f"merge --ff-only {REVERSAO}", volta)
    _painel(s, saida, True)
    assert m.aplicar(a, saida, TURNO) == 1
    e = _estado(saida)
    assert e["estado"] == "rollback_aprovado" and e["coerente"] is True
    assert s.head == REVERSAO and s.iniciadas("pegasus-llm") == 2
    v = json.loads((saida / "verificacao_rollback.json").read_text())
    falhas = {k: x for k, x in {**v["comparacao"], **v["funcionais"]}.items() if not x["ok"]}
    assert not falhas, falhas
    assert v["comparacao"]["revisao_no_engine"]["observado"] == ["main", "main"]
    assert v["comparacao"]["hash_do_perfil"]["observado"] == ORIGINAL_SHA
    assert _tempos(saida) == ["producao_parada", "rollback_parada", "rollback_restaurada"]
    assert decisao == [m.LIMITE_SUBIDA_S]  # 3.3: no limite, não depois
    antes = s.comandos[
        : next(i for i, x in enumerate(s.comandos) if REVERSAO in x and "merge" in x)
    ]
    assert sum("/health" in x for x in antes) == m.LIMITE_SUBIDA_S // m.INTERVALO_S + 1


def test_parada_lenta_encurta_a_subida_pelo_prazo_global(prod):
    """2.1: o prazo é da fase, não de cada passo: uma parada de 90 s deixa só o resto
    do prazo da P4 para a subida, e a reserva do rollback fica intacta."""
    a, s, saida = prod
    _registrar(a, saida)
    s.saude_ok = False
    relogio = _relogio(a)
    s.quando("systemctl --user stop pegasus-llm", lambda: a.dormir(90))
    decisao = []

    def volta():
        decisao.append(relogio[0])
        s.saude_ok = True

    s.quando(f"merge --ff-only {REVERSAO}", volta)
    _painel(s, saida, True)
    assert m.aplicar(a, saida, TURNO) == 1
    fase_p4 = m.PRAZO_TOTAL_S - m.RESERVA_ROLLBACK_S
    assert decisao and decisao[0] <= fase_p4
    assert decisao[0] + m.RESERVA_ROLLBACK_S <= m.PRAZO_TOTAL_S


def test_reinicio_pelo_systemd_dispara_o_rollback_sem_esperar(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.reinicia_sozinho = True
    s.health_falha_ate = 10**6

    def volta():
        s.reinicia_sozinho = False
        s.health_falha_ate = 0

    s.quando(f"merge --ff-only {REVERSAO}", volta)
    _painel(s, saida, True)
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
    _painel(s, saida, None, True)  # a P4 reprovada não chega ao painel; o rollback sim
    assert m.aplicar(a, saida, TURNO) == 1
    v = json.loads((saida / "verificacao_p4.json").read_text())
    assert v["veredito"] == "reprovado" and not v["comparacao"][criterio]["ok"]
    assert s.head == REVERSAO and _estado(saida)["estado"] == "rollback_aprovado"


def test_painel_com_falha_faz_rollback(prod):
    a, s, saida = prod
    _registrar(a, saida)
    _painel(s, saida, False, True)
    assert m.aplicar(a, saida, TURNO) == 1
    assert json.loads((saida / "verificacao_p4.json").read_text())["veredito"] == "reprovado"
    assert s.head == REVERSAO and _estado(saida)["estado"] == "rollback_aprovado"


def test_sem_resposta_do_painel_fica_aguardando_com_o_llm_no_ar(prod):
    a, s, saida = prod
    _registrar(a, saida)
    _relogio(a)
    _painel(s, saida, None)
    assert m.aplicar(a, saida, TURNO) == 10
    e = _estado(saida)
    assert e["estado"] == "p4_aguardando_painel" and e["coerente"] is True
    assert e["servicos"]["estados"]["pegasus-llm"] == "active"
    assert _momentos(saida).count("espera do painel (p4)") >= m.LIMITE_PAINEL_S // m.INTERVALO_S


def test_rollback_aguardando_painel_tem_codigo_proprio(prod):
    a, s, saida = prod
    _registrar(a, saida)
    _relogio(a)
    _painel(s, saida, False, None)
    assert m.aplicar(a, saida, TURNO) == 11
    assert _estado(saida)["estado"] == "rollback_aguardando_painel"


def test_rollback_reprovado_na_validacao_mantem_o_original_no_ar_e_diz_isso(prod):
    """2.2: código 2 com o LLM no ar na configuração original; o estado registrado diz
    exatamente isso (sem afirmar uma parada que não houve)."""
    a, s, saida = prod
    _registrar(a, saida)
    s.erros_llm = 1  # reprova a P4 e continua no rollback
    _painel(s, saida)
    assert m.aplicar(a, saida, TURNO) == 2
    e = _estado(saida)
    assert e["estado"] == "rollback_reprovado" and e["coerente"] is True
    assert e["servicos"]["estados"]["pegasus-llm"] == "active" and s.head == REVERSAO


def test_rollback_que_nao_sobe_para_o_llm_com_confirmacao(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.start_falha_depois = 1  # a P4 sobe; o rollback não
    s.erros_llm = 1
    assert m.aplicar(a, saida, TURNO) == 2
    e = _estado(saida)
    assert e["estado"] == "rollback_reprovado" and e["coerente"] is True
    assert e["servicos"]["estados"]["pegasus-llm"] in ("inactive", "failed")
    assert "rollback_sem_restauracao" in _tempos(saida)


def test_resultado_desconhecido_reprova(prod):
    a, s, saida = prod
    original = _registrar(a, saida)
    atual = dict(original, kv_tokens=None, memoria=None, engine=None)
    esperado = {"git_head": ORIGINAL, "revisao": None, "perfil_sha256": ORIGINAL_SHA}
    c = m.comparar(original, atual, esperado, {})
    assert not c["kv_cache"]["ok"] and not c["vram_por_unidade"]["ok"]
    assert not c["revisao_no_engine"]["ok"] and not c["llm_estavel"]["ok"]


def test_pasta_reutilizada_e_recusada(prod):
    a, s, saida = prod
    _registrar(a, saida)
    (saida / "painel_p4.json").write_text("{}")
    with pytest.raises(SystemExit):
        m.aplicar(a, saida, TURNO)


# --- critério sem_erros_novos corrigido (parecer da 1ª execução, itens 2 e 3) ---------

INV_API, PID_API = "a" * 32, "2934072"
JANELAS = [(1000.0, 1077.0), (1079.0, 1130.0)]


def _linha(t, mensagem, invocacao=INV_API, pid=PID_API, prefixo=True):
    if prefixo:
        mensagem = f"2026-12-21 23:09:59,083 {mensagem}"
    return {"t": t, "mensagem": mensagem, "invocacao": invocacao, "pid": pid, "cursor": f"s={t}"}


def _api(*linhas):
    return m.classificar_api(list(linhas), INV_API, PID_API, JANELAS)


def test_queda_valida_e_tolerada_e_listada():
    r = _api(_linha(1007, m.QUEDA_API), _linha(1076, m.VOLTA_API))
    assert len(r["tolerados"]) == 1 and r["tolerados"][0]["interrupcao"] == 0
    assert r["nao_tolerados"] == []


def test_uma_queda_por_interrupcao_nas_duas_interrupcoes():
    r = _api(
        _linha(1007, m.QUEDA_API),
        _linha(1076, m.VOLTA_API),
        _linha(1087, m.QUEDA_API),
        _linha(1129, m.VOLTA_API),
    )
    assert [x["interrupcao"] for x in r["tolerados"]] == [0, 1] and not r["nao_tolerados"]


@pytest.mark.parametrize(
    ("linhas", "motivo"),
    [
        (  # duplicada na mesma interrupção
            [_linha(1007, m.QUEDA_API), _linha(1010, m.QUEDA_API), _linha(1076, m.VOLTA_API)],
            "segunda ocorrência na mesma interrupção",
        ),
        (  # fora de qualquer interrupção (operação normal)
            [_linha(1200, m.QUEDA_API), _linha(1201, m.VOLTA_API)],
            "fora de uma interrupção do executor",
        ),
        ([_linha(1007, m.QUEDA_API)], "sem a volta do LLM na mesma interrupção"),
        (  # volta só depois do fim da interrupção
            [_linha(1007, m.QUEDA_API), _linha(1079.5, m.VOLTA_API)],
            "sem a volta do LLM na mesma interrupção",
        ),
        (  # outra execução da API
            [_linha(1007, m.QUEDA_API, invocacao="b" * 32), _linha(1076, m.VOLTA_API)],
            "outra execução ou outro processo da API",
        ),
        (  # outro processo
            [_linha(1007, m.QUEDA_API, pid="1"), _linha(1076, m.VOLTA_API)],
            "outra execução ou outro processo da API",
        ),
        (  # mensagem quase igual
            [_linha(1007, m.QUEDA_API + "!"), _linha(1076, m.VOLTA_API)],
            "mensagem diferente",
        ),
        (  # mesma mensagem dentro de outra
            [_linha(1007, "x " + m.QUEDA_API, prefixo=False), _linha(1076, m.VOLTA_API)],
            "mensagem diferente",
        ),
        (
            [_linha(1007, "ERROR pegasus.stt: falhou"), _linha(1076, m.VOLTA_API)],
            "mensagem diferente",
        ),
        ([_linha(1007, "Traceback (most recent call last):", prefixo=False)], "mensagem diferente"),
        ([_linha(1007, "CRITICAL pegasus.api: parou")], "mensagem diferente"),
    ],
)
def test_outros_casos_da_api_nao_sao_tolerados(linhas, motivo):
    r = _api(*linhas)
    assert r["nao_tolerados"] and r["nao_tolerados"][-1]["motivo"] == motivo


INV_VELHA, PID_VELHO, INV_NOVA = "c" * 32, "2828499", "d" * 32
ENCERRAMENTO = [{"invocacao": INV_VELHA, "pid": PID_VELHO, "inicio": 1000.0, "fim": 1000.9}]
ENGINE_DEAD = [
    "AsyncLLM output_handler failed.",
    "Traceback (most recent call last):",
    "vllm.v1.engine.exceptions.EngineDeadError: EngineCore encountered an issue.",
]


def _vllm(t, texto, invocacao=INV_VELHA, pid=PID_VELHO):
    mensagem = f"(APIServer pid={pid}) ERROR 12-21 23:09:52 [async_llm.py:943] {texto}"
    return _linha(t, mensagem, invocacao=invocacao, pid=pid, prefixo=False)


def test_engine_dead_na_parada_pedida_e_nao_bloqueante():
    r = m.classificar_encerramento([_vllm(1000.3, x) for x in ENGINE_DEAD], INV_NOVA, ENCERRAMENTO)
    assert len(r["nao_bloqueantes"]) == 3 and r["nao_tolerados"] == []


@pytest.mark.parametrize(
    ("linhas", "motivo"),
    [
        (  # na operação normal, antes da parada
            [_vllm(900, x) for x in ENGINE_DEAD],
            "fora da parada pedida (operação normal)",
        ),
        (  # na execução nova
            [_vllm(1100, x, invocacao=INV_NOVA, pid="3000051") for x in ENGINE_DEAD],
            "execução atual do LLM",
        ),
        (  # de uma execução que o executor não parou
            [_vllm(1000.3, x, invocacao="e" * 32) for x in ENGINE_DEAD],
            "execução sem parada registrada",
        ),
        (  # na parada, mas sem a assinatura completa (outro erro)
            [_vllm(1000.3, "CUDA error: an illegal memory access")],
            "fora da assinatura",
        ),
        (  # assinatura com uma linha de outro processo
            [*[_vllm(1000.3, x) for x in ENGINE_DEAD], _vllm(1000.4, "x", pid="1")],
            "fora da assinatura",
        ),
    ],
)
def test_engine_dead_fora_das_condicoes_reprova(linhas, motivo):
    r = m.classificar_encerramento(linhas, INV_NOVA, ENCERRAMENTO)
    assert r["nao_tolerados"] and r["nao_tolerados"][0]["motivo"] == motivo
    assert r["nao_bloqueantes"] == []


def test_sem_cursor_ou_journal_ilegivel_reprova():
    ok, observado = m.avaliar_erros({}, {"erros": {"pegasus-llm": 0}, "linhas_novas": {}}, {})
    assert ok is False and "sem cursor" in observado["linhas_novas"]
    assert m.ler_entradas('{"MESSAGE": "x"}\n') is None


def test_p4_real_com_queda_da_api_e_engine_dead_e_aprovada_e_registra_tudo(prod):
    """De ponta a ponta, como na 1ª execução: aviso de queda e volta na API a cada
    parada e o encerramento do vLLM parado. Agora aprovada, com tudo listado."""
    a, s, saida = prod
    s.engine_dead = True
    r = _registrar(a, saida)
    assert all(r["cursores"].values())
    _painel(s, saida, True)
    assert m.aplicar(a, saida, TURNO) == 0
    v = json.loads((saida / "verificacao_p4.json").read_text())
    obs = v["comparacao"]["sem_erros_novos"]["observado"]
    assert v["comparacao"]["sem_erros_novos"]["ok"] is True
    assert len(obs["api"]["tolerados"]) == 1 and len(obs["llm"]["nao_bloqueantes"]) == 3
    assert (saida / m.ENCERRAMENTOS).exists()


def test_p4_com_outro_erro_na_api_continua_reprovando(prod):
    a, s, saida = prod
    _registrar(a, saida)
    s.quando(
        "systemctl --user start pegasus-llm",
        lambda: s.anotar("pegasus-api", "ERROR pegasus.stt: falha no Whisper"),
    )
    _painel(s, saida, None, True)
    # reprovada e revertida; o erro continua novo em relação ao original, e o rollback
    # também reprova (fica no ar na configuração original)
    assert m.aplicar(a, saida, TURNO) == 2
    assert _estado(saida)["servicos"]["estados"]["pegasus-llm"] == "active"
    v = json.loads((saida / "verificacao_p4.json").read_text())
    nao = v["comparacao"]["sem_erros_novos"]["observado"]["api"]["nao_tolerados"]
    assert [x["motivo"] for x in nao] == ["mensagem diferente"]


def test_queda_sem_volta_na_mesma_interrupcao_reprova_de_ponta_a_ponta(prod, monkeypatch):
    a, s, saida = prod
    _registrar(a, saida)
    monkeypatch.setattr(m, "VOLTA_API", "nunca")
    s.quando("systemctl --user stop pegasus-llm", lambda: setattr(s, "api_fora", True))
    s.anotar("pegasus-api", m.QUEDA_API)  # aviso antes da parada: fora da interrupção
    _painel(s, saida, None, True)
    assert m.aplicar(a, saida, TURNO) == 2  # P4 e rollback reprovados
    v = json.loads((saida / "verificacao_p4.json").read_text())
    assert not v["comparacao"]["sem_erros_novos"]["ok"]


def test_reanalise_da_1a_execucao_sobre_as_evidencias_reais():
    """Os dados reais da 1ª execução (05b49de): com o critério corrigido, P4 e rollback
    passam em `sem_erros_novos`; o veredito histórico continua o mesmo."""
    from pathlib import Path

    base = Path(__file__).resolve().parents[1] / "auditoria" / "evidencias_ensaios" / "P4"
    saida, journal = base / "manutencao", base / "reanalise_criterio"
    r = m.reanalisar(
        saida,
        (journal / "journal_api.jsonl").read_text(encoding="utf-8"),
        (journal / "journal_llm.jsonl").read_text(encoding="utf-8"),
    )
    assert r["p4"]["sem_erros_novos"] and r["rollback"]["sem_erros_novos"]
    tolerados = r["rollback"]["observado"]["api"]["tolerados"]
    assert [x["interrupcao"] for x in tolerados] == [0, 1]
    assert len(r["rollback"]["observado"]["llm"]["nao_bloqueantes"]) == 8
    assert json.loads((saida / "estado.json").read_text())["estado"] == "rollback_reprovado"
