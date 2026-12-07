"""Interface para a base do START (RAG), ainda não ligada.

Quando houver a base do START, uma implementação de `FonteExterna` devolve fatos
(já revisados) para a fala, e o llm.py os junta aos da base local antes do BM25.
Por enquanto não há nenhuma fonte externa: `fontes()` devolve uma lista vazia."""

from typing import Protocol

from app.conhecimento import Fato


class FonteExterna(Protocol):
    nome: str

    async def buscar(self, texto: str, k: int = 3) -> list[Fato]:
        """Os até `k` fatos da fonte mais próximos da fala, só os revisados."""
        ...


def fontes() -> list[FonteExterna]:
    return []
