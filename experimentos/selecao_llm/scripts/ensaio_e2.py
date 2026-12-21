"""E2: comportamento real do `systemd-run --user` com unidades de teste inofensivas.

Autorizada pelo coordenador e pelo auditor com condicionantes (2026-12-21). Não roda a
máquina de estados da janela nem nenhuma rotina real de restauração, recuperação ou
vigilância. Só cria unidades `pegasus-sup-teste-<id>-*`, montadas pelo mesmo
`_transitoria` da janela, com comandos que gravam um marcador no diretório do ensaio
(e dormem, no caso da vigia de teste). O R8 é a função real `encerrar_supervisao`,
com os nomes de teste. A limpeza usa só os nomes exatos criados aqui.

Cenários:
1. guarda de 60 s (timer) que dispara naturalmente, com uma vigia de teste ao lado;
   depois, o R8 como a guarda o chamaria (`guarda_servico=False`);
2. guarda de 60 s cancelada antes do disparo pelo R8 do fluxo principal
   (`guarda_servico=True`); o marcador dela não pode aparecer.

Uso (no servidor):
    python -m scripts.ensaio_e2 executar --saida $EXP/ensaios/E2/execucao
O subcomando `marcador` é o que as unidades de teste executam.
"""

import argparse
import json
import os
import secrets
import sys
import time
from pathlib import Path

PREFIXO_TESTE = "pegasus-sup-teste-"
VARIAVEIS = ("PEGASUS_EXP", "PEGASUS_PRODUCAO", "CUDA_VISIBLE_DEVICES")
GUARDA_S = 60
ESPERA_DISPARO_S = 90  # prazo para o marcador da guarda natural
ESPERA_CANCELADA_S = GUARDA_S + 20  # depois do cancelamento, o marcador não pode vir
PROPRIEDADES = (
    "Id",
    "LoadState",
    "ActiveState",
    "SubState",
    "Restart",
    "CollectMode",
    "WorkingDirectory",
    "Environment",
    "ExecStart",
    "ControlGroup",
    "MainPID",
)
PROPRIEDADES_TIMER = (
    "Id",
    "LoadState",
    "ActiveState",
    "SubState",
    "TimersMonotonic",
    "AccuracyUSec",
    "Unit",
)
# Revisão final (P1): tolerância experimental do disparo, não garantia de tempo real.
TOLERANCIA_DISPARO_S = 2.0


class Interrompido(Exception):
    """Critério de interrupção da E2 (condicionante 4)."""


# --- comando das unidades de teste -------------------------------------------------------


def marcador(arquivo: Path, dormir_s: float) -> None:
    """Grava quem executou (interpretador, diretório, módulo importado e as três
    variáveis definidas pela unidade) e, se pedido, dorme. Escrita exclusiva."""
    import scripts.janela as janela  # o mesmo import do `-m scripts.janela` real

    dados = {
        "t": time.time(),
        "pid": os.getpid(),
        "interpretador": sys.executable,
        "diretorio": os.getcwd(),
        "modulo_janela": janela.__file__,
        "variaveis": {v: os.environ.get(v) for v in VARIAVEIS},
    }
    with arquivo.open("x", encoding="utf-8") as f:
        json.dump(dados, f, indent=1)
    if dormir_s:
        time.sleep(dormir_s)


# --- ensaio ------------------------------------------------------------------------------


class Ensaio:
    def __init__(self, saida: Path) -> None:
        from scripts.comum import EXP, PRODUCAO, executar
        from scripts.janela import Ambiente

        saida.mkdir(parents=True)  # pasta nova: falha se já existe
        self.saida = saida
        self.id = secrets.token_hex(3)
        self.amb = Ambiente(
            executor=executar,
            exp=saida / "exp",  # ALERTA do R8 de teste fica aqui, longe de uma janela real
            producao=PRODUCAO,
            diretorio=EXP / "repo" / "experimentos" / "selecao_llm",
            python=sys.executable,
        )
        self.criadas: list[str] = []  # nomes exatos (com o sufixo .service/.timer)
        self.resultado: dict = {"id": self.id, "passos": []}

    def nome(self, papel: str) -> str:
        return f"{PREFIXO_TESTE}{self.id}-{papel}"

    def passo(self, texto: str, **dados) -> None:
        registro = {"t": time.time(), "passo": texto, **dados}
        self.resultado["passos"].append(registro)
        print(json.dumps(registro, ensure_ascii=False), flush=True)

    def rodar(self, comando: list[str], limite_s: float = 30) -> tuple[int, str]:
        return self.amb.rodar(comando, limite_s)

    def show(self, unidade: str, props: tuple[str, ...]) -> dict[str, str]:
        codigo, saida = self.rodar(
            ["systemctl", "--user", "show", unidade, *(f"--property={p}" for p in props)]
        )
        if codigo != 0:
            raise Interrompido(f"systemctl show {unidade} saiu com {codigo}")
        return dict(linha.split("=", 1) for linha in saida.splitlines() if "=" in linha)

    # --- pré-verificações (condicionante 4) ---

    def pre_verificacoes(self) -> None:
        from scripts.comum import EXP
        from scripts.exclusividade import Estado, verificar_exclusividade

        codigo, saida = self.rodar(
            ["systemctl", "--user", "list-units", "--all", "--plain", "--no-legend"]
            + ["pegasus-sup-*", "pegasus-exp-*"]
        )
        if codigo != 0:
            raise Interrompido(f"list-units saiu com {codigo}")
        if saida.strip():
            raise Interrompido(f"supervisão ou experimento anterior carregado: {saida.strip()}")
        estado_real = EXP / "janela_estado.json"  # só a existência; não é aberto
        if estado_real.exists():
            raise Interrompido(f"existe estado de janela real: {estado_real}")
        r = verificar_exclusividade(modo="inicio")
        self.passo("exclusividade", estado=r.estado.value, motivos=r.motivos, unidades=r.unidades)
        if r.estado != Estado.LIVRE:
            raise Interrompido(f"exclusividade {r.estado.value}: {r.motivos}")

    # --- criação ---

    def criar(self, papel: str, timer_s: int | None, dormir_s: float) -> str:
        from scripts.janela import _transitoria, opcoes_timer

        nome = self.nome(papel)
        marcador_arq = self.saida / f"marcador_{papel}.json"
        comando = [
            *_transitoria(self.amb, nome),
            "--setenv=CUDA_VISIBLE_DEVICES=",
            *(opcoes_timer(timer_s) if timer_s else []),  # as mesmas opções da guarda
            "--",
            self.amb.python,
            "-m",
            "scripts.ensaio_e2",
            "marcador",
            "--arquivo",
            str(marcador_arq),
            "--dormir-s",
            str(dormir_s),
        ]
        self.criadas += [f"{nome}.timer", f"{nome}.service"] if timer_s else [f"{nome}.service"]
        inicio = time.monotonic()
        try:
            codigo, saida = self.rodar(comando, 30)
        except Exception as e:  # rodar já converte timeout em -1; isto é defensivo
            raise Interrompido(f"systemd-run {nome}: {e}") from e
        self.passo("criada", unidade=nome, codigo=codigo, s=round(time.monotonic() - inicio, 3))
        if codigo != 0:
            raise Interrompido(f"systemd-run {nome} saiu com {codigo}: {saida.strip()}")
        return nome

    def conferir_propriedades(self, nome: str, *, timer: bool, rodando: bool) -> None:
        servico = self.show(f"{nome}.service", PROPRIEDADES)
        self.passo("propriedades", unidade=f"{nome}.service", **servico)
        esperado_env = {
            f"PEGASUS_EXP={self.amb.exp}",
            f"PEGASUS_PRODUCAO={self.amb.producao}",
            "CUDA_VISIBLE_DEVICES=",
        }
        problemas = []
        if servico.get("Restart") != "no":
            problemas.append(f"Restart={servico.get('Restart')}")
        if servico.get("CollectMode") != "inactive-or-failed":
            problemas.append(f"CollectMode={servico.get('CollectMode')}")
        if servico.get("WorkingDirectory") != str(self.amb.diretorio):
            problemas.append(f"WorkingDirectory={servico.get('WorkingDirectory')}")
        if set(servico.get("Environment", "").split()) != esperado_env:
            problemas.append(f"Environment={servico.get('Environment')}")
        if f"path={self.amb.python} " not in servico.get("ExecStart", ""):
            problemas.append("ExecStart sem o interpretador absoluto")
        if rodando:
            # Direto pelo cgroup: `pids_das_unidades` ignora de propósito as unidades de
            # supervisão (nunca autorizam processos na GPU), e por isso deu vazio na 1ª
            # execução da E2.
            from scripts.exclusividade import cgroup_da_unidade, ler_cgroup

            cgroup = servico.get("ControlGroup", "")
            if not cgroup_da_unidade(nome, cgroup):
                problemas.append(f"cgroup que não é o da unidade: {cgroup}")
            pids = ler_cgroup(cgroup)
            self.passo("cgroup", unidade=nome, cgroup=cgroup, pids=sorted(pids))
            if int(servico.get("MainPID", 0)) not in pids:
                problemas.append(f"MainPID {servico.get('MainPID')} fora do cgroup {pids}")
        if timer:
            t = self.show(f"{nome}.timer", PROPRIEDADES_TIMER)
            self.passo("propriedades", unidade=f"{nome}.timer", **t)
            if t.get("ActiveState") != "active" or t.get("Unit") != f"{nome}.service":
                problemas.append(f"timer: {t}")
            if "OnActiveUSec=1min " not in t.get("TimersMonotonic", ""):  # 60 s
                problemas.append(f"TimersMonotonic={t.get('TimersMonotonic')}")
            if t.get("AccuracyUSec") != "1s":  # P1
                problemas.append(f"AccuracyUSec={t.get('AccuracyUSec')}")
        if problemas:
            raise Interrompido(f"{nome}: propriedades inesperadas: {problemas}")

    def conferir_marcador(self, papel: str) -> dict:
        """O que o processo da unidade viu: interpretador, diretório, módulo e variáveis."""
        m = json.loads((self.saida / f"marcador_{papel}.json").read_text())
        self.passo("marcador", papel=papel, **m)
        problemas = []
        if m["interpretador"] != self.amb.python:
            problemas.append(f"interpretador {m['interpretador']}")
        if m["diretorio"] != str(self.amb.diretorio):
            problemas.append(f"diretório {m['diretorio']}")
        if m["modulo_janela"] != str(self.amb.diretorio / "scripts" / "janela.py"):
            problemas.append(f"módulo {m['modulo_janela']}")
        esperado = {
            "PEGASUS_EXP": str(self.amb.exp),
            "PEGASUS_PRODUCAO": str(self.amb.producao),
            "CUDA_VISIBLE_DEVICES": "",
        }
        if m["variaveis"] != esperado:
            problemas.append(f"variáveis {m['variaveis']}")
        if problemas:
            raise Interrompido(f"marcador {papel}: {problemas}")
        return m

    def carregadas(self) -> dict[str, str]:
        """LoadState/ActiveState de cada unidade criada (pelos nomes exatos)."""
        estados = {}
        for u in self.criadas:
            p = self.show(u, ("LoadState", "ActiveState", "SubState"))
            estados[u] = f"{p.get('LoadState')}/{p.get('ActiveState')}/{p.get('SubState')}"
        return estados

    # --- cenários ---

    def cenario_disparo_natural(self) -> None:
        from scripts.janela import encerrar_supervisao

        vigia = self.criar("vigia1", None, dormir_s=600)
        inicio = time.time()
        guarda = self.criar("guarda1", GUARDA_S, dormir_s=0)
        time.sleep(3)
        self.conferir_propriedades(vigia, timer=False, rodando=True)
        self.conferir_propriedades(guarda, timer=True, rodando=False)
        self.conferir_marcador("vigia1")
        arq = self.saida / "marcador_guarda1.json"
        while not arq.exists():
            if time.time() - inicio > ESPERA_DISPARO_S:
                raise Interrompido(f"a guarda de teste não disparou em {ESPERA_DISPARO_S} s")
            time.sleep(1)
        time.sleep(2)
        m = self.conferir_marcador("guarda1")
        apos = m["t"] - inicio
        atraso = apos - GUARDA_S
        self.passo(
            "disparo_natural",
            apos_s=round(apos, 3),
            atraso_s=round(atraso, 3),
            tolerancia_s=TOLERANCIA_DISPARO_S,
        )
        if not 0 <= atraso <= TOLERANCIA_DISPARO_S:
            raise Interrompido(f"disparo fora da tolerância: {atraso:.3f} s de atraso")
        self.passo("estado_apos_disparo", estados=self.carregadas())
        ok = encerrar_supervisao(self.amb, guarda_servico=False, guarda=guarda, vigia=vigia)
        self.passo("r8_como_guarda", ok=ok, estados=self.carregadas())
        if not ok:
            raise Interrompido("R8 (como a guarda) não confirmou a parada")

    def cenario_cancelamento(self) -> None:
        from scripts.janela import encerrar_supervisao

        vigia = self.criar("vigia2", None, dormir_s=600)
        inicio = time.time()
        guarda = self.criar("guarda2", GUARDA_S, dormir_s=0)
        time.sleep(10)
        self.conferir_propriedades(guarda, timer=True, rodando=False)
        ok = encerrar_supervisao(self.amb, guarda_servico=True, guarda=guarda, vigia=vigia)
        self.passo("r8_fluxo_principal", ok=ok, apos_s=round(time.time() - inicio, 3))
        self.passo("estado_apos_r8", estados=self.carregadas())
        if not ok:  # revisão final (P2): o R8 tem de confirmar nos dois caminhos
            raise Interrompido("R8 (fluxo principal) não confirmou a parada")
        while time.time() - inicio < ESPERA_CANCELADA_S:
            time.sleep(2)
        disparou = (self.saida / "marcador_guarda2.json").exists()
        self.passo("cancelada_sem_disparo", disparou=disparou, apos_s=ESPERA_CANCELADA_S)
        if disparou:
            raise Interrompido("a guarda cancelada disparou")

    # --- limpeza (nomes exatos) ---

    def limpar(self) -> bool:
        estados = self.carregadas()
        ativas = [u for u, e in estados.items() if e.split("/")[1] not in ("inactive",)]
        if ativas:
            codigo, _ = self.rodar(["systemctl", "--user", "stop", *ativas], 60)
            self.passo("limpeza_stop", unidades=ativas, codigo=codigo)
        falhas = [u for u, e in self.carregadas().items() if e.split("/")[1] == "failed"]
        if falhas:
            codigo, _ = self.rodar(["systemctl", "--user", "reset-failed", *falhas], 30)
            self.passo("limpeza_reset_failed", unidades=falhas, codigo=codigo)
        time.sleep(2)
        final = self.carregadas()
        codigo, saida = self.rodar(
            ["systemctl", "--user", "list-units", "--all", "--plain", "--no-legend"]
            + [f"{PREFIXO_TESTE}{self.id}-*"]
        )
        codigo_p, procs = self.rodar(["pgrep", "-af", f"{self.saida}/marcador_"])
        removidas = all(e.startswith("not-found/inactive") for e in final.values())
        self.passo(
            "limpeza_final",
            estados=final,
            list_units=saida.strip(),
            processos=procs.strip() if codigo_p == 0 else "",
            removidas=removidas and not saida.strip() and codigo_p == 1,
        )
        return removidas and not saida.strip() and codigo_p == 1

    def executar(self, so_cancelamento: bool = False) -> int:
        codigo = 0
        try:
            self.pre_verificacoes()
            if not so_cancelamento:
                self.cenario_disparo_natural()
            self.cenario_cancelamento()
        except Interrompido as e:
            self.passo("INTERROMPIDO", motivo=str(e))
            codigo = 1
        finally:
            if self.criadas:
                try:
                    if not self.limpar():
                        codigo = codigo or 2
                except Interrompido as e:
                    self.passo("LIMPEZA_FALHOU", motivo=str(e))
                    codigo = 2
            self.resultado["codigo"] = codigo
            self.resultado["comandos"] = self.amb.eventos
            with (self.saida / "resultado.json").open("x", encoding="utf-8") as f:
                json.dump(self.resultado, f, indent=1, ensure_ascii=False)
        return codigo


def main() -> None:
    parser = argparse.ArgumentParser(description="E2: systemd-run com unidades de teste.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("marcador")
    m.add_argument("--arquivo", type=Path, required=True)
    m.add_argument("--dormir-s", type=float, default=0)
    e = sub.add_parser("executar")
    e.add_argument("--saida", type=Path, required=True)
    # 3ª execução: só o cenário que faltou (o disparo natural já foi verificado).
    e.add_argument("--so-cancelamento", action="store_true")
    args = parser.parse_args()
    if args.cmd == "marcador":
        marcador(args.arquivo, args.dormir_s)
    else:
        sys.exit(Ensaio(args.saida).executar(args.so_cancelamento))


if __name__ == "__main__":
    main()
