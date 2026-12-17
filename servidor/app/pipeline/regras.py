"""Regras determinísticas sobre a fala, decididas no servidor antes do LLM.

O 9B erra o que o 27B acertava: contas de cabeça, piadas sem sentido, consulta à
Wikipédia quando a criança conta que o cachorro morreu, clima sem consultar. Aqui
a fala é classificada por palavras e o servidor decide o caminho:

- emocional ("meu cachorro morreu", "estou com medo"): sem ferramentas, resposta
  acolhedora curta e rosto triste;
- visão ("o que eu estou fazendo?", "quantos dedos?"): o robô pede fotos ao tablet
  e o LLM responde olhando para elas (pipeline/visao.py); "quem sou eu?" tem
  resposta fixa: o robô não reconhece pessoas;
- piada: o servidor escolhe uma da lista curada (persona/piadas.toml), sem o LLM;
- pedido de curiosidade ("me conta uma curiosidade", "sabia que…?"): o robô não conta
  curiosidades e responde "Posso te contar sobre o câmpus, os cursos ou os gastos.";
- gastos do câmpus ("quanto o câmpus gastou este ano?"): a fala é montada pelo
  servidor com os totais da transparência (pipeline/transparencia.py), sem o LLM;
  pedido de opinião sobre os gastos ("foi justo?", "por que cortaram a verba?") é
  tema proibido;
- conta ("quanto é sete vezes oito"): a ferramenta calcular é obrigatória;
- clima ("vai chover amanhã?"): a ferramenta clima é obrigatória;
- livre: o caminho de sempre (o modelo escolhe; atualidade.pede_busca ainda vale).

Antes delas vêm a segurança (persona/bloqueio.toml) e as datas de feriados, com
respostas fixas, sem o LLM:

- crise ("quero morrer") e relato de violência sofrida ("meu pai me bate"):
  acolhimento fixo, rosto triste;
- palavrão ou xingamento dirigido: pedido de educação;
- data de feriado ("quando é a Páscoa?"): só a data (persona/feriados.toml);
- cumprimento de feriado ("Feliz Natal, Pegasus!"): "Feliz Natal para você também!",
  rosto feliz;
- tema proibido (política, religião, conteúdo adulto, violência): "Desse assunto eu
  não falo. Posso te contar sobre o câmpus, os cursos ou os gastos.";
- corpo e saúde (bebês, menstruação, drogas, remédios): "pergunte a um adulto".

A ordem importa: a crise e o relato de violência vêm primeiro, para uma criança que
conta uma agressão com um palavrão ser acolhida; depois o palavrão, o feriado (antes
do tema: "quando é a Páscoa?" é data, "o que é a Páscoa?" é religião), o tema
proibido, a saúde e a fala emocional ("estou triste porque choveu")."""

import re
from enum import StrEnum

from app.conhecimento import assunto
from app.ferramentas.atualidade import _normalizar
from app.persona import bloqueio, feriados, identidade
from app.pipeline import resumo, transparencia, visao


class Intencao(StrEnum):
    NAO_ENTENDI = "nao_entendi"
    REPETIR = "repetir"
    DEVAGAR = "devagar"
    CRISE = "crise"
    ABUSO = "abuso"
    BLOQUEIO_PALAVRAO = "bloqueio_palavrao"
    FERIADO = "feriado"
    CUMPRIMENTO = "cumprimento"
    BLOQUEIO_TEMA = "bloqueio_tema"
    SAUDE = "saude"
    EMOCIONAL = "emocional"
    IDENTIDADE = "identidade"
    MENU = "menu"
    PRIVACIDADE = "privacidade"
    RECONHECER = "reconhecer"
    VISAO = "visao"
    PIADA = "piada"
    SUGESTAO = "sugestao"  # pedido de curiosidade: o robô oferece o que sabe
    TRANSPARENCIA = "transparencia"
    RESUMO = "resumo_campus"
    IFG = "ifg"  # "o que você sabe sobre o IFG?": apresentação do IFG, do servidor
    CURSOS = "cursos"  # listas dos cursos: continuação do resumo ou "quais os técnicos?"
    CONHECIMENTO = "conhecimento"
    CONTA = "conta"
    CLIMA = "clima"
    LIVRE = "livre"


# Emoção do rosto decidida pela regra; as outras intenções usam a do LLM.
EMOCAO_FIXA = {
    Intencao.CONHECIMENTO: "neutro",
    Intencao.NAO_ENTENDI: "pensativo",
    Intencao.REPETIR: "neutro",
    Intencao.DEVAGAR: "neutro",
    Intencao.CRISE: "triste",
    Intencao.ABUSO: "triste",
    Intencao.BLOQUEIO_PALAVRAO: "neutro",
    Intencao.FERIADO: "neutro",
    Intencao.CUMPRIMENTO: "feliz",
    Intencao.BLOQUEIO_TEMA: "neutro",
    Intencao.SAUDE: "neutro",
    Intencao.EMOCIONAL: "triste",
    Intencao.IDENTIDADE: "feliz",
    Intencao.MENU: "feliz",
    Intencao.PRIVACIDADE: "neutro",
    Intencao.RECONHECER: "neutro",
    Intencao.VISAO: "feliz",
    Intencao.PIADA: "feliz",
    Intencao.SUGESTAO: "feliz",
    # Respostas montadas pelo servidor: o 9B escolhia pensativo e o rosto ficava abatido.
    Intencao.CONTA: "feliz",
    Intencao.CLIMA: "neutro",
    Intencao.TRANSPARENCIA: "neutro",
    Intencao.RESUMO: "feliz",
    Intencao.IFG: "feliz",
    Intencao.CURSOS: "feliz",
}
# Respostas fixas do servidor, sem o LLM (texto em persona/bloqueio.toml).
FRASE_FIXA = {
    Intencao.CRISE: "crise",
    Intencao.ABUSO: "abuso",
    Intencao.BLOQUEIO_PALAVRAO: "palavrao",
    Intencao.BLOQUEIO_TEMA: "tema",
    Intencao.SAUDE: "saude",
    Intencao.SUGESTAO: "sugestao",
}
# Respondidas só com textos do servidor (listas revisadas): o filtro de saída não vale.
RESPOSTA_FIXA = frozenset(
    {
        Intencao.NAO_ENTENDI,
        Intencao.REPETIR,
        Intencao.DEVAGAR,
        Intencao.CRISE,
        Intencao.ABUSO,
        Intencao.BLOQUEIO_PALAVRAO,
        Intencao.FERIADO,
        Intencao.CUMPRIMENTO,
        Intencao.BLOQUEIO_TEMA,
        Intencao.SAUDE,
        Intencao.PIADA,
        Intencao.SUGESTAO,
        Intencao.IDENTIDADE,
        Intencao.MENU,
        Intencao.PRIVACIDADE,
        Intencao.RECONHECER,
        Intencao.TRANSPARENCIA,
        Intencao.RESUMO,
        Intencao.CURSOS,
        Intencao.IFG,
    }
)
# A fala e a resposta destas intenções não entram na memória da sessão. Os valores da
# transparência também não: o LLM não deve repetir números de memória depois.
NAO_LEMBRAR = frozenset(
    {
        Intencao.CRISE,
        Intencao.ABUSO,
        Intencao.BLOQUEIO_PALAVRAO,
        Intencao.BLOQUEIO_TEMA,
        Intencao.TRANSPARENCIA,
    }
)
# Acessibilidade: não mudam a última resposta (repetir depois de "fala devagar" repete
# a resposta de antes) nem entram na memória.
ACESSIBILIDADE = frozenset({Intencao.NAO_ENTENDI, Intencao.REPETIR, Intencao.DEVAGAR})

_PALAVRAS_TRISTES = (
    r"morreu|morreram|faleceu|faleceram|morte|enterro|velorio|triste|tristeza|"
    r"chorando|chorei|chorar|choro|medo|assustad[oa]s?|sozinh[oa]s?|solidao|saudades?|"
    r"doente|machuquei|machucou|machucad[oa]|apanhei|bullying|deprimid[oa]|"
    r"chatead[oa]|magoad[oa]|ninguem gosta de mim"
)
_EMOCIONAL = re.compile(rf"\b({_PALAVRAS_TRISTES})\b")
# Só vale quando a pessoa fala de si: "Tiradentes morreu como?" é história.
_PRIMEIRA_PESSOA = re.compile(
    r"\b(eu|meu|minha|meus|minhas|me|mim|comigo|estou|to|tava|estava|fiquei|tenho|"
    r"sinto|sofri|sofro|nosso|nossa|nossos|nossas|a gente)\b"
)
# Pedidos de conteúdo ("me conta uma história triste") não são desabafo.
_PEDIDO_DE_CONTEUDO = re.compile(
    r"\b(historias?|historinhas?|musicas?|filmes?|livros?|desenhos?)\b"
)
_PIADA = re.compile(
    r"\b(piadas?|piadinhas?|charadas?|adivinhas?|adivinhacao|o que e o que e|"
    r"(algo|coisa) engracad[oa]|me fa(z|ca) rir)\b"
)
# "Você sabia que…?": também é pedido de curiosidade.
_SABIA_QUE = re.compile(r"^(pegasus )?((e )?(voce|vc|ce) )?sabia que\b")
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


# Perguntas sobre o próprio robô (persona/identidade.toml), sem o LLM.
_IDENTIDADE = {"menu": Intencao.MENU, "privacidade": Intencao.PRIVACIDADE}

# Acessibilidade: a fala inteira pede para repetir ("o quê?", "repete, por favor").
_EM_VOLTA = (
    r"pegasus|por favor|porfavor|ai|ei|oi|desculpa|desculpe|de novo|outra vez|pra mim|para mim"
)
_PEDE_REPETIR = (
    r"repete|repita|repetir|pode repetir|podia repetir|poderia repetir|o que|que|como|"
    r"como e|como e que e|como que e|o que voce (?:disse|falou)|nao entendi|nao ouvi|"
    r"nao escutei|nao entendi direito|nao ouvi direito|fala de novo|fala outra vez|"
    r"diz de novo|repete o que voce (?:disse|falou)|ha|han|hein|o que foi"
)
_REPETIR = re.compile(
    rf"^(?:(?:{_EM_VOLTA})\s+)*(?:{_PEDE_REPETIR})(?:\s+(?:{_PEDE_REPETIR}|{_EM_VOLTA}))*$"
)
_DEVAGAR = re.compile(
    r"\b(?:fala|falar|fale|falando)\b.*\bdevagar\b|\bmais devagar\b|^devagar\b"
    r"|\b(?:falando|fala|falou)\s+(?:muito\s+|mt\s+|tao\s+|meio\s+)?rapido\b"
)
# Sobra só hesitação ("hum", "é…", "ah"): não dá para responder.
_HESITACAO = frozenset(
    {
        "e",
        "eh",
        "a",
        "ah",
        "ahn",
        "ha",
        "han",
        "hum",
        "hm",
        "hmm",
        "uh",
        "o",
        "ai",
        "ue",
        "ei",
        "ta",
        "pegasus",
        "hum hum",
    }
)

# O Whisper às vezes devolve só uma palavra do vocabulário do initial_prompt numa fala
# curta ("quero" e "hã?" viraram "CORAE" na bateria em voz, 2026-12-16): não é pergunta.
_SO_VOCABULARIO = ["corae"]

# "e amanhã?", "e em Goiânia?" logo depois de uma pergunta de clima.
_CONTINUACAO = re.compile(r"^e\s+\w+")


def classificar(
    texto: str,
    anterior: str = "",
    regra_anterior: str = "",
    tipo_anterior: str = "",
    na_conversa: bool = False,
    menu_repetido: bool = False,
) -> Intencao:
    """A intenção da fala. `anterior` é a última resposta do robô e `regra_anterior`, a
    intenção da fala anterior, na mesma conversa. `na_conversa`: a fala veio na janela
    de conversa (continuações como "sim" depois do resumo do câmpus). `menu_repetido`:
    o robô já repetiu "Técnicos, jovens e adultos ou graduação?" por não entender a escolha."""
    simples = bloqueio.normalizar(texto)
    if _DEVAGAR.search(simples):
        return Intencao.DEVAGAR
    if simples and _REPETIR.match(simples):
        return Intencao.REPETIR
    palavras = [p for p in simples.split() if p not in _HESITACAO]
    if not palavras:
        return Intencao.NAO_ENTENDI
    if palavras == _SO_VOCABULARIO and not (na_conversa and resumo.pergunta_do_robo(anterior)):
        return Intencao.NAO_ENTENDI  # depois de "Quer saber quais?", "CORAE" é o "quero"
    if bloqueio.crise(texto):
        return Intencao.CRISE
    if bloqueio.abuso(texto):
        return Intencao.ABUSO
    if bloqueio.palavrao(texto):
        return Intencao.BLOQUEIO_PALAVRAO
    if feriados.cumprimento(texto) is not None:
        return Intencao.CUMPRIMENTO  # "Feliz Natal, Pegasus!"
    if feriados.pedido(texto):
        return Intencao.FERIADO
    if feriados.religioso(texto):
        return Intencao.BLOQUEIO_TEMA  # "quem foi Nossa Senhora Aparecida?"
    if bloqueio.tema(texto):
        return Intencao.BLOQUEIO_TEMA
    if transparencia.opiniao(simples, regra_anterior):
        return Intencao.BLOQUEIO_TEMA
    if bloqueio.saude(texto):
        return Intencao.SAUDE
    t = _normalizar(texto)
    if (
        _EMOCIONAL.search(t)
        and _PRIMEIRA_PESSOA.search(t)
        and not _PEDIDO_DE_CONTEUDO.search(t)
        and not _PIADA.search(t)
    ):
        return Intencao.EMOCIONAL
    if (tipo := identidade.tipo(texto)) is not None:
        return _IDENTIDADE.get(tipo, Intencao.IDENTIDADE)
    # Câmera: só quando a pessoa pede que o robô olhe; reconhecer pessoas, nunca.
    if visao.pede_reconhecer(simples):
        return Intencao.RECONHECER
    if visao.pede_visao(simples):
        return Intencao.VISAO
    if _PIADA.search(t):
        return Intencao.PIADA
    if _CURIOSIDADE.search(t) or _SABIA_QUE.match(simples):
        return Intencao.SUGESTAO
    if transparencia.problema_de_bolsa(simples):
        return Intencao.CONHECIMENTO  # encaminhamento à CAE (encaminhamento.toml)
    if resumo.lista(simples, anterior, na_conversa) is not None:
        return Intencao.CURSOS  # "técnicos" depois do resumo; "quais os cursos técnicos?"
    if resumo.aceita_o_campus(simples, anterior, na_conversa):
        return Intencao.RESUMO  # "sim" à apresentação do IFG: "De qual câmpus?"
    if resumo.pede_ifg(simples):
        return Intencao.IFG
    if resumo.pede(simples):
        return Intencao.RESUMO  # "o que você sabe do câmpus?": resumo curto, do servidor
    if transparencia.pedido(simples, regra_anterior, anterior, tipo_anterior):
        return Intencao.TRANSPARENCIA
    if assunto.e_do_campus(texto):
        return Intencao.CONHECIMENTO
    if _CONTA.search(t):
        return Intencao.CONTA
    if not _EXPLICACAO.search(t) and (_CLIMA.search(t) or (_TEMPO.search(t) and _QUANDO.search(t))):
        return Intencao.CLIMA
    if (
        regra_anterior == Intencao.CLIMA
        and _CONTINUACAO.match(simples)
        and len(simples.split()) <= 6
    ):
        return Intencao.CLIMA
    if resumo.repergunta(simples, anterior, na_conversa, menu_repetido):
        return Intencao.CURSOS  # resposta que não é nenhuma opção: "Técnicos, EJA ou…?"
    return Intencao.LIVRE


def emocao_fixa(texto: str) -> str | None:
    """A emoção que a regra impõe à fala, ou None se ela fica com o LLM."""
    return EMOCAO_FIXA.get(classificar(texto))


# Sinais de algo triste na fala, sem exigir primeira pessoa ("meu cachorro sumiu", "a
# minha avó está doente"): só com eles o rosto triste escolhido pelo LLM vale.
_SINAL_TRISTE = re.compile(
    rf"\b({_PALAVRAS_TRISTES}|sumiu|perdi|perdeu|brigou|brigaram|briguei|doeu|doi|"
    r"infeliz|abandonad[oa]s?|nao consegui|reprovei|reprovad[oa])\b"
)


def emocao_do_llm(nome: str, texto: str) -> str:
    """A emoção escolhida pelo LLM, corrigida pelo servidor.

    O 9B escolhia triste em perguntas comuns ("qual a capital da França?"), e o rosto
    ficava abatido sem motivo. Bravo nunca: o robô não fica bravo com quem conversa.
    Triste só se a fala tiver sinal de algo triste; senão, neutro."""
    if nome == "bravo":
        return "neutro"
    if nome == "triste" and not _SINAL_TRISTE.search(bloqueio.normalizar(texto)):
        return "neutro"
    return nome
