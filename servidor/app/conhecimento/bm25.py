"""BM25 (Okapi) simples, sem dependências: a base tem poucas centenas de fatos curtos.

As palavras são comparadas sem acento, sem as mais comuns (stopwords) e reduzidas
aos 6 primeiros caracteres, depois de tirar o plural ("bibliotecas" e "biblioteca"
viram "biblio"; "funcionamento" e "funciona", "funcio")."""

import math
from collections import Counter

from app.persona.bloqueio import normalizar

STOPWORDS = frozenset(
    """a o as os um uma uns umas de do da dos das em no na nos nas por pelo pela pelos
    pelas para pra pro com sem e ou que qual quais quem como onde quando quanto quanta
    quantos quantas e eh se ao aos a as isso isto esse essa este esta ele ela eles elas
    eu voce vc me mim meu minha meus minhas seu sua seus suas tem ter tinha ha la aqui
    ai ja mais muito muita ser sao foi era fica ficam faz fazer sobre tambem so nao sim
    me fala diz dizer sabe saber existe pode posso""".split()
)
# Aparecem em quase toda pergunta sobre o câmpus e não distinguem um fato de outro:
# contam para a ordem (BM25), não para a cobertura.
GENERICAS_TEXTO = "ifg instituto federal campus inhumas goias escola"
K1 = 1.5
B = 0.75


def termos(texto: str) -> list[str]:
    saida = []
    for palavra in normalizar(texto).split():
        if palavra in STOPWORDS or len(palavra) < 2:
            continue
        if len(palavra) > 4 and palavra.endswith("s"):
            palavra = palavra[:-2] if palavra.endswith("es") and len(palavra) > 5 else palavra[:-1]
        saida.append(palavra[:6])
    return saida


GENERICAS = frozenset(termos(GENERICAS_TEXTO))


class Indice:
    def __init__(self, documentos: list[str]):
        self.docs = [Counter(termos(d)) for d in documentos]
        self.tamanhos = [sum(c.values()) for c in self.docs]
        self.media = (sum(self.tamanhos) / len(self.docs)) if self.docs else 0.0
        frequencia = Counter(t for c in self.docs for t in c)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in frequencia.items()}

    def buscar(self, consulta: str, k: int = 3) -> list[tuple[int, float, float]]:
        """(índice do documento, pontuação, cobertura) dos `k` melhores, só os com
        pontuação > 0. A cobertura é a fração das palavras distintivas da consulta
        (fora as GENERICAS) que estão no documento; sem nenhuma, vale 0."""
        pedidos = set(termos(consulta))
        distintivas = pedidos - GENERICAS
        pontos = []
        for i, doc in enumerate(self.docs):
            total = 0.0
            for t in pedidos:
                if (f := doc.get(t)) is None:
                    continue
                norma = K1 * (1 - B + B * self.tamanhos[i] / (self.media or 1))
                total += self.idf[t] * f * (K1 + 1) / (f + norma)
            if total > 0:
                achadas = sum(1 for t in distintivas if t in doc)
                cobertura = achadas / len(distintivas) if distintivas else 0.0
                pontos.append((i, total, cobertura))
        return sorted(pontos, key=lambda p: -p[1])[:k]
