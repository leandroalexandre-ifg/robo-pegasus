"""Validação da P4: fixação da revisão do 9B por `--revision` (checkpoint_B.md, §3.3).

Fases:
- `antes`: na manutenção, com a produção ainda no ar (linha de base). Com
  `--sem-pedidos`, só leituras (pode rodar fora da manutenção);
- `depois`: logo depois do `pegasus-ligar`, comparando com o arquivo da fase `antes`.

Verificações (cada uma `ok` verdadeiro, falso ou None quando não se aplica):
1. **Integridade:** sha256 de cada arquivo do snapshot `b7b02b9b…` igual à tabela da
   §3.2 (pesos, configurações e tokenizer).
2. **Configuração:** perfil `servidor/llm/qwen3.5-9b.env` da produção com o mesmo
   `PEGASUS_MODELO` (nome usado pela API e pelo painel) e, depois, com
   `--revision <commit>` no `PEGASUS_LLM_ARGS`; `llm.env` apontando para ele.
3. **Revisão carregada:** `non-default args` e a linha do engine do log do `pegasus-llm`
   com `revision` e `tokenizer_revision` iguais ao commit; `revisao_do_modelo` comprovada.
4. **Compatibilidade da API:** `/v1/models` com o id `RedHatAI/Qwen3.5-9B-FP8-dynamic`;
   `/status` da API com `llm.disponivel`; (com pedidos) turno de teste pela API da
   produção (tablet `bateria`) registrado como teste.
5. **Pedidos** (sem `--sem-pedidos`), direto no vLLM da produção com o nome do modelo:
   texto, ferramenta (extraída pelo parser) e imagem (sintética, gerada aqui: sem
   pessoas, fora da AU8). Na fase `depois`, as respostas a temperatura 0 são comparadas
   com as da fase `antes` (informativo: o tokenizer pode ter mudado, §3.2).
6. **Memória** na 5090 dos processos do Pegasus a ±5% da fase `antes`.

Uso (no servidor):
    python -m scripts.validar_p4 antes [--sem-pedidos] --saida DIR
    python -m scripts.validar_p4 depois --saida DIR
"""

import argparse
import base64
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import httpx

from scripts import janela
from scripts.comum import PRODUCAO
from scripts.roteiros import MODELO_9B, REVISAO_9B

SNAPSHOT = (
    PRODUCAO
    / "modelos"
    / "hub"
    / "models--RedHatAI--Qwen3.5-9B-FP8-dynamic"
    / "snapshots"
    / REVISAO_9B
)
PERFIL = PRODUCAO / "servidor" / "llm" / "qwen3.5-9b.env"
URL_LLM = "http://127.0.0.1:8101"
URL_API = "http://127.0.0.1:8100/status"
TURNO_R7 = Path(__file__).resolve().parent / "turno_r7.sh"
# Manifesto da P4 (checkpoint_B.md, §3.2), conferido contra os blobs: a tabela vem dele,
# nunca digitada aqui.
MANIFESTO = (
    Path(__file__).resolve().parents[1]
    / "auditoria"
    / "evidencias_ensaios"
    / "P4"
    / "sha256_snapshots.txt"
)


def hashes_do_manifesto(texto: str, revisao: str = REVISAO_9B) -> dict[str, str]:
    """`sha256  <revisao>/<arquivo>` → {arquivo: sha256}, só da revisão pedida."""
    tabela = {}
    for linha in texto.splitlines():
        partes = linha.split()
        if len(partes) == 2 and partes[1].startswith(f"{revisao}/"):
            tabela[partes[1].split("/", 1)[1]] = partes[0]
    if not tabela:
        raise ValueError(f"manifesto sem arquivos da revisão {revisao}")
    return tabela


_ENGINE = re.compile(
    r"Initializing a V1 LLM engine.*?revision=([^,]+), tokenizer_revision=([^,]+),"
)


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 24), b""):
            h.update(bloco)
    return h.hexdigest()


# Fora do manifesto sha256 (o glob que o gerou não pegava arquivos ocultos), conferido
# pelo blob em conferencia_blobs.txt e não lido pelo vLLM nem pelo transformers: o
# sha256 vai ao resultado, sem reprovar.
OCULTOS_CONHECIDOS = (".gitattributes",)


def integridade(hashes: dict[str, str], pasta: Path = SNAPSHOT, calcular=sha256) -> dict:
    divergentes = {}
    for nome, esperado in hashes.items():
        caminho = pasta / nome
        obtido = calcular(caminho) if caminho.exists() else None
        if obtido != esperado:
            divergentes[nome] = obtido
    presentes = sorted(p.name for p in pasta.iterdir()) if pasta.exists() else []
    fora = [n for n in presentes if n not in hashes]
    conhecidos = {n: calcular(pasta / n) for n in fora if n in OCULTOS_CONHECIDOS}
    extras = [n for n in fora if n not in OCULTOS_CONHECIDOS]
    ok = not divergentes and not extras and bool(presentes)
    return {"ok": ok, "divergentes": divergentes, "extras": extras, "ocultos": conhecidos}


def ler_perfil(texto: str) -> dict[str, str]:
    valores = {}
    for linha in texto.splitlines():
        if linha.startswith("#") or "=" not in linha:
            continue
        nome, _, valor = linha.partition("=")
        valores[nome.strip()] = valor.strip().strip('"')
    return valores


_PADRAO = object()


def revisao_padrao(fase: str) -> str | None:
    """Sem `--revisao-esperada`: antes da P4, nenhuma; depois, a fixada."""
    return REVISAO_9B if fase == "depois" else None


def configuracao(
    fase: str, perfil_texto: str, destino_llm_env: str | None, esperada=_PADRAO
) -> dict:
    p = ler_perfil(perfil_texto)
    args = p.get("PEGASUS_LLM_ARGS", "").split()
    revisao = args[args.index("--revision") + 1] if "--revision" in args else None
    esperado = revisao_padrao(fase) if esperada is _PADRAO else esperada
    return {
        "ok": p.get("PEGASUS_MODELO") == MODELO_9B
        and revisao == esperado
        and "--tokenizer-revision" not in args
        and destino_llm_env == str(PERFIL),
        "modelo": p.get("PEGASUS_MODELO"),
        "revisao_no_perfil": revisao,
        "llm_env": destino_llm_env,
    }


def revisao_carregada(
    fase: str, log: str, args_vllm: str | None, modelos: dict | None, esperada=_PADRAO
) -> dict:
    """Com uma revisão esperada (a fase `depois`, ou qualquer fase com
    `--revisao-esperada <commit>`, como a linha de base de uma janela depois da P4), ela
    tem de estar no engine e comprovada. Sem revisão esperada (antes da P4), só registra."""
    engines = _ENGINE.findall(log)
    revisao, tokenizer = engines[-1] if engines else (None, None)
    prova = janela.revisao_do_modelo({"modelo": modelos, "args_vllm": args_vllm})
    esperado = revisao_padrao(fase) if esperada is _PADRAO else esperada
    if esperado is None:
        return {"ok": None, "engine": [revisao, tokenizer], "prova": prova}
    ok = revisao == tokenizer == esperado and prova["comprovada"] and prova["revisao"] == esperado
    return {"ok": ok, "engine": [revisao, tokenizer], "prova": prova}


def compatibilidade(modelos: dict | None, status: dict | None) -> dict:
    return {
        "ok": bool(modelos)
        and modelos.get("id") == MODELO_9B
        and bool(status)
        and bool(status.get("llm", {}).get("disponivel")),
        "id_servido": (modelos or {}).get("id"),
        "llm_disponivel": (status or {}).get("llm", {}).get("disponivel"),
    }


def imagem_sintetica() -> bytes:
    """Quadrado vermelho sobre fundo branco (512 px), em JPEG. Sem pessoas."""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (512, 512), "white")
    ImageDraw.Draw(img).rectangle((128, 128, 384, 384), fill=(220, 20, 20))
    saida = io.BytesIO()
    img.save(saida, format="JPEG", quality=90)
    return saida.getvalue()


FERRAMENTA = {
    "type": "function",
    "function": {
        "name": "calcular",
        "description": "Calcula uma expressão aritmética.",
        "parameters": {
            "type": "object",
            "properties": {"expressao": {"type": "string"}},
            "required": ["expressao"],
        },
    },
}


def pedidos_de_validacao() -> dict[str, dict]:
    base = {"model": MODELO_9B, "temperature": 0, "max_tokens": 64, "seed": 101}
    sem_raciocinio = {"chat_template_kwargs": {"enable_thinking": False}}
    jpeg = base64.b64encode(imagem_sintetica()).decode()
    return {
        "texto": {
            **base,
            **sem_raciocinio,
            "messages": [{"role": "user", "content": "Responda só com a palavra azul."}],
        },
        "ferramenta": {
            **base,
            **sem_raciocinio,
            "messages": [{"role": "user", "content": "Use a ferramenta: quanto é 7 vezes 8?"}],
            "tools": [FERRAMENTA],
            "tool_choice": "auto",
        },
        "visao": {
            **base,
            **sem_raciocinio,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{jpeg}"},
                        },
                        {
                            "type": "text",
                            "text": "Qual é a cor do quadrado? Responda com uma palavra.",
                        },
                    ],
                }
            ],
        },
    }


def avaliar_resposta(nome: str, codigo: int, corpo: dict | None) -> dict:
    if codigo != 200 or not corpo:
        return {"ok": False, "http": codigo}
    msg = corpo["choices"][0]["message"]
    texto = (msg.get("content") or "").strip()
    if nome == "texto":
        ok = "azul" in texto.lower()
    elif nome == "ferramenta":
        ok = any(c["function"]["name"] == "calcular" for c in msg.get("tool_calls") or [])
    else:
        ok = "vermelh" in texto.lower()
    return {"ok": ok, "http": codigo, "texto": texto[:200], "tool_calls": msg.get("tool_calls")}


def memoria(processos: list[dict] | None, antes: list[dict] | None) -> dict:
    if processos is None or not antes:
        return {"ok": None}
    total = sum(int(p["memoria"].split()[0]) for p in processos)
    base = sum(int(p["memoria"].split()[0]) for p in antes)
    return {"ok": abs(total - base) <= 0.05 * base, "mib": total, "mib_antes": base}


def _executar(comando: list[str], limite: float = 60) -> tuple[int, str]:
    r = subprocess.run(comando, capture_output=True, text=True, timeout=limite)
    return r.returncode, r.stdout


def coletar(fase: str, com_pedidos: bool, anterior: dict | None, esperada=_PADRAO) -> dict:
    amb = janela.Ambiente()
    log = janela.log_da_execucao(amb, "pegasus-llm", "Initializing a V1 LLM engine") or ""
    destino = janela._saida(amb, ["readlink", "-f", str(janela.LLM_ENV)])
    modelos = janela.modelo_carregado(amb)
    r: dict = {
        "fase": fase,
        "integridade": integridade(hashes_do_manifesto(MANIFESTO.read_text(encoding="utf-8"))),
        "configuracao": configuracao(fase, PERFIL.read_text(encoding="utf-8"), destino, esperada),
        "revisao": revisao_carregada(fase, log, janela.args_do_vllm(amb), modelos, esperada),
        "compatibilidade": compatibilidade(modelos, janela.status_da_api(amb)),
        "processos_5090": janela._processos(amb),
    }
    r["memoria"] = memoria(r["processos_5090"], (anterior or {}).get("processos_5090"))
    if com_pedidos:
        respostas = {}
        with httpx.Client(base_url=URL_LLM, timeout=60) as http:
            for nome, corpo in pedidos_de_validacao().items():
                resp = http.post("/v1/chat/completions", json=corpo)
                dados = resp.json() if resp.status_code == 200 else None
                respostas[nome] = avaliar_resposta(nome, resp.status_code, dados)
        if anterior and anterior.get("pedidos"):
            for nome, resp in respostas.items():
                resp["igual_antes"] = resp.get("texto") == anterior["pedidos"][nome].get("texto")
        r["pedidos"] = respostas
        codigo, saida = _executar([str(TURNO_R7)], 180)
        achada = re.search(r"sessão ([0-9a-f]+)", saida)
        registrado = janela._turno_registrado(amb, achada.group(1)) if achada else False
        r["turno_api"] = {
            "ok": codigo == 0 and bool(registrado),
            "sessao": achada and achada.group(1),
        }
    verificacoes = [v.get("ok") for k, v in r.items() if isinstance(v, dict) and "ok" in v]
    verificacoes += [v["ok"] for v in r.get("pedidos", {}).values()]
    r["ok"] = all(v is not False for v in verificacoes) and (fase == "antes" or all(verificacoes))
    return r


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("fase", choices=("antes", "depois"))
    parser.add_argument("--sem-pedidos", action="store_true")
    parser.add_argument("--saida", type=Path, required=True)
    parser.add_argument(
        "--revisao-esperada",
        help="'nenhuma' ou o commit; padrão: nenhuma antes, b7b02b9b… depois (3.6: use "
        "o commit na linha de base de uma janela depois da P4)",
    )
    args = parser.parse_args()
    if args.fase == "depois" and args.sem_pedidos:
        raise SystemExit("a fase depois sempre faz os pedidos")
    args.saida.mkdir(parents=True, exist_ok=True)
    anterior = None
    if args.fase == "depois":
        anterior = json.loads((args.saida / "validacao_antes.json").read_text(encoding="utf-8"))
    nome = f"validacao_{args.fase}{'_sem_pedidos' if args.sem_pedidos else ''}.json"
    destino = args.saida / nome
    if destino.exists():
        raise SystemExit(f"{destino} já existe")
    esperada = _PADRAO
    if args.revisao_esperada == "nenhuma":
        esperada = None
    elif args.revisao_esperada:
        if not re.fullmatch(r"[0-9a-f]{40}", args.revisao_esperada):
            raise SystemExit("--revisao-esperada: 'nenhuma' ou um commit de 40 dígitos")
        esperada = args.revisao_esperada
    r = coletar(args.fase, not args.sem_pedidos, anterior, esperada)
    r["revisao_esperada"] = revisao_padrao(args.fase) if esperada is _PADRAO else esperada
    destino.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ok": r["ok"], "arquivo": str(destino)}))
    sys.exit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
