"""A fala é sobre o câmpus? (assuntos.toml)"""

import re
import tomllib
from functools import cache
from pathlib import Path

from app.persona.bloqueio import _compilar, normalizar

ARQUIVO = Path(__file__).parent / "assuntos.toml"
_LUGAR = re.compile(
    r"\b(?:onde (?:fica|ficam|e|eh|esta|estao|tem)|como (?:chego|eu chego|faco para chegar|"
    r"vou)|em que bloco|qual bloco|perto de que)\b"
)
_ESCOLA = re.compile(
    r"\b(?:quando|que dia|qual (?:e o|o) horario|horario|que horas|a que horas|tem|teve|"
    r"quantos|quantas|abre|abrem|fecha|fecham|funciona|funcionam|o campus|no campus|"
    r"do campus)\b"
)


@cache
def _padroes(caminho: Path = ARQUIVO) -> tuple[re.Pattern, re.Pattern, re.Pattern]:
    dados = tomllib.loads(caminho.read_text(encoding="utf-8"))
    return tuple(_compilar(dados[chave]) for chave in ("termos", "lugares", "escola"))


def e_do_campus(texto: str) -> bool:
    t = normalizar(texto)
    termos, lugares, escola = _padroes()
    if termos.search(t):
        return True
    if _LUGAR.search(t) and lugares.search(t):
        return True
    return bool(_ESCOLA.search(t) and escola.search(t))
