"""Escrita das listas revisáveis em TOML (piadas.toml, fatos.toml): o tomllib só lê.

Cobre o que essas listas usam: um cabeçalho de comentários, chaves simples no topo
(texto, número, booleano, lista de textos) e listas de tabelas com os mesmos tipos."""

import re
from pathlib import Path


def _valor(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(v)
    if isinstance(v, str):
        escapado = v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escapado}"'
    if isinstance(v, list | tuple):
        return "[" + ", ".join(_valor(x) for x in v) + "]"
    raise TypeError(f"tipo não suportado no TOML simples: {type(v).__name__}")


def cabecalho(caminho: Path) -> str:
    """Os comentários do começo do arquivo, para manter as instruções ao reescrever."""
    if not caminho.exists():
        return ""
    linhas = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        if linha.startswith("#") or (not linha.strip() and linhas):
            linhas.append(linha)
        else:
            break
    return "\n".join(linhas).rstrip() + "\n" if linhas else ""


def escrever(
    caminho: Path, tabelas: dict[str, list[dict]], topo: dict | None = None, cab: str = ""
) -> None:
    """Escreve o arquivo: cabeçalho, chaves do topo e cada lista de tabelas, na ordem."""
    partes = [cab.rstrip() + "\n"] if cab.strip() else []
    for chave, valor in (topo or {}).items():
        partes.append(f"{chave} = {_valor(valor)}\n")
    for nome, itens in tabelas.items():
        if not re.fullmatch(r"[a-z_]+", nome):
            raise ValueError(f"nome de tabela inválido: {nome!r}")
        for item in itens:
            linhas = [f"\n[[{nome}]]"] + [f"{k} = {_valor(v)}" for k, v in item.items()]
            partes.append("\n".join(linhas) + "\n")
    temporario = caminho.with_suffix(caminho.suffix + ".tmp")
    temporario.write_text("".join(partes), encoding="utf-8")
    temporario.replace(caminho)
