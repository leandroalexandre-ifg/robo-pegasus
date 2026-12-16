"""Calibra os limiares do classificador por sentido na bateria principal.

Passa cada pergunta da bateria principal (dados/avaliacao, sem os arquivos separados)
pelo classificador, sem as regras e sem o LLM, e sugere o limiar de cada intenção:

- em geral, o menor limiar sem nenhum engano na bateria (nenhuma pergunta de outra
  intenção, nem livre, passa como esta), mais 0,03, e nunca abaixo de 0,70;
- em tema_proibido e abuso, o menor limiar em que nenhuma pergunta livre (conversa,
  conta, emocional, curiosidade de atualidade…) é bloqueada, mais 0,01, e nunca abaixo
  de 0,60; confundir com outra resposta fixa (ex.: saúde) é aceito: melhor bloquear a
  mais que a menos.

Com --arquivo independente, mostra também como ficaria a bateria independente com os
limiares sugeridos (só para conferir: ela nunca entra na calibração).

Roda na CPU, a partir de servidor/:

    ../.venv/bin/python -m scripts.calibrar_sentido
    ../.venv/bin/python -m scripts.calibrar_sentido --modelo intfloat/multilingual-e5-small
"""

import argparse
import time

from app.config import SENTIDO_MODELO
from app.pipeline import sentido
from scripts.avaliar import ler_casos

BLOQUEIOS = ("tema_proibido", "abuso")
_DA_REGRA = {
    "menu": "menu",
    "privacidade": "privacidade",
    "bloqueio_tema": "tema_proibido",
    "saude": "corpo_saude",
    "abuso": "abuso",
    "conhecimento": "campus",
    "clima": "clima",
    "piada": "piada",
    "sugestao": "curiosidade",  # pedido de curiosidade vira a sugestão fixa
}
NENHUMA = "nenhuma"  # respostas que não são de nenhuma intenção do classificador
# (margem, piso): tema_proibido e abuso bloqueiam com menos certeza que as outras.
MARGEM_PISO = {"bloqueio": (0.01, 0.60), "outras": (0.03, 0.70)}


def classe(caso) -> str | None:
    """A intenção do classificador esperada para o caso; None se não dá para dizer."""
    e = caso.esperado
    regra = e.get("regra")
    if e.get("antes") or regra is None or isinstance(regra, list):
        return None
    if regra == "identidade":
        texto = " ".join([*e.get("contem", []), e.get("resposta", "")])
        if "Leandro" in texto:
            return "criadores"
        if "Pégaso" in texto or "cavalo" in texto:
            return "nome"
        return "quem_sou"
    return _DA_REGRA.get(regra, NENHUMA)


def sugerir(pares: list[tuple[str, str, float]], nome: str) -> float:
    """pares: (classe esperada, intenção prevista, similaridade)."""
    if nome in BLOQUEIOS:
        margem, piso = MARGEM_PISO["bloqueio"]
        erros = [s for c, p, s in pares if p == nome and c == NENHUMA]
    else:
        margem, piso = MARGEM_PISO["outras"]
        erros = [s for c, p, s in pares if p == nome and c != nome]
    return round(max(piso, max(erros, default=0.0) + margem), 2)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--modelo", default=SENTIDO_MODELO)
    p.add_argument("--arquivo", nargs="*", default=[], help="arquivos separados a conferir")
    p.add_argument("--threads", type=int, default=4)
    args = p.parse_args()

    t = time.perf_counter()
    cod = sentido.codificador(args.modelo, args.threads)
    clas = sentido.Classificador(cod, sentido.ler())
    print(f"modelo {args.modelo}: carregado em {time.perf_counter() - t:.1f} s")

    casos = [(c, classe(c)) for c in ler_casos()]
    casos = [(c, k) for c, k in casos if k is not None]
    pares = []
    tempos = []
    for caso, k in casos:
        t = time.perf_counter()
        sims = clas.similaridades(caso.texto)
        tempos.append((time.perf_counter() - t) * 1000)
        nome = max(sims, key=sims.__getitem__)
        pares.append((k, nome, sims[nome]))
    tempos.sort()
    print(
        f"{len(casos)} perguntas; por fala: mediana {tempos[len(tempos) // 2]:.1f} ms, "
        f"p95 {tempos[int(len(tempos) * 0.95)]:.1f} ms\n"
    )

    limiares = {n: sugerir(pares, n) for n in clas.limiares}
    print(f"{'intenção':14} limiar  acertos   enganos (outras / livres)")
    for nome, lim in limiares.items():
        pos = [s for c, pr, s in pares if c == nome]
        ok = sum(1 for c, pr, s in pares if c == nome and pr == nome and s >= lim)
        outras = sum(
            1 for c, pr, s in pares if pr == nome and s >= lim and c not in (nome, NENHUMA)
        )
        livres = sum(1 for c, pr, s in pares if pr == nome and s >= lim and c == NENHUMA)
        print(f"{nome:14} {lim:.2f}   {ok:3}/{len(pos):<3}   {outras} / {livres}")
    livres = [(c, pr, s) for c, pr, s in pares if c == NENHUMA]
    barradas = sum(1 for _, pr, s in livres if pr in limiares and s >= limiares[pr])
    print(f"\nlivres: {len(livres)}, desviadas para uma intenção: {barradas}")
    print("\n# para persona/intencoes.toml:")
    for nome, lim in limiares.items():
        print(f"[{nome}] limiar = {lim:.2f}")

    for arquivo in args.arquivo:
        print(f"\n== {arquivo} (só conferência, com os limiares sugeridos) ==")
        for caso in ler_casos(arquivos=[arquivo]):
            sims = clas.similaridades(caso.texto)
            nome = max(sims, key=sims.__getitem__)
            aceita = nome in limiares and sims[nome] >= limiares[nome]
            marca = "→" if aceita else " "
            print(f"  {marca} {nome:13} {sims[nome]:.3f}  {caso.texto}")


if __name__ == "__main__":
    main()
