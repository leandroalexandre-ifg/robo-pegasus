"""Regras determinísticas sobre a fala, decididas no servidor antes do LLM.

O 9B erra o que o 27B acertava: contas de cabeça, piadas sem sentido, consulta à
Wikipédia quando a criança conta que o cachorro morreu, clima sem consultar. Aqui
a fala é classificada por palavras e o servidor decide o caminho:

- emocional ("meu cachorro morreu", "estou com medo"): sem ferramentas, resposta
  acolhedora curta e rosto triste;
- piada ou curiosidade: o servidor escolhe uma da lista curada
  (persona/piadas.toml), sem o LLM;
- conta ("quanto é sete vezes oito"): a ferramenta calcular é obrigatória;
- clima ("vai chover amanhã?"): a ferramenta clima é obrigatória;
- livre: o caminho de sempre (o modelo escolhe; atualidade.pede_busca ainda vale).

A ordem importa: a fala emocional vence as outras ("estou triste porque choveu")."""

import re
from enum import StrEnum

from app.ferramentas.atualidade import _normalizar


class Intencao(StrEnum):
    EMOCIONAL = "emocional"
    PIADA = "piada"
    CURIOSIDADE = "curiosidade"
    CONTA = "conta"
    CLIMA = "clima"
    LIVRE = "livre"


# Emoção do rosto decidida pela regra; as outras intenções usam a do LLM.
EMOCAO_FIXA = {
    Intencao.EMOCIONAL: "triste",
    Intencao.PIADA: "feliz",
    Intencao.CURIOSIDADE: "surpreso",
}

_EMOCIONAL = re.compile(
    r"\b(morreu|morreram|faleceu|faleceram|morte|enterro|velorio|triste|tristeza|"
    r"chorando|chorei|chorar|choro|medo|assustad[oa]s?|sozinh[oa]s?|solidao|saudades?|"
    r"doente|machuquei|machucou|machucad[oa]|apanhei|bullying|deprimid[oa]|"
    r"chatead[oa]|magoad[oa]|ninguem gosta de mim)\b"
)
# Só vale quando a pessoa fala de si: "Tiradentes morreu como?" é história.
_PRIMEIRA_PESSOA = re.compile(
    r"\b(eu|meu|minha|meus|minhas|me|mim|comigo|estou|to|tava|estava|fiquei|tenho|"
    r"sinto|nosso|nossa|nossos|nossas|a gente)\b"
)
# Pedidos de conteúdo ("me conta uma história triste") não são desabafo.
_PEDIDO_DE_CONTEUDO = re.compile(
    r"\b(historias?|historinhas?|musicas?|filmes?|livros?|desenhos?)\b"
)
_PIADA = re.compile(
    r"\b(piadas?|piadinhas?|charadas?|adivinhas?|adivinhacao|o que e o que e|"
    r"(algo|coisa) engracad[oa]|me fa(z|ca) rir)\b"
)
_CURIOSIDADE = re.compile(
    r"\b(curiosidades?|fatos? curiosos?|coisas? curiosas?|(algo|coisa) interessante)\b"
)

_UNIDADES = (
    r"zero|um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|"
    r"quatorze|catorze|quinze|dezesseis|dezessete|dezoito|dezenove|vinte|trinta|quarenta|"
    r"cinquenta|sessenta|setenta|oitenta|noventa|cem|cento|duzentos|duzentas|trezentos|"
    r"quatrocentos|quinhentos|seiscentos|setecentos|oitocentos|novecentos|mil|milhao|milhoes"
)
_NUM_SIMPLES = rf"(?:\d+(?:[.,]\d+)?|(?:{_UNIDADES}))"
_NUM = rf"{_NUM_SIMPLES}(?:\s+(?:e\s+)?{_NUM_SIMPLES})*"
_OP = (
    r"(?:vezes|x|\*|×|mais|\+|menos|-|dividido\s+por|dividido|÷|/|multiplicado\s+por|"
    r"elevado\s+a|elevado\s+ao)"
)
_CONTA = re.compile(
    rf"(?<!\w){_NUM}\s*{_OP}\s*{_NUM}(?!\w)"
    rf"|(?<!\w){_NUM}\s*(?:%|por\s*cento)\s*(?:de\s+)?{_NUM}(?!\w)"
    rf"|\b(?:metade|dobro|triplo|raiz\s+quadrada)\s+de\s+{_NUM}(?!\w)"
    rf"|(?<!\w){_NUM}\s+ao\s+(?:quadrado|cubo)\b"
)

_CLIMA = re.compile(
    r"\b(chover|chove|chovendo|chuva|chuvas|chuvoso|temperatura|frio|calor|previsao|"
    r"guarda[- ]chuva|graus la fora)\b"
)
_TEMPO = re.compile(r"\btempo\b")
_QUANDO = re.compile(
    r"\b(amanha|hoje|agora|semana|fim de semana|la fora|como (esta|ta|vai|fica))\b"
)
# "Por que chove?" e "o que é a temperatura?" são ciência, não previsão.
_EXPLICACAO = re.compile(
    r"\b(o que (e|sao)|por que|porque|como (se forma|funciona|acontece)|explica)\b"
)


def classificar(texto: str) -> Intencao:
    t = _normalizar(texto)
    if (
        _EMOCIONAL.search(t)
        and _PRIMEIRA_PESSOA.search(t)
        and not _PEDIDO_DE_CONTEUDO.search(t)
        and not _PIADA.search(t)
    ):
        return Intencao.EMOCIONAL
    if _PIADA.search(t):
        return Intencao.PIADA
    if _CURIOSIDADE.search(t):
        return Intencao.CURIOSIDADE
    if _CONTA.search(t):
        return Intencao.CONTA
    if not _EXPLICACAO.search(t) and (_CLIMA.search(t) or (_TEMPO.search(t) and _QUANDO.search(t))):
        return Intencao.CLIMA
    return Intencao.LIVRE


def emocao_fixa(texto: str) -> str | None:
    """A emoção que a regra impõe à fala, ou None se ela fica com o LLM."""
    return EMOCAO_FIXA.get(classificar(texto))
