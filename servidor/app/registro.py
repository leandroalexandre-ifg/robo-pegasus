"""Registro dos tempos de cada turno, em arquivo rotacionado, sem texto nem áudio.

Cada linha de `turnos.jsonl` é um objeto JSON. Só entram os campos de CAMPOS:
medidas, contagens e identificadores. Nada do que o usuário disse ou o robô
respondeu chega aqui, nem a duração de falas descartadas na escuta contínua.

Turnos de teste (tablets "bateria" e "teste-*", dos clientes de teste pelo WebSocket)
são gravados com "teste": true e ficam fora do resumo e do pegasus-status.
"""

import collections
import json
import logging
import logging.handlers
import statistics
import time
from pathlib import Path

ARQUIVO = "turnos.jsonl"
CAMPOS = frozenset(
    {
        "sessao",
        "tablet",
        "audio_s",
        "fim_escuta",
        "frases",
        "memoria",
        "emocoes",
        "regra",  # regras.Intencao: só o nome da regra, nunca a fala
        "sentido",  # classificador por sentido: intenção mais parecida e similaridade
        "bloqueio",  # saida ou dados: a resposta virou a frase de tema
        "ferramentas",
        "ms",
        "etapa",
        "erro",
        "teste",  # turno de um tablet de teste (bateria, teste-*): fora do resumo
        "captura",  # configuração de captura do microfone (hello), para comparar
        "confianca",  # confiança média da transcrição (avg_logprob), nunca o texto
        # Instrumentação da seleção do LLM (PEGASUS_INSTRUMENTACAO=1): caminho,
        # componentes executados (com tokens por chamada) e resultado; nunca texto.
        "execucao",
    }
)
# Tablets dos clientes de teste (scripts.tokens): o "bateria" das baterias pelo
# WebSocket e os "teste-*".
TABLET_BATERIA = "bateria"
TIPOS = frozenset(
    # previa_cancelada: o turno especulativo começou e a pessoa voltou a falar antes da
    # confirmação do VAD (só com PEGASUS_INSTRUMENTACAO=1).
    {"turno", "sem_fala", "ativacao", "despedida", "falha", "interrompido", "previa_cancelada"}
)

# Resumo em memória para o /status: contagem por tipo e latências recentes (sem os
# turnos de teste, contados à parte).
contagem: collections.Counter[str] = collections.Counter()
contagem_teste: collections.Counter[str] = collections.Counter()
_latencias: collections.deque[int] = collections.deque(maxlen=100)

log = logging.getLogger("pegasus.turnos")
_arquivo = logging.getLogger("pegasus.turnos.arquivo")
_arquivo.propagate = False  # o arquivo recebe só o JSON; o log geral recebe a linha resumida


def configurar(pasta: Path, dias: int) -> Path:
    """Grava os turnos em `pasta/turnos.jsonl`, trocando de arquivo à meia-noite e
    guardando `dias` arquivos antigos."""
    pasta.mkdir(parents=True, exist_ok=True, mode=0o700)
    caminho = pasta / ARQUIVO
    for antigo in list(_arquivo.handlers):
        _arquivo.removeHandler(antigo)
        antigo.close()
    destino = logging.handlers.TimedRotatingFileHandler(
        caminho, when="midnight", backupCount=dias, encoding="utf-8"
    )
    destino.setFormatter(logging.Formatter("%(message)s"))
    _arquivo.addHandler(destino)
    _arquivo.setLevel(logging.INFO)
    return caminho


def e_teste(tablet: str) -> bool:
    """O tablet é de um cliente de teste (bateria pelo WebSocket, teste-*)."""
    return tablet == TABLET_BATERIA or tablet.startswith("teste-")


def registrar(tipo: str, **dados) -> dict:
    """Registra um turno. Campos fora de CAMPOS são recusados, para que nenhum
    texto da conversa entre no registro por engano."""
    if tipo not in TIPOS:
        raise ValueError(f"tipo de registro desconhecido: {tipo}")
    if extras := set(dados) - CAMPOS:
        raise ValueError(f"campos não permitidos no registro: {sorted(extras)}")
    registro = {"t": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "tipo": tipo, **dados}
    if dados.get("teste"):
        contagem_teste[tipo] += 1
        _arquivo.info(json.dumps(registro, ensure_ascii=False))
        log.info("%s (teste) %s", tipo, json.dumps(dados, ensure_ascii=False))
        return registro
    contagem[tipo] += 1
    # Só turnos com resposta: o "Oi?" da ativação é bem mais rápido e distorceria a conta.
    if tipo == "turno" and "fala_ate_primeiro_audio" in (ms := dados.get("ms") or {}):
        _latencias.append(ms["fala_ate_primeiro_audio"])
    linha = json.dumps(registro, ensure_ascii=False)
    _arquivo.info(linha)
    log.info("%s %s", tipo, json.dumps(dados, ensure_ascii=False))
    return registro


def resumo() -> dict:
    """Turnos desde a subida e a latência (fim da fala → primeiro áudio) dos últimos 100
    turnos com resposta."""
    resultado: dict = {"por_tipo": dict(contagem)}
    if contagem_teste:
        resultado["teste"] = sum(contagem_teste.values())
    if _latencias:
        ordenadas = sorted(_latencias)
        resultado["fala_ate_primeiro_audio_ms"] = {
            "amostras": len(ordenadas),
            "mediana": round(statistics.median(ordenadas)),
            "p90": ordenadas[min(len(ordenadas) - 1, int(0.9 * len(ordenadas)))],
            "max": ordenadas[-1],
        }
    return resultado
