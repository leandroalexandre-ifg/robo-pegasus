"""Instrumentação da execução de um turno (seleção do LLM, experimentos/selecao_llm, E2 §7.1).

Cada turno guarda o que efetivamente executou: o caminho principal, a lista de
componentes (com cada chamada ao LLM, sua finalidade e seus tokens) e o resultado
final. Só vai ao registro com PEGASUS_INSTRUMENTACAO=1, e só com tempos, contagens,
nomes e ids, nunca texto.

As chamadas ao LLM (llm.py) encontram a Execucao do turno por uma ContextVar, posta
por turno.falar só com a instrumentação ligada (`no_turno`) e restaurada no fim do
turno: as tarefas criadas durante o turno (emoção em paralelo, extração da busca)
herdam o contexto; turnos simultâneos (outras sessões, a prévia) têm cada um o seu.

Dado ausente é None, nunca 0: uma chamada cancelada antes do `usage` fica sem tokens.
"""

import contextlib
import contextvars
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

# Finalidades das chamadas ao LLM. As auxiliares não produzem o texto da resposta.
FINALIDADES = ("resposta", "segunda_rodada", "visao", "emocao", "extracao")
AUXILIARES = frozenset({"emocao", "extracao"})
# Componentes cujo resultado indica uma falha com fallback (o turno ainda respondeu).
# "invalida": a emoção do LLM veio sem uma emoção reconhecível e virou neutro.
_FALHAS_PARCIAIS = frozenset({"erro", "timeout", "atrasada", "cancelada", "invalida"})
# regras.Intencao que são respostas de segurança (bloqueio na entrada).
SEGURANCA = {
    "crise": "crise",
    "abuso": "abuso",
    "bloqueio_palavrao": "palavrao",
    "bloqueio_tema": "tema",
    "saude": "saude",
}
_COM_LLM = frozenset({"livre", "conta", "clima"})

_atual: contextvars.ContextVar["Execucao | None"] = contextvars.ContextVar("execucao", default=None)


def atual() -> "Execucao | None":
    return _atual.get()


@contextlib.contextmanager
def no_turno(execucao: "Execucao | None") -> Iterator[None]:
    """Liga a Execucao ao contexto do turno (None: instrumentação desligada) e restaura
    o valor anterior no fim, mesmo com cancelamento."""
    token = _atual.set(execucao)
    try:
        yield
    finally:
        try:
            _atual.reset(token)
        except ValueError:  # fechado em outro contexto (gerador coletado): só desliga
            _atual.set(None)


_ESPACOS = re.compile(r"\s+")


def _normalizar(texto: str) -> str:
    return _ESPACOS.sub(" ", texto).strip()


@dataclass
class Chamada:
    """Uma chamada ao LLM."""

    finalidade: str
    ferramentas: int = 0  # ferramentas oferecidas no pedido
    fluxo: bool = True  # streaming: tem TTFT; sem fluxo: só a latência (duracao_ms)
    _inicio: float = field(default_factory=time.perf_counter, repr=False)
    ttft_ms: float | None = None  # só em fluxo: até o 1º pedaço com conteúdo
    duracao_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cached_tokens: int | None = None
    finish_reason: str | None = None
    resultado: str | None = None  # ok, erro, cancelada; None enquanto não terminou
    caracteres: int = 0  # caracteres de texto com conteúdo devolvidos (nunca o texto)
    # O texto devolvido, só em memória durante o turno (para saber a origem de cada
    # frase entregue); nunca vai ao registro.
    _texto: list[str] = field(default_factory=list, repr=False)
    descartada: bool = False  # o texto gerado foi descartado (consenso, divergência…)

    @property
    def auxiliar(self) -> bool:
        return self.finalidade in AUXILIARES

    def primeiro(self) -> None:
        if self.fluxo and self.ttft_ms is None:
            self.ttft_ms = (time.perf_counter() - self._inicio) * 1000

    def texto(self, pedaco: str, com_conteudo: bool = True) -> None:
        """Um pedaço de texto devolvido; só os com conteúdo (letras ou números) contam
        em `caracteres`, mas todos entram no texto (para comparar as frases)."""
        if com_conteudo:
            self.caracteres += len(pedaco)
        self._texto.append(pedaco)

    def descartar(self) -> None:
        self.descartada = True
        self._texto.clear()

    @property
    def texto_entregavel(self) -> str:
        return "" if self.descartada else "".join(self._texto)

    def uso(self, usage) -> None:
        """Lê o `usage` da resposta (ou do último pedaço do fluxo), se houver."""
        if usage is None:
            return
        self.prompt_tokens = getattr(usage, "prompt_tokens", None)
        self.completion_tokens = getattr(usage, "completion_tokens", None)
        detalhes = getattr(usage, "prompt_tokens_details", None)
        if detalhes is not None:
            self.cached_tokens = getattr(detalhes, "cached_tokens", None)

    def fim(self, resultado: str) -> None:
        if self.resultado is None:
            self.resultado = resultado
            self.duracao_ms = (time.perf_counter() - self._inicio) * 1000

    def resumo(self) -> dict:
        return {
            "nome": f"llm:{self.finalidade}",
            "auxiliar": self.auxiliar,
            # "pendente": ainda não tinha terminado quando o turno foi registrado
            # (emoção que chegou tarde, por exemplo); não é o mesmo que cancelada.
            "resultado": self.resultado or "pendente",
            "fluxo": self.fluxo,
            "descartada": self.descartada,
            "ferramentas": self.ferramentas,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cached_tokens": self.cached_tokens,
            "finish_reason": self.finish_reason,
            "ttft_ms": _ms(self.ttft_ms),
            "duracao_ms": _ms(self.duracao_ms),
        }


def _ms(valor: float | None) -> float | None:
    return None if valor is None else round(valor, 1)


@dataclass
class Execucao:
    """O que executou num turno. `componentes` guarda os que não são chamadas ao LLM,
    na ordem em que executaram; `chamadas`, as chamadas ao LLM."""

    componentes: list[dict] = field(default_factory=list)
    chamadas: list[Chamada] = field(default_factory=list)
    regra_inicial: str = ""
    origens: list[str] = field(default_factory=list)  # por frase entregue: llm/deterministica
    modificado: list[str] = field(default_factory=list)
    falha_componente: str | None = None

    def componente(self, nome: str, resultado: str, **dados) -> None:
        self.componentes.append({"nome": nome, "resultado": resultado, **dados})

    def chamada(self, finalidade: str, ferramentas: int = 0, fluxo: bool = True) -> Chamada:
        c = Chamada(finalidade, ferramentas, fluxo)
        self.chamadas.append(c)
        return c

    def falhou(self, componente: str) -> None:
        """O primeiro componente que falhou (os seguintes costumam ser consequência)."""
        if self.falha_componente is None:
            self.falha_componente = componente

    def modificar(self, como: str) -> None:
        if como not in self.modificado:
            self.modificado.append(como)

    @property
    def caracteres_llm(self) -> int:
        """Texto com conteúdo devolvido pelas chamadas que produzem a resposta, sem o
        descartado."""
        return sum(c.caracteres for c in self.chamadas if not c.auxiliar and not c.descartada)

    def origem_da_frase(self, frase: str) -> str:
        """Origem de uma frase entregue: "llm" se ela está no texto que as chamadas de
        resposta devolveram (e não foi descartado); senão, o texto é do servidor
        (clima, conta, consenso da busca, fala pronta). Não basta ter havido texto do
        LLM antes: a fala do consenso vem depois de um começo de geração descartado."""
        alvo = _normalizar(frase)
        if not alvo:
            return "deterministica"
        for c in self.chamadas:
            if not c.auxiliar and alvo in _normalizar(c.texto_entregavel):
                return "llm"
        return "deterministica"

    def resumo(self, *, frases: int, tipo: str, reserva: bool = False) -> dict:
        """O objeto `execucao` do registro."""
        componentes = [*self.componentes, *(c.resumo() for c in self.chamadas)]
        return {
            "caminho_principal": self.caminho_principal(),
            "componentes": componentes,
            "resultado": self.resultado(frases=frases, tipo=tipo, reserva=reserva),
            "indicadores": self.indicadores(),
        }

    def caminho_principal(self) -> str:
        regra = self.regra_inicial
        if not regra:
            return "nenhum"
        if regra in SEGURANCA:
            return f"seguranca:{SEGURANCA[regra]}"
        if regra in ("conhecimento", "visao", "emocional"):
            return regra
        if regra in _COM_LLM:
            ferramenta = any(c["nome"].startswith("ferramenta:") for c in self.componentes)
            return "ferramenta" if ferramenta else "livre"
        return f"regra:{regra}"

    def resultado(self, *, frases: int, tipo: str, reserva: bool = False) -> dict:
        if not frases:
            origem = "nenhuma"
        elif "llm" in self.origens and "deterministica" in self.origens:
            origem = "hibrida"  # parte das frases do LLM, parte do servidor
        elif "llm" in self.origens:
            origem = "llm"
        else:
            origem = "deterministica"
        modificado = list(self.modificado)
        if "corte_frases" in modificado and not self._cortou_geracao():
            modificado.remove("corte_frases")  # o limite coincidiu com o fim da geração
        falha = None
        if tipo == "falha" or reserva:
            falha = "total"
            if reserva:
                self.falhou("llm:resposta")
        elif self._falhas_parciais():
            falha = "parcial"
        resultado = {
            "origem_texto": origem,
            "modificado": modificado or False,
            "falha": falha,
            "falha_componente": self.falha_componente if falha else None,
        }
        if tipo == "interrompido":
            resultado["interrompido"] = True
        return resultado

    def _cortou_geracao(self) -> bool:
        return any(c.resultado == "cancelada" for c in self.chamadas if not c.auxiliar)

    def _falhas_parciais(self) -> bool:
        if any(c["resultado"] in _FALHAS_PARCIAIS for c in self.componentes):
            for c in self.componentes:
                if c["resultado"] in _FALHAS_PARCIAIS:
                    self.falhou(c["nome"])
                    break
            return True
        erros = [c for c in self.chamadas if c.resultado == "erro"]
        if erros:
            self.falhou(f"llm:{erros[0].finalidade}")
            return True
        return False

    def indicadores(self) -> dict:
        """As distinções do E2 §7.1, derivadas (também recalculáveis na análise)."""
        chamadas = self.chamadas
        llm_texto = "llm" in self.origens
        return {
            "sem_chamada_llm": not chamadas,
            # Pelo menos uma chamada, todas auxiliares, e a resposta não veio do LLM.
            "so_auxiliares": bool(chamadas) and all(c.auxiliar for c in chamadas) and not llm_texto,
        }
