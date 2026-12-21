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

Uso (no servidor; `$M` = pasta da manutenção):
    python -m scripts.manutencao_p4 registrar --saida $M
    python -m scripts.manutencao_p4 aplicar --saida $M
    python -m scripts.manutencao_p4 painel --saida $M --resultado ok|falha
    python -m scripts.manutencao_p4 reverter --saida $M     (manual, se o painel falhar)

Códigos de saída: 0 aprovado; 1 reprovado com rollback feito e validado;
2 conflito ou falha sem restauração (produção sem LLM, coordenador); 10 aguardando o
painel; 3 pré-condição não atendida (nada foi tocado).
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path

from scripts import janela
from scripts.exclusividade import Estado, Indeterminado, pids_das_unidades
from scripts.validar_p4 import avaliar_resposta, pedidos_de_validacao

COMMIT_ORIGINAL = "05558ce2d4eb883974521f5fb68479bf439a87c7"
COMMIT_P4 = "23feeb43c8682b140b7c74b3203ec0f05eba0021"
COMMIT_REVERSAO = "5b190bce3d092c01caa9b3e1c4a25cb573723bca"
BRANCHES = {COMMIT_P4: "manutencao/p4-revisao-9b", COMMIT_REVERSAO: "manutencao/p4-reversao"}
REVISAO = "b7b02b9b0e128b5961be3226ce85d71cd52a94a7"
PERFIL = "servidor/llm/qwen3.5-9b.env"
LLM = "pegasus-llm"
PRESERVADAS = ("pegasus-api", "pegasus-busca")
URL_SAUDE = "http://127.0.0.1:8101/health"
URL_LLM = "http://127.0.0.1:8101/v1/chat/completions"
LIMITE_PARADA_S = 120
LIMITE_SUBIDA_S = 120
LIMITE_API_S = 30
INTERVALO_S = 5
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
    )
    return r


# --- troca de configuração -------------------------------------------------------------


def exigir_livre(amb: janela.Ambiente, momento: str) -> None:
    resultado = amb.verificar("restauracao")
    amb.evento(f"exclusividade ({momento}): {resultado.estado.value}")
    if resultado.estado != Estado.LIVRE:
        raise Conflito(f"{momento}: {resultado.estado.value} {resultado.motivos}")


def conferir_commit(amb: janela.Ambiente, alvo: str, pai: str) -> None:
    """3.5: o checkout está no pai, limpo; o commit revisado é o da branch, filho direto
    do pai, e só altera o perfil."""
    git = ["git", "-C", str(amb.producao)]
    head = janela._saida(amb, [*git, "rev-parse", "HEAD"])
    status = janela._saida(amb, [*git, "status", "--porcelain"])
    if head != pai or status is None or status.strip():
        raise PreCondicao(f"checkout em {head} (esperado {pai[:7]}) ou com alterações")
    codigo, _ = amb.rodar([*git, "fetch", "origin", BRANCHES[alvo]], 120)
    ramo = janela._saida(amb, [*git, "rev-parse", f"origin/{BRANCHES[alvo]}"])
    pai_do_alvo = janela._saida(amb, [*git, "rev-parse", f"{alvo}^"])
    arquivos = janela._saida(amb, [*git, "diff", "--name-only", pai, alvo])
    if codigo != 0 or ramo != alvo or pai_do_alvo != pai or arquivos != PERFIL:
        raise PreCondicao(
            f"commit {alvo[:7]} não confere: branch {ramo}, pai {pai_do_alvo}, "
            f"arquivos {arquivos!r}"
        )


def marca(saida: Path, amb: janela.Ambiente, nome: str) -> None:
    with (saida / "tempos_p4.txt").open("a", encoding="utf-8") as f:
        f.write(f"{janela._iso(amb)} {nome}\n")


def aguardar_subida(amb: janela.Ambiente, limite_s: float = LIMITE_SUBIDA_S) -> float:
    """/health do vLLM com a exclusividade conferida a cada consulta (3.2). Unidade que
    falha ou é reiniciada pelo systemd: falha na hora, sem esperar o prazo (3.3)."""
    inicio = amb.agora()
    while True:
        exigir_livre(amb, "espera da subida")
        estado = janela.estados_individuais(amb, [LLM])
        if estado is None or estado[LLM] not in ("active", "activating"):
            raise FalhaTroca(f"{LLM} saiu da subida: {estado}")
        if propriedade(amb, LLM, "NRestarts") not in ("0", None):
            raise FalhaTroca(f"{LLM} reiniciado pelo systemd durante a subida")
        codigo, _ = amb.rodar(["curl", "-sf", "--max-time", "3", URL_SAUDE], 10)
        if codigo == 0:
            return amb.agora() - inicio
        if amb.agora() - inicio >= limite_s:
            raise FalhaTroca(f"{LLM} sem /health em {limite_s:.0f} s")
        amb.dormir(INTERVALO_S)


def aguardar_api(amb: janela.Ambiente, limite_s: float = LIMITE_API_S) -> None:
    inicio = amb.agora()
    while True:
        status = janela.status_da_api(amb)
        if status and status.get("llm", {}).get("disponivel"):
            return
        if amb.agora() - inicio >= limite_s:
            raise FalhaTroca(f"a API não viu o LLM em {limite_s:.0f} s")
        amb.dormir(2)


def trocar(amb: janela.Ambiente, saida: Path, alvo: str, pai: str, prefixo: str) -> dict:
    """Para o pegasus-llm, leva o checkout ao commit revisado e sobe de novo. Devolve os
    tempos e o estado no instante em que ficou pronto."""
    conferir_commit(amb, alvo, pai)
    try:
        exigir_livre(amb, "antes de parar")
    except Conflito as e:
        raise PreCondicao(str(e)) from e
    marca(saida, amb, f"{prefixo}_parada")
    inicio = amb.agora()
    ok, por_que = janela.parar_confirmado(amb, [LLM])
    parada_s = amb.agora() - inicio
    if not ok or parada_s > LIMITE_PARADA_S:
        raise FalhaTroca(f"parada: {por_que} ({parada_s:.0f} s)")
    codigo, _ = amb.rodar(["git", "-C", str(amb.producao), "merge", "--ff-only", alvo], 60)
    head = janela._saida(amb, ["git", "-C", str(amb.producao), "rev-parse", "HEAD"])
    if codigo != 0 or head != alvo:
        raise FalhaTroca(f"checkout não foi a {alvo[:7]} (HEAD {head})")
    exigir_livre(amb, "antes de subir")
    amb.rodar(["systemctl", "--user", "reset-failed", LLM])
    codigo, _ = amb.rodar(["systemctl", "--user", "start", LLM], 60)
    if codigo != 0:
        raise FalhaTroca(f"systemctl start {LLM} saiu com {codigo}")
    subida_s = aguardar_subida(amb)
    exigir_livre(amb, "logo depois da subida")
    aguardar_api(amb)
    marca(saida, amb, f"{prefixo}_restaurada")
    return {
        "parada_s": round(parada_s, 1),
        "subida_s": round(subida_s, 1),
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
    erros, erros0 = atual.get("erros") or {}, original.get("erros") or {}
    c["sem_erros_novos"] = (
        erros.get(LLM) == 0
        and erros.get("pegasus-api") is not None
        and erros.get("pegasus-api") == erros0.get("pegasus-api"),
        erros,
    )
    return {k: {"ok": ok, "observado": v} for k, (ok, v) in c.items()}


# --- testes funcionais e veredito ------------------------------------------------------


def testes_funcionais(amb: janela.Ambiente, turno: list[str]) -> dict:
    """Pedidos de texto, ferramenta e imagem sintética direto no vLLM da produção, e o
    turno de teste pela API (registrado como teste)."""
    r = {}
    for nome, corpo in pedidos_de_validacao().items():
        codigo, saida = amb.rodar(
            [*CURL_JSON, "-d", json.dumps(corpo), URL_LLM],
            90,
        )
        try:
            dados = json.loads(saida) if codigo == 0 else None
        except ValueError:
            dados = None
        avaliado = avaliar_resposta(nome, 200 if dados and "choices" in dados else 0, dados)
        r[nome] = {"ok": avaliado["ok"], "observado": avaliado.get("texto")}
    codigo, saida = amb.rodar(turno, 180)
    achada = janela._SESSAO.search(saida or "")
    registrado = janela._turno_registrado(amb, achada.group(1)) if achada else False
    r["turno_api"] = {"ok": codigo == 0 and registrado is True, "observado": bool(achada)}
    return r


def veredito(verificacao: dict) -> str:
    itens = [*verificacao["comparacao"].values(), *verificacao["funcionais"].values()]
    if not all(i["ok"] is True for i in itens):
        return "reprovado"
    painel = verificacao.get("painel")
    if painel is None:
        return "aguardando_painel"
    return "aprovado" if painel["ok"] is True else "reprovado"


def validar(amb, saida, original, esperado, troca, turno, nome) -> dict:
    atual = registrar(amb)
    janela.escrever_atomico(saida / f"registro_{nome}.json", atual)
    v = {
        "nome": nome,
        "troca": troca,
        "comparacao": comparar(original, atual, esperado, troca),
        "funcionais": testes_funcionais(amb, turno),
        "painel": None,
        "revisao_original": {"prova": original.get("revisao_modelo"), "nota": INCERTEZA},
    }
    v["veredito"] = veredito(v)
    janela.escrever_atomico(saida / f"verificacao_{nome}.json", v)
    return v


def _esperado(original: dict, alvo: str, perfil_sha: str | None) -> dict:
    if alvo == COMMIT_P4:
        return {"git_head": COMMIT_P4, "revisao": REVISAO, "perfil_sha256": perfil_sha}
    return {
        "git_head": COMMIT_REVERSAO,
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


def parar_com_seguranca(amb: janela.Ambiente, saida: Path, motivo: str) -> None:
    """Conflito ou falha sem saída segura: o pegasus-llm fica parado (3.2, §4)."""
    ok, por_que = janela.parar_confirmado(amb, [LLM])
    marca(saida, amb, "llm_parado_por_seguranca")
    janela.escrever_atomico(
        saida / "interrompida.json",
        {"motivo": motivo, "llm_parado": ok, "detalhe": por_que, "t": janela._iso(amb)},
    )


def reverter(amb, saida, original, turno, motivo) -> int:
    """Rollback imediato para o commit de reversão, validado contra o original."""
    janela.escrever_atomico(saida / "rollback_motivo.json", {"motivo": motivo})
    try:
        troca = trocar(amb, saida, COMMIT_REVERSAO, COMMIT_P4, "rollback")
    except PreCondicao as e:  # no rollback, mesmo conflito antes de parar é parada segura
        parar_com_seguranca(amb, saida, f"rollback impedido: {e}")
        return 2
    except Conflito as e:
        parar_com_seguranca(amb, saida, f"conflito no rollback: {e}")
        return 2
    except FalhaTroca as e:
        parar_com_seguranca(amb, saida, f"rollback sem restauração: {e}")
        return 2
    esperado = _esperado(original, COMMIT_REVERSAO, None)
    v = validar(amb, saida, original, esperado, troca, turno, "rollback")
    return 1 if v["veredito"] in ("aguardando_painel", "aprovado") else 2


def aplicar(amb: janela.Ambiente, saida: Path, turno: list[str]) -> int:
    original = json.loads((saida / REGISTRO).read_text(encoding="utf-8"))
    if original.get("git_head") != COMMIT_ORIGINAL or original.get("exclusividade") != "LIVRE":
        return 3
    perfil_sha = sha_do_perfil_no_commit(amb, COMMIT_P4)
    if perfil_sha is None:
        return 3
    try:
        troca = trocar(amb, saida, COMMIT_P4, COMMIT_ORIGINAL, "producao")
    except PreCondicao as e:
        janela.escrever_atomico(saida / "nao_iniciada.json", {"motivo": str(e)})
        return 3
    except Conflito as e:
        parar_com_seguranca(amb, saida, f"conflito: {e}")
        return 2
    except FalhaTroca as e:
        head = janela._saida(amb, ["git", "-C", str(amb.producao), "rev-parse", "HEAD"])
        if head == COMMIT_ORIGINAL:  # falhou antes do checkout: volta a subir o original
            return _resubir_original(amb, saida, original, turno, str(e))
        return reverter(amb, saida, original, turno, f"falha na troca: {e}")
    esperado = _esperado(original, COMMIT_P4, perfil_sha)
    v = validar(amb, saida, original, esperado, troca, turno, "p4")
    if v["veredito"] == "reprovado":
        return reverter(amb, saida, original, turno, "validação da P4 reprovada")
    return 10


def _resubir_original(amb, saida, original, turno, motivo) -> int:
    """Falha antes de o checkout mudar (na parada): o original continua no disco; se o
    LLM parou, sobe de novo com as mesmas verificações."""
    janela.escrever_atomico(saida / "rollback_motivo.json", {"motivo": motivo})
    try:
        marca(saida, amb, "rollback_parada")
        exigir_livre(amb, "antes de subir o original")
        amb.rodar(["systemctl", "--user", "reset-failed", LLM])
        amb.rodar(["systemctl", "--user", "start", LLM], 60)
        aguardar_subida(amb)
        exigir_livre(amb, "logo depois da subida")
        aguardar_api(amb)
        marca(saida, amb, "rollback_restaurada")
    except (Conflito, FalhaTroca) as e:
        parar_com_seguranca(amb, saida, f"original sem restauração: {e}")
        return 2
    pronto = {
        "mainpid": propriedade(amb, LLM, "MainPID"),
        "nrestarts": propriedade(amb, LLM, "NRestarts"),
    }
    troca = {"pronto": pronto}
    esperado = {
        "git_head": COMMIT_ORIGINAL,
        "revisao": None,
        "perfil_sha256": original["sha256"].get(original["llm_env"]),
    }
    v = validar(amb, saida, original, esperado, troca, turno, "rollback")
    return 1 if v["veredito"] in ("aguardando_painel", "aprovado") else 2


def registrar_painel(saida: Path, ok: bool, observacao: str, relogio: str) -> dict:
    """Confirmação do responsável pelo painel, na verificação mais recente (P4 ou
    rollback)."""
    nome = "rollback" if (saida / "verificacao_rollback.json").exists() else "p4"
    caminho = saida / f"verificacao_{nome}.json"
    v = json.loads(caminho.read_text(encoding="utf-8"))
    v["painel"] = {"ok": ok, "observacao": observacao, "t": relogio}
    v["veredito"] = veredito(v)
    janela.escrever_atomico(caminho, v)
    return v


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="acao", required=True)
    for nome in ("registrar", "aplicar", "reverter", "painel"):
        p = sub.add_parser(nome)
        p.add_argument("--saida", type=Path, required=True)
        if nome == "painel":
            p.add_argument("--resultado", choices=("ok", "falha"), required=True)
            p.add_argument("--observacao", default="")
    args = parser.parse_args()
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
        resumo = {"git_head": r["git_head"], "exclusividade": r["exclusividade"], "faltam": faltam}
        print(json.dumps(resumo))
        sys.exit(0 if not faltam and r["exclusividade"] == "LIVRE" else 3)
    if args.acao == "aplicar":
        codigo = aplicar(amb, args.saida, turno)
    elif args.acao == "reverter":
        original = json.loads((args.saida / REGISTRO).read_text(encoding="utf-8"))
        codigo = reverter(amb, args.saida, original, turno, "decisão do operador (painel)")
    else:
        v = registrar_painel(args.saida, args.resultado == "ok", args.observacao, janela._iso(amb))
        codigo = {"aprovado": 0, "reprovado": 1}.get(v["veredito"], 10)
    print(json.dumps({"codigo": codigo}))
    sys.exit(codigo)


if __name__ == "__main__":
    main()
