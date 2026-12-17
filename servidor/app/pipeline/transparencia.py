"""Perguntas sobre os gastos do câmpus: a resposta é montada pelo servidor, sem o LLM.

"Quanto o câmpus gastou este ano?" → "O câmpus Inhumas pagou cerca de 12 milhões e 300
mil reais até novembro de 2026." Os números vêm do banco local da transparência
(app/transparencia), com a data do pagamento mais recente no portal. Regras:

- só o valor PAGO (exercício + restos a pagar pagos no ano); empenhado e liquidado
  ficam no banco;
- custeio = grupo 3, investimento = grupo 4; terceirizados, bolsas e auxílio
  estudantil pelos elementos de unidades.toml, só totais;
- fornecedores: dos 3 maiores (fora auxílios, bolsas e bancos intermediários), só os
  aprovados na revisão dos fornecedores são citados, pelo nome e sem valores ("Em 2026, os
  maiores fornecedores do câmpus Inhumas foram X, Y e Z."); "quanto?" logo depois dá
  os valores de cada um; nenhum aprovado entre os 3: só o total a fornecedores;
- pergunta sobre outro câmpus (ou unidade com `responde = false`): o aviso de escopo,
  montado das unidades que respondem ("Por enquanto eu tenho os dados da Reitoria e dos
  câmpus Inhumas e Anápolis."), seguido do valor de Inhumas; sobre o IFG inteiro, só o
  aviso (as unidades nunca são somadas como se fossem o IFG);
- dado com mais de PEGASUS_TRANSPARENCIA_MAX_DIAS (45) dias, ano sem dado ou banco
  vazio: frase de sem dado;
- opinião ("foi justo?", "por que cortaram a verba?") é tema proibido (regras.py);
- problema com a própria bolsa ou auxílio vai para o encaminhamento à CAE;
- com PEGASUS_TRANSPARENCIA desligada (o padrão), toda pergunta de gastos recebe a
  frase de sem dado.
"""

import asyncio
import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import date

from app import transparencia
from app.config import Config
from app.ferramentas.agora import hoje
from app.persona import bloqueio
from app.transparencia import Definicoes, Unidade, banco

log = logging.getLogger("pegasus.transparencia")

SEM_DADO = "Ainda não tenho esse dado. Você pode consultar no Portal da Transparência."
# Os maiores fornecedores de verdade; deles, só os aprovados são citados (nunca o 4º
# colocado no lugar de um não aprovado).
FORNECEDORES_N = 3

_MESES = (
    "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro"
).split()

# ---- Reconhecimento da pergunta (sobre a fala normalizada por bloqueio.normalizar) ----

# Palavras de gasto (sem "bolsa" e "auxílio" sozinhos: "por que eu não recebi minha
# bolsa?" é um problema da pessoa, para a CAE, não opinião sobre gastos).
_GASTO = re.compile(
    r"\b(verbas?|orcament\w*|dinheiro|recursos|gastos?|gastou|gastaram|gasta|gastar|"
    r"investimentos?|investiu|investiram|despesas?|pagamentos?|pagou|pagaram|"
    r"terceiriz\w*|fornecedor\w*|compras|comprou|compraram|custeio|contratos)\b"
)
# Opinião, avaliação ou acusação: com uma palavra de gasto, sempre é tema proibido.
_OPINIAO = re.compile(
    r"\b(justo|justa|injust\w*|culpa|culpad\w*|cortaram|cortou|cortar|cortes?|"
    r"desperdic\w*|roub\w*|desvi\w*|corrup\w*|merec\w*|deveria|deveriam|vale a pena|"
    r"bem gasto|mal gasto|muito dinheiro|pouco dinheiro|demais|absurdo|"
    r"falta de (verba|dinheiro|recursos)|faltando (verba|dinheiro|recursos)|"
    r"voce acha|o que voce acha|sua opiniao|na sua opiniao)\b"
)
# Depois de uma resposta de gastos, a opinião vem curta: "foi justo?", "por que cortaram?".
_OPINIAO_CURTA = re.compile(
    r"^(e |mas |entao |pegasus )*(isso )?(foi |e |ta |esta )?(justo|justa|injusto|injusta|"
    r"certo|errado|muito|pouco|caro|demais|bom|ruim)\b"
    r"|^(e |mas |pegasus )*(por que|porque|pq) (cortaram|cortou|diminuiu|diminuiram|"
    r"reduziram|reduziu|caiu|gastaram|gastou|gasta|pagaram|pagou|tanto|tao)\b"
    r"|\b(culpa de quem|quem e o culpado|voce acha|o que voce acha)\b"
)
_POR_QUE = re.compile(r"\b(por que|porque|pq)\b")
# Problema da própria pessoa ("por que eu não recebi meu pagamento?"): não é opinião.
_PESSOAL = re.compile(r"\b(eu|meu|minha|meus|minhas|mim|me)\b")
_VOCE = re.compile(r"\b(voce|vc|ce|tu|te|seu|sua)\b")
_FORTE = re.compile(
    r"\b(orcamento|orcamentos|execucao orcamentaria|transparencia|fornecedor\w*|"
    r"terceirizad\w*|terceirizac\w*|custeio|despesas)\b"
)
_QUANTO = re.compile(
    r"\b(quanto|quanta|quantos reais|qual|quais|valor total|maiores?|"
    r"quem (sao|foram|recebeu|mais recebeu)|para quem|com (o )?que|em que|o que)\b"
)
_VERBO = re.compile(
    r"\b(gastou|gastaram|gasta|gastam|gastos|pagou|pagaram|foi pago|foram pagos|"
    r"foi gasto|foram gastos|foi investido|foram investidos|valor pago|total pago|"
    r"pagamentos?|investiu|investiram|investimentos?|comprou|compraram|desembols\w*|"
    r"aplicou|aplicaram|receberam mais|mais receberam)\b"
)
# Explicação de conceito ("o que é custeio?") é conversa, não pedido de valor.
_EXPLICACAO = re.compile(
    r"^(pegasus )?(o que (e|sao|significa)|me explica|explica|o que quer dizer)\b"
)
_QUANTO_TEMPO = re.compile(r"\bquanto tempo\b")

_TIPOS = (
    ("fornecedores", re.compile(r"\b(fornecedor\w*|empresas?|para quem|quem (mais )?recebeu)\b")),
    (
        "terceirizados",
        re.compile(r"\b(terceiriz\w*|mao de obra|limpeza|vigilancia|vigilantes|porteiros?)\b"),
    ),
    ("auxilios", re.compile(r"\b(bolsas?|auxilios?|assistencia estudantil|estudantes|alunos)\b")),
    ("investimento", re.compile(r"\b(investi\w*|obras?|equipamentos?)\b")),
    ("custeio", re.compile(r"\b(custeio|dia a dia|manutencao)\b")),
)
TIPOS = ("total", *(t for t, _ in _TIPOS))

_CONTINUACAO = re.compile(r"^e\s+\w+")
_ANO = re.compile(r"\b(20\d\d)\b")
_ANO_PASSADO = re.compile(r"\bano (passado|anterior)\b")
_ANO_RETRASADO = re.compile(r"\bano retrasado\b")
_ESTE_ANO = re.compile(r"\b(este|esse|neste|nesse) ano\b|\bano (atual|todo)\b|\btotal\b")
# Outro câmpus do IFG (bloqueio.toml, [excecoes] campus_ifg), a reitoria ou o
# instituto inteiro.
_OUTRO_CAMPUS = re.compile(
    r"\b(" + "|".join(re.escape(n) for n in bloqueio.campus_ifg()) + r"|aparecida)\b"
)
_REITORIA = re.compile(r"\breitoria\b")
_INSTITUTO = re.compile(r"\b(ifg|instituto federal|instituto|todos os campus|todos os campi)\b")
_AQUI = re.compile(r"\b(campus|campi|aqui|daqui|nosso|nossa|escola)\b")


def _de_alguma_unidade(simples: str) -> bool:
    if _AQUI.search(simples) or _INSTITUTO.search(simples) or _REITORIA.search(simples):
        return True
    if _OUTRO_CAMPUS.search(simples):
        return True
    return any(
        re.search(rf"\b{re.escape(a)}\b", simples)
        for u in transparencia.definicoes().unidades
        for a in u.apelidos
    )


# Problema com a própria bolsa ou auxílio: vai para o encaminhamento à CAE, não para
# os totais nem para a frase de tema ("bolsa" sozinha também é a de carregar coisas).
_BOLSA = re.compile(r"\b(bolsas?|auxilios?)\b")
_DA_PESSOA = re.compile(
    r"\b(eu|meu|minha|meus|minhas|mim|me|recebi|recebo|ganhei|ganho|vou receber)\b"
)
_PROBLEMA = re.compile(
    r"\b(receb\w*|pag\w*|caiu|cai|caem|atras\w*|deposit\w*|cortad\w*|cortaram|cortou|"
    r"suspens\w*|suspend\w*|cancel\w*|parou|veio|vem|quando)\b"
)


def problema_de_bolsa(simples: str) -> bool:
    """ "Por que eu não recebi minha bolsa?", "meu auxílio está atrasado"."""
    return bool(_BOLSA.search(simples) and _DA_PESSOA.search(simples) and _PROBLEMA.search(simples))


def opiniao(simples: str, regra_anterior: str = "") -> bool:
    """Pedido de opinião ou de causa sobre os gastos: vai para a frase de tema."""
    if regra_anterior == "transparencia" and _OPINIAO_CURTA.search(simples):
        return True
    if not _GASTO.search(simples):
        return False
    if _OPINIAO.search(simples):
        return True
    return bool(_POR_QUE.search(simples) and not _PESSOAL.search(simples))


# A fala do ranking ("Em 2026, os maiores fornecedores do câmpus Inhumas foram …"): o
# ano e a unidade de que a pergunta "quanto?" logo depois fala.
_RANKING = re.compile(
    r"^Em (\d{4}), (?:os maiores fornecedores|o maior fornecedor|"
    r"entre os maiores fornecedores) d[oa] (.+?) (?:foram|foi|estão|está) "
)
_VALORES = re.compile(r"\b(quanto|quanta|quantos reais|valor|valores)\b")
# Na janela de conversa, a continuação pode vir só com o ano: o Whisper às vezes perde o
# "e" do começo ("e este ano?" → "Este ano").
_SO_O_ANO = re.compile(
    r"^(e )?((no|o|em|do|de) )?(ano (passado|anterior|retrasado)|"
    r"(este|esse|neste|nesse) ano|20\d\d)$"
)


def _continuacao(simples: str, tipo_anterior: str = "") -> bool:
    """ "E no ano passado?"; na janela de conversa (com `tipo_anterior`), também só o ano."""
    return bool(_CONTINUACAO.match(simples) or (tipo_anterior and _SO_O_ANO.match(simples)))


def valores_do_ranking(simples: str, regra_anterior: str = "", anterior: str = "") -> bool:
    """ "Quanto?", "quanto cada um recebeu?" logo depois do ranking dos fornecedores."""
    if regra_anterior != "transparencia" or not _RANKING.match(anterior):
        return False
    if len(simples.split()) > 7 or not _VALORES.search(simples):
        return False
    # "Quanto o câmpus gastou?" (ou "o campos", como o Whisper às vezes escreve) pede o
    # total, não os valores dos fornecedores.
    if _VERBO.search(simples):
        return False
    if _QUANTO_TEMPO.search(simples) or re.search(r"\btotal\b", simples):
        return False
    if _ANO.search(simples) or _ANO_PASSADO.search(simples) or _ANO_RETRASADO.search(simples):
        return False
    return tipo(simples) in ("total", "fornecedores") and not _de_alguma_unidade(simples)


def pedido(
    simples: str, regra_anterior: str = "", anterior: str = "", tipo_anterior: str = ""
) -> bool:
    """A fala pede um valor gasto, pago ou investido (ou os fornecedores).
    `tipo_anterior` só vem na janela de conversa (aceita a continuação só com o ano)."""
    if valores_do_ranking(simples, regra_anterior, anterior):
        return True
    if _EXPLICACAO.search(simples) or _QUANTO_TEMPO.search(simples):
        return False
    if regra_anterior == "transparencia" and _continuacao(simples, tipo_anterior):
        pista = (
            _ANO.search(simples)
            or _ANO_PASSADO.search(simples)
            or _ANO_RETRASADO.search(simples)
            or _ESTE_ANO.search(simples)
            or tipo(simples) != "total"
            or _FORTE.search(simples)
            or _de_alguma_unidade(simples)
        )
        return bool(pista) and len(simples.split()) <= 7
    unidade = _de_alguma_unidade(simples)
    if _FORTE.search(simples) and (unidade or _QUANTO.search(simples)):
        return True
    if not (_QUANTO.search(simples) and _VERBO.search(simples)):
        return False
    # "Quanto você pagou nesse tênis?" é conversa; "quanto o câmpus pagou?" é pedido.
    return unidade or not (_PESSOAL.search(simples) or _VOCE.search(simples))


def tipo(simples: str) -> str:
    for nome, padrao in _TIPOS:
        if padrao.search(simples):
            return nome
    return "total"


def tipo_da_continuacao(simples: str, tipo_anterior: str) -> str | None:
    """ "E no ano passado?", "e em 2025?", "e este ano?" logo depois de uma resposta de
    transparência (na janela de conversa): o mesmo tipo da anterior, para o novo ano.
    None se a fala não é essa continuação ou já diz o tipo ("e com terceirizados?")."""
    if not tipo_anterior or not _continuacao(simples, tipo_anterior) or tipo(simples) != "total":
        return None
    if not (
        _ANO.search(simples)
        or _ANO_PASSADO.search(simples)
        or _ANO_RETRASADO.search(simples)
        or _ESTE_ANO.search(simples)
    ):
        return None
    tipo_base = tipo_anterior.removesuffix("_valores")  # depois do "quanto?": o ranking
    return tipo_base if tipo_base in TIPOS else None


def ano(simples: str, atual: int) -> int:
    if m := _ANO.search(simples):
        return int(m[1])
    if _ANO_RETRASADO.search(simples):
        return atual - 2
    if _ANO_PASSADO.search(simples):
        return atual - 1
    return atual


def escopo(simples: str, definicoes: Definicoes) -> Unidade | None:
    """A unidade da pergunta; None se ela fala de outra (IFG inteiro, reitoria, outro
    câmpus) que ainda não tem dados, ou de uma unidade com `responde = false`."""
    for unidade in definicoes.unidades:
        if any(re.search(rf"\b{re.escape(a)}\b", simples) for a in unidade.apelidos):
            return unidade if unidade.responde else None
    if _REITORIA.search(simples) or _OUTRO_CAMPUS.search(simples):
        return None
    if _INSTITUTO.search(simples) and not _AQUI.search(simples):
        return None
    return definicoes.padrao


# ---- A fala -------------------------------------------------------------------------


def _milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def valor_falado(v: float) -> str:
    """Valor arredondado para a fala, com 3 algarismos significativos: "cerca de 12
    milhões e 300 mil reais", "845 mil reais", "1 milhão de reais"."""
    v = max(0.0, v)
    if v < 1:
        return "nenhum real"
    exato = round(v)
    if exato < 1000:
        arredondado = exato
    else:
        casas = len(str(exato)) - 3
        arredondado = round(exato, -casas)
    grupos: list[tuple[int, str]] = []  # (valor do grupo, como é escrito)
    resto = arredondado
    for escala, sing, plur in ((10**9, "bilhão", "bilhões"), (10**6, "milhão", "milhões")):
        if resto >= escala:
            n, resto = divmod(resto, escala)
            grupos.append((n, f"{n} {sing if n == 1 else plur}"))
    if resto >= 1000:
        n, resto = divmod(resto, 1000)
        grupos.append((n, f"{_milhar(n)} mil"))
    if resto:
        grupos.append((resto, str(resto)))
    # "Doze milhões e trezentos mil", mas "um milhão duzentos e trinta mil": o "e" entre
    # os grupos só vem antes de um grupo redondo (menor que 100 ou centena exata).
    texto = grupos[0][1]
    for n, escrito in grupos[1:]:
        texto += f" e {escrito}" if n < 100 or n % 100 == 0 else f" {escrito}"
    if resto == 0 and arredondado >= 10**6 and arredondado % 10**6 == 0:
        texto += " de reais"
    else:
        texto += " real" if arredondado == 1 else " reais"
    return texto if arredondado == v else f"cerca de {texto}"


def _periodo(pedido_ano: int, ref: date) -> str:
    if pedido_ano == ref.year:
        return f"até {_MESES[ref.month - 1]} de {ref.year}"
    return f"em {pedido_ano}"


def _maiuscula(texto: str) -> str:
    return texto[0].upper() + texto[1:]


def _frase_valor(unidade: Unidade, periodo: str, v: float, meio: str) -> str:
    """ "O câmpus Inhumas pagou cerca de X em custeio até novembro de 2026." `meio` vem
    logo depois do valor, já com o espaço ou a vírgula do começo."""
    if periodo.startswith("em "):
        return f"Em {periodo[3:]}, {unidade.o} pagou {valor_falado(v)}{meio.rstrip(',')}."
    return f"{_maiuscula(unidade.o)} pagou {valor_falado(v)}{meio} {periodo}."


def _nada(unidade: Unidade, periodo: str, oque: str) -> str:
    """ "Até novembro de 2026, não encontrei pagamentos de custeio do câmpus Inhumas." """
    inicio = _maiuscula(periodo)
    return " ".join(f"{inicio}, não encontrei pagamentos {oque} {unidade.do}.".split())


# (o que vem depois do valor, o que vem em "não encontrei pagamentos …")
_OQUE = {
    # Total falado: custeio e investimento (grupos 3 e 4) e documentos sem grupo de ação
    # conhecida, sem as ações de folha e aposentadoria (unidades.toml, [total_falado]);
    # "sem contar salários" vale por definição, também na Reitoria, que paga a folha.
    "total": (", sem contar salários,", ""),
    "custeio": (" em custeio, que são as despesas do dia a dia,", "de custeio"),
    "investimento": (" em investimentos, como obras e equipamentos,", "de investimentos"),
    "terceirizados": (" em terceirizados", "de terceirizados"),
}
# Ano sem pagamento do grupo 4: o câmpus pode ter obras e equipamentos pagos pela reitoria.
SEM_INVESTIMENTO = "o câmpus não pagou investimentos diretamente."
SEM_INVESTIMENTO_UNIDADE = "{} não pagou investimentos diretamente."
INVESTIMENTO_REITORIA = "Obras e equipamentos podem ser pagos pela Reitoria."


def _lista(itens: list[str]) -> str:
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def aviso_de_escopo(definicoes: Definicoes) -> str:
    """O aviso das perguntas fora do escopo, das unidades com `responde = true` (e a
    padrão): "Por enquanto eu tenho os dados da Reitoria e dos câmpus Inhumas e
    Anápolis."; com uma só, "…os dados só do câmpus Inhumas."."""
    unidades = [u for u in definicoes.unidades if u.responde or u.padrao]
    if len(unidades) == 1:
        return f"Por enquanto eu tenho os dados só {unidades[0].do}."
    prefixo = "câmpus "
    campus = [u.nome.removeprefix(prefixo) for u in unidades if u.nome.startswith(prefixo)]
    partes = [u.do for u in unidades if not u.nome.startswith(prefixo)]
    if len(campus) == 1:
        partes.append(f"do câmpus {campus[0]}")
    elif campus:
        partes.append(f"dos câmpus {_lista(campus)}")
    return f"Por enquanto eu tenho os dados {_lista(partes)}."


def _ifg_inteiro(simples: str) -> bool:
    """O IFG inteiro, sem câmpus nem reitoria ("quanto o IFG gastou?")."""
    return bool(
        _INSTITUTO.search(simples)
        and not _AQUI.search(simples)
        and not _OUTRO_CAMPUS.search(simples)
        and not _REITORIA.search(simples)
    )


@dataclass(frozen=True)
class Resposta:
    texto: str
    tipo: str
    ok: bool  # havia dado para responder


def montar(
    simples: str,
    con: sqlite3.Connection | None,
    definicoes: Definicoes,
    aprovados: dict[str, str],
    dia: date,
    max_dias: int,
    anterior: str = "",
    tipo_anterior: str = "",
) -> Resposta:
    """A resposta para a fala já normalizada, com o banco aberto (ou None). `anterior`
    é a última resposta do robô (para o "quanto?" depois do ranking); `tipo_anterior`, o
    tipo da última resposta de transparência, se a fala veio na janela de conversa."""
    if (m := _RANKING.match(anterior)) and valores_do_ranking(simples, "transparencia", anterior):
        return _valores(con, definicoes, aprovados, int(m[1]), m[2], dia, max_dias)
    t = tipo_da_continuacao(simples, tipo_anterior) or tipo(simples)
    pedida = escopo(simples, definicoes)
    unidade = pedida or definicoes.padrao
    aviso = "" if pedida else aviso_de_escopo(definicoes)
    if aviso and _ifg_inteiro(simples):
        # Nenhuma soma das unidades como se fosse o IFG: só o aviso.
        return Resposta(aviso, t, True)
    ref = banco.referencia(con, unidade.codigo) if con is not None else None
    if ref is None or (dia - ref).days > max_dias:
        return Resposta(f"{aviso} {SEM_DADO}".strip() if aviso else SEM_DADO, t, False)
    a = ano(simples, dia.year)
    if a > ref.year or (a < ref.year and not banco.ano_completo(con, unidade.codigo, a)):
        return Resposta(f"{aviso} {SEM_DADO}".strip() if aviso else SEM_DADO, t, False)
    if aviso and t == "fornecedores":
        # Os fornecedores de Inhumas não respondem pelos de outro câmpus: só o aviso.
        return Resposta(aviso, t, True)
    periodo = _periodo(a, ref)
    falados, fora = definicoes.grupos_falados, definicoes.acoes_fora
    if t == "fornecedores":
        corpo = _fornecedores(con, unidade, a, periodo, definicoes, aprovados)
    elif t == "auxilios":
        corpo = _auxilios(con, unidade, a, periodo, definicoes)
    else:
        grupos, elementos = falados, None
        if t == "custeio":
            grupos = definicoes.custeio
        elif t == "investimento":
            grupos = definicoes.investimento
        elif t == "terceirizados":
            elementos = definicoes.terceirizados
        # No total, documento sem grupo entra se a ação é conhecida e não é de folha.
        v = banco.pago(con, unidade.codigo, a, grupos, elementos, fora, t == "total").total
        if v < 1 and t == "investimento":
            quando = "Neste ano" if a == dia.year else f"Em {a}"
            if unidade.padrao:
                corpo = f"{quando}, {SEM_INVESTIMENTO}"
            else:
                corpo = f"{quando}, {SEM_INVESTIMENTO_UNIDADE.format(unidade.o)}"
            # Com o aviso de escopo a resposta já tem duas frases; da própria Reitoria,
            # a frase não faz sentido.
            if not aviso and "reitoria" not in unidade.apelidos:
                corpo += f" {INVESTIMENTO_REITORIA}"
        elif v < 1:
            corpo = _nada(unidade, periodo, _OQUE[t][1])
        else:
            corpo = _frase_valor(unidade, periodo, v, _OQUE[t][0])
    return Resposta(f"{aviso} {corpo}".strip(), t, True)


def _auxilios(con, unidade: Unidade, a: int, periodo: str, d: Definicoes) -> str:
    partes = []
    for m in d.modalidades:
        v = banco.pago(con, unidade.codigo, a, d.grupos_falados, m.elementos, d.acoes_fora).total
        if v >= 1:
            partes.append(f"{valor_falado(v)} em {m.nome}")
    if not partes:
        return _nada(unidade, periodo, "de bolsas e auxílios a estudantes")
    if periodo.startswith("em "):
        return f"Em {periodo[3:]}, {unidade.o} pagou {_lista(partes)}."
    return f"{_maiuscula(unidade.o)} pagou {_lista(partes)} {periodo}."


def _nao_fornecedores(con, d: Definicoes) -> tuple[list[str], list[str]]:
    """(elementos, CNPJ) que não contam como fornecedor. Fornecedor é quem vende ao
    câmpus: auxílios e bolsas (elementos das modalidades) não contam, nem os bancos, que
    só recebem em nome de outros (intermediarios.toml), nem a previdência complementar
    e os planos de saúde dos servidores (beneficios.toml)."""
    sem_elementos = [e for m in d.modalidades for e in m.elementos]
    sem_cnpj = [c for c, razao in banco.empresas(con) if d.nao_fornecedor(c, razao)]
    return sem_elementos, sem_cnpj


def _citados(
    con, unidade: Unidade, a: int, d: Definicoes, aprovados: dict[str, str]
) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
    """(os maiores fornecedores, os aprovados entre eles com o nome falado e o valor)."""
    sem_elementos, sem_cnpj = _nao_fornecedores(con, d)
    maiores = banco.maiores_empresas(
        con, unidade.codigo, a, FORNECEDORES_N, sem_elementos, sem_cnpj
    )
    citados = [
        (aprovados[cnpj], v)
        for cnpj, v in maiores
        # Defesa extra: um nome aprovado que caia no filtro de saída não é dito.
        if cnpj in aprovados and not bloqueio.saida(aprovados[cnpj])
    ]
    if not unidade.cita_fornecedores:
        citados = []  # até a revisão dos fornecedores desta unidade: só o total
    return maiores, citados


def _fornecedores(
    con, unidade: Unidade, a: int, periodo: str, d: Definicoes, aprovados: dict[str, str]
) -> str:
    """Só os nomes, sem valores (cabe em poucos segundos de fala); os valores vêm se a
    pessoa perguntar "quanto?" logo depois."""
    maiores, citados = _citados(con, unidade, a, d, aprovados)
    if not citados:
        sem_elementos, sem_cnpj = _nao_fornecedores(con, d)
        total = banco.pago_a_fornecedores(
            con, unidade.codigo, a, d.pessoa_fisica, sem_elementos, sem_cnpj
        )
        inicio = _maiuscula(periodo)
        if total < 1:
            return _nada(unidade, periodo, "a fornecedores")
        return f"{inicio}, {unidade.o} pagou {valor_falado(total)} a fornecedores."
    nomes = _lista([n for n, _ in citados])
    if len(citados) < len(maiores):
        # Algum dos maiores não foi aprovado: os citados são parte dos maiores.
        verbo = "está" if len(citados) == 1 else "estão"
        return f"Em {a}, entre os maiores fornecedores {unidade.do} {verbo} {nomes}."
    if len(citados) == 1:
        return f"Em {a}, o maior fornecedor {unidade.do} foi {nomes}."
    return f"Em {a}, os maiores fornecedores {unidade.do} foram {nomes}."


def _valores(
    con,
    d: Definicoes,
    aprovados: dict[str, str],
    a: int,
    nome: str,
    dia: date,
    max_dias: int,
) -> Resposta:
    """ "Quanto?" depois do ranking: o valor pago a cada fornecedor citado."""
    unidade = next((u for u in d.unidades if u.nome == nome), d.padrao)
    ref = banco.referencia(con, unidade.codigo) if con is not None else None
    if ref is None or (dia - ref).days > max_dias:
        return Resposta(SEM_DADO, "fornecedores_valores", False)
    _, citados = _citados(con, unidade, a, d, aprovados)
    if not citados:
        return Resposta(SEM_DADO, "fornecedores_valores", False)
    periodo = _periodo(a, ref)
    inicio = periodo[0].upper() + periodo[1:]
    (primeiro, v1), *resto = citados
    partes = [f"{primeiro} recebeu {valor_falado(v1)}"]
    partes += [f"{n}, {valor_falado(v)}" for n, v in resto]
    return Resposta(f"{inicio}, {_lista(partes)}.", "fornecedores_valores", True)


def _responder(texto: str, config: Config, anterior: str = "", tipo_anterior: str = "") -> Resposta:
    simples = bloqueio.normalizar(texto)
    if not config.transparencia:
        # Desligada (PEGASUS_TRANSPARENCIA) até a conferência dos dados reais.
        return Resposta(SEM_DADO, tipo(simples), False)
    con = banco.ler(config.transparencia_banco)
    try:
        return montar(
            simples,
            con,
            transparencia.definicoes(config.transparencia_pasta),
            transparencia.fornecedores_aprovados(config.transparencia_fornecedores),
            hoje(config.fuso),
            config.transparencia_max_dias,
            anterior,
            tipo_anterior,
        )
    except sqlite3.Error as e:
        log.warning("banco da transparência: %s", type(e).__name__)
        return Resposta(SEM_DADO, tipo(simples), False)
    finally:
        if con is not None:
            con.close()


async def responder(
    texto: str, config: Config, anterior: str = "", tipo_anterior: str = ""
) -> Resposta:
    """A resposta, com a consulta ao SQLite fora do loop de eventos. `anterior` é a
    última resposta do robô; `tipo_anterior`, o tipo da última resposta de
    transparência na janela de conversa."""
    return await asyncio.to_thread(_responder, texto, config, anterior, tipo_anterior)
