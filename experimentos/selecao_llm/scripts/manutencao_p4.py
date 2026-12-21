"""Manutenção da P4: fixação da revisão do Qwen3.5 9B FP8 (autorização de 2026-12-21).

Executa o procedimento de `auditoria/procedimento_P4.md` (revisão 2) com as condicionantes
do auditor:

- **3.1** sem `pegasus-ligar` nem `pegasus-status`: só `systemctl --user` sobre o
  `pegasus-llm`, e os endpoints dele e da API. A `pegasus-api` e a `pegasus-busca` não
  são paradas: o perfil só muda argumentos do vLLM (a API lê o `PEGASUS_MODELO`, que não
  muda) e elas devem continuar com o mesmo processo;
- **3.2** exclusividade (modo `restauracao`: na 5090, só processos das unidades da
  produção) antes de parar, antes de subir, a cada consulta durante a espera e logo
  depois da subida. Memória livre nunca conta;
- **3.3** limites antecipados, tirados das subidas reais desde 01/12 (parada: mediana
  1 s, máximo 90 s, que é o TimeoutStopSec; subida até o /health: 41 a 70 s): 120 s
  para parar e 120 s para subir. Estourou, falhou ou o systemd reiniciou sozinho: o
  rollback começa na hora, sem esperar mais;
- **3.4** a validação compara o estado depois da troca com o **registro original**
  (configuração e hashes, modelo servido, unidades e processos, VRAM, API, erros novos,
  pedidos funcionais, turno de teste e painel). Qualquer resultado desconhecido reprova;
- **3.5** só os commits revisados: a P4 (`23feeb4`) sobre o original (`05558ce`) e a
  reversão (`5b190bc`) sobre a P4, cada um conferido (pai, branch e arquivo alterado)
  antes do `merge --ff-only` por hash, sem nada além da `main` original.

Em conflito ou exclusividade inconclusiva, o `pegasus-llm` é parado (ou não é subido) e
a produção fica sem o LLM até o coordenador decidir: nada é feito sobre o que não é do
Pegasus.

Parecer final pré-P4: prazo global de indisponibilidade (600 s) no relógio monotônico,
com reserva explícita para o rollback e os commits buscados e conferidos antes da
interrupção (2.1); estados finais distintos e coerentes com os serviços (2.2);
exclusividade também na espera da API, nos testes funcionais e na espera do painel (2.3).

Uso (no servidor; `$M` = pasta da manutenção):
    python -m scripts.manutencao_p4 registrar --saida $M
    python -m scripts.manutencao_p4 aplicar --saida $M          (fica supervisionando)
    python -m scripts.manutencao_p4 painel --saida $M --resultado ok|falha   (outro terminal)
    python -m scripts.manutencao_p4 reverter --saida $M         (só depois de um "aguardando")

Estado final em `$M/estado.json` (estado, código, serviços lidos no fim, coerência):
0 p4_aprovada; 1 rollback_aprovado; 2 rollback_reprovado (LLM no ar na configuração
original, ou parado com confirmação se o original não subiu: ver `servicos`);
3 nao_iniciada (nada foi tocado); 4 contencao_por_conflito (pegasus-llm e pegasus-api
parados com confirmação; coordenador); 5 contencao_sem_confirmacao (parada não
confirmada: coordenador, urgente); 10 p4_aguardando_painel; 11 rollback_aguardando_painel.
"""

import argparse
import ast
import calendar
import json
import re
import sys
import time
from pathlib import Path

from scripts import janela
from scripts.exclusividade import Estado, Indeterminado, pids_das_unidades
from scripts.validar_p4 import avaliar_resposta, pedidos_de_validacao

# 2ª tentativa (parecer da 1ª execução, 05b49de): a base é a produção depois do rollback
# da 1ª (5b190bc, árvore idêntica à de 05558ce), com commits novos de aplicação e de
# reversão. A 1ª tentativa usou 05558ce → 23feeb4 → 5b190bc (relatorio_P4.md).
COMMIT_ORIGINAL = "5b190bce3d092c01caa9b3e1c4a25cb573723bca"
COMMIT_P4 = "fc3c4bf8c29d1f597b2294e538a57739eb8c53df"
COMMIT_REVERSAO = "d69aa90d6a30ccde2ff9c4bc737aed081644b542"
BRANCHES = {COMMIT_P4: "manutencao/p4b-revisao-9b", COMMIT_REVERSAO: "manutencao/p4b-reversao"}
REVISAO = "b7b02b9b0e128b5961be3226ce85d71cd52a94a7"
PERFIL = "servidor/llm/qwen3.5-9b.env"
LLM = "pegasus-llm"
PRESERVADAS = ("pegasus-api", "pegasus-busca")
URL_SAUDE = "http://127.0.0.1:8101/health"
URL_LLM = "http://127.0.0.1:8101/v1/chat/completions"
# 2.1 (parecer final): prazo global de indisponibilidade (AU5), medido com relógio
# monotônico (`amb.agora`), com reserva para o rollback. Cada passo é limitado pelo menor
# entre o próprio limite e o que resta do prazo da fase; comandos têm timeout explícito.
PRAZO_TOTAL_S = 600
LIMITE_PARADA_S = 100  # TimeoutStopSec 90 s: o systemd mata o processo antes disso
LIMITE_GIT_S = 15  # merge --ff-only local, sem rede (commits já presentes)
LIMITE_START_S = 15  # Type=simple: o start volta logo
LIMITE_SUBIDA_S = 120  # subidas medidas de 41 a 70 s
LIMITE_API_S = 30
# Pior caso de uma volta de verificação: exclusividade (systemctl 10 s, nvidia-smi 2×15 s,
# cgroups) + is-active + show + curl de 3 s. Típico < 1 s.
VOLTA_MAX_S = 75
RESERVA_ROLLBACK_S = (
    LIMITE_PARADA_S
    + LIMITE_GIT_S
    + LIMITE_START_S
    + LIMITE_SUBIDA_S
    + LIMITE_API_S
    + 2 * VOLTA_MAX_S
)
LIMITE_PAINEL_S = 900  # com o LLM no ar: não conta na indisponibilidade
INTERVALO_S = 5
ESTADOS = {
    "p4_aprovada": 0,
    "rollback_aprovado": 1,
    "rollback_reprovado": 2,
    "nao_iniciada": 3,
    "contencao_por_conflito": 4,
    "contencao_sem_confirmacao": 5,
    "p4_aguardando_painel": 10,
    "rollback_aguardando_painel": 11,
}
TOLERANCIA = 0.05
REGISTRO = "registro_original.json"
INCERTEZA = (
    "Revisão originalmente carregada não comprovada: o vLLM subiu em 16/12 pelo nome do "
    "repositório (revision=main). O refs/main aponta para b7b02b9b desde 07/12, o que "
    "indica, sem provar, que o snapshot carregado era esse."
)
_ENGINE = re.compile(r"revision=([^,\s]+), tokenizer_revision=([^,\s]+)")
_KV = re.compile(r"GPU KV cache size: ([\d,]+) tokens")
_ERROS = "ERROR|Traceback|CRITICAL"
_ERRO = re.compile(_ERROS)
# Parecer da 1ª execução, item 2: o único evento tolerado na API, por mensagem exata
# (o prefixo é o formato do logging da API: data, hora e milissegundos).
_PREFIXO_LOG = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} "
QUEDA_API = "ERROR pegasus.saude: LLM fora do ar; tablets em desconectado"
VOLTA_API = "INFO pegasus.saude: LLM de volta; tablets liberados"
_QUEDA = re.compile(_PREFIXO_LOG + re.escape(QUEDA_API))
_VOLTA = re.compile(_PREFIXO_LOG + re.escape(VOLTA_API))
_PADRAO_API = _ERROS + "|LLM de volta; tablets liberados"
ENCERRAMENTOS = "encerramentos.jsonl"
CURL_JSON = ["curl", "-s", "--max-time", "60", "-H", "Content-Type: application/json"]


class Conflito(Exception):
    """Exclusividade CONFLITO ou INCONCLUSIVO."""


class FalhaTroca(Exception):
    """Parada, checkout ou subida fora do previsto ou do prazo."""


class PreCondicao(Exception):
    """Antes de qualquer ação: nada foi tocado (commit que não confere, conflito)."""


# --- leitura do estado -----------------------------------------------------------------


def propriedade(amb: janela.Ambiente, unidade: str, nome: str) -> str | None:
    codigo, saida = amb.rodar(
        ["systemctl", "--user", "show", unidade, f"--property={nome}", "--value"]
    )
    return saida.strip() if codigo == 0 else None


def linhas_da_execucao(amb: janela.Ambiente, unidade: str, padrao: str) -> list[str] | None:
    """Linhas do log da execução atual que casam com o padrão; None se a consulta falhou.
    O `journalctl -g` sai com 1 quando nada casa: aí a lista é vazia."""
    invocacao = (propriedade(amb, unidade, "InvocationID") or "").strip()
    if not janela._INVOCACAO.fullmatch(invocacao):
        return None
    comando = ["journalctl", "--user", "-u", unidade, f"_SYSTEMD_INVOCATION_ID={invocacao}"]
    codigo, saida = amb.rodar([*comando, "-o", "cat", "-g", padrao], 60)
    if codigo == 1 and not saida:
        return []
    if codigo != 0:
        return None
    return [linha for linha in saida.splitlines() if linha.strip()]


def cursor_do_journal(amb: janela.Ambiente, unidade: str) -> str | None:
    """Cursor da última entrada do journal da unidade: as linhas novas são as que vêm
    depois dele (`--after-cursor`), sem depender de horário nem de contagem."""
    codigo, saida = amb.rodar(["journalctl", "--user", "-u", unidade, "-n", "1", "-o", "json"], 30)
    try:
        return json.loads(saida.strip().splitlines()[-1])["__CURSOR"] if codigo == 0 else None
    except (ValueError, IndexError, KeyError):
        return None


def _entrada(dados: dict) -> dict:
    mensagem = dados.get("MESSAGE")
    if isinstance(mensagem, list):  # o journal entrega bytes quando não é UTF-8
        mensagem = bytes(mensagem).decode("utf-8", "replace")
    return {
        "t": int(dados["__REALTIME_TIMESTAMP"]) / 1e6,
        "mensagem": mensagem or "",
        "invocacao": dados.get("_SYSTEMD_INVOCATION_ID"),
        "pid": str(dados.get("_PID")),
        "cursor": dados["__CURSOR"],
    }


def ler_entradas(texto: str) -> list[dict] | None:
    """Linhas `journalctl -o json` → entradas; None se alguma não for legível."""
    try:
        return [_entrada(json.loads(x)) for x in texto.splitlines() if x.strip()]
    except (ValueError, KeyError, TypeError):
        return None


def linhas_novas(amb: janela.Ambiente, unidade: str, cursor: str | None, padrao: str):
    """Entradas da unidade depois do cursor cuja mensagem casa com o padrão; None se o
    cursor falta ou a consulta falhou (desconhecido reprova)."""
    if not cursor:
        return None
    comando = ["journalctl", "--user", "-u", unidade, f"--after-cursor={cursor}"]
    codigo, saida = amb.rodar([*comando, "-o", "json", "-g", padrao], 60)
    if codigo == 1 and not saida.strip():
        return []
    return ler_entradas(saida) if codigo == 0 else None


def _t(iso: str) -> float:
    """Marco `AAAA-MM-DDTHH:MM:SSZ` → segundos desde a época, em UTC (o `_t` do
    conferir_ciclo lê como hora local, o que basta para diferenças, não para instantes)."""
    return float(calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ")))


def interrupcoes(texto: str) -> list[tuple[float, float]]:
    """Intervalos (início, fim) sem LLM comandados por este executor, de `tempos_p4.txt`:
    cada `*_parada` até o `*_restaurada` seguinte. Um intervalo aberto não entra."""
    r, inicio = [], None
    for linha in texto.splitlines():
        partes = linha.split()
        if len(partes) != 2:
            continue
        if partes[1].endswith("_parada") and inicio is None:
            inicio = _t(partes[0])
        elif partes[1].endswith("_restaurada") and inicio is not None:
            r.append((inicio, _t(partes[0])))
            inicio = None
    return r


def classificar_api(linhas, invocacao, pid, janelas) -> dict:
    """Item 2: uma linha de erro nova da API só é tolerada se for exatamente o aviso de
    queda do monitor de saúde, da execução e do processo da API registrados no original,
    dentro de uma interrupção do executor (marcos com resolução de 1 s), a primeira
    daquela interrupção, e seguida, na mesma interrupção, da linha de volta. O resto
    reprova. Cada linha tolerada é listada."""
    da_api = [x for x in linhas if x["invocacao"] == invocacao and x["pid"] == str(pid)]
    voltas = [x for x in da_api if _VOLTA.fullmatch(x["mensagem"])]
    tolerados, nao_tolerados, usadas = [], [], set()
    for x in linhas:
        if not _ERRO.search(x["mensagem"]):
            continue  # linhas de volta e outras INFO não são erros
        # A primeira interrupção ainda sem ocorrência que contém o instante (com marcos de
        # 1 s, duas interrupções seguidas podem se tocar). Nunca mais de uma por interrupção.
        contem = [k for k, (a, b) in enumerate(janelas) if a <= x["t"] <= b + 1]
        livres = [k for k in contem if k not in usadas]
        i = livres[0] if livres else (contem[0] if contem else None)
        motivo = None
        if not _QUEDA.fullmatch(x["mensagem"]):
            motivo = "mensagem diferente"
        elif x not in da_api:
            motivo = "outra execução ou outro processo da API"
        elif i is None:
            motivo = "fora de uma interrupção do executor"
        elif i in usadas:
            motivo = "segunda ocorrência na mesma interrupção"
        elif not any(x["t"] < v["t"] <= janelas[i][1] + 1 for v in voltas):
            motivo = "sem a volta do LLM na mesma interrupção"
        if motivo:
            nao_tolerados.append({**x, "motivo": motivo})
        else:
            usadas.add(i)
            tolerados.append({**x, "interrupcao": i})
    return {"tolerados": tolerados, "nao_tolerados": nao_tolerados}


def classificar_encerramento(linhas, invocacao_atual, encerramentos) -> dict:
    """Item 3: erros do vLLM depois do cursor original. Na execução atual, ou fora do
    intervalo de uma parada pedida por este executor (operação normal), reprovam. Dentro
    de uma parada pedida, só o encerramento conhecido é não bloqueante: todas as linhas
    do processo HTTP parado (`(APIServer pid=<MainPID>) ERROR`), com
    `AsyncLLM output_handler failed` e `EngineDeadError`. Não há exceção genérica para
    o EngineDeadError: fora dessas condições, ele reprova como qualquer erro."""
    nao_tolerados, grupos = [], {}
    for x in linhas:
        e = next((e for e in encerramentos if e["invocacao"] == x["invocacao"]), None)
        if x["invocacao"] == invocacao_atual:
            nao_tolerados.append({**x, "motivo": "execução atual do LLM"})
        elif e is None:
            nao_tolerados.append({**x, "motivo": "execução sem parada registrada"})
        elif not e["inicio"] - 1 <= x["t"] <= e["fim"] + 1:
            nao_tolerados.append({**x, "motivo": "fora da parada pedida (operação normal)"})
        else:
            grupos.setdefault(e["invocacao"], (e, []))[1].append(x)
    nao_bloqueantes = []
    for e, grupo in grupos.values():
        mensagens = [x["mensagem"] for x in grupo]
        assinatura = (
            all(m.startswith(f"(APIServer pid={e['pid']}) ERROR") for m in mensagens)
            and any("AsyncLLM output_handler failed" in m for m in mensagens)
            and any("EngineDeadError" in m for m in mensagens)
        )
        alvo = nao_bloqueantes if assinatura else nao_tolerados
        motivo = "encerramento da parada pedida" if assinatura else "fora da assinatura"
        alvo.extend({**x, "motivo": motivo} for x in grupo)
    return {"nao_bloqueantes": nao_bloqueantes, "nao_tolerados": nao_tolerados}


def avaliar_erros(original: dict, atual: dict, esperado: dict) -> tuple[bool, dict]:
    """O critério `sem_erros_novos` corrigido: 0 erros na execução atual do LLM; as
    linhas novas (pelo cursor do original) classificadas; desconhecido reprova."""
    novas = atual.get("linhas_novas") or {}
    api, llm = novas.get("pegasus-api"), novas.get(LLM)
    erros_llm = (atual.get("erros") or {}).get(LLM)
    observado: dict = {"erros_execucao_atual_llm": erros_llm}
    if api is None or llm is None:
        return False, {**observado, "linhas_novas": "ilegíveis ou sem cursor"}
    classe_api = classificar_api(
        api,
        (original.get("invocacao") or {}).get("pegasus-api"),
        ((original.get("unidades") or {}).get("pegasus-api") or {}).get("MainPID"),
        esperado.get("interrupcoes") or [],
    )
    classe_llm = classificar_encerramento(
        llm, (atual.get("invocacao") or {}).get(LLM), esperado.get("encerramentos") or []
    )
    observado.update(api=classe_api, llm=classe_llm)
    ok = erros_llm == 0 and not classe_api["nao_tolerados"] and not classe_llm["nao_tolerados"]
    return ok, observado


def memoria_por_unidade(amb: janela.Ambiente, unidades: list[str]) -> dict[str, int] | None:
    """MiB na 5090 dos processos de cada unidade (pelo cgroup); None se indeterminado."""
    processos = janela._processos(amb)
    if processos is None:
        return None
    memoria = {}
    try:
        for unidade in unidades:
            pids = pids_das_unidades(amb.executor, [unidade], amb.ler_cgroup)
            memoria[unidade] = sum(
                int(str(p["memoria"]).split()[0]) for p in processos if p["pid"] in pids
            )
    except (Indeterminado, ValueError):
        return None
    return memoria


def registrar(amb: janela.Ambiente) -> dict:
    """O estado completo da produção (o original, ou o depois de uma troca)."""
    r = janela._r0_com_revisao(janela.registrar_estado(amb))
    engine = linhas_da_execucao(amb, LLM, "Initializing a V1 LLM engine")
    kv = linhas_da_execucao(amb, LLM, "GPU KV cache size")
    achado = _ENGINE.search(engine[-1]) if engine else None
    tokens = _KV.search(kv[-1]) if kv else None
    todas = (LLM, *PRESERVADAS)
    r.update(
        engine=list(achado.groups()) if achado else None,
        kv_tokens=int(tokens.group(1).replace(",", "")) if tokens else None,
        invocacao={u: propriedade(amb, u, "InvocationID") for u in todas},
        nrestarts={u: propriedade(amb, u, "NRestarts") for u in todas},
        erros={
            u: (None if (e := linhas_da_execucao(amb, u, _ERROS)) is None else len(e))
            for u in (LLM, "pegasus-api")
        },
        memoria=memoria_por_unidade(amb, [LLM, "pegasus-api"]),
        exclusividade=amb.verificar("restauracao").estado.value,
        cursores={u: cursor_do_journal(amb, u) for u in (LLM, "pegasus-api")},
    )
    return r


# --- troca de configuração -------------------------------------------------------------


class Prazo:
    """Prazo de uma fase no relógio monotônico; `limite(x)` é o menor entre x e o resto."""

    def __init__(self, amb: janela.Ambiente, segundos: float):
        self.amb = amb
        self.fim = amb.agora() + segundos

    def resta(self) -> float:
        return self.fim - self.amb.agora()

    def limite(self, passo_s: float, nome: str) -> float:
        resta = self.resta()
        if resta <= 0:
            raise FalhaTroca(f"prazo da fase esgotado antes de: {nome}")
        return min(passo_s, resta)


def exigir_livre(amb: janela.Ambiente, momento: str, saida: Path | None = None) -> None:
    """Exclusividade em modo restauração (na 5090, só pegasus-llm e pegasus-api: o Whisper
    da API continua lá quando só o LLM para). Cada consulta vai ao registro de evidências."""
    resultado = amb.verificar("restauracao")
    amb.evento(f"exclusividade ({momento}): {resultado.estado.value}")
    if saida is not None:
        with (saida / "exclusividade.jsonl").open("a", encoding="utf-8") as f:
            linha = {"t": janela._iso(amb), "momento": momento, "estado": resultado.estado.value}
            f.write(json.dumps({**linha, "motivos": list(resultado.motivos)}) + "\n")
    if resultado.estado != Estado.LIVRE:
        raise Conflito(f"{momento}: {resultado.estado.value} {list(resultado.motivos)}")


def preparar(amb: janela.Ambiente, saida: Path, original: dict) -> str:
    """2.1 e 3.5, antes de qualquer interrupção: busca as duas branches, confere os dois
    commits revisados (presentes localmente, pai, branch, só o perfil) e que a reversão
    devolve exatamente o perfil original. Depois disso nada usa a rede. Devolve o
    sha256 do perfil da P4."""
    git = ["git", "-C", str(amb.producao)]
    head = janela._saida(amb, [*git, "rev-parse", "HEAD"])
    status = janela._saida(amb, [*git, "status", "--porcelain"])
    if head != COMMIT_ORIGINAL or status is None or status.strip():
        raise PreCondicao(f"checkout em {head} (esperado {COMMIT_ORIGINAL[:7]}) ou alterado")
    codigo, _ = amb.rodar([*git, "fetch", "origin", *BRANCHES.values()], 120)
    if codigo != 0:
        raise PreCondicao("git fetch das branches da manutenção falhou")
    for alvo, pai in ((COMMIT_P4, COMMIT_ORIGINAL), (COMMIT_REVERSAO, COMMIT_P4)):
        existe, _ = amb.rodar([*git, "cat-file", "-e", f"{alvo}^{{commit}}"], 15)
        ramo = janela._saida(amb, [*git, "rev-parse", f"origin/{BRANCHES[alvo]}"])
        pai_do_alvo = janela._saida(amb, [*git, "rev-parse", f"{alvo}^"])
        arquivos = janela._saida(amb, [*git, "diff", "--name-only", pai, alvo])
        if existe != 0 or ramo != alvo or pai_do_alvo != pai or arquivos != PERFIL:
            raise PreCondicao(
                f"commit {alvo[:7]} não confere: local {existe == 0}, branch {ramo}, "
                f"pai {pai_do_alvo}, arquivos {arquivos!r}"
            )
    perfil_p4 = sha_do_perfil_no_commit(amb, COMMIT_P4)
    perfil_reversao = sha_do_perfil_no_commit(amb, COMMIT_REVERSAO)
    perfil_original = original["sha256"].get(original["llm_env"])
    if perfil_p4 is None or perfil_reversao is None or perfil_reversao != perfil_original:
        raise PreCondicao("perfil da reversão diferente do original, ou ilegível")
    janela.escrever_atomico(
        saida / "preparacao.json",
        {
            "commits": {"original": COMMIT_ORIGINAL, "p4": COMMIT_P4, "reversao": COMMIT_REVERSAO},
            "perfil_sha256": {"p4": perfil_p4, "reversao": perfil_reversao},
            "t": janela._iso(amb),
        },
    )
    return perfil_p4


def conferir_local(amb: janela.Ambiente, pai: str) -> None:
    """Antes de cada troca: checkout no pai esperado e limpo (sem rede)."""
    git = ["git", "-C", str(amb.producao)]
    head = janela._saida(amb, [*git, "rev-parse", "HEAD"])
    status = janela._saida(amb, [*git, "status", "--porcelain"])
    if head != pai or status is None or status.strip():
        raise FalhaTroca(f"checkout em {head} (esperado {pai[:7]}) ou alterado")


def marca(saida: Path, amb: janela.Ambiente, nome: str) -> None:
    with (saida / "tempos_p4.txt").open("a", encoding="utf-8") as f:
        f.write(f"{janela._iso(amb)} {nome}\n")


def parar_llm(amb: janela.Ambiente, prazo: Prazo, saida: Path | None = None) -> float:
    """Para só o pegasus-llm e confirma (inactive e PIDs fora da 5090) dentro do limite."""
    inicio = amb.agora()
    limite = prazo.limite(LIMITE_PARADA_S, "parada")
    try:
        pids = pids_das_unidades(amb.executor, [LLM], amb.ler_cgroup)
    except Indeterminado as e:
        raise FalhaTroca(f"PIDs do {LLM} indeterminados: {e}") from e
    encerrada = {
        "invocacao": propriedade(amb, LLM, "InvocationID"),
        "pid": propriedade(amb, LLM, "MainPID"),
        "inicio": amb.relogio(),
    }
    codigo, _ = amb.rodar(["systemctl", "--user", "stop", LLM], limite)
    while True:
        estado = janela.estados_individuais(amb, [LLM])
        processos = janela._processos(amb)
        if (
            codigo == 0
            and estado is not None
            and estado[LLM] in janela.PARADAS
            and processos is not None
            and not pids & {p["pid"] for p in processos}
        ):
            if saida is not None:
                with (saida / ENCERRAMENTOS).open("a", encoding="utf-8") as f:
                    f.write(json.dumps({**encerrada, "fim": amb.relogio()}) + "\n")
            return amb.agora() - inicio
        if codigo != 0 or amb.agora() - inicio >= limite:
            raise FalhaTroca(f"parada não confirmada em {limite:.0f} s (código {codigo})")
        amb.dormir(2)


def aguardar_subida(amb: janela.Ambiente, saida: Path, prazo: Prazo) -> float:
    """/health do vLLM com a exclusividade a cada consulta (3.2). Unidade que sai da
    subida ou é reiniciada pelo systemd: falha na hora (3.3). Não começa uma volta que
    possa passar do prazo da fase."""
    inicio = amb.agora()
    limite = prazo.limite(LIMITE_SUBIDA_S, "subida")
    while True:
        exigir_livre(amb, "espera da subida", saida)
        estado = janela.estados_individuais(amb, [LLM])
        if estado is None or estado[LLM] not in ("active", "activating"):
            raise FalhaTroca(f"{LLM} saiu da subida: {estado}")
        if propriedade(amb, LLM, "NRestarts") != "0":
            raise FalhaTroca(f"{LLM} reiniciado pelo systemd (ou NRestarts ilegível)")
        codigo, _ = amb.rodar(["curl", "-sf", "--max-time", "3", URL_SAUDE], 10)
        if codigo == 0:
            return amb.agora() - inicio
        if amb.agora() - inicio + INTERVALO_S > limite:
            raise FalhaTroca(f"{LLM} sem /health em {limite:.0f} s")
        amb.dormir(INTERVALO_S)


def aguardar_api(amb: janela.Ambiente, saida: Path, prazo: Prazo) -> None:
    """A API volta a ver o LLM; exclusividade a cada consulta (2.3)."""
    inicio = amb.agora()
    limite = prazo.limite(LIMITE_API_S, "API")
    while True:
        exigir_livre(amb, "espera da API", saida)
        status = janela.status_da_api(amb)
        if status and status.get("llm", {}).get("disponivel"):
            return
        if amb.agora() - inicio + 2 > limite:
            raise FalhaTroca(f"a API não viu o LLM em {limite:.0f} s")
        amb.dormir(2)


def trocar(
    amb: janela.Ambiente, saida: Path, alvo: str | None, pai: str, prefixo: str, segundos: float
) -> dict:
    """Para o pegasus-llm, leva o checkout ao commit (alvo None: só reinicia o que está no
    disco) e sobe de novo, tudo dentro de `segundos` desde a parada."""
    conferir_local(amb, pai)
    exigir_livre(amb, "antes de parar", saida)
    marca(saida, amb, f"{prefixo}_parada")
    prazo = Prazo(amb, segundos)
    parada_s = None
    if (janela.estados_individuais(amb, [LLM]) or {}).get(LLM) not in janela.PARADAS:
        parada_s = parar_llm(amb, prazo, saida)
    if alvo is not None:
        git = ["git", "-C", str(amb.producao)]
        limite = prazo.limite(LIMITE_GIT_S, "checkout")
        codigo, _ = amb.rodar([*git, "merge", "--ff-only", alvo], limite)
        head = janela._saida(amb, [*git, "rev-parse", "HEAD"])
        if codigo != 0 or head != alvo:
            raise FalhaTroca(f"checkout não foi a {alvo[:7]} (HEAD {head})")
    exigir_livre(amb, "antes de subir", saida)
    amb.rodar(["systemctl", "--user", "reset-failed", LLM], 10)
    codigo, _ = amb.rodar(
        ["systemctl", "--user", "start", LLM], prazo.limite(LIMITE_START_S, "start")
    )
    if codigo != 0:
        raise FalhaTroca(f"systemctl start {LLM} saiu com {codigo}")
    subida_s = aguardar_subida(amb, saida, prazo)
    exigir_livre(amb, "logo depois da subida", saida)
    aguardar_api(amb, saida, prazo)
    marca(saida, amb, f"{prefixo}_restaurada")
    return {
        "parada_s": None if parada_s is None else round(parada_s, 1),
        "subida_s": round(subida_s, 1),
        "prazo_da_fase_s": segundos,
        "folga_s": round(prazo.resta(), 1),
        "pronto": {
            "mainpid": propriedade(amb, LLM, "MainPID"),
            "nrestarts": propriedade(amb, LLM, "NRestarts"),
        },
    }


# --- comparação com o registro original (3.4) ------------------------------------------


def _args(texto: str | None) -> dict | None:
    try:
        valor = ast.literal_eval(texto or "")
    except (ValueError, SyntaxError):
        return None
    return valor if isinstance(valor, dict) else None


def _perto(a, b) -> bool:
    return a is not None and b is not None and b > 0 and abs(a - b) <= TOLERANCIA * b


def comparar(original: dict, atual: dict, esperado: dict, troca: dict) -> dict:
    """Cada verificação: (ok, observado). Sem dado é reprovação (3.4)."""
    c: dict[str, tuple[bool, object]] = {}
    revisao = esperado["revisao"]
    c["checkout"] = (
        atual["git_head"] == esperado["git_head"] and atual["git_status"] == "",
        [atual["git_head"], atual["git_status"]],
    )
    c["llm_env"] = (
        atual["llm_env"] is not None and atual["llm_env"] == original["llm_env"],
        atual["llm_env"],
    )
    perfil = original["llm_env"]
    outros = {a for a in set(original["sha256"]) | set(atual["sha256"]) if a != perfil}
    mudaram = sorted(a for a in outros if atual["sha256"].get(a) != original["sha256"].get(a))
    c["hashes_fora_do_perfil"] = (
        not mudaram and all(atual["sha256"].get(a) for a in outros),
        mudaram,
    )
    c["hash_do_perfil"] = (
        atual["sha256"].get(perfil) == esperado["perfil_sha256"],
        atual["sha256"].get(perfil),
    )
    c["refs_dos_modelos"] = (
        bool(atual["refs_modelos"]) and atual["refs_modelos"] == original["refs_modelos"],
        atual["refs_modelos"],
    )
    id_original = (original.get("modelo") or {}).get("id")
    id_atual = (atual.get("modelo") or {}).get("id")
    c["modelo_servido"] = (id_atual is not None and id_atual == id_original, id_atual)
    a0, a1 = _args(original.get("args_vllm")), _args(atual.get("args_vllm"))
    if a0 is None or a1 is None:
        c["argumentos_do_vllm"] = (False, "sem os argumentos")
    else:
        resto0 = {k: v for k, v in a0.items() if k != "revision"}
        resto1 = {k: v for k, v in a1.items() if k != "revision"}
        c["argumentos_do_vllm"] = (
            resto0 == resto1 and a1.get("revision") == revisao and "revision" not in a0,
            {
                "revision": a1.get("revision"),
                "diferencas": sorted(set(resto0) ^ set(resto1))
                + sorted(k for k in set(resto0) & set(resto1) if resto0[k] != resto1[k]),
            },
        )
    engine = atual.get("engine")
    esperado_engine = [revisao, revisao] if revisao else original.get("engine")
    c["revisao_no_engine"] = (
        engine is not None and esperado_engine is not None and engine == esperado_engine,
        engine,
    )
    prova = atual.get("revisao_modelo") or {}
    c["revisao_comprovada"] = (
        (prova.get("comprovada") is True and prova.get("revisao") == revisao)
        if revisao
        else prova.get("comprovada") is False,
        prova,
    )
    kv = atual.get("kv_tokens")
    c["kv_cache"] = (_perto(kv, original.get("kv_tokens")), kv)
    unidades = atual.get("unidades") or {}
    orig_unidades = original.get("unidades") or {}
    c["unidades_ativas"] = (
        all((unidades.get(u) or {}).get("ActiveState") == "active" for u in (LLM, *PRESERVADAS)),
        {u: (unidades.get(u) or {}).get("ActiveState") for u in (LLM, *PRESERVADAS)},
    )
    c["api_e_busca_preservadas"] = (
        all(
            (unidades.get(u) or {}).get("MainPID") == (orig_unidades.get(u) or {}).get("MainPID")
            and atual["invocacao"].get(u) is not None
            and atual["invocacao"].get(u) == original["invocacao"].get(u)
            for u in PRESERVADAS
        ),
        {u: (unidades.get(u) or {}).get("MainPID") for u in PRESERVADAS},
    )
    pronto = troca.get("pronto") or {}
    c["llm_estavel"] = (
        pronto.get("mainpid") is not None
        and (unidades.get(LLM) or {}).get("MainPID") == pronto.get("mainpid")
        and atual["nrestarts"].get(LLM) == pronto.get("nrestarts") == "0",
        {
            "mainpid": (unidades.get(LLM) or {}).get("MainPID"),
            "nrestarts": atual["nrestarts"].get(LLM),
        },
    )
    processos = atual.get("processos_5090")
    c["processos_na_5090"] = (
        atual.get("exclusividade") == Estado.LIVRE.value
        and processos is not None
        and len(processos) == len(original.get("processos_5090") or []),
        None if processos is None else len(processos),
    )
    mem, mem0 = atual.get("memoria") or {}, original.get("memoria") or {}
    c["vram_por_unidade"] = (
        bool(mem0) and all(_perto(mem.get(u), mem0.get(u)) for u in (LLM, "pegasus-api")),
        {"antes": mem0, "depois": mem},
    )
    api, api0 = atual.get("api") or {}, original.get("api") or {}
    c["api"] = (
        api.get("llm", {}).get("disponivel") is True
        and api.get("versao_protocolo") == api0.get("versao_protocolo") is not None
        and api.get("ativacao") == api0.get("ativacao"),
        {"disponivel": api.get("llm", {}).get("disponivel")},
    )
    c["sem_erros_novos"] = avaliar_erros(original, atual, esperado)
    return {k: {"ok": ok, "observado": v} for k, (ok, v) in c.items()}


# --- testes funcionais e veredito ------------------------------------------------------


def testes_funcionais(amb: janela.Ambiente, turno: list[str], saida: Path) -> dict:
    """Pedidos de texto, ferramenta e imagem sintética direto no vLLM da produção, e o
    turno de teste pela API (registrado como teste); exclusividade antes de cada um e no
    fim (2.3)."""
    r = {}
    for nome, corpo in pedidos_de_validacao().items():
        exigir_livre(amb, f"teste funcional {nome}", saida)
        codigo, texto = amb.rodar([*CURL_JSON, "-d", json.dumps(corpo), URL_LLM], 90)
        try:
            dados = json.loads(texto) if codigo == 0 else None
        except ValueError:
            dados = None
        avaliado = avaliar_resposta(nome, 200 if dados and "choices" in dados else 0, dados)
        r[nome] = {"ok": avaliado["ok"], "observado": avaliado.get("texto")}
    exigir_livre(amb, "teste funcional turno_api", saida)
    codigo, texto = amb.rodar(turno, 180)
    achada = janela._SESSAO.search(texto or "")
    registrado = janela._turno_registrado(amb, achada.group(1)) if achada else False
    r["turno_api"] = {"ok": codigo == 0 and registrado is True, "observado": bool(achada)}
    exigir_livre(amb, "depois dos testes funcionais", saida)
    return r


def veredito(verificacao: dict) -> str:
    itens = [*verificacao["comparacao"].values(), *verificacao["funcionais"].values()]
    if not all(i["ok"] is True for i in itens):
        return "reprovado"
    painel = verificacao.get("painel")
    if painel is None:
        return "aguardando_painel"
    return "aprovado" if painel["ok"] is True else "reprovado"


def _contexto_de_erros(saida: Path) -> dict:
    tempos = saida / "tempos_p4.txt"
    arquivo = saida / ENCERRAMENTOS
    return {
        "interrupcoes": interrupcoes(tempos.read_text(encoding="utf-8")) if tempos.exists() else [],
        "encerramentos": [
            json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()
        ]
        if arquivo.exists()
        else [],
    }


def validar(amb, saida, original, esperado, troca, turno, nome) -> dict:
    atual = registrar(amb)
    cursores = original.get("cursores") or {}
    atual["linhas_novas"] = {
        "pegasus-api": linhas_novas(amb, "pegasus-api", cursores.get("pegasus-api"), _PADRAO_API),
        LLM: linhas_novas(amb, LLM, cursores.get(LLM), _ERROS),
    }
    esperado = {**esperado, **_contexto_de_erros(saida)}
    janela.escrever_atomico(saida / f"registro_{nome}.json", atual)
    v = {
        "nome": nome,
        "troca": troca,
        "comparacao": comparar(original, atual, esperado, troca),
        "funcionais": testes_funcionais(amb, turno, saida),
        "painel": None,
        "revisao_original": {"prova": original.get("revisao_modelo"), "nota": INCERTEZA},
    }
    v["veredito"] = veredito(v)
    janela.escrever_atomico(saida / f"verificacao_{nome}.json", v)
    return v


def _esperado(original: dict, git_head: str, perfil_sha: str | None) -> dict:
    if git_head == COMMIT_P4:
        return {"git_head": COMMIT_P4, "revisao": REVISAO, "perfil_sha256": perfil_sha}
    return {
        "git_head": git_head,
        "revisao": None,
        "perfil_sha256": original["sha256"].get(original["llm_env"]),
    }


def sha_do_perfil_no_commit(amb: janela.Ambiente, commit: str) -> str | None:
    """sha256 do perfil como está no commit (sem tocar o checkout)."""
    codigo, saida = amb.rodar(
        ["bash", "-c", f"git -C {amb.producao} show {commit}:{PERFIL} | sha256sum"], 30
    )
    achado = re.match(r"^([0-9a-f]{64})\b", saida or "")
    return achado.group(1) if codigo == 0 and achado else None


# --- estado final (2.2) ----------------------------------------------------------------


def servicos(amb: janela.Ambiente) -> dict:
    """O estado real das unidades e dos processos na 5090, lido no fim."""
    estados = janela.estados_individuais(amb, [LLM, *PRESERVADAS])
    return {
        "estados": estados,
        "mainpid": {u: propriedade(amb, u, "MainPID") for u in (LLM, *PRESERVADAS)},
        "processos_5090": janela._processos(amb),
    }


def coerente(estado: str, real: dict) -> bool:
    """O estado registrado bate com os serviços: LLM no ar nos estados aprovado,
    aguardando e rollback reprovado depois de subir; parado na contenção."""
    estados = real.get("estados")
    if estados is None:
        return False
    if estado in ("contencao_por_conflito", "rollback_reprovado_parado"):
        return estados.get(LLM) in janela.PARADAS
    if estado == "contencao_sem_confirmacao":
        return True  # registra justamente que não se confirmou
    return estados.get(LLM) == "active"


def encerrar(amb: janela.Ambiente, saida: Path, estado: str, detalhe: str = "", **extra) -> int:
    """Grava `estado.json` com o estado, o código de saída e o estado real dos serviços.
    `rollback_reprovado` vale para o LLM no ar (o original subiu, mas a validação ou o
    painel falhou) e para o LLM parado com confirmação (o original não subiu)."""
    real = servicos(amb)
    chave = estado
    if estado == "rollback_reprovado" and (real.get("estados") or {}).get(LLM) != "active":
        chave = "rollback_reprovado_parado"
    registro = {
        "estado": estado,
        "codigo": ESTADOS[estado],
        "detalhe": detalhe,
        "servicos": real,
        "coerente": coerente(chave, real),
        "indisponibilidade_min": _indisponibilidade(saida),
        "t": janela._iso(amb),
        **extra,
    }
    janela.escrever_atomico(saida / "estado.json", registro)
    return ESTADOS[estado]


def _indisponibilidade(saida: Path) -> float | None:
    from scripts.conferir_ciclo import indisponibilidade_manutencao

    try:
        texto = (saida / "tempos_p4.txt").read_text(encoding="utf-8")
        return round(indisponibilidade_manutencao(texto), 2)
    except (OSError, ValueError):
        return None


def conter(amb: janela.Ambiente, saida: Path, motivo: str) -> int:
    """Conflito (ou exclusividade inconclusiva): medida de contenção autorizada, só sobre
    o Pegasus. Para o pegasus-llm e a pegasus-api (o Whisper também está na 5090) e
    confirma que nenhum PID deles ficou na GPU. A busca não usa GPU e fica. Nada é
    feito sobre outros processos; o coordenador é avisado."""
    ok, por_que = janela.parar_confirmado(amb, [LLM, "pegasus-api"])
    marca(saida, amb, "contencao")
    estado = "contencao_por_conflito" if ok else "contencao_sem_confirmacao"
    return encerrar(amb, saida, estado, motivo, parada_confirmada=ok, parada=por_que)


def aguardar_painel(amb: janela.Ambiente, saida: Path, nome: str) -> bool | None:
    """Espera a confirmação do painel (`painel_<nome>.json`, gravado pelo subcomando
    `painel` em outro terminal) com a exclusividade a cada 5 s (2.3). None: sem resposta
    no limite (o LLM continua no ar, aguardando)."""
    arquivo = saida / f"painel_{nome}.json"
    inicio = amb.agora()
    while True:
        exigir_livre(amb, f"espera do painel ({nome})", saida)
        if arquivo.exists():
            resposta = json.loads(arquivo.read_text(encoding="utf-8"))
            caminho = saida / f"verificacao_{nome}.json"
            v = json.loads(caminho.read_text(encoding="utf-8"))
            v["painel"] = resposta
            v["veredito"] = veredito(v)
            janela.escrever_atomico(caminho, v)
            return resposta["ok"] is True
        if amb.agora() - inicio >= LIMITE_PAINEL_S:
            return None
        amb.dormir(INTERVALO_S)


def reverter(amb, saida, original, turno, motivo) -> int:
    """Rollback imediato para o commit de reversão (ou, se o checkout ainda é o original,
    só a nova subida dele), validado contra o registro original e confirmado no painel."""
    janela.escrever_atomico(saida / "rollback_motivo.json", {"motivo": motivo})
    head = janela._saida(amb, ["git", "-C", str(amb.producao), "rev-parse", "HEAD"])
    alvo, pai = (None, COMMIT_ORIGINAL) if head == COMMIT_ORIGINAL else (COMMIT_REVERSAO, COMMIT_P4)
    try:
        troca = trocar(amb, saida, alvo, pai, "rollback", RESERVA_ROLLBACK_S)
    except Conflito as e:
        return conter(amb, saida, f"conflito no rollback: {e}")
    except FalhaTroca as e:
        ok, por_que = janela.parar_confirmado(amb, [LLM])
        marca(saida, amb, "rollback_sem_restauracao")
        if not ok:
            return encerrar(amb, saida, "contencao_sem_confirmacao", f"{e}; parada: {por_que}")
        return encerrar(amb, saida, "rollback_reprovado", f"o original não subiu: {e}")
    esperado = _esperado(original, alvo or COMMIT_ORIGINAL, None)
    try:
        v = validar(amb, saida, original, esperado, troca, turno, "rollback")
        if v["veredito"] == "reprovado":
            return encerrar(amb, saida, "rollback_reprovado", "validação do rollback reprovada")
        painel = aguardar_painel(amb, saida, "rollback")
    except Conflito as e:
        return conter(amb, saida, f"conflito na validação do rollback: {e}")
    if painel is None:
        return encerrar(amb, saida, "rollback_aguardando_painel", "sem resposta do painel")
    if not painel:
        return encerrar(amb, saida, "rollback_reprovado", "painel falhou no rollback")
    return encerrar(amb, saida, "rollback_aprovado", motivo)


def aplicar(amb: janela.Ambiente, saida: Path, turno: list[str]) -> int:
    original = json.loads((saida / REGISTRO).read_text(encoding="utf-8"))
    for velho in ("estado.json", "painel_p4.json", "painel_rollback.json", "tempos_p4.txt"):
        if (saida / velho).exists():
            raise SystemExit(f"{velho} já existe: use uma pasta nova")
    if original.get("git_head") != COMMIT_ORIGINAL or original.get("exclusividade") != "LIVRE":
        return encerrar(amb, saida, "nao_iniciada", "registro original fora do esperado")
    try:
        perfil_sha = preparar(amb, saida, original)
        exigir_livre(amb, "antes da manutenção", saida)
    except (PreCondicao, Conflito) as e:
        return encerrar(amb, saida, "nao_iniciada", str(e))
    try:
        troca = trocar(
            amb, saida, COMMIT_P4, COMMIT_ORIGINAL, "producao", PRAZO_TOTAL_S - RESERVA_ROLLBACK_S
        )
    except Conflito as e:
        return conter(amb, saida, f"conflito na troca: {e}")
    except FalhaTroca as e:
        return reverter(amb, saida, original, turno, f"falha na troca: {e}")
    esperado = _esperado(original, COMMIT_P4, perfil_sha)
    try:
        v = validar(amb, saida, original, esperado, troca, turno, "p4")
        if v["veredito"] == "reprovado":
            return reverter(amb, saida, original, turno, "validação da P4 reprovada")
        painel = aguardar_painel(amb, saida, "p4")
    except Conflito as e:
        return conter(amb, saida, f"conflito na validação da P4: {e}")
    if painel is None:
        return encerrar(amb, saida, "p4_aguardando_painel", "sem resposta do painel")
    if not painel:
        return reverter(amb, saida, original, turno, "painel falhou com a P4")
    return encerrar(amb, saida, "p4_aprovada")


def registrar_painel(saida: Path, ok: bool, observacao: str, relogio: str) -> Path:
    """Grava a resposta do responsável pelo painel para a etapa em curso (rollback, se
    ele já começou, senão P4). O `aplicar` a lê na espera supervisionada."""
    nome = "rollback" if (saida / "rollback_motivo.json").exists() else "p4"
    destino = saida / f"painel_{nome}.json"
    if destino.exists():
        raise SystemExit(f"{destino} já existe")
    janela.escrever_atomico(destino, {"ok": ok, "observacao": observacao, "t": relogio})
    return destino


def reanalisar(saida: Path, api_jsonl: str, llm_jsonl: str) -> dict:
    """Reanálise da 1ª execução (05b49de) com o critério corrigido, só sobre arquivos; o
    veredito histórico não muda. A 1ª execução não gravou cursores: as linhas novas são
    as do journal (`-o json`) a partir do instante do registro original, e as paradas
    pedidas são reconstruídas dos registros (InvocationID e MainPID antes de cada parada)
    e dos marcos de tempo com a duração medida de cada parada."""

    def ler(nome):
        return json.loads((saida / nome).read_text(encoding="utf-8"))

    original, p4, rollback = ler(REGISTRO), ler("registro_p4.json"), ler("registro_rollback.json")
    troca_p4, troca_rb = (
        ler("verificacao_p4.json")["troca"],
        ler("verificacao_rollback.json")["troca"],
    )
    tempos = (saida / "tempos_p4.txt").read_text(encoding="utf-8")
    marcos = {linha.split()[1]: _t(linha.split()[0]) for linha in tempos.splitlines()}
    janelas = interrupcoes(tempos)
    encerramentos = [
        {
            "invocacao": original["invocacao"][LLM],
            "pid": original["unidades"][LLM]["MainPID"],
            "inicio": marcos["producao_parada"],
            "fim": marcos["producao_parada"] + troca_p4["parada_s"],
        },
        {
            "invocacao": p4["invocacao"][LLM],
            "pid": p4["unidades"][LLM]["MainPID"],
            "inicio": marcos["rollback_parada"],
            "fim": marcos["rollback_parada"] + troca_rb["parada_s"],
        },
    ]
    inicio = _t(original["t"])
    api, llm = ler_entradas(api_jsonl), ler_entradas(llm_jsonl)
    if api is None or llm is None:
        raise SystemExit("journal ilegível")
    r = {
        "nota": "Reanálise com o critério corrigido; não altera o veredito histórico "
        "(rollback_reprovado, código 2).",
        "base": "linhas a partir do registro original (sem cursor na 1ª execução)",
        "interrupcoes": janelas,
        "encerramentos": encerramentos,
    }
    for nome, registro, n in (("p4", p4, 1), ("rollback", rollback, 2)):
        ate = _t(registro["t"]) + 5
        novas = {
            "pegasus-api": [x for x in api if inicio <= x["t"] <= ate],
            LLM: [x for x in llm if inicio <= x["t"] <= ate],
        }
        ok, observado = avaliar_erros(
            original,
            {**registro, "linhas_novas": novas},
            {"interrupcoes": janelas[:n], "encerramentos": encerramentos[:n]},
        )
        r[nome] = {"sem_erros_novos": ok, "observado": observado}
    return r


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="acao", required=True)
    for nome in ("registrar", "aplicar", "reverter", "painel", "reanalisar"):
        p = sub.add_parser(nome)
        p.add_argument("--saida", type=Path, required=True)
        if nome == "reanalisar":
            p.add_argument("--journal-api", type=Path, required=True)
            p.add_argument("--journal-llm", type=Path, required=True)
            p.add_argument("--destino", type=Path, required=True)
        if nome == "painel":
            p.add_argument("--resultado", choices=("ok", "falha"), required=True)
            p.add_argument("--observacao", default="")
    args = parser.parse_args()
    if args.acao == "reanalisar":
        r = reanalisar(
            args.saida,
            args.journal_api.read_text(encoding="utf-8"),
            args.journal_llm.read_text(encoding="utf-8"),
        )
        janela.escrever_atomico(args.destino, r)
        print(json.dumps({k: r[k]["sem_erros_novos"] for k in ("p4", "rollback")}))
        sys.exit(0)
    amb = janela.Ambiente()
    turno = [str(Path(__file__).resolve().parent / "turno_r7.sh")]
    args.saida.mkdir(parents=True, exist_ok=True)
    if args.acao == "registrar":
        destino = args.saida / REGISTRO
        if destino.exists():
            raise SystemExit(f"{destino} já existe")
        r = registrar(amb)
        janela.escrever_atomico(destino, r)
        faltam = [k for k, v in r.items() if v is None and k not in ("api",)]
        faltam += [f"cursor {u}" for u, c in r["cursores"].items() if not c]
        resumo = {"git_head": r["git_head"], "exclusividade": r["exclusividade"], "faltam": faltam}
        print(json.dumps(resumo))
        sys.exit(0 if not faltam and r["exclusividade"] == "LIVRE" else 3)
    if args.acao == "aplicar":
        codigo = aplicar(amb, args.saida, turno)
    elif args.acao == "reverter":
        original = json.loads((args.saida / REGISTRO).read_text(encoding="utf-8"))
        codigo = reverter(amb, args.saida, original, turno, "decisão do operador")
    else:
        destino = registrar_painel(
            args.saida, args.resultado == "ok", args.observacao, janela._iso(amb)
        )
        print(json.dumps({"painel": str(destino)}))
        sys.exit(0)
    print(json.dumps({"codigo": codigo}))
    sys.exit(codigo)


if __name__ == "__main__":
    main()
