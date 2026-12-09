"""Classificador por sentido: pega as variações que as regras exatas não preveem.

Vale depois de `regras.classificar`, só quando a fala saiu "livre", e antes do LLM.
A fala vira um vetor (embeddings de um modelo pequeno e multilíngue, na CPU) e é
comparada com os exemplos de `persona/intencoes.toml`: a intenção do exemplo mais
parecido vale se a similaridade (cosseno) passar do limiar dela. Abaixo do limiar,
ou se o mais parecido for um exemplo de [livre], a fala segue para o LLM.

O modelo vem de PEGASUS_SENTIDO_MODELO (vazio desliga a camada). Roda na CPU, numa
thread, para não bloquear o loop de eventos; o registro guarda só a intenção e a
similaridade, nunca o texto.
"""

import asyncio
import logging
import re
import threading
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from app.config import Config
from app.pipeline.regras import Intencao

log = logging.getLogger(__name__)

ARQUIVO = Path(__file__).resolve().parents[1] / "persona" / "intencoes.toml"
LIVRE = "livre"
# Nome em intencoes.toml → (intenção das regras, tipo da resposta de identidade).
INTENCOES: dict[str, tuple[Intencao, str | None]] = {
    "criadores": (Intencao.IDENTIDADE, "criadores"),
    "quem_sou": (Intencao.IDENTIDADE, "quem_sou"),
    "nome": (Intencao.IDENTIDADE, "nome"),
    "menu": (Intencao.MENU, None),
    "privacidade": (Intencao.PRIVACIDADE, None),
    "tema_proibido": (Intencao.BLOQUEIO_TEMA, None),
    "corpo_saude": (Intencao.SAUDE, None),
    "abuso": (Intencao.ABUSO, None),
    "campus": (Intencao.CONHECIMENTO, None),
    "clima": (Intencao.CLIMA, None),
    "piada": (Intencao.PIADA, None),
    "curiosidade": (Intencao.CURIOSIDADE, None),
}
EXEMPLOS_MIN, EXEMPLOS_MAX = 15, 30
# Os modelos E5 foram treinados com este prefixo nas perguntas.
_PREFIXOS = {
    "intfloat/multilingual-e5-small": "query: ",
    "intfloat/multilingual-e5-base": "query: ",
}
# A palavra de ativação no começo não diz nada sobre a intenção.
_ATIVACAO = re.compile(r"^\W*(?:(?:ei|oi|ô|o)\W+)?pegasus\b\W*", re.IGNORECASE)


class IntencoesInvalidas(ValueError):
    pass


@dataclass(frozen=True)
class Intencoes:
    exemplos: dict[str, list[str]]  # inclui [livre]
    limiares: dict[str, float]  # só as intenções de INTENCOES


def ler(caminho: Path = ARQUIVO) -> Intencoes:
    try:
        dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise IntencoesInvalidas(f"{caminho}: TOML inválido: {e}") from None
    desconhecidas = set(dados) - set(INTENCOES) - {LIVRE}
    if desconhecidas:
        raise IntencoesInvalidas(f"{caminho}: intenções desconhecidas {sorted(desconhecidas)}")
    exemplos, limiares = {}, {}
    for nome, secao in dados.items():
        lista = [e.strip() for e in secao.get("exemplos", []) if isinstance(e, str) and e.strip()]
        if not EXEMPLOS_MIN <= len(lista) <= EXEMPLOS_MAX:
            raise IntencoesInvalidas(
                f"{caminho}: [{nome}] tem {len(lista)} exemplos "
                f"(de {EXEMPLOS_MIN} a {EXEMPLOS_MAX})"
            )
        exemplos[nome] = lista
        if nome != LIVRE:
            limiar = secao.get("limiar")
            if not isinstance(limiar, int | float) or not 0 < limiar <= 1:
                raise IntencoesInvalidas(f"{caminho}: [{nome}] precisa de limiar entre 0 e 1")
            limiares[nome] = float(limiar)
    return Intencoes(exemplos, limiares)


class Codificador(Protocol):
    def __call__(self, textos: list[str]) -> np.ndarray:
        """Um vetor normalizado (norma 1) por texto."""


@dataclass(frozen=True)
class Resultado:
    nome: str  # a intenção do exemplo mais parecido (pode ser "livre")
    similaridade: float
    aceita: bool  # passou do limiar e não é "livre"

    @property
    def intencao(self) -> Intencao | None:
        return INTENCOES[self.nome][0] if self.aceita else None

    @property
    def tipo(self) -> str | None:
        """Qual resposta de identidade (criadores, quem_sou, nome), se for o caso."""
        return INTENCOES[self.nome][1] if self.aceita else None


class Classificador:
    def __init__(self, codificar: Codificador, intencoes: Intencoes):
        self._codificar = codificar
        self.limiares = intencoes.limiares
        self._rotulos = [n for n, lista in intencoes.exemplos.items() for _ in lista]
        textos = [e for lista in intencoes.exemplos.values() for e in lista]
        self._vetores = codificar(textos)

    def similaridades(self, texto: str) -> dict[str, float]:
        """A maior similaridade da fala com os exemplos de cada intenção."""
        texto = _ATIVACAO.sub("", texto).strip() or texto
        sims = self._vetores @ self._codificar([texto])[0]
        melhores: dict[str, float] = {}
        for rotulo, sim in zip(self._rotulos, sims, strict=True):
            if sim > melhores.get(rotulo, -1.0):
                melhores[rotulo] = float(sim)
        return melhores

    def classificar(self, texto: str) -> Resultado:
        sims = self.similaridades(texto)
        nome = max(sims, key=sims.__getitem__)
        sim = round(sims[nome], 3)
        aceita = nome != LIVRE and sim >= self.limiares[nome]
        return Resultado(nome, sim, aceita)


def codificador(modelo: str, threads: int = 4) -> Codificador:
    """Embeddings pela média dos tokens (o pooling dos dois modelos medidos), na CPU."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(threads)
    tokenizador = AutoTokenizer.from_pretrained(modelo)
    rede = AutoModel.from_pretrained(modelo).to("cpu").eval()
    prefixo = _PREFIXOS.get(modelo, "")

    def codificar(textos: list[str]) -> np.ndarray:
        x = tokenizador(
            [prefixo + t for t in textos],
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=64,
        )
        with torch.inference_mode():
            h = rede(**x).last_hidden_state
        m = x["attention_mask"].unsqueeze(-1).to(h.dtype)
        v = (h * m).sum(1) / m.sum(1)
        return torch.nn.functional.normalize(v, dim=-1).numpy()

    return codificar


_classificador: Classificador | None = None
_montando = threading.Lock()


def _montar(config: Config) -> Classificador:
    global _classificador
    with _montando:  # duas falas ao mesmo tempo na subida: um só carregamento
        if _classificador is None:
            cod = codificador(config.sentido_modelo, config.sentido_threads)
            _classificador = Classificador(cod, ler())
            log.info(
                "classificador por sentido: %s (%d intenções)",
                config.sentido_modelo,
                len(_classificador.limiares),
            )
    return _classificador


async def carregar(config: Config) -> Classificador | None:
    """Carrega o modelo e codifica os exemplos (uma vez). None se a camada está desligada."""
    if not config.sentido_modelo:
        return None
    if _classificador is not None:
        return _classificador
    return await asyncio.to_thread(_montar, config)


async def classificar(texto: str, config: Config) -> Resultado | None:
    """A intenção da fala pelo sentido; None se a camada está desligada."""
    if (c := await carregar(config)) is None:
        return None
    return await asyncio.to_thread(c.classificar, texto)
