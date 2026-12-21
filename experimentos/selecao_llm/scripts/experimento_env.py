"""Gera `~/.config/robo-pegasus/experimento.env` (E2, §4.1; checkpoint B, preparação).

**Sem ler o `pegasus.env`.** Os valores funcionais da API vêm do resumo de configuração
que a API da produção grava no log ao subir (`app.config.resumo_publico`, linha
"configuração: {...}" da execução atual da `pegasus-api` no journal), que é a fonte autorizada
para conferir a configuração em uso. O resto é o padrão do código ou o isolamento do
experimento (portas 8110/8111, estado, caches e temporários em `$EXP`, tablets
`exp-1…exp-8` e `bateria` com tokens novos, instrumentação ligada).

**Limite conhecido:** uma variável que o `pegasus.env` define e que não aparece no resumo
(por exemplo, limiares do VAD e do STT, limites em ms, prompt do Whisper) fica no
padrão do código. Ver o relatório da preparação (riscos residuais).

O arquivo é gravado com modo 600 por troca atômica e **nunca é impresso**: a saída mostra
só os nomes das variáveis, a origem de cada uma e o sha256 do arquivo. Um arquivo que já
existe só é trocado com `--substituir` (os tokens mudam).

Uso (no servidor, com o venv experimental):
    python -m scripts.experimento_env [--substituir] [--log ARQUIVO_COM_A_LINHA]
"""

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

from scripts.comum import EXP, PRODUCAO, UUID_5090

ARQUIVO = Path.home() / ".config" / "robo-pegasus" / "experimento.env"
VENV = EXP / "venvs" / "base"
CUDA_HOME = VENV / "lib" / "python3.12" / "site-packages" / "nvidia" / "cu13"
TABLETS = [f"exp-{i}" for i in range(1, 9)] + ["bateria"]
PORTA_API = 8110
PORTA_LLM = 8111
_LINHA = re.compile(r"configuração: (\{.*\})\s*$")


class ResumoInvalido(ValueError):
    """O resumo da configuração da produção não tem o que é preciso."""


def resumo_do_log(texto: str) -> dict:
    """O resumo de configuração mais recente do log da API da produção."""
    achados = [m.group(1) for linha in texto.splitlines() if (m := _LINHA.search(linha))]
    if not achados:
        raise ResumoInvalido("nenhuma linha 'configuração: {...}' no log da API")
    return json.loads(achados[-1])


def funcionais(resumo: dict) -> dict[str, str]:
    """Valores funcionais da produção, pelo resumo do log (iguais no experimento)."""
    obrigatorios = (
        "ativacao conversa_s emocao_modo llm_modelo voz ferramentas fuso transparencia "
        "cidade campus_local vad_silencio_ms vad_previa_ms memoria_turnos memoria_s "
        "whisper sentido"
    ).split()
    if faltam := [c for c in obrigatorios if c not in resumo]:
        raise ResumoInvalido(f"faltam no resumo: {faltam}")
    partes = [p.strip() for p in resumo["whisper"].split(",")]
    if len(partes) != 3 or not partes[1].startswith(("cuda", "cpu")):
        raise ResumoInvalido(f"whisper inesperado: {resumo['whisper']!r}")
    ferramentas = resumo["ferramentas"]
    campus = resumo["campus_local"]
    valores = {
        "PEGASUS_ATIVACAO": resumo["ativacao"],
        "PEGASUS_CONVERSA_S": str(resumo["conversa_s"]),
        "PEGASUS_EMOCAO_MODO": resumo["emocao_modo"],
        "PEGASUS_MODELO": resumo["llm_modelo"],
        "PEGASUS_PIPER_VOZ": str(PRODUCAO / "modelos" / "piper" / f"{resumo['voz']}.onnx"),
        "PEGASUS_FERRAMENTAS": "" if ferramentas == "nenhuma" else ",".join(ferramentas),
        "PEGASUS_FUSO": resumo["fuso"],
        "PEGASUS_TRANSPARENCIA": "1" if resumo["transparencia"] == "ligada" else "0",
        "PEGASUS_CIDADE": resumo["cidade"],
        "PEGASUS_CAMPUS_LOCAL": "" if campus == "nenhum" else campus,
        "PEGASUS_VAD_SILENCIO_MS": str(resumo["vad_silencio_ms"]),
        "PEGASUS_VAD_PREVIA_MS": str(resumo["vad_previa_ms"]),
        "PEGASUS_MEMORIA_TURNOS": str(resumo["memoria_turnos"]),
        "PEGASUS_MEMORIA_S": str(resumo["memoria_s"]),
        "PEGASUS_WHISPER_MODELO": partes[0],
        "PEGASUS_WHISPER_DISPOSITIVO": partes[1].split()[0],
        "PEGASUS_WHISPER_PRECISAO": partes[2],
        "PEGASUS_SENTIDO_MODELO": "" if resumo["sentido"] == "desligado" else resumo["sentido"],
    }
    if "emocao_espera_ms" in resumo:
        valores["PEGASUS_EMOCAO_ESPERA_MS"] = str(resumo["emocao_espera_ms"])
    return valores


def isolamento(exp: Path = EXP, producao: Path = PRODUCAO) -> dict[str, str]:
    """Isolamento do experimento (E2, §4.1): nada grava fora de `$EXP`."""
    cache = exp / "cache" / "base"
    estado = exp / "estado"
    ficticia = estado / "transparencia_ficticia"
    return {
        "CUDA_VISIBLE_DEVICES": UUID_5090,
        "PEGASUS_WHISPER_GPU": UUID_5090,
        "CUDA_HOME": str(CUDA_HOME),
        "PATH": f"{CUDA_HOME / 'bin'}:{VENV / 'bin'}:/usr/local/bin:/usr/bin:/bin",
        "VLLM_USE_FLASHINFER_SAMPLER": "0",
        "HF_HOME": str(producao / "modelos"),  # só leitura: nada é baixado
        "HF_HUB_OFFLINE": "1",
        "PEGASUS_WHISPER_CACHE": str(producao / "modelos" / "hub"),
        "VLLM_CACHE_ROOT": str(cache / "vllm"),
        "TRITON_CACHE_DIR": str(cache / "triton"),
        "TORCHINDUCTOR_CACHE_DIR": str(cache / "inductor"),
        "FLASHINFER_WORKSPACE_BASE": str(cache / "flashinfer"),
        "XDG_CACHE_HOME": str(cache / "xdg"),
        "UV_CACHE_DIR": str(cache / "uv"),
        "TMPDIR": str(exp / "tmp"),
        # `app` do clone experimental; `scripts` continua o da pasta de trabalho
        # (experimentos/selecao_llm), que vem antes no sys.path com `-m`.
        "PYTHONPATH": str(exp / "repo" / "servidor"),
        "XDG_STATE_HOME": str(estado),
        "PEGASUS_LOG_PASTA": str(estado / "robo-pegasus"),
        "PEGASUS_HOST": "127.0.0.1",
        "PEGASUS_PORTA_API": str(PORTA_API),
        "PEGASUS_LLM_URL": f"http://127.0.0.1:{PORTA_LLM}/v1",
        "PEGASUS_MAX_SESSOES": "8",
        "PEGASUS_INSTRUMENTACAO": "1",
        "PEGASUS_TRANSPARENCIA_BANCO": str(ficticia / "transparencia.db"),
        "PEGASUS_TRANSPARENCIA_PASTA": str(ficticia / "transparencia"),
        "PEGASUS_TRANSPARENCIA_FORNECEDORES": str(ficticia / "transparencia" / "fornecedores.toml"),
    }


def tablets(gerar=secrets.token_urlsafe) -> str:
    return ",".join(f"{nome}:{gerar(24)}" for nome in TABLETS)


def conteudo(resumo: dict, exp: Path = EXP, producao: Path = PRODUCAO, gerar=secrets.token_urlsafe):
    """(texto do arquivo, origem de cada variável). Sem aspas: o systemd e o bash leem
    igual (nenhum valor tem espaço)."""
    partes = [
        ("produção (log da API)", funcionais(resumo)),
        ("isolamento", isolamento(exp, producao)),
        ("tokens novos", {"PEGASUS_TABLETS": tablets(gerar)}),
    ]
    linhas = ["# Gerado por scripts/experimento_env.py. Modo 600; nunca imprimir."]
    origens = {}
    for origem, valores in partes:
        linhas.append(f"# {origem}")
        for nome, valor in valores.items():
            if any(c.isspace() for c in valor) or '"' in valor or "'" in valor:
                raise ValueError(f"{nome}: valor com espaço ou aspas")
            linhas.append(f"{nome}={valor}")
            origens[nome] = origem
    return "\n".join(linhas) + "\n", origens


def gravar(arquivo: Path, texto: str, substituir: bool = False) -> str:
    """Grava com modo 600 desde a criação, por troca atômica; devolve o sha256."""
    if arquivo.exists() and not substituir:
        raise FileExistsError(f"{arquivo} já existe (use --substituir)")
    arquivo.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporario = tempfile.mkstemp(dir=arquivo.parent, prefix=".experimento.env.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(texto)
        os.chmod(temporario, 0o600)
        os.replace(temporario, arquivo)
    except BaseException:
        os.unlink(temporario)
        raise
    return hashlib.sha256(texto.encode()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--substituir", action="store_true")
    parser.add_argument("--log", type=Path, help="arquivo com a linha do log (padrão: journal)")
    parser.add_argument("--saida", type=Path, default=ARQUIVO)
    args = parser.parse_args()
    if args.log:
        texto_log = args.log.read_text(encoding="utf-8")
    else:
        from scripts import janela

        # A configuração da execução atual da API (InvocationID), não a de uma subida antiga.
        texto_log = janela.log_da_execucao(janela.Ambiente(), "pegasus-api", "configuração: ")
        if not texto_log:
            raise SystemExit("sem a linha de configuração da execução atual da pegasus-api")
    texto, origens = conteudo(resumo_do_log(texto_log))
    sha = gravar(args.saida, texto, args.substituir)
    json.dump(
        {"arquivo": str(args.saida), "sha256": sha, "variaveis": origens},
        sys.stdout,
        ensure_ascii=False,
        indent=1,
    )
    print()


if __name__ == "__main__":
    main()
